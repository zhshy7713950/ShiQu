"""Standalone retention cleanup and isolated backup/restore drill."""

from __future__ import annotations

import json
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time

from fastapi.testclient import TestClient

from server import maintenance
from server.app import create_app
from server.auth import initialize
from server.net import FetchResponse
from server.storage import database


def run_drill() -> int:
    now_ts = time()
    old_ts = int(now_ts) - 35 * 86400
    fresh_ts = int(now_ts) - 2 * 86400
    fake_images = {
        "https://img.example/saved-cover.png": b"P" * 450,
        "https://img.example/old-cover.png": b"Q" * 450,
        "https://img.example/fresh-cover.png": b"R" * 450,
    }

    def fake_fetch(url, **_kwargs):
        return FetchResponse(200, url, {"content-type": "image/png"}, fake_images[url])

    with (
        TemporaryDirectory() as live_dir,
        TemporaryDirectory() as backup_dir,
        TemporaryDirectory() as restore_dir,
    ):
        app = create_app(
            live_dir, now=lambda: now_ts, fetch=fake_fetch, media_max_bytes=1000
        )
        password = secrets.token_urlsafe(18)
        initialize(live_dir, "drill_user", password)
        with database(live_dir) as db:
            db.execute("DELETE FROM sources")
            db.execute(
                """INSERT INTO sources(name, url, canonical_url, topic, interval_sec, enabled)
                VALUES('SampleRSS', 'https://sample.example/rss', 'https://sample.example/rss', '技术', 3600, 1)"""
            )
            db.executemany(
                """INSERT INTO posts(id, title, body, author, source, topic, published, collected, image, blocks, content_kind)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                [
                    (1, "超过30天普通文章", "将被清理", "a", "RemovedSrc", "技术", old_ts, old_ts, "https://img.example/old-cover.png", "[]", "summary"),
                    (2, "超过30天已收藏全文", "必须保留", "a", "RemovedSrc", "工具", old_ts, old_ts, "https://img.example/saved-cover.png", '[{"type":"paragraph","text":"收藏全文可读"}]', "full"),
                    (3, "30天内新文章", "保留", "b", "SampleRSS", "见闻", fresh_ts, fresh_ts, "https://img.example/fresh-cover.png", "[]", "summary"),
                ],
            )
            db.executemany(
                "INSERT INTO entries(source, guid, post, source_name) VALUES(?,?,?,?)",
                [
                    ("RemovedSrc", "r1", 1, "RemovedSrc"),
                    ("RemovedSrc", "r2", 2, "RemovedSrc"),
                    ("SampleRSS", "r3", 3, "SampleRSS"),
                ],
            )

        with TestClient(app) as client:
            token = client.post(
                "/v1/login",
                json={"name": "drill_user", "password": password, "device": "Drill"},
            ).json()["token"]
            client.headers["Authorization"] = "Bearer " + token
            fid = client.post("/v1/folders", json={"name": "长期保存"}).json()["id"]
            client.put(
                "/v1/posts/2/state",
                json={"read": True, "liked": True, "saved": True, "folder_id": fid},
            )
            client.put("/v1/preferences/topic", json={"topic": "已隐藏频道", "hidden": True})
            for pid in (2, 1, 3):
                assert client.get(f"/v1/posts/{pid}/media/cover").status_code == 200

            clean_res = maintenance.cleanup(
                live_dir, now=lambda: now_ts, retention_days=30, media_max_bytes=1000
            )
            print("CLEANUP:", json.dumps(clean_res, ensure_ascii=False))
            assert clean_res["posts_deleted"] == 1
            assert clean_res["entries_deleted"] == 1
            assert clean_res["posts_remaining"] == 2
            assert clean_res["saves_remaining"] == 1
            assert clean_res["media_bytes"] <= 1000

            archive = Path(backup_dir) / "shiqu-drill.tar.gz"
            manifest = maintenance.backup_library(live_dir, archive)
            print("BACKUP:", json.dumps(manifest, ensure_ascii=False))

            # Verify corrupt archive fails safely
            bad_archive = Path(backup_dir) / "corrupt.tar.gz"
            bad_archive.write_bytes(b"corrupt")
            try:
                maintenance.restore_library(bad_archive, Path(restore_dir) / "bad")
                raise AssertionError("损坏备份未被拒绝")
            except ValueError as exc:
                print("CORRUPT_REJECTED:", exc)
            assert not (Path(restore_dir) / "bad" / "reader.sqlite").exists()

            # Verify existing live volume is never overwritten
            try:
                maintenance.restore_library(archive, live_dir)
                raise AssertionError("已有数据目录未被拒绝")
            except ValueError as exc:
                print("EXISTING_REJECTED:", exc)

            # Verify isolated restore matches every count and survives login
            isolated = Path(restore_dir) / "isolated"
            restored = maintenance.restore_library(archive, isolated)
            print("RESTORE:", json.dumps(restored["counts"], ensure_ascii=False))
            assert restored["counts"] == manifest["counts"]

            with TestClient(create_app(isolated)) as rclient:
                login_resp = rclient.post(
                    "/v1/login",
                    json={"name": "drill_user", "password": password, "device": "DrillRestored"},
                )
                login_resp.raise_for_status()
                rclient.headers["Authorization"] = "Bearer " + login_resp.json()["token"]
                assert rclient.get("/v1/stats").json() == {"read": 1, "saved": 1, "liked": 1}
                assert rclient.get("/v1/posts/2").json()["blocks"][0]["text"] == "收藏全文可读"
                assert rclient.get("/v1/folders").json()[0]["name"] == "长期保存"
                assert len(rclient.get("/v1/sources").json()) == 1
                assert rclient.get("/v1/preferences").json()["hidden_topics"] == ["已隐藏频道"]

            # Original service remains completely usable
            assert client.get("/v1/stats").json() == {"read": 1, "saved": 1, "liked": 1}
            print("M4 RESTORE DRILL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(run_drill())
