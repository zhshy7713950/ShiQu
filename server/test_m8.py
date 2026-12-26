"""M8 tests (Cards 34–38): cache/stale detection, auto title translation, bilingual full translation, dual-layer summary, and local feedback."""

from __future__ import annotations

import json
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from server import ai_reading
from server.app import create_app
from server.extract import extract_blocks
from server.net import FetchResponse
from server.storage import database, migrate
from server.test_m6 import _create_phase1_db, _login


def _ok_resp(url: str, text: str, *, in_tok: int = 20, out_tok: int = 12, reason_tok: int = 0) -> FetchResponse:
    body = json.dumps(
        {
            "choices": [{"message": {"content": text}}],
            "usage": {
                "prompt_tokens": in_tok,
                "completion_tokens": out_tok,
                "completion_tokens_details": {"reasoning_tokens": reason_tok},
            },
        },
        ensure_ascii=False,
    ).encode("utf-8")
    return FetchResponse(200, url, {"content-type": "application/json"}, body)


def _err_resp(url: str, status: int, code: str, message: str) -> FetchResponse:
    body = json.dumps({"error": {"code": code, "message": message}}).encode("utf-8")
    return FetchResponse(status, url, {"content-type": "application/json"}, body)


def _setup_two_models(c: TestClient) -> dict:
    p = c.post(
        "/v1/ai/providers",
        json={"name": "VolcM8", "kind": "volcengine", "base_url": "https://ark.example/api/v3", "priority": 10},
    ).json()
    k1 = c.post(
        f"/v1/ai/providers/{p['id']}/keys",
        json={"name": "Key1", "api_key": "SYNTH-M8-KEY-1", "priority": 10},
    ).json()
    k2 = c.post(
        f"/v1/ai/providers/{p['id']}/keys",
        json={"name": "Key2", "api_key": "SYNTH-M8-KEY-2", "priority": 20},
    ).json()
    m1 = c.post(
        f"/v1/ai/providers/{p['id']}/models",
        json={"model_id": "model-a", "pricing_tier": "free_verified", "priority": 10},
    ).json()
    m2 = c.post(
        f"/v1/ai/providers/{p['id']}/models",
        json={"model_id": "model-b", "pricing_tier": "free_verified", "priority": 20},
    ).json()
    b1 = c.post("/v1/ai/bindings", json={"key_id": k1["id"], "model_row_id": m1["id"], "priority": 10}).json()
    b2 = c.post("/v1/ai/bindings", json={"key_id": k2["id"], "model_row_id": m1["id"], "priority": 20}).json()
    b3 = c.post("/v1/ai/bindings", json={"key_id": k1["id"], "model_row_id": m2["id"], "priority": 30}).json()
    c.put("/v1/ai/settings", json={"enabled": True, "paid_enabled": False})
    return {"p": p, "k1": k1, "k2": k2, "m1": m1, "m2": m2, "b1": b1, "b2": b2, "b3": b3}


