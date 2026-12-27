"""M6 tests (Cards 24–28): migration, profiles, secrets, ledger, controlled title translation."""

from __future__ import annotations

import json
import sqlite3
import tarfile
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from server import maintenance
from server.app import create_app
from server.auth import initialize
from server.storage import database, migrate

PASSWORD = "Disposable-M6-Password-123"


def _login(client: TestClient, device: str = "TestPhone", name: str = "tester") -> str:
    resp = client.post("/v1/login", json={"name": name, "password": PASSWORD, "device": device})
    assert resp.status_code == 200, resp.text
    token = resp.json()["token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return token


def _create_phase1_db(directory: str, now_ts: int = 1798248000) -> dict:
    """Create a realistic Phase-1 (M5) SQLite database without any M6 tables or columns."""
    db_path = Path(directory) / "reader.sqlite"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute(
            "CREATE TABLE account (id INTEGER PRIMARY KEY CHECK(id=1), name TEXT, salt BLOB, verifier BLOB)"
        )
        conn.execute(
            """CREATE TABLE sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT, digest BLOB UNIQUE,
                device TEXT, created INTEGER, expires INTEGER)"""
        )
        conn.execute(
            """CREATE TABLE posts (
                id INTEGER PRIMARY KEY, title TEXT, body TEXT, author TEXT,
                source TEXT, topic TEXT, published INTEGER, image TEXT, link TEXT,
                canonical_url TEXT, excerpt TEXT, content_kind TEXT NOT NULL DEFAULT 'summary',
                content_note TEXT NOT NULL DEFAULT '', blocks TEXT, collected INTEGER,
                post_kind TEXT NOT NULL DEFAULT 'article', discussion_url TEXT,
                reply_count INTEGER, score INTEGER)"""
        )
        conn.execute(
            """CREATE TABLE sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
                url TEXT NOT NULL UNIQUE, canonical_url TEXT NOT NULL UNIQUE,
                topic TEXT NOT NULL DEFAULT '未分类', interval_sec INTEGER NOT NULL DEFAULT 7200,
                allow_extract INTEGER NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1,
                next_due INTEGER NOT NULL DEFAULT 0, failures INTEGER NOT NULL DEFAULT 0,
                last_success INTEGER, last_attempt INTEGER, last_error TEXT NOT NULL DEFAULT '',
                last_added INTEGER NOT NULL DEFAULT 0, etag TEXT NOT NULL DEFAULT '',
                last_modified TEXT NOT NULL DEFAULT '')"""
        )
        conn.execute(
            """CREATE TABLE entries (
                source TEXT, guid TEXT, post INTEGER REFERENCES posts(id),
                source_id INTEGER, source_name TEXT, discussion_url TEXT,
                item_url TEXT, reply_count INTEGER, score INTEGER,
                PRIMARY KEY(source, guid))"""
        )
        conn.execute(
            "CREATE TABLE read_history (post_id INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE, read_at INTEGER NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE likes (post_id INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE, liked_at INTEGER NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE folders (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, created_at INTEGER NOT NULL)"
        )
        conn.execute(
            """CREATE TABLE saves (
                post_id INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE,
                saved_at INTEGER NOT NULL, folder_id INTEGER REFERENCES folders(id) ON DELETE SET NULL)"""
        )
        conn.execute(
            "CREATE TABLE hidden_topics (topic TEXT PRIMARY KEY, hidden_at INTEGER NOT NULL)"
        )
        conn.execute(
            """CREATE TABLE media_cache (
                key TEXT PRIMARY KEY, url TEXT NOT NULL, post_id INTEGER,
                content_type TEXT NOT NULL, size_bytes INTEGER NOT NULL, accessed_at INTEGER NOT NULL)"""
        )
        conn.execute("INSERT INTO meta(key, value) VALUES('default_source_seeded', '1')")
        conn.execute(
            """INSERT INTO sources(id, name, url, canonical_url, topic, interval_sec, allow_extract, enabled)
            VALUES(1, 'ExampleEng', 'https://example.com/feed.xml', 'https://example.com/feed.xml', '技术', 3600, 0, 1)"""
        )
        posts = []
        entries = []
        for i in range(1, 16):
            ts = now_ts - (16 - i) * 600
            title = (
                "How Modern SQLite Handles Atomic Schema Changes"
                if i == 15
                else f"Phase 1 Story {i}"
            )
            posts.append(
                (
                    i,
                    title,
                    f"Original body for story {i} — private-marker-body",
                    "alice",
                    "ExampleEng",
                    "技术" if i % 2 == 0 else "太空",
                    ts,
                    None,
                    f"https://example.com/posts/{i}",
                    f"https://example.com/posts/{i}",
                    f"Excerpt {i}",
                    "full",
                    "",
                    json.dumps([{"type": "paragraph", "text": f"Original body for story {i}"}]),
                    ts,
                    "article",
                    None,
                    i if i % 3 == 0 else None,
                    None,
                )
            )
            entries.append(
                ("ExampleEng", f"g-{i}", i, 1, "ExampleEng", None, f"https://example.com/posts/{i}", None, None)
            )
        conn.executemany(
            """INSERT INTO posts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", posts
        )
        conn.executemany(
            """INSERT INTO entries VALUES(?,?,?,?,?,?,?,?,?)""", entries
        )
        conn.execute("INSERT INTO folders(id, name, created_at) VALUES(1, '精选资料', ?)", (now_ts,))
        conn.execute("INSERT INTO saves(post_id, saved_at, folder_id) VALUES(15, ?, 1)", (now_ts,))
        conn.execute("INSERT INTO saves(post_id, saved_at, folder_id) VALUES(14, ?, NULL)", (now_ts,))
        conn.execute("INSERT INTO read_history(post_id, read_at) VALUES(15, ?)", (now_ts,))
        conn.execute("INSERT INTO likes(post_id, liked_at) VALUES(15, ?)", (now_ts,))
        conn.commit()
    finally:
        conn.close()
    initialize(directory, "tester", PASSWORD)
    return {"post_count": 15, "saved_count": 2, "read_count": 1, "liked_count": 1}


class TestCard24Migration(unittest.TestCase):
    def test_mid_migration_failure_rolls_back_and_retries_cleanly(self):
        with TemporaryDirectory() as directory:
            _create_phase1_db(directory)

            def fail_midway(_conn):
                raise RuntimeError("simulated disk error mid-migration")

            with self.assertRaises(RuntimeError):
                migrate(directory, now=lambda: 1798249000, _on_m6_step=fail_midway)

            # Verify zero partial M6 tables, no m6_v1 marker, and no allow_ai column left behind
            with database(directory) as db:
                tables = {
                    r[0]
                    for r in db.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                self.assertFalse(any(t.startswith("ai_") for t in tables), f"leaked tables: {tables}")
                if "schema_migrations" in tables:
                    marker = db.execute(
                        "SELECT 1 FROM schema_migrations WHERE version='m6_v1'"
                    ).fetchone()
                    self.assertIsNone(marker)
                source_cols = {r["name"] for r in db.execute("PRAGMA table_info(sources)")}
                self.assertNotIn("allow_ai", source_cols)
                self.assertEqual(db.execute("SELECT count(*) FROM posts").fetchone()[0], 15)

            # Retry succeeds cleanly
            migrate(directory, now=lambda: 1798249100)
            with database(directory) as db:
                row = db.execute(
                    "SELECT version, applied_at FROM schema_migrations WHERE version='m6_v1'"
                ).fetchone()
                self.assertIsNotNone(row)
                self.assertEqual(row["applied_at"], 1798249100)
                source_cols = {r["name"] for r in db.execute("PRAGMA table_info(sources)")}
                self.assertIn("allow_ai", source_cols)

    def test_idempotent_double_start_defaults_off_and_preserves_phase1_client(self):
        with TemporaryDirectory() as directory, TemporaryDirectory() as backup_dir:
            counts = _create_phase1_db(directory)
            backup_path = Path(backup_dir) / "phase1-pre-m6.tar.gz"
            manifest = maintenance.backup_library(directory, backup_path)
            self.assertEqual(manifest["counts"]["posts"], counts["post_count"])

            # Start #1
            app1 = create_app(directory, now=lambda: 1798250000)
            with TestClient(app1) as c1:
                _login(c1, device="OldClient")
                self.assertEqual(c1.get("/v1/stats").json()["saved"], 2)

            # Start #2 with later timestamp — migration must NOT re-apply
            app2 = create_app(directory, now=lambda: 1798259999)
            with TestClient(app2) as c2:
                with database(directory) as db:
                    rows = {
                        r["version"]: r["applied_at"]
                        for r in db.execute(
                            "SELECT version, applied_at FROM schema_migrations"
                        ).fetchall()
                    }
                    self.assertEqual(set(rows.keys()), {"m6_v1", "m7_v1", "m8_v1", "m9_v1", "m10_v1", "m11_v1", "m12_v1"})
                    self.assertEqual(rows["m6_v1"], 1798250000)
                    self.assertEqual(rows["m7_v1"], 1798250000)
                    self.assertEqual(rows["m8_v1"], 1798250000)

                    settings = db.execute("SELECT * FROM ai_settings WHERE id=1").fetchone()
                    self.assertEqual(settings["enabled"], 0)
                    self.assertEqual(settings["paid_enabled"], 0)
                    self.assertEqual(settings["monthly_budget_micro_yuan"], 10_000_000)
                    self.assertEqual(db.execute("SELECT count(*) FROM ai_jobs").fetchone()[0], 0)
                    self.assertEqual(db.execute("SELECT count(*) FROM ai_results").fetchone()[0], 0)

                # Old client endpoints all work with stable IDs and counts
                _login(c2, device="OldClient2")
                self.assertEqual(len(c2.get("/v1/sessions").json()), 2)
                page1 = c2.get("/v1/posts?mode=latest").json()
                self.assertEqual(len(page1["items"]), 10)
                self.assertIsNotNone(page1["next"])
                page2 = c2.get(f"/v1/posts?mode=latest&cursor={page1['next']}").json()
                self.assertEqual(len(page2["items"]), 5)
                ids = [p["id"] for p in page1["items"] + page2["items"]]
                self.assertEqual(sorted(ids), list(range(1, 16)))

                self.assertEqual(len(c2.get("/v1/posts?mode=recommend").json()["items"]), 10)
                self.assertEqual(len(c2.get("/v1/posts?mode=hot").json()["items"]), 5)

                search = c2.get("/v1/search?q=SQLite").json()
                self.assertEqual([p["id"] for p in search["items"]], [15])

                saves = c2.get("/v1/saves").json()
                self.assertEqual(saves["total"], 2)
                stats = c2.get("/v1/stats").json()
                self.assertEqual(stats, {"read": 1, "saved": 2, "liked": 1})

                detail = c2.get("/v1/posts/15").json()
                self.assertEqual(detail["id"], 15)
                self.assertTrue(detail["saved"])
                self.assertIsNotNone(detail["read_at"])
                self.assertTrue(detail["liked"])

                self.assertEqual(len(c2.get("/v1/sources").json()), 1)
                self.assertEqual(len(c2.get("/v1/channels").json()["channels"]), 2)
                # Update state as old client
                upd = c2.put("/v1/posts/1/state", json={"read": True, "saved": True}).json()
                self.assertEqual(upd["stats"]["saved"], 3)
                self.assertEqual(upd["stats"]["read"], 2)


class TestCard25Profiles(unittest.TestCase):
    def test_four_providers_multi_keys_models_endpoints_bindings_and_validation(self):
        with TemporaryDirectory() as directory:
            initialize(directory, "tester", PASSWORD)
            with TestClient(create_app(directory, now=lambda: 1798250000)) as c:
                _login(c)

                # Create all four provider kinds
                volc = c.post(
                    "/v1/ai/providers",
                    json={"name": "火山引擎", "kind": "volcengine", "base_url": "https://ark.cn-beijing.volces.com/api/v3"},
                )
                self.assertEqual(volc.status_code, 200, volc.text)
                volc_id = volc.json()["id"]

                zhipu = c.post(
                    "/v1/ai/providers",
                    json={"name": "智谱 GLM", "kind": "zhipu", "base_url": "https://open.bigmodel.cn/api/paas/v4"},
                )
                self.assertEqual(zhipu.status_code, 200, zhipu.text)

                sense = c.post(
                    "/v1/ai/providers",
                    json={"name": "商汤日日新", "kind": "sensetime", "base_url": "https://api.sensenova.cn/compatible-mode/v1"},
                )
                self.assertEqual(sense.status_code, 200, sense.text)

                custom = c.post(
                    "/v1/ai/providers",
                    json={"name": "OpenAI 兼容", "kind": "openai_compat", "base_url": "https://api.example.com/v1"},
                )
                self.assertEqual(custom.status_code, 200, custom.text)
                custom_id = custom.json()["id"]

                # Validation: empty / duplicate provider name, invalid URL
                self.assertEqual(
                    c.post("/v1/ai/providers", json={"name": "   ", "kind": "zhipu", "base_url": "https://a.example/v1"}).status_code,
                    400,
                )
                self.assertEqual(
                    c.post("/v1/ai/providers", json={"name": "openai 兼容", "kind": "openai_compat", "base_url": "https://a.example/v1"}).status_code,
                    409,
                )
                self.assertEqual(
                    c.post("/v1/ai/providers", json={"name": "BadURL", "kind": "openai_compat", "base_url": "ftp://a.example/v1"}).status_code,
                    400,
                )

                # Two keys under volcengine
                k1 = c.post(f"/v1/ai/providers/{volc_id}/keys", json={"name": "Key 1", "api_key": "SYNTH-K1-DEMO-0001"})
                k2 = c.post(f"/v1/ai/providers/{volc_id}/keys", json={"name": "Key 2", "api_key": "SYNTH-K2-DEMO-0002"})
                self.assertEqual(k1.status_code, 200, k1.text)
                self.assertEqual(k2.status_code, 200, k2.text)
                k1_id, k2_id = k1.json()["id"], k2.json()["id"]

                # Validation: empty / duplicate key name
                self.assertEqual(
                    c.post(f"/v1/ai/providers/{volc_id}/keys", json={"name": " ", "api_key": "SYNTH-X"}).status_code,
                    400,
                )
                self.assertEqual(
                    c.post(f"/v1/ai/providers/{volc_id}/keys", json={"name": "key 1", "api_key": "SYNTH-X"}).status_code,
                    409,
                )

                # Two Model IDs and one ep endpoint under volcengine
                m1 = c.post(f"/v1/ai/providers/{volc_id}/models", json={"model_id": "doubao-lite", "is_endpoint": False, "pricing_tier": "free_verified"})
                m2 = c.post(f"/v1/ai/providers/{volc_id}/models", json={"model_id": "doubao-pro", "is_endpoint": False, "pricing_tier": "free_verified"})
                ep = c.post(f"/v1/ai/providers/{volc_id}/models", json={"model_id": "ep-20261226-demo", "is_endpoint": True, "pricing_tier": "free_verified"})
                self.assertEqual(m1.status_code, 200, m1.text)
                self.assertEqual(m2.status_code, 200, m2.text)
                self.assertEqual(ep.status_code, 200, ep.text)
                m1_id, m2_id, ep_id = m1.json()["id"], m2.json()["id"], ep.json()["id"]

                # Validation: empty / duplicate model ID
                self.assertEqual(
                    c.post(f"/v1/ai/providers/{volc_id}/models", json={"model_id": "   "}).status_code,
                    400,
                )
                self.assertEqual(
                    c.post(f"/v1/ai/providers/{volc_id}/models", json={"model_id": "DOUBAO-LITE"}).status_code,
                    409,
                )

                # Bind Key 1 to all 3, and Key 2 to doubao-pro
                b1 = c.post("/v1/ai/bindings", json={"key_id": k1_id, "model_row_id": m1_id, "priority": 10})
                b2 = c.post("/v1/ai/bindings", json={"key_id": k1_id, "model_row_id": m2_id, "priority": 20})
                b3 = c.post("/v1/ai/bindings", json={"key_id": k1_id, "model_row_id": ep_id, "priority": 30})
                b4 = c.post("/v1/ai/bindings", json={"key_id": k2_id, "model_row_id": m2_id, "priority": 40})
                for r in (b1, b2, b3, b4):
                    self.assertEqual(r.status_code, 200, r.text)
                b4_id = b4.json()["id"]
                b1_id = b1.json()["id"]

                # Cross-provider binding must be rejected
                ck = c.post(f"/v1/ai/providers/{custom_id}/keys", json={"name": "CK1", "api_key": "SYNTH-CK-0001"}).json()
                self.assertEqual(
                    c.post("/v1/ai/bindings", json={"key_id": ck["id"], "model_row_id": m1_id}).status_code,
                    400,
                )

                # Update priority & disable a binding
                p_upd = c.patch(f"/v1/ai/bindings/{b4_id}", json={"priority": 5})
                self.assertEqual(p_upd.status_code, 200)
                self.assertEqual(p_upd.json()["priority"], 5)
                d_upd = c.patch(f"/v1/ai/bindings/{b1_id}", json={"enabled": False})
                self.assertEqual(d_upd.status_code, 200)
                self.assertFalse(d_upd.json()["enabled"])

                # Delete Key 1 — Key 2 <-> doubao-pro and all models remain untouched
                self.assertEqual(c.delete(f"/v1/ai/keys/{k1_id}").status_code, 200)

                providers_before = c.get("/v1/ai/providers").json()

            # Restart app on same directory and verify config persists identically
            with TestClient(create_app(directory, now=lambda: 1798250100)) as c2:
                _login(c2, device="RestartCheck")
                providers_after = c2.get("/v1/ai/providers").json()
                self.assertEqual(providers_before, providers_after)
                volc_after = next(p for p in providers_after if p["id"] == volc_id)
                self.assertEqual([k["id"] for k in volc_after["keys"]], [k2_id])
                self.assertEqual(len(volc_after["models"]), 3)
                self.assertEqual(len(volc_after["bindings"]), 1)
                self.assertEqual(volc_after["bindings"][0]["id"], b4_id)
                self.assertEqual(volc_after["bindings"][0]["priority"], 5)
                self.assertTrue(volc_after["bindings"][0]["enabled"])


class TestCard26Secrets(unittest.TestCase):
    def test_encryption_desensitization_missing_key_recovery_and_revoked_device(self):
        marker1 = "SYNTH-SECRET-7B2E9D41-TESTONLY"
        marker2 = "SYNTH-SECRET-REPLACE-88AA-ONLY"
        with (
            TemporaryDirectory() as live_dir,
            TemporaryDirectory() as key_dir,
            TemporaryDirectory() as backup_dir,
            TemporaryDirectory() as restore1_dir,
            TemporaryDirectory() as restore2_dir,
        ):
            _create_phase1_db(live_dir)
            key_file = Path(key_dir) / "master.key"
            outbound_calls = []

            def mock_transport(url, payload, headers):
                outbound_calls.append((url, payload, headers))
                raise AssertionError("Should not be called when key material is missing")

            app = create_app(
                live_dir,
                now=lambda: 1798250000,
                ai_transport=mock_transport,
                secret_key_path=key_file,
            )
            with TestClient(app) as c:
                _login(c, device="AdminPhone")
                prov = c.post(
                    "/v1/ai/providers",
                    json={"name": "Volc", "kind": "volcengine", "base_url": "https://ark.example/v3"},
                ).json()
                k_resp = c.post(
                    f"/v1/ai/providers/{prov['id']}/keys",
                    json={"name": "Primary", "api_key": marker1},
                )
                self.assertEqual(k_resp.status_code, 200, k_resp.text)
                key_id = k_resp.json()["id"]
                model = c.post(
                    f"/v1/ai/providers/{prov['id']}/models",
                    json={"model_id": "m-free", "pricing_tier": "free_verified"},
                ).json()
                c.post("/v1/ai/bindings", json={"key_id": key_id, "model_row_id": model["id"], "priority": 1})

                # Replace secret
                r_resp = c.patch(f"/v1/ai/keys/{key_id}", json={"api_key": marker2})
                self.assertEqual(r_resp.status_code, 200, r_resp.text)
                # Invalid empty replacement must not echo marker
                bad = c.patch(f"/v1/ai/keys/{key_id}", json={"api_key": "   "})
                self.assertEqual(bad.status_code, 400)

                overview = c.get("/v1/ai/overview").json()
                for blob in (k_resp.text, r_resp.text, bad.text, json.dumps(overview, ensure_ascii=False)):
                    self.assertNotIn(marker1, blob)
                    self.assertNotIn(marker2, blob)

                # Seed one pre-existing AI result to verify readability without master key
                with database(live_dir) as db:
                    db.execute(
                        """INSERT INTO ai_results(post_id, task_type, target_lang, content_hash,
                        source_text, result_text, provider_name, model_id, created_at)
                        VALUES(15, 'title_translate', 'zh-Hans', 'h1', 'Original', '已有译文', 'Volc', 'm-free', 1798250000)"""
                    )

                # Raw sqlite file must not contain plaintext markers
                raw_db = (Path(live_dir) / "reader.sqlite").read_bytes()
                self.assertNotIn(marker1.encode(), raw_db)
                self.assertNotIn(marker2.encode(), raw_db)

                # Backup tarball must not contain plaintext markers or master key file
                archive = Path(backup_dir) / "m6-backup.tar.gz"
                maintenance.backup_library(live_dir, archive)
                raw_tar = archive.read_bytes()
                self.assertNotIn(marker1.encode(), raw_tar)
                self.assertNotIn(marker2.encode(), raw_tar)
                with tarfile.open(archive, "r:gz") as tar:
                    names = tar.getnames()
                    self.assertEqual(set(names), {"manifest.json", "reader.sqlite"})
                    self.assertNotIn("master.key", names)

                # Enable AI in live db backup check via isolated restore
                # Revoked device cannot access AI management routes
                dev2_token = _login(c, device="RevokedPhone")
                sessions = c.get("/v1/sessions").json()
                dev2_id = next(s["id"] for s in sessions if s["device"] == "RevokedPhone")
                c.headers["Authorization"] = f"Bearer {dev2_token}"
                self.assertEqual(c.get("/v1/ai/overview").status_code, 200)
                # Revoke self (device 2)
                self.assertEqual(c.delete(f"/v1/sessions/{dev2_id}").status_code, 200)
                for method, path, body in (
                    ("GET", "/v1/ai/overview", None),
                    ("POST", "/v1/ai/providers", {"name": "X", "kind": "zhipu", "base_url": "https://x.example/v1"}),
                    ("PATCH", f"/v1/ai/keys/{key_id}", {"api_key": "SYNTH-REVOKED"}),
                    ("PUT", "/v1/ai/settings", {"enabled": True}),
                ):
                    resp = c.request(method, path, json=body)
                    self.assertEqual(resp.status_code, 401, f"{method} {path} -> {resp.status_code}")

            # Restore #1 WITHOUT key file
            maintenance.restore_library(archive, restore1_dir)
            missing_key_path = Path(restore1_dir) / "no-such-master.key"
            with TestClient(
                create_app(
                    restore1_dir,
                    now=lambda: 1798250100,
                    ai_transport=mock_transport,
                    secret_key_path=missing_key_path,
                )
            ) as r1:
                _login(r1, device="Restored1")
                ov = r1.get("/v1/ai/overview").json()
                self.assertFalse(ov["secret_material"]["available"])
                self.assertGreaterEqual(ov["secret_material"]["unreadable_keys"], 1)
                # Existing articles and cached AI results remain readable
                post15 = r1.get("/v1/posts/15").json()
                self.assertEqual(post15["id"], 15)
                self.assertEqual(len(r1.get("/v1/posts").json()["items"]), 10)
                self.assertEqual(post15.get("ai_title", {}).get("translated_title"), "已有译文")

            # Recovery Path 1: provide original key file -> key decrypts again
            with TestClient(
                create_app(
                    restore1_dir,
                    now=lambda: 1798250200,
                    ai_transport=mock_transport,
                    secret_key_path=key_file,
                )
            ) as r1_ok:
                _login(r1_ok, device="Restored1OK")
                ov = r1_ok.get("/v1/ai/overview").json()
                self.assertTrue(ov["secret_material"]["available"])
                self.assertEqual(ov["secret_material"]["unreadable_keys"], 0)

            # Recovery Path 2: without original key file, re-enter new secret -> fresh master key created
            maintenance.restore_library(archive, restore2_dir)
            fresh_key_path = Path(restore2_dir) / "fresh.key"
            with TestClient(
                create_app(
                    restore2_dir,
                    now=lambda: 1798250300,
                    ai_transport=mock_transport,
                    secret_key_path=fresh_key_path,
                )
            ) as r2:
                _login(r2, device="Restored2")
                self.assertFalse(r2.get("/v1/ai/overview").json()["secret_material"]["available"])
                re_enter = r2.patch(f"/v1/ai/keys/{key_id}", json={"api_key": "SYNTH-REENTERED-0009"})
                self.assertEqual(re_enter.status_code, 200, re_enter.text)
                self.assertTrue(fresh_key_path.is_file())
                ov = r2.get("/v1/ai/overview").json()
                self.assertTrue(ov["secret_material"]["available"])
                self.assertEqual(ov["secret_material"]["unreadable_keys"], 0)
                self.assertNotIn("SYNTH-REENTERED-0009", re_enter.text)
                self.assertEqual(len(outbound_calls), 0)


class TestCard27Ledger(unittest.TestCase):
    def test_concurrency_alert_rollover_unknown_grant_timeout_and_reconcile(self):
        from server import ai as ai_mod
        from server.net import FetchResponse

        # 2026-12-31 23:30:00 Beijing Time (UTC+8) = 1798731000
        clock = {"ts": 1798731000}

        with TemporaryDirectory() as directory:
            _create_phase1_db(directory, now_ts=clock["ts"])
            key_file = Path(directory) / "master.key"
            with TestClient(
                create_app(directory, now=lambda: clock["ts"], secret_key_path=key_file)
            ) as c:
                _login(c)
                # Budget = 0.05 yuan (50_000 micro_yuan), paid_enabled = False initially
                c.put(
                    "/v1/ai/settings",
                    json={
                        "enabled": True,
                        "paid_enabled": False,
                        "monthly_budget_micro_yuan": 50_000,
                        "daily_request_limit": 5,
                        "daily_token_limit": 5000,
                        "alert_threshold_pct": 80,
                    },
                )
                prov = c.post(
                    "/v1/ai/providers",
                    json={"name": "P", "kind": "openai_compat", "base_url": "https://api.example/v1"},
                ).json()
                key = c.post(
                    f"/v1/ai/providers/{prov['id']}/keys",
                    json={"name": "K1", "api_key": "SYNTH-LEDGER-KEY"},
                ).json()
                paid_model = c.post(
                    f"/v1/ai/providers/{prov['id']}/models",
                    json={
                        "model_id": "m-paid",
                        "pricing_tier": "paid",
                        "input_price_micro_per_1k": 30_000,
                        "output_price_micro_per_1k": 30_000,
                    },
                ).json()
                unknown_model = c.post(
                    f"/v1/ai/providers/{prov['id']}/models",
                    json={"model_id": "m-unknown", "pricing_tier": "unknown"},
                ).json()
                grant_model = c.post(
                    f"/v1/ai/providers/{prov['id']}/models",
                    json={
                        "model_id": "m-grant",
                        "pricing_tier": "grant",
                        "input_price_micro_per_1k": 10_000,
                        "output_price_micro_per_1k": 10_000,
                    },
                ).json()
                b_paid = c.post("/v1/ai/bindings", json={"key_id": key["id"], "model_row_id": paid_model["id"]}).json()
                b_unknown = c.post("/v1/ai/bindings", json={"key_id": key["id"], "model_row_id": unknown_model["id"]}).json()
                b_grant = c.post("/v1/ai/bindings", json={"key_id": key["id"], "model_row_id": grant_model["id"]}).json()

                with database(directory) as db:
                    row_unknown = ai_mod._load_binding_full(db, b_unknown["id"])
                    row_grant = ai_mod._load_binding_full(db, b_grant["id"])
                    row_paid = ai_mod._load_binding_full(db, b_paid["id"])

                # Unknown and grant MUST NOT be treated as free when paid_enabled=0
                from fastapi import HTTPException

                with self.assertRaises(HTTPException) as ctx1:
                    ai_mod.reserve_budget(
                        directory, binding_row=row_unknown, post_id=15, task_type="title_translate",
                        est_input_tokens=500, est_output_tokens=500, now=lambda: clock["ts"],
                    )
                self.assertEqual(ctx1.exception.status_code, 402)
                with self.assertRaises(HTTPException) as ctx2:
                    ai_mod.reserve_budget(
                        directory, binding_row=row_grant, post_id=15, task_type="title_translate",
                        est_input_tokens=500, est_output_tokens=500, now=lambda: clock["ts"],
                    )
                self.assertEqual(ctx2.exception.status_code, 402)

                # Enable paid; unknown (missing prices) must STILL be rejected
                c.put("/v1/ai/settings", json={"paid_enabled": True})
                with self.assertRaises(HTTPException) as ctx3:
                    ai_mod.reserve_budget(
                        directory, binding_row=row_unknown, post_id=15, task_type="title_translate",
                        est_input_tokens=500, est_output_tokens=500, now=lambda: clock["ts"],
                    )
                self.assertEqual(ctx3.exception.status_code, 402)

                # Concurrent contention: budget 50_000, each reservation costs 30_000 (1000 tokens * 30_000 / 1000)
                barrier = threading.Barrier(2)
                results = []
                lock = threading.Lock()

                def worker():
                    barrier.wait()
                    try:
                        r = ai_mod.reserve_budget(
                            directory, binding_row=row_paid, post_id=15, task_type="title_translate",
                            est_input_tokens=500, est_output_tokens=500, now=lambda: clock["ts"],
                        )
                        with lock:
                            results.append(("ok", r))
                    except HTTPException as exc:
                        with lock:
                            results.append(("err", exc.status_code))

                t1 = threading.Thread(target=worker)
                t2 = threading.Thread(target=worker)
                t1.start(); t2.start(); t1.join(); t2.join()
                self.assertEqual(sorted(x[0] for x in results), ["err", "ok"])
                ok_entry = next(x[1] for x in results if x[0] == "ok")
                err_code = next(x[1] for x in results if x[0] == "err")
                self.assertEqual(err_code, 402)
                self.assertEqual(ok_entry["reserved_micro_yuan"], 30_000)

                # Settle ok_entry TWICE -> second call must be idempotent (deducted once)
                s1 = ai_mod.settle_ledger(
                    directory, ok_entry["id"], input_tokens=400, output_tokens=300, now=lambda: clock["ts"]
                )
                s2 = ai_mod.settle_ledger(
                    directory, ok_entry["id"], input_tokens=999, output_tokens=999, now=lambda: clock["ts"]
                )
                self.assertEqual(s1["actual_micro_yuan"], 21_000)
                self.assertEqual(s2["actual_micro_yuan"], 21_000)
                self.assertEqual(s2["input_tokens"], 400)

                # Reserve another 21_000 (700 tokens) -> total 42_000 / 50_000 = 84% -> triggers 80% alert ONCE
                r_alert1 = ai_mod.reserve_budget(
                    directory, binding_row=row_paid, post_id=15, task_type="title_translate",
                    est_input_tokens=400, est_output_tokens=300, now=lambda: clock["ts"],
                )
                # Timeout marks pending_reconcile and keeps reservation
                ai_mod.mark_pending_reconcile(
                    directory, r_alert1["id"], "timeout", "simulated timeout", now=lambda: clock["ts"]
                )
                # Another small reservation (3000 micro_yuan -> 45_000 = 90%) -> still ONLY 1 alert this month!
                r_alert2 = ai_mod.reserve_budget(
                    directory, binding_row=row_paid, post_id=15, task_type="title_translate",
                    est_input_tokens=50, est_output_tokens=50, now=lambda: clock["ts"],
                )
                ai_mod.settle_ledger(
                    directory, r_alert2["id"], input_tokens=50, output_tokens=50, now=lambda: clock["ts"]
                )
                ov = c.get("/v1/ai/overview").json()
                self.assertEqual(len(ov["alerts"]), 1)
                self.assertEqual(ov["alerts"][0]["alert_type"], "budget_80pct")
                self.assertEqual(ov["month"]["pending_micro_yuan"], 21_000)
                self.assertEqual(ov["month"]["committed_micro_yuan"], 45_000)

            # Restart app -> pending reservation persists!
            with TestClient(
                create_app(directory, now=lambda: clock["ts"], secret_key_path=key_file)
            ) as c_restart:
                _login(c_restart, device="AfterRestart")
                ledger_dec = c_restart.get("/v1/ai/ledger").json()
                self.assertEqual(ledger_dec["month"]["pending_micro_yuan"], 21_000)
                self.assertEqual(ledger_dec["month"]["pending_count"], 1)

                # Advance clock across Beijing midnight & month boundary (2027-01-01 00:10 +08:00)
                clock["ts"] = 1798733400
                ov_jan = c_restart.get("/v1/ai/overview").json()
                self.assertEqual(ov_jan["month"]["month_key"], "2027-01")
                self.assertEqual(ov_jan["month"]["committed_micro_yuan"], 0)
                self.assertEqual(ov_jan["day"]["requests"], 0)
                # Previous month's pending record is preserved!
                dec_prev = c_restart.get("/v1/ai/ledger?month_key=2026-12").json()
                self.assertEqual(dec_prev["month"]["pending_micro_yuan"], 21_000)

                # Manual reconcile against simulated platform bill (actual = 0.015 yuan = 15_000 micro_yuan)
                rec = c_restart.post(
                    f"/v1/ai/ledger/{r_alert1['id']}/reconcile",
                    json={"actual_yuan": "0.015", "note": "已与平台账单核对"},
                )
                self.assertEqual(rec.status_code, 200, rec.text)
                self.assertEqual(rec.json()["status"], "reconciled")
                self.assertEqual(rec.json()["actual_micro_yuan"], 15_000)
                dec_after = c_restart.get("/v1/ai/ledger?month_key=2026-12").json()
                self.assertEqual(dec_after["month"]["pending_micro_yuan"], 0)
                self.assertEqual(dec_after["month"]["settled_micro_yuan"], 21_000 + 3_000 + 15_000)


class TestCard28FirstRun(unittest.TestCase):
    def test_controlled_title_translation_privacy_timeout_fallback_and_free_probe(self):
        from server.net import FetchResponse

        with TemporaryDirectory() as directory:
            _create_phase1_db(directory, now_ts=1798250000)
            key_file = Path(directory) / "master.key"
            calls = []
            mode = {"behavior": "ok"}

            def mock_transport(url, payload, headers):
                calls.append({"url": url, "payload": payload, "headers": headers})
                if mode["behavior"] == "timeout":
                    raise TimeoutError("simulated provider timeout")
                content = (
                    "OK"
                    if payload.get("messages", [{}])[-1].get("content") == "Reply with OK."
                    else "现代 SQLite 如何处理原子结构变更"
                )
                body = json.dumps(
                    {
                        "choices": [{"message": {"content": content}}],
                        "usage": {"prompt_tokens": 28, "completion_tokens": 12},
                    },
                    ensure_ascii=False,
                ).encode("utf-8")
                return FetchResponse(200, url, {"content-type": "application/json"}, body)

            with TestClient(
                create_app(
                    directory,
                    now=lambda: 1798250000,
                    ai_transport=mock_transport,
                    secret_key_path=key_file,
                )
            ) as c:
                _login(c, device="iPhone17Pro")
                prov = c.post(
                    "/v1/ai/providers",
                    json={"name": "火山模拟", "kind": "volcengine", "base_url": "https://ark.example/api/v3"},
                ).json()
                key = c.post(
                    f"/v1/ai/providers/{prov['id']}/keys",
                    json={"name": "Key1", "api_key": "SYNTH-FIRST-RUN-KEY"},
                ).json()
                m_free = c.post(
                    f"/v1/ai/providers/{prov['id']}/models",
                    json={"model_id": "doubao-free-demo", "pricing_tier": "free_verified"},
                ).json()
                m_paid = c.post(
                    f"/v1/ai/providers/{prov['id']}/models",
                    json={
                        "model_id": "doubao-paid-demo",
                        "pricing_tier": "paid",
                        "input_price_micro_per_1k": 1000,
                        "output_price_micro_per_1k": 2000,
                    },
                ).json()
                b_free = c.post(
                    "/v1/ai/bindings",
                    json={"key_id": key["id"], "model_row_id": m_free["id"], "priority": 1},
                ).json()
                b_paid = c.post(
                    "/v1/ai/bindings",
                    json={"key_id": key["id"], "model_row_id": m_paid["id"], "priority": 2},
                ).json()

                # 1. AI OFF -> 409, zero outbound requests
                r_off = c.post("/v1/posts/15/ai/title-translate")
                self.assertEqual(r_off.status_code, 409)
                self.assertEqual(len(calls), 0)

                # Enable AI
                c.put("/v1/ai/settings", json={"enabled": True, "paid_enabled": False})

                # 2. Source disallows AI -> 403, zero outbound requests
                c.patch("/v1/sources/1", json={"allow_ai": False})
                r_denied = c.post("/v1/posts/15/ai/title-translate")
                self.assertEqual(r_denied.status_code, 403)
                self.assertEqual(len(calls), 0)
                c.patch("/v1/sources/1", json={"allow_ai": True})

                # 3. Paid model probe is blocked (free_verified only) -> 403, zero outbound requests
                r_probe_paid = c.post(f"/v1/ai/bindings/{b_paid['id']}/probe")
                self.assertEqual(r_probe_paid.status_code, 403)
                self.assertEqual(len(calls), 0)

                # 4. Budget mismatch (disable free binding, leave only paid with paid_enabled=0) -> 402, zero outbound requests
                c.patch(f"/v1/ai/bindings/{b_free['id']}", json={"enabled": False})
                r_budget = c.post("/v1/posts/15/ai/title-translate")
                self.assertEqual(r_budget.status_code, 402)
                self.assertEqual(len(calls), 0)
                c.patch(f"/v1/ai/bindings/{b_free['id']}", json={"enabled": True})

                # 5. Success with free_verified binding -> strictly minimal outbound payload
                r_ok = c.post("/v1/posts/15/ai/title-translate")
                self.assertEqual(r_ok.status_code, 200, r_ok.text)
                data = r_ok.json()
                self.assertEqual(data["post_id"], 15)
                self.assertEqual(data["translated_title"], "现代 SQLite 如何处理原子结构变更")
                self.assertEqual(data["usage"]["input_tokens"], 28)
                self.assertEqual(data["usage"]["output_tokens"], 12)
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0]["payload"].get("thinking"), {"type": "disabled"})
                sent_json = json.dumps(calls[0]["payload"], ensure_ascii=False)
                self.assertIn("How Modern SQLite Handles Atomic Schema Changes", sent_json)
                for forbidden in (
                    "tester",
                    PASSWORD,
                    "private-marker-body",
                    "精选资料",
                    "iPhone17Pro",
                    "127.0.0.1",
                    "testserver",
                ):
                    self.assertNotIn(forbidden, sent_json)
                    self.assertNotIn(forbidden, json.dumps(calls[0]["headers"]))

                # Result is linked to post 15 and persists even after AI is turned off
                c.put("/v1/ai/settings", json={"enabled": False})
                detail = c.get("/v1/posts/15").json()
                self.assertEqual(detail["ai_title"]["translated_title"], "现代 SQLite 如何处理原子结构变更")
                self.assertEqual(detail["ai_title"]["model_id"], "doubao-free-demo")

                # 6. Free probe succeeds when AI enabled (with thinking disabled)
                c.put("/v1/ai/settings", json={"enabled": True})
                r_probe = c.post(f"/v1/ai/bindings/{b_free['id']}/probe")
                self.assertEqual(r_probe.status_code, 200, r_probe.text)
                self.assertTrue(r_probe.json()["ok"])
                self.assertEqual(calls[-1]["payload"].get("thinking"), {"type": "disabled"})

                # 7. Timeout preserves reservation and original article remains immediately readable
                mode["behavior"] = "timeout"
                r_to = c.post("/v1/posts/14/ai/title-translate")
                self.assertEqual(r_to.status_code, 504)
                post14 = c.get("/v1/posts/14").json()
                self.assertEqual(post14["title"], "Phase 1 Story 14")
                ledger_pending = c.get("/v1/ai/ledger?status=pending_reconcile").json()["items"]
                self.assertEqual(len(ledger_pending), 1)
                self.assertEqual(ledger_pending[0]["error_code"], "timeout")

    def test_thinking_disabled_fallback_and_reasoning_only_empty_error(self):
        from server.net import FetchResponse

        with TemporaryDirectory() as directory:
            _create_phase1_db(directory, now_ts=1798250000)
            key_file = Path(directory) / "master.key"
            calls = []
            mode = {"behavior": "reject_thinking"}

            def mock_transport(url, payload, headers):
                calls.append(dict(payload))
                if mode["behavior"] == "reasoning_only":
                    body = json.dumps(
                        {
                            "choices": [{"message": {"content": "", "reasoning": "thinking..."}}],
                            "usage": {"prompt_tokens": 10, "completion_tokens": 16},
                        }
                    ).encode("utf-8")
                    return FetchResponse(200, url, {"content-type": "application/json"}, body)
                if "thinking" in payload:
                    body = json.dumps(
                        {"error": {"message": "Unknown parameter: thinking"}}
                    ).encode("utf-8")
                    return FetchResponse(400, url, {"content-type": "application/json"}, body)
                content = (
                    "OK"
                    if payload.get("messages", [{}])[-1].get("content") == "Reply with OK."
                    else "测试译文"
                )
                body = json.dumps(
                    {
                        "choices": [{"message": {"content": content}}],
                        "usage": {"prompt_tokens": 10, "completion_tokens": 6},
                    },
                    ensure_ascii=False,
                ).encode("utf-8")
                return FetchResponse(200, url, {"content-type": "application/json"}, body)

            with TestClient(
                create_app(
                    directory,
                    now=lambda: 1798250000,
                    ai_transport=mock_transport,
                    secret_key_path=key_file,
                )
            ) as c:
                _login(c, device="iPhone17Pro")
                c.put("/v1/ai/settings", json={"enabled": True, "paid_enabled": False})
                prov = c.post(
                    "/v1/ai/providers",
                    json={"name": "Compat", "kind": "openai_compat", "base_url": "https://compat.example/v1"},
                ).json()
                key = c.post(
                    f"/v1/ai/providers/{prov['id']}/keys",
                    json={"name": "Key1", "api_key": "SYNTH-COMPAT-KEY"},
                ).json()
                m_free = c.post(
                    f"/v1/ai/providers/{prov['id']}/models",
                    json={"model_id": "compat-free", "pricing_tier": "free_verified"},
                ).json()
                b_free = c.post(
                    "/v1/ai/bindings",
                    json={"key_id": key["id"], "model_row_id": m_free["id"], "priority": 1},
                ).json()

                # 1. translate_title tries thinking=disabled first, then retries once without it
                r_tr = c.post("/v1/posts/15/ai/title-translate")
                self.assertEqual(r_tr.status_code, 200, r_tr.text)
                self.assertEqual(r_tr.json()["translated_title"], "测试译文")
                self.assertEqual(len(calls), 2)
                self.assertEqual(calls[0].get("thinking"), {"type": "disabled"})
                self.assertNotIn("thinking", calls[1])

                # 2. probe follows the same single-retry fallback
                calls.clear()
                r_pr = c.post(f"/v1/ai/bindings/{b_free['id']}/probe")
                self.assertEqual(r_pr.status_code, 200, r_pr.text)
                self.assertEqual(r_pr.json()["reply"], "OK")
                self.assertEqual(len(calls), 2)
                self.assertEqual(calls[0].get("thinking"), {"type": "disabled"})
                self.assertNotIn("thinking", calls[1])

                # 3. Reasoning-only empty content returns descriptive 502 error
                mode["behavior"] = "reasoning_only"
                r_ro = c.post(f"/v1/ai/bindings/{b_free['id']}/probe")
                self.assertEqual(r_ro.status_code, 502)
                self.assertIn("思考内容", r_ro.text)


if __name__ == "__main__":
    unittest.main()
