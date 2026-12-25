"""Two-round real-source catalog verifier.

Usage:
  .venv/bin/python -m checks.verify_catalog catalog/pilot-6.json --doh
  .venv/bin/python -m checks.verify_catalog catalog/sources.json --doh --sample-links 3
"""

from __future__ import annotations

import argparse
import json
import secrets
import ssl
import time
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote, urlsplit

import certifi
from fastapi.testclient import TestClient

from server.app import create_app
from server.auth import initialize
from server.extract import canonicalize_url
from server.net import FetchError, is_public_ip, safe_fetch
from server.storage import database


def _doh_lookup(host: str, region: str = "global") -> str | None:
    ctx = ssl.create_default_context(cafile=certifi.where())
    qhost = quote(host, safe="")
    endpoints = (
        [
            f"https://223.5.5.5/resolve?name={qhost}&type=A",
            f"https://1.1.1.1/dns-query?name={qhost}&type=A",
        ]
        if region == "cn"
        else [
            f"https://1.1.1.1/dns-query?name={qhost}&type=A",
            f"https://223.5.5.5/resolve?name={qhost}&type=A",
        ]
    )
    for url in endpoints:
        req = urllib.request.Request(
            url, headers={"Accept": "application/dns-json", "User-Agent": "Shiqu/0.4"}
        )
        try:
            with urllib.request.urlopen(req, timeout=5, context=ctx) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception:
            # Try fallback DoH endpoint on any network or JSON error
            continue
        for ans in data.get("Answer") or []:
            candidate = str(ans.get("data") or "").strip()
            if ans.get("type") == 1 and is_public_ip(candidate):
                return candidate
    return None


def make_fetcher(use_doh: bool, host_regions: dict[str, str] | None = None):
    cache: dict[str, str] = {}
    regions = host_regions or {}

    def resolve_ip(host: str, _port: int) -> str:
        key = host.rstrip(".").lower()
        if key not in cache:
            ip = _doh_lookup(key, regions.get(key, "global"))
            if not ip:
                raise FetchError(502, f"DoH 无法解析公网地址：{key}")
            cache[key] = ip
        return cache[key]

    def fetcher(url: str, headers: dict[str, str] | None = None):
        if use_doh:
            return safe_fetch(url, headers=headers, timeout=14.0, resolver=resolve_ip)
        return safe_fetch(url, headers=headers, timeout=14.0)

    return fetcher