class TestCard34CacheAndStale(unittest.TestCase):
    def test_m8_migration_idempotent(self):
        with TemporaryDirectory() as d:
            _create_phase1_db(d)
            migrate(d)
            migrate(d)
            with database(d) as db:
                versions = {r["version"] for r in db.execute("SELECT version FROM schema_migrations")}
                self.assertIn("m8_v1", versions)
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                self.assertIn("ai_feedback", tables)

    def test_cache_reuse_across_key_and_default_model_and_isolation(self):
        with TemporaryDirectory() as d:
            _create_phase1_db(d, now_ts=1798300000)
            key_file = Path(d) / "master.key"
            calls = []
            fail_next = {"on": False}

            def transport(url, payload, headers):
                calls.append((payload["model"], headers.get("Authorization", "")))
                if fail_next["on"]:
                    fail_next["on"] = False
                    return _err_resp(url, 503, "provider_error", "temp down")
                msg = payload["messages"][-1]["content"]
                if "short_summary" in payload["messages"][0]["content"]:
                    return _ok_resp(
                        url,
                        json.dumps(
                            {
                                "short_summary": f"来自 {payload['model']} 的中文短摘要。",
                                "key_points": [
                                    {"kind": "fact", "text": "要点一：SQLite 原子迁移"},
                                    {"kind": "fact", "text": "要点二：保留历史数据"},
                                    {"kind": "opinion", "text": "要点三：适合自建阅读"},
                                ],
                            },
                            ensure_ascii=False,
                        ),
                    )
                return _ok_resp(url, f"译({payload['model']}):{msg[:20]}")

            app = create_app(d, now=lambda: 1798300000, ai_transport=transport, secret_key_path=key_file)
            with TestClient(app) as c:
                _login(c)
                topo = _setup_two_models(c)
                # Ensure post 15 is full & saved
                long_body = "Modern SQLite supports atomic schema migrations using transactional DDL. " * 6
                with database(d) as db:
                    db.execute(
                        "UPDATE posts SET content_kind='full', body=?, excerpt='', blocks='[]' WHERE id=15",
                        (long_body,),
                    )
                    db.execute("INSERT OR IGNORE INTO saves(post_id, saved_at) VALUES(15, 1798300000)")

                # First call uses model-a via Key1
                r1 = c.post("/v1/posts/15/ai/title-translate")
                self.assertEqual(r1.status_code, 200)
                self.assertFalse(r1.json()["cached"])
                self.assertEqual(r1.json()["model_id"], "model-a")
                self.assertEqual(len(calls), 1)
                first_created = r1.json()["created_at"]

                # Swap active Key to Key2 -> cache HIT, zero new calls
                c.patch(f"/v1/ai/bindings/{topo['b1']['id']}", json={"enabled": False})
                r_key_swap = c.post("/v1/posts/15/ai/title-translate")
                self.assertEqual(r_key_swap.status_code, 200)
                self.assertTrue(r_key_swap.json()["cached"])
                self.assertEqual(len(calls), 1)

                # Change default model to model-b -> reading/requesting without force still returns old model-a cache
                c.patch(f"/v1/ai/bindings/{topo['b2']['id']}", json={"enabled": False})
                r_model_swap = c.post("/v1/posts/15/ai/title-translate")
                self.assertEqual(r_model_swap.status_code, 200)
                self.assertTrue(r_model_swap.json()["cached"])
                self.assertEqual(r_model_swap.json()["model_id"], "model-a")
                self.assertEqual(len(calls), 1)

                # Also generate summary on model-b
                rs = c.post("/v1/posts/15/ai/summary")
                self.assertEqual(rs.status_code, 200)
                self.assertEqual(rs.json()["model_id"], "model-b")
                self.assertEqual(len(calls), 2)

                # Force regenerate title fails -> old version & timestamp preserved, save intact
                fail_next["on"] = True
                r_fail = c.post("/v1/posts/15/ai/title-translate", json={"force": True})
                self.assertGreaterEqual(r_fail.status_code, 500)
                post_after_fail = c.get("/v1/posts/15").json()
                self.assertTrue(post_after_fail["saved"])
                self.assertEqual(post_after_fail["ai_title"]["model_id"], "model-a")
                self.assertEqual(post_after_fail["ai_title"]["created_at"], first_created)

                # Reset provider cooldown triggered by simulated 503 before retrying
                c.post("/v1/ai/health/reset", json={})

                # Force regenerate title succeeds -> billed under new default model-b, summary untouched
                r_force = c.post("/v1/posts/15/ai/title-translate", json={"force": True})
                self.assertEqual(r_force.status_code, 200)
                self.assertEqual(r_force.json()["model_id"], "model-b")
                self.assertFalse(r_force.json()["cached"])
                ledger_models = [x["model_id"] for x in c.get("/v1/ai/ledger").json()["items"] if x["task_type"] == "title_translate" and x["status"] == "settled"]
                self.assertIn("model-a", ledger_models)
                self.assertIn("model-b", ledger_models)

                # Body change marks summary stale, keeps title_translate FRESH (isolated hashes!)
                with database(d) as db:
                    db.execute("UPDATE posts SET body=?, blocks='[]' WHERE id=15", (long_body + " Extra updated paragraph.",))
                bundle = c.get("/v1/posts/15/ai/results").json()
                self.assertFalse(bundle["title_translate"]["is_stale"])
                self.assertTrue(bundle["summary"]["is_stale"])


