"""Run with python -m checks.m20_load. Each line is one timed ASGI request."""

import json
import math
import os
from concurrent.futures import ThreadPoolExecutor
from server.net import FetchResponse
from tempfile import TemporaryDirectory
from time import perf_counter, time

from fastapi.testclient import TestClient
from server.app import create_app
from server.auth import initialize
from server.storage import database
from server.test_api import PASSWORD, login


def latency(rows, limit):
    times = sorted(row["ms"] for row in rows)
    failures = sum(row["status"] != 200 for row in rows)
    p95 = times[math.ceil(len(times) * 0.95) - 1] if times else None
    return dict(
        n=len(rows),
        p95=p95,
        failures=failures,
        passed=len(rows) >= 200 and not failures and p95 <= limit,
    )


def populate(root, *, clusters=False):
    now = int(time())
    with database(root) as db:
        db.executemany(
            """INSERT INTO posts(id,title,topic,source,body,author,published,collected,reply_count)
            VALUES(?,?,?,?,?,'作者',?,?,?)""",
            (
                (
                    i,
                    ("天文" if i % 2 else "Space") + f" event {i // 3:05} item {i:05}",
                    f"栏目{i % 7}",
                    f"来源{i % 12}",
                    "长文内容" * 1000 if i % 100 == 0 else "Observation 实验记录",
                    now - i,
                    now - i,
                    i % 100,
                )
                for i in range(1, 50001)
            ),
        )

        if clusters:
            # Same event number in the generated titles, three distinct sources.
            starts = range(3, 50000 - 2, 150)
            db.executemany(
                """INSERT INTO event_clusters(id, title, lead_post_id, created_at, updated_at)
                              VALUES(?, ?, ?, ?, ?)""",
                ((i, f"event {i // 3:05}", i, now, now) for i in starts),
            )
            db.executemany(
                """INSERT INTO event_cluster_members(cluster_id, post_id, position, added_at)
                              VALUES(?, ?, ?, ?)""",
                ((i, i + j, j, now) for i in starts for j in range(3)),
            )


def run(n=200, mixed=False, *, clusters=False):
    candidate = os.environ.get("M20_CANDIDATE", "local")

    def fetch(url, headers=None):
        rss = f"<rss><channel><title>Test</title><item><title>News</title><link>{url}/1</link></item></channel></rss>"
        return FetchResponse(200, url, {}, rss.encode())

    with (
        TemporaryDirectory() as root,
        TestClient(create_app(root, fetch=fetch), raise_server_exceptions=False) as c,
        ThreadPoolExecutor(2) as workers,
    ):
        initialize(root, "tester", PASSWORD)
        login(c)
        populate(root, clusters=clusters)
        c.put("/v1/posts/10/state", json={"saved": True}).raise_for_status()
        c.put("/v1/interests", json={"choice": "fresh"}).raise_for_status()
        if mixed:
            feeds = [
                c.post(
                    "/v1/sources", json={"name": host, "url": f"https://{host}/feed"}
                )
                .raise_for_status()
                .json()["id"]
                for host in ("example.org", "example.net")
            ]
        cursor = None
        for i in range(n + 20):
            jobs = []
            if mixed and i % 10 == 0:
                jobs = [
                    workers.submit(c.post, f"/v1/sources/{fid}/refresh")
                    for fid in feeds
                ]
            page = i % (5 if mixed else 2) and cursor
            for kind, path, params in (
                (
                    "recommend",
                    "/v1/posts",
                    dict(mode="recommend", **({"cursor": page} if page else {})),
                ),
                (
                    "search",
                    "/v1/search",
                    dict(q="event 00010" if i % 2 else f"item {i + 1:05}"),
                ),
            ):
                start = perf_counter()
                response = c.get(path, params=params)
                elapsed = round(1000 * (perf_counter() - start), 2)
                status = response.status_code
                if status == 200 and not response.json().get("items"):
                    status = "empty"
                if kind == "recommend":
                    cursor = response.json().get("next") if status == 200 else None
                print(
                    json.dumps(
                        dict(
                            candidate=candidate,
                            mixed=mixed,
                            clusters=clusters,
                            kind=kind,
                            warmup=i < 20,
                            index=i,
                            ms=elapsed,
                            status=status,
                        )
                    ),
                    flush=True,
                )
                if mixed and kind == "recommend" and status == 200:
                    for item in response.json()["items"]:
                        c.post(
                            f"/v1/recommendations/seen/{item['id']}"
                        ).raise_for_status()
            for job in jobs:
                job.result().raise_for_status()


def window(rows):
    """Check continuity only. Correlate task events with system logs separately."""
    if not rows:
        raise ValueError("Missing observation")
    first, last = rows[0], rows[-1]
    hours = (last["ts"] - first["ts"]) / 3600
    if hours < 72 or not first["release"] or not first["boot"]:
        raise ValueError("Incomplete window")
    for row in rows:
        if (
            row["release"] != first["release"]
            or row["boot"] != first["boot"]
            or row["oom"] != 0
            or row["limit"] != 512 * 1024**2
            or row["arch"] not in ("arm64", "aarch64")
        ):
            raise ValueError("Environment changed, restart or OOM")
        for key in ("cpu", "memory", "disk", "queue", "errors", "requests"):
            if not math.isfinite(row[key]) or row[key] < 0:
                raise ValueError(key)
    for a, b in zip(rows, rows[1:]):
        if not 0 < b["ts"] - a["ts"] <= 900 or any(
            b[k] < a[k] for k in ("requests", "errors")
        ):
            raise ValueError("Gap or counter reset")
    n = last["requests"] - first["requests"]
    errors = last["errors"] - first["errors"]
    if not n or errors > n:
        raise ValueError("Invalid request counts")
    return dict(
        hours=hours,
        requests=n,
        errors=errors,
        failure_rate=errors / n,
        peaks={
            k: max(row[k] for row in rows) for k in ("cpu", "memory", "disk", "queue")
        },
    )


def report(rows):
    if len({(r["candidate"], r["mixed"], r.get("clusters", False)) for r in rows}) != 1:
        raise ValueError("Mixed builds or scenarios")
    result = {"candidate": rows[0]["candidate"], "mixed": rows[0]["mixed"]}
    if rows[0].get("clusters"):
        result["clusters"] = True
    for kind, limit in (("recommend", 500), ("search", 800)):
        samples = [r for r in rows if r["kind"] == kind]
        if [r["index"] for r in samples] != list(range(len(samples))) or any(
            r["warmup"] != (r["index"] < 20) for r in samples
        ):
            raise ValueError("Missing or mislabeled request")
        result[kind] = latency(samples[20:], limit)
        result[kind]["cold_ms"] = samples[0]["ms"] if samples else None
        result[kind]["max_ms"] = max((r["ms"] for r in samples), default=None)
        if any(r["status"] != 200 for r in samples[:20]):
            result[kind]["passed"] = False
    return result


if __name__ == "__main__":
    import sys

    if len(sys.argv) == 1 or sys.argv[1] in ("mixed", "clustered"):
        run(mixed=len(sys.argv) > 1, clusters=sys.argv[1:] == ["clustered"])
    else:
        with open(sys.argv[2]) as stream:
            print(
                json.dumps(
                    {"window": window, "report": report}[sys.argv[1]](
                        [json.loads(line) for line in stream]
                    ),
                    indent=2,
                )
            )