def verify_catalog(path: str, *, use_doh: bool = False, sample_links: int = 3) -> int:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    entries = raw["sources"] if isinstance(raw, dict) else raw
    host_regions = {}
    for e in entries:
        h = (urlsplit(e["url"]).hostname or "").lower()
        if h:
            host_regions[h] = e.get("region", "global")

    fetcher = make_fetcher(use_doh, host_regions)
    with TemporaryDirectory() as directory:
        app = create_app(directory, fetch=fetcher)
        password = secrets.token_urlsafe(24)
        initialize(directory, "temporary", password)
        with database(directory) as db:
            db.execute("DELETE FROM sources")

        with TestClient(app) as client:
            tok = client.post(
                "/v1/login",
                json={"name": "temporary", "password": password, "device": "Verifier"},
            ).json()["token"]
            client.headers["Authorization"] = "Bearer " + tok

            imp1 = client.post("/v1/sources/import", json={"sources": entries})
            imp1.raise_for_status()
            imp2 = client.post("/v1/sources/import", json={"sources": entries})
            imp2.raise_for_status()
            assert imp2.json()["added"] == 0, f"重复导入不应新增: {imp2.json()}"
            print(
                f"IMPORT first={imp1.json()} repeat={imp2.json()} (idempotent OK)"
            )

            sources = client.get("/v1/sources").json()
            passed = []
            failed = []
            for src in sources:
                sid = src["id"]
                t0 = time.monotonic()
                r1 = client.post(f"/v1/sources/{sid}/refresh")
                d1 = time.monotonic() - t0
                if r1.status_code != 200:
                    err = r1.json().get("detail", f"HTTP {r1.status_code}")
                    failed.append((src["name"], src["url"], f"R1:{r1.status_code}:{err}"))
                    print(f"FAIL {src['name']} | R1 HTTP {r1.status_code} ({d1:.2f}s) | {err}")
                    continue
                added1 = r1.json()["added"]
                t1 = time.monotonic()
                r2 = client.post(f"/v1/sources/{sid}/refresh")
                d2 = time.monotonic() - t1
                if r2.status_code != 200:
                    err = r2.json().get("detail", f"HTTP {r2.status_code}")
                    failed.append((src["name"], src["url"], f"R2:{r2.status_code}:{err}"))
                    print(f"FAIL {src['name']} | R2 HTTP {r2.status_code} ({d2:.2f}s) | {err}")
                    continue
                added2 = r2.json()["added"]
                if added2 != 0:
                    failed.append((src["name"], src["url"], f"R2 added={added2} (expected 0)"))
                    print(f"FAIL {src['name']} | R2 added={added2} (duplicate!)")
                    continue
                passed.append((src["name"], src["topic"], src["url"], added1, added2, d1, d2))
                print(
                    f"OK   {src['name']} [{src['topic']}] | R1=+{added1} ({d1:.2f}s) R2=+{added2} ({d2:.2f}s) | {src['url']}"
                )

            # Check cross-source dedup integrity (unique canonical_url across posts)
            with database(directory) as db:
                total_posts = db.execute("SELECT count(*) FROM posts").fetchone()[0]
                distinct_canon = db.execute(
                    "SELECT count(DISTINCT canonical_url) FROM posts WHERE canonical_url IS NOT NULL AND canonical_url != ''"
                ).fetchone()[0]
                non_empty_canon = db.execute(
                    "SELECT count(*) FROM posts WHERE canonical_url IS NOT NULL AND canonical_url != ''"
                ).fetchone()[0]
                sample_rows = db.execute(
                    """SELECT source, title, link, content_kind, post_kind, reply_count
                    FROM posts GROUP BY source ORDER BY id ASC"""
                ).fetchall()
            print(
                f"DEDUP total_posts={total_posts} distinct_canonical={distinct_canon} non_empty_canonical={non_empty_canon}"
            )
            assert distinct_canon == non_empty_canon, "发现重复 canonical_url 主卡"

            # Verify sample original article URLs return readable HTTP 200
            checked = 0
            for row in sample_rows:
                if not row["link"]:
                    continue
                link_status = "skip"
                if checked < sample_links:
                    try:
                        resp = fetcher(
                            row["link"],
                            headers={"Accept": "text/html,application/xhtml+xml,*/*"},
                        )
                        link_status = f"HTTP {resp.status} ({len(resp.body)}B)"
                        if resp.status == 200 and len(resp.body) > 0:
                            checked += 1
                    except Exception as exc:
                        link_status = f"ERR {exc}"
                print(
                    f"SAMPLE {row['source']} | {row['post_kind']}/{row['content_kind']} | "
                    f"replies={row['reply_count']} | {link_status} | {row['title'][:60]} | {row['link']}"
                )

            # Check pausing one source leaves remaining sources refreshable
            if len(sources) >= 2:
                pause_id = sources[0]["id"]
                client.patch(f"/v1/sources/{pause_id}", json={"enabled": False}).raise_for_status()
                assert client.post(f"/v1/sources/{pause_id}/refresh").status_code == 400
                second_id = next((s["id"] for s in sources[1:] if any(p[0] == s["name"] for p in passed)), None)
                if second_id is not None:
                    chk = client.post(f"/v1/sources/{second_id}/refresh")
                    assert chk.status_code == 200, f"停用一源后其余源应可继续刷新: {chk.text}"
                    print(f"PAUSE_CHECK paused_id={pause_id} other_id={second_id} HTTP 200 OK")

            # Verify independent domain count
            domains = {
                canonicalize_url(p[2]).split("/")[2]
                for p in passed
                if canonicalize_url(p[2])
            }
            print(
                f"SUMMARY passed={len(passed)} failed={len(failed)} unique_domains={len(domains)}"
            )
            if failed:
                print("FAILED_LIST:")
                for item in failed:
                    print(" -", item)
            return 0 if not failed else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("catalog")
    ap.add_argument("--doh", action="store_true")
    ap.add_argument("--sample-links", type=int, default=3)
    args = ap.parse_args()
    raise SystemExit(
        verify_catalog(args.catalog, use_doh=args.doh, sample_links=args.sample_links)
    )