class TestCard35AutoTitleTranslate(unittest.TestCase):
    def test_mixed_feed_only_new_allowed_foreign_auto_translated_no_backfill(self):
        with TemporaryDirectory() as d:
            _create_phase1_db(d, now_ts=1798300000)
            key_file = Path(d) / "master.key"
            calls = []

            def mock_fetch(url, headers=None):
                xml = (
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    "<rss version='2.0'><channel><title>Mixed</title>"
                    "<item><title>你好世界，这是一篇中文新闻</guid><guid>zh1</guid>"
                    "<link>https://mix.example/zh1</link><description>全中文摘要内容。</description></item>"
                    "<item><title>New Foreign Engine Launch</title><guid>en1</guid>"
                    "<link>https://mix.example/en1</link><description>Short foreign excerpt here.</description></item>"
                    "<item><title>Only Foreign Title Item</title><guid>en2</guid>"
                    "<link>https://mix.example/en2</link><description></description></item>"
                    "</channel></rss>"
                )
                return FetchResponse(200, url, {"content-type": "application/xml"}, xml.encode("utf-8"))

            def mock_ai(url, payload, headers):
                content = payload["messages"][-1]["content"]
                calls.append(content)
                if content.startswith("{"):
                    parsed = json.loads(content)
                    return _ok_resp(
                        url,
                        json.dumps(
                            {
                                "title": f"译:{parsed['title']}",
                                "excerpt": f"摘译:{parsed['excerpt']}",
                            },
                            ensure_ascii=False,
                        ),
                    )
                return _ok_resp(url, f"译:{content}")

            # Fix malformed </guid> in xml above via clean feed string
            def clean_fetch(url, headers=None):
                if "restricted" in url:
                    xml = (
                        '<?xml version="1.0" encoding="UTF-8"?>'
                        "<rss version='2.0'><channel><title>Restricted</title>"
                        "<item><title>Restricted Foreign Headline</title><guid>r1</guid>"
                        "<link>https://restricted.example/r1</link><description>Do not send.</description></item>"
                        "</channel></rss>"
                    )
                else:
                    xml = (
                        '<?xml version="1.0" encoding="UTF-8"?>'
                        "<rss version='2.0'><channel><title>Mixed</title>"
                        "<item><title>你好世界，这是一篇中文新闻</title><guid>zh1</guid>"
                        "<link>https://mix.example/zh1</link><description>全中文摘要内容。</description></item>"
                        "<item><title>New Foreign Engine Launch</title><guid>en1</guid>"
                        "<link>https://mix.example/en1</link><description>Short foreign excerpt here.</description></item>"
                        "<item><title>Only Foreign Title Item</title><guid>en2</guid>"
                        "<link>https://mix.example/en2</link><description></description></item>"
                        "</channel></rss>"
                    )
                return FetchResponse(200, url, {"content-type": "application/xml"}, xml.encode("utf-8"))

            app = create_app(d, fetch=clean_fetch, now=lambda: 1798300000, ai_transport=mock_ai, secret_key_path=key_file)
            with TestClient(app) as c:
                _login(c)
                _setup_two_models(c)

                # Enabling AI must NOT backfill the 15 pre-existing Phase-1 posts
                self.assertEqual(c.get("/v1/ai/jobs").json()["summary"]["total"], 0)

                s_ok = c.post(
                    "/v1/sources",
                    json={"name": "MixFeed", "url": "https://mix.example/rss", "topic": "技术", "allow_ai": True},
                ).json()
                s_no = c.post(
                    "/v1/sources",
                    json={"name": "NoAI", "url": "https://restricted.example/rss", "topic": "技术", "allow_ai": False},
                ).json()

                c.post(f"/v1/sources/{s_ok['id']}/refresh")
                c.post(f"/v1/sources/{s_no['id']}/refresh")
                app.state.ai_worker.run_until_idle()

                # Exactly 2 foreign items from MixFeed called (zh1 skipped, r1 restricted, 15 old skipped)
                self.assertEqual(len(calls), 2)

                feed_items = c.get("/v1/posts?mode=latest").json()["items"]
                by_title = {it["title"]: it for it in feed_items}
                self.assertIsNone(by_title["你好世界，这是一篇中文新闻"].get("ai_title"))
                self.assertIsNone(by_title["Restricted Foreign Headline"].get("ai_title"))
                en1 = by_title["New Foreign Engine Launch"]
                self.assertEqual(en1["ai_title"]["translated_title"], "译:New Foreign Engine Launch")
                self.assertEqual(en1["ai_title"]["translated_excerpt"], "摘译:Short foreign excerpt here.")
                en2 = by_title["Only Foreign Title Item"]
                self.assertEqual(en2["ai_title"]["translated_title"], "译:Only Foreign Title Item")
                self.assertEqual(en2["ai_title"]["translated_excerpt"], "")

                # Refreshing again sends ZERO extra calls
                c.post(f"/v1/sources/{s_ok['id']}/refresh")
                app.state.ai_worker.run_until_idle()
                self.assertEqual(len(calls), 2)

    def test_foreign_language_detection_cases(self):
        self.assertFalse(ai_reading.is_foreign_text("中文标题包含 AI 和 HTTP"))
        self.assertTrue(ai_reading.is_foreign_text("Understanding SQLite WAL Mode"))
        self.assertTrue(ai_reading.is_foreign_text("新しいリーダーアプリ"))


class TestCard36BilingualFullTranslate(unittest.TestCase):
    def test_blocks_preserve_code_and_links_and_partial_resume_skips_paid_segments(self):
        html = (
            "<article>"
            "<h2>Section One</h2>"
            '<p>Read the <a href="https://example.org/docs">official docs</a> carefully.</p>'
            '<img src="https://example.org/pic.png" alt="Diagram">'
            '<pre><code class="language-python">def hello():\n    return 42</code></pre>'
            "<p>Final paragraph explaining the benchmark results.</p>"
            "</article>"
        )
        blocks = extract_blocks(html, "https://example.org/article", "Title")
        types = [b["type"] for b in blocks]
        self.assertEqual(types, ["heading", "paragraph", "image", "code", "paragraph"])
        self.assertEqual(blocks[1]["links"], [{"text": "official docs", "url": "https://example.org/docs"}])
        self.assertEqual(blocks[3]["language"], "python")
        self.assertIn("def hello():", blocks[3]["text"])

        with TemporaryDirectory() as d:
            _create_phase1_db(d, now_ts=1798300000)
            key_file = Path(d) / "master.key"
            with database(d) as db:
                db.execute(
                    "UPDATE posts SET content_kind='full', blocks=?, body='fallback' WHERE id=15",
                    (json.dumps(blocks, ensure_ascii=False),),
                )

            sent_texts = []
            fail_once_on_third = {"armed": True}

            def mock_ai(url, payload, headers):
                user_text = payload["messages"][-1]["content"]
                sent_texts.append(user_text)
                if "Final paragraph" in user_text and fail_once_on_third["armed"]:
                    fail_once_on_third["armed"] = False
                    return _err_resp(url, 429, "rate_limit", "temp limit")
                return _ok_resp(url, f"中:{user_text}", in_tok=15, out_tok=10)

            # First run succeeds on segments 0, 1 and fails on segment 2 -> returns partial
            with database(d) as db:
                pass
            app = create_app(d, now=lambda: 1798300000, ai_transport=mock_ai, secret_key_path=key_file)
            with TestClient(app) as c:
                _login(c)
                _setup_two_models(c)
                # Disable failover models so a single rate_limit surfaces as a partial stop
                c.put("/v1/ai/policies/translate", json={"mode": "no_fallback"})

                # First run succeeds on segments 0, 1 and fails on segment 2 -> returns partial
                r1 = c.post("/v1/posts/15/ai/full-translate")
                self.assertEqual(r1.status_code, 200)
                data1 = r1.json()
                self.assertEqual(data1["status"], "partial")
                self.assertEqual(data1["completed_segments"], 2)
                self.assertEqual(data1["total_segments"], 3)
                self.assertTrue(data1["can_resume"])
                # Code block MUST NEVER be sent outbound
                self.assertFalse(any("def hello" in t for t in sent_texts))
                # Segment 0 -> block 0, Segment 1 -> block 1 (image=2, code=3 skipped)
                self.assertEqual([s["block_index"] for s in data1["segments"]], [0, 1])

                # Reset health cooldown and resume: must ONLY call segment 2 (block 4)
                c.post("/v1/ai/health/reset", json={})
                sent_texts.clear()
                r2 = c.post("/v1/posts/15/ai/full-translate")
                self.assertEqual(r2.status_code, 200)
                data2 = r2.json()
                self.assertEqual(data2["status"], "ready")
                self.assertEqual(data2["completed_segments"], 3)
                self.assertEqual([s["block_index"] for s in data2["segments"]], [0, 1, 4])
                self.assertEqual(sent_texts, ["Final paragraph explaining the benchmark results."])

                # Leaving and re-entering with AI OFF still serves cached full translation
                c.put("/v1/ai/settings", json={"enabled": False})
                sent_texts.clear()
                detail = c.get("/v1/posts/15").json()
                self.assertEqual(detail["ai_full_translation"]["status"], "ready")
                self.assertEqual(len(detail["ai_full_translation"]["segments"]), 3)
                self.assertEqual(sent_texts, [])

    def test_async_full_translate_streams_segments_progressively_and_respects_force(self):
        blocks = [
            {"type": "heading", "level": 2, "text": "Section One"},
            {"type": "paragraph", "text": "Second paragraph waiting on gate."},
            {"type": "paragraph", "text": "Third paragraph completes the article."},
        ]
        with TemporaryDirectory() as d:
            _create_phase1_db(d, now_ts=1798300000)
            key_file = Path(d) / "master.key"
            with database(d) as db:
                db.execute(
                    "UPDATE posts SET content_kind='full', blocks=?, body='fallback' WHERE id=15",
                    (json.dumps(blocks, ensure_ascii=False),),
                )

            seg1_entered = threading.Event()
            release_seg1 = threading.Event()
            gate_armed = {"on": True}
            call_count = {"n": 0}

            def gated_ai(url, payload, headers):
                user_text = payload["messages"][-1]["content"]
                call_count["n"] += 1
                if gate_armed["on"] and "Second paragraph" in user_text:
                    seg1_entered.set()
                    release_seg1.wait(timeout=5.0)
                return _ok_resp(url, f"中:{user_text}", in_tok=10, out_tok=8)

            # Use long ai_poll_interval so test proves immediate wakeup via on_enqueue callback
            app = create_app(
                d,
                now=lambda: 1798300000,
                background=True,
                ai_poll_interval=2.0,
                ai_transport=gated_ai,
                secret_key_path=key_file,
            )
            with TestClient(app) as c:
                _login(c)

                # Async call while AI is OFF returns 409 immediately without queueing a job
                r_off = c.post("/v1/posts/15/ai/full-translate", json={"async_mode": True})
                self.assertEqual(r_off.status_code, 409)
                self.assertEqual(c.get("/v1/ai/jobs").json()["summary"]["total"], 0)

                _setup_two_models(c)
                c.put("/v1/ai/policies/translate", json={"mode": "no_fallback"})

                t0 = time.monotonic()
                r_start = c.post("/v1/posts/15/ai/full-translate", json={"async_mode": True})
                self.assertEqual(r_start.status_code, 200)
                start_data = r_start.json()
                self.assertIsNotNone(start_data["job"])
                job_id = start_data["job"]["id"]

                # Worker must wake up promptly (< 1.5s vs 2.0s poll interval) and pause on segment 1
                self.assertTrue(seg1_entered.wait(timeout=1.5), "Worker did not wake promptly")
                self.assertLess(time.monotonic() - t0, 1.8)

                # While segment 1 is blocked, GET must ALREADY expose segment 0 as partial
                mid = c.get("/v1/posts/15/ai/full-translate").json()
                self.assertIsNotNone(mid["result"])
                self.assertEqual(mid["result"]["status"], "partial")
                self.assertEqual(mid["result"]["completed_segments"], 1)
                self.assertEqual(mid["result"]["total_segments"], 3)
                self.assertEqual(mid["result"]["segments"][0]["translated"], "中:Section One")
                self.assertEqual(mid["job"]["id"], job_id)
                self.assertEqual(mid["job"]["status"], "running")
                first_result_id = mid["result"]["id"]

                # Release segment 1 and wait for completion
                release_seg1.set()
                deadline = time.monotonic() + 5.0
                final = None
                while time.monotonic() < deadline:
                    final = c.get("/v1/posts/15/ai/full-translate").json()
                    if final["job"] and final["job"]["status"] == "succeeded":
                        break
                    time.sleep(0.05)
                self.assertIsNotNone(final)
                self.assertEqual(final["job"]["status"], "succeeded")
                self.assertEqual(final["result"]["status"], "ready")
                self.assertEqual(final["result"]["completed_segments"], 3)
                self.assertEqual(call_count["n"], 3)

                # Async force=True must trigger fresh calls rather than returning cached result
                gate_armed["on"] = False
                r_force = c.post(
                    "/v1/posts/15/ai/full-translate",
                    json={"async_mode": True, "force": True},
                )
                self.assertEqual(r_force.status_code, 200)
                force_job = r_force.json()["job"]
                self.assertIsNotNone(force_job)
                self.assertNotEqual(force_job["id"], job_id)
                deadline = time.monotonic() + 5.0
                final_force = None
                while time.monotonic() < deadline:
                    final_force = c.get("/v1/posts/15/ai/full-translate").json()
                    if final_force["job"] and final_force["job"]["id"] == force_job["id"] and final_force["job"]["status"] == "succeeded":
                        break
                    time.sleep(0.05)
                self.assertIsNotNone(final_force)
                self.assertEqual(final_force["job"]["status"], "succeeded")
                self.assertNotEqual(final_force["result"]["id"], first_result_id)
                self.assertEqual(call_count["n"], 6)


class TestCard37DualLayerSummary(unittest.TestCase):
    def test_full_excerpt_short_and_insufficient_samples(self):
        with TemporaryDirectory() as d:
            _create_phase1_db(d, now_ts=1798300000)
            key_file = Path(d) / "master.key"
            calls = []

            def mock_ai(url, payload, headers):
                calls.append(payload["messages"][-1]["content"])
                return _ok_resp(
                    url,
                    json.dumps(
                        {
                            "short_summary": "NASA 宣布 2027 年任务并未推迟，但发射窗口仍不确定，需进一步核查。",
                            "key_points": [
                                {"kind": "fact", "text": "2027 年计划并未取消"},
                                {"kind": "speculation", "text": "最终窗口可能随测试结果调整"},
                                {"kind": "opinion", "text": "负责人认为当前节奏合理"},
                            ],
                        },
                        ensure_ascii=False,
                    ),
                )

            with database(d) as db:
                # 15: full long article
                db.execute(
                    "UPDATE posts SET content_kind='full', post_kind='article', body=?, blocks='[]' WHERE id=15",
                    ("NASA said the 2027 mission is not cancelled, though the exact launch window remains uncertain. " * 6,),
                )
                # 14: excerpt only
                db.execute(
                    "UPDATE posts SET content_kind='summary', post_kind='article', body=?, blocks='[]' WHERE id=14",
                    ("This is a short RSS excerpt mentioning only a partial preview of the conference talk.",),
                )
                # 13: short discussion post
                db.execute(
                    "UPDATE posts SET content_kind='full', post_kind='discussion', body=?, blocks='[]' WHERE id=13",
                    ("Ask HN: Which self-hosted RSS reader do you still use every day after two years?",),
                )
                # 12: insufficient content
                db.execute(
                    "UPDATE posts SET content_kind='summary', post_kind='article', body='', excerpt='', blocks='[]' WHERE id=12",
                )

            # First run succeeds on segments 0, 1 and fails on segment 2 -> returns partial
            with database(d) as db:
                pass
            app = create_app(d, now=lambda: 1798300000, ai_transport=mock_ai, secret_key_path=key_file)
            with TestClient(app) as c:
                _login(c)
                _setup_two_models(c)
                # Disable failover models so a single rate_limit surfaces as a partial stop
                c.put("/v1/ai/policies/translate", json={"mode": "no_fallback"})

                # Full article -> 1 single call returns both layers
                r_full = c.post("/v1/posts/15/ai/summary").json()
                self.assertEqual(r_full["basis"], "full")
                self.assertEqual(len(r_full["key_points"]), 3)
                self.assertIn("2027", r_full["short_summary"])
                self.assertEqual(len(calls), 1)

                # Excerpt only -> clearly marked excerpt_only
                r_exc = c.post("/v1/posts/14/ai/summary").json()
                self.assertEqual(r_exc["basis"], "excerpt_only")
                self.assertEqual(r_exc["basis_label"], "基于摘录")
                self.assertIn("摘录", r_exc["notice"])
                self.assertEqual(len(calls), 2)

                # Short post -> zero AI call, preserves original post
                r_short = c.post("/v1/posts/13/ai/summary").json()
                self.assertEqual(r_short["basis"], "short_post")
                self.assertTrue(r_short["preserve_original"])
                self.assertIn("Ask HN", r_short["short_post_original"])
                self.assertEqual(len(calls), 2)

                # Insufficient -> zero AI call, never invents content
                r_ins = c.post("/v1/posts/12/ai/summary").json()
                self.assertEqual(r_ins["basis"], "insufficient")
                self.assertEqual(r_ins["short_summary"], "")
                self.assertEqual(r_ins["key_points"], [])
                self.assertEqual(len(calls), 2)

                # Worker also supports async summary job (ready for Card 39)
                with database(d) as db:
                    db.execute("UPDATE posts SET content_kind='full', body=?, blocks='[]' WHERE id=11", ("Detailed engineering post about SQLite locking and backups. " * 6,))
                job = c.post("/v1/posts/11/ai/summary", json={"async_mode": True}).json()["job"]
                done = app.state.ai_worker.run_until_idle()
                self.assertTrue(any(j["id"] == job["id"] and j["status"] == "succeeded" for j in done))
                self.assertEqual(c.get("/v1/posts/11/ai/summary").json()["result"]["basis"], "full")


class TestCard38FeedbackAndSafeRegen(unittest.TestCase):
    def test_feedback_stays_local_works_when_ai_off_and_regen_checks_budget(self):
        with TemporaryDirectory() as d:
            _create_phase1_db(d, now_ts=1798300000)
            key_file = Path(d) / "master.key"
            outbound_bodies = []

            def mock_ai(url, payload, headers):
                outbound_bodies.append(json.dumps(payload, ensure_ascii=False))
                return _ok_resp(url, "重新生成的安全译文")

            app = create_app(d, now=lambda: 1798300000, ai_transport=mock_ai, secret_key_path=key_file)
            with TestClient(app) as c:
                _login(c)
                topo = _setup_two_models(c)

                first = c.post("/v1/posts/15/ai/title-translate").json()
                self.assertEqual(first["id"] > 0, True)

                # Turn AI OFF -> feedback submission, listing, deletion MUST still work
                c.put("/v1/ai/settings", json={"enabled": False})
                secret_note = "PRIVATE-FEEDBACK-NOTE-NEVER-SEND-TO-LLM-998877"
                fb = c.post(
                    "/v1/ai/feedback",
                    json={
                        "post_id": 15,
                        "result_id": first["id"],
                        "target_type": "title_translate",
                        "issue_type": "inaccurate",
                        "note": secret_note,
                    },
                )
                self.assertEqual(fb.status_code, 200)
                fb_data = fb.json()
                self.assertEqual(fb_data["result_model_id"], "model-a")
                self.assertEqual(fb_data["result_id"], first["id"])

                # Extensible for M9 feedback target types
                fb_score = c.post(
                    "/v1/ai/feedback",
                    json={"post_id": 15, "target_type": "score", "issue_type": "other", "note": "未来评分反馈"},
                )
                self.assertEqual(fb_score.status_code, 200)

                # Safe regen blocked when AI disabled -> zero outbound, old result preserved
                outbound_bodies.clear()
                r_off = c.post("/v1/posts/15/ai/regenerate", json={"target_type": "title_translate"})
                self.assertEqual(r_off.status_code, 409)
                self.assertEqual(outbound_bodies, [])

                # Switch to paid model with 0 budget -> regen blocked 402, zero outbound, old result preserved
                c.put("/v1/ai/settings", json={"enabled": True, "paid_enabled": True, "monthly_budget_micro_yuan": 0})
                for bid in (topo["b1"]["id"], topo["b2"]["id"], topo["b3"]["id"]):
                    c.patch(f"/v1/ai/bindings/{bid}", json={"enabled": False})
                mp = c.post(
                    f"/v1/ai/providers/{topo['p']['id']}/models",
                    json={"model_id": "paid-m8", "pricing_tier": "paid", "input_price_micro_per_1k": 1000, "output_price_micro_per_1k": 2000},
                ).json()
                bp = c.post("/v1/ai/bindings", json={"key_id": topo["k1"]["id"], "model_row_id": mp["id"], "priority": 1}).json()
                r_budget = c.post("/v1/posts/15/ai/regenerate", json={"target_type": "title_translate"})
                self.assertEqual(r_budget.status_code, 402)
                self.assertEqual(outbound_bodies, [])
                self.assertEqual(c.get("/v1/posts/15").json()["ai_title"]["id"], first["id"])

                # Enable budget -> regen succeeds AND NEVER sends feedback note outbound
                c.patch(f"/v1/ai/bindings/{bp['id']}", json={"enabled": False})
                c.patch(f"/v1/ai/bindings/{topo['b1']['id']}", json={"enabled": True})
                r_ok = c.post("/v1/posts/15/ai/regenerate", json={"target_type": "title_translate"})
                self.assertEqual(r_ok.status_code, 200)
                self.assertEqual(r_ok.json()["translated_title"], "重新生成的安全译文")
                self.assertEqual(len(outbound_bodies), 1)
                self.assertNotIn(secret_note, outbound_bodies[0])

                # List & clear feedback locally
                all_fb = c.get("/v1/ai/feedback?post_id=15").json()
                self.assertEqual(len(all_fb), 2)
                self.assertEqual(c.delete(f"/v1/ai/feedback/{fb_data['id']}").status_code, 200)
                self.assertEqual(len(c.get("/v1/ai/feedback?post_id=15").json()), 1)
                self.assertEqual(c.delete("/v1/ai/feedback?post_id=15").json()["deleted"], 1)
                self.assertEqual(c.get("/v1/ai/feedback?post_id=15").json(), [])


if __name__ == "__main__":
    unittest.main()
