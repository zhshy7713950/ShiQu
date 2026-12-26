"""M7 tests (Cards 29–33): persistent jobs, routing failover, four providers, controls, task center."""

from __future__ import annotations

import json
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from server import ai_providers, ai_runtime
from server.app import create_app
from server.net import FetchResponse
from server.storage import database, migrate
from server.test_m6 import _create_phase1_db, _login


def _ok_resp(url: str, content: str, *, in_tok: int = 20, out_tok: int = 10, reason_tok: int = 0) -> FetchResponse:
    usage: dict = {"prompt_tokens": in_tok, "completion_tokens": out_tok}
    if reason_tok:
        usage["completion_tokens_details"] = {"reasoning_tokens": reason_tok}
    body = json.dumps(
        {"choices": [{"message": {"content": content}}], "usage": usage},
        ensure_ascii=False,
    ).encode("utf-8")
    return FetchResponse(200, url, {"content-type": "application/json"}, body)


def _err_resp(url: str, status: int, code: str = "", message: str = "", headers: dict | None = None) -> FetchResponse:
    body = json.dumps({"error": {"code": code, "message": message}}, ensure_ascii=False).encode("utf-8")
    return FetchResponse(status, url, headers or {"content-type": "application/json"}, body)


def _setup_routing_topology(c: TestClient, *, enable_ai: bool = True, paid_enabled: bool = False):
    """Volcengine A/B share Key1 (quota_group=volc_pool), Key2 also in volc_pool, independent Zhipu."""
    c.put("/v1/ai/settings", json={"enabled": enable_ai, "paid_enabled": paid_enabled})
    volc = c.post(
        "/v1/ai/providers",
        json={"name": "火山模拟", "kind": "volcengine", "base_url": "https://ark.example/api/v3", "priority": 10},
    ).json()
    k1 = c.post(
        f"/v1/ai/providers/{volc['id']}/keys",
        json={"name": "Key1", "api_key": "SYNTH-VOLC-KEY-1", "quota_group": "volc_pool", "priority": 10},
    ).json()
    k2 = c.post(
        f"/v1/ai/providers/{volc['id']}/keys",
        json={"name": "Key2", "api_key": "SYNTH-VOLC-KEY-2", "quota_group": "volc_pool", "priority": 20},
    ).json()
    m_a = c.post(
        f"/v1/ai/providers/{volc['id']}/models",
        json={"model_id": "doubao-a", "pricing_tier": "free_verified", "capabilities": ["title_translate", "translate", "summary"], "priority": 10},
    ).json()
    m_b = c.post(
        f"/v1/ai/providers/{volc['id']}/models",
        json={"model_id": "doubao-b", "pricing_tier": "free_verified", "capabilities": ["title_translate", "translate", "summary"], "priority": 20},
    ).json()
    b_a1 = c.post("/v1/ai/bindings", json={"key_id": k1["id"], "model_row_id": m_a["id"], "priority": 10}).json()
    b_b1 = c.post("/v1/ai/bindings", json={"key_id": k1["id"], "model_row_id": m_b["id"], "priority": 20}).json()
    b_a2 = c.post("/v1/ai/bindings", json={"key_id": k2["id"], "model_row_id": m_a["id"], "priority": 30}).json()

    zhipu = c.post(
        "/v1/ai/providers",
        json={"name": "智谱模拟", "kind": "zhipu", "base_url": "https://open.example/api/paas/v4", "priority": 20},
    ).json()
    kz = c.post(
        f"/v1/ai/providers/{zhipu['id']}/keys",
        json={"name": "ZKey", "api_key": "SYNTH-ZHIPU-KEY", "priority": 10},
    ).json()
    mz = c.post(
        f"/v1/ai/providers/{zhipu['id']}/models",
        json={"model_id": "glm-free", "pricing_tier": "free_verified", "capabilities": ["title_translate", "translate", "summary"], "priority": 10},
    ).json()
    bz = c.post("/v1/ai/bindings", json={"key_id": kz["id"], "model_row_id": mz["id"], "priority": 40}).json()
    return {
        "volc": volc, "k1": k1, "k2": k2, "m_a": m_a, "m_b": m_b,
        "b_a1": b_a1, "b_b1": b_b1, "b_a2": b_a2,
        "zhipu": zhipu, "kz": kz, "mz": mz, "bz": bz,
    }


class TestCard29Jobs(unittest.TestCase):
    def test_m7_migration_rollback_and_idempotency(self):
        with TemporaryDirectory() as directory:
            _create_phase1_db(directory)

            def boom(_conn):
                raise RuntimeError("mid-m7 failure")

            with self.assertRaises(RuntimeError):
                migrate(directory, now=lambda: 1798249000, _on_m7_step=boom)

            with database(directory) as db:
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
                self.assertNotIn("ai_task_policies", tables)
                self.assertNotIn("ai_health_state", tables)
                self.assertNotIn("ai_routing_events", tables)
                cols = {r["name"] for r in db.execute("PRAGMA table_info(ai_settings)")}
                self.assertNotIn("background_paused", cols)
                m = db.execute("SELECT 1 FROM schema_migrations WHERE version='m7_v1'").fetchone()
                self.assertIsNone(m)

            migrate(directory, now=lambda: 1798249100)
            migrate(directory, now=lambda: 1798249999)
            with database(directory) as db:
                row = db.execute("SELECT applied_at FROM schema_migrations WHERE version='m7_v1'").fetchone()
                self.assertEqual(row["applied_at"], 1798249100)
                self.assertEqual(db.execute("SELECT count(*) FROM ai_task_policies").fetchone()[0], 6)

    def test_dedupe_priority_single_concurrency_and_nonblocking_reading(self):
        with TemporaryDirectory() as directory:
            _create_phase1_db(directory, now_ts=1798250000)
            key_file = Path(directory) / "master.key"
            order: list[str] = []
            in_flight = {"cur": 0, "max": 0}
            guard = threading.Lock()
            first_started = threading.Event()
            release_first = threading.Event()

            def mock_transport(url, payload, headers):
                raw = payload["messages"][-1]["content"]
                text = json.loads(raw)["title"] if raw.startswith("{") else raw
                with guard:
                    in_flight["cur"] += 1
                    in_flight["max"] = max(in_flight["max"], in_flight["cur"])
                    order.append(text)
                try:
                    if text == "Phase 1 Story 1":
                        first_started.set()
                        release_first.wait(timeout=3.0)
                    return _ok_resp(url, f"译:{text}")
                finally:
                    with guard:
                        in_flight["cur"] -= 1

            app = create_app(directory, now=lambda: 1798250000, ai_transport=mock_transport, secret_key_path=key_file)
            with TestClient(app) as c:
                _login(c)
                _setup_routing_topology(c)

                # Enqueue same input twice -> deduplicated, only 1 job executed
                j1 = c.post("/v1/ai/jobs", json={"post_id": 1, "task_type": "title_translate"}).json()
                j1_dup = c.post("/v1/ai/jobs", json={"post_id": 1, "task_type": "title_translate"}).json()
                self.assertFalse(j1["deduplicated"])
                self.assertTrue(j1_dup["deduplicated"])
                self.assertEqual(j1["job"]["id"], j1_dup["job"]["id"])

                # Enqueue another background job
                c.post("/v1/ai/jobs", json={"post_id": 2, "task_type": "title_translate"})

                # Start worker thread #1 (holds Story 1) and attempt concurrent worker #2 (must not overlap)
                t1 = threading.Thread(target=app.state.ai_worker.step)
                t1.start()
                self.assertTrue(first_started.wait(timeout=2.0))

                # Reading posts MUST NOT wait for the slow model!
                t_read = time.monotonic()
                posts_resp = c.get("/v1/posts?mode=latest")
                self.assertEqual(posts_resp.status_code, 200)
                self.assertLess(time.monotonic() - t_read, 1.0)

                # Concurrent step() returns None because concurrency limit is 1
                self.assertIsNone(app.state.ai_worker.step())

                # Enqueue an interactive job while Story 1 is running -> runs BEFORE Story 2!
                c.post("/v1/ai/jobs", json={"post_id": 3, "task_type": "title_translate", "interactive": True})
                release_first.set()
                t1.join(timeout=3.0)

                app.state.ai_worker.run_until_idle()
                self.assertEqual(in_flight["max"], 1)
                self.assertEqual(order, ["Phase 1 Story 1", "Phase 1 Story 3", "Phase 1 Story 2"])

    def test_restart_recovery_queued_free_running_and_billable_running(self):
        with TemporaryDirectory() as directory:
            _create_phase1_db(directory, now_ts=1798250000)
            key_file = Path(directory) / "master.key"
            calls = []

            def mock_transport(url, payload, headers):
                calls.append(payload["model"])
                return _ok_resp(url, "恢复译文")

            with TestClient(
                create_app(directory, now=lambda: 1798250000, ai_transport=mock_transport, secret_key_path=key_file)
            ) as c:
                _login(c)
                topo = _setup_routing_topology(c, paid_enabled=True)
                m_paid = c.post(
                    f"/v1/ai/providers/{topo['volc']['id']}/models",
                    json={"model_id": "doubao-paid", "pricing_tier": "paid", "input_price_micro_per_1k": 1000, "output_price_micro_per_1k": 2000},
                ).json()
                b_paid = c.post(
                    "/v1/ai/bindings",
                    json={"key_id": topo["k1"]["id"], "model_row_id": m_paid["id"], "priority": 5},
                ).json()

                # Simulate: (a) queued job, (b) running free job with attempts=1, (c) running billable job with reserved ledger
                j_q = c.post("/v1/ai/jobs", json={"post_id": 1, "task_type": "title_translate"}).json()["job"]
                j_free = c.post("/v1/ai/jobs", json={"post_id": 2, "task_type": "title_translate"}).json()["job"]
                j_paid = c.post("/v1/ai/jobs", json={"post_id": 3, "task_type": "title_translate"}).json()["job"]

                with database(directory) as db:
                    db.execute("UPDATE ai_jobs SET status='running', attempts=1 WHERE id=?", (j_free["id"],))
                    cur_l = db.execute(
                        """INSERT INTO ai_ledger(
                            request_id, post_id, task_type, provider_id, key_id, model_row_id,
                            model_id, binding_id, pricing_tier, is_billable, status, day_key, month_key,
                            reserved_micro_yuan, reserved_tokens, created_at, updated_at
                        ) VALUES('paid-midflight', 3, 'title_translate', ?, ?, ?, 'doubao-paid', ?, 'paid', 1, 'reserved', '2026-12-26', '2026-12', 5000, 100, 1798250000, 1798250000)""",
                        (topo["volc"]["id"], topo["k1"]["id"], m_paid["id"], b_paid["id"]),
                    )
                    db.execute(
                        "UPDATE ai_jobs SET status='running', attempts=1, last_ledger_id=? WHERE id=?",
                        (cur_l.lastrowid, j_paid["id"]),
                    )

            # Restart app -> recover_on_startup runs
            app2 = create_app(directory, now=lambda: 1798250100, ai_transport=mock_transport, secret_key_path=key_file)
            with TestClient(app2) as c2:
                _login(c2)
                jf = c2.get(f"/v1/ai/jobs/{j_free['id']}").json()
                jp = c2.get(f"/v1/ai/jobs/{j_paid['id']}").json()
                jq = c2.get(f"/v1/ai/jobs/{j_q['id']}").json()
                self.assertEqual(jq["status"], "queued")
                self.assertEqual(jf["status"], "queued")
                self.assertEqual(jf["attempts"], 1)  # attempt count persisted!
                self.assertEqual(jp["status"], "pending_reconcile")
                self.assertFalse(jp["safe_to_retry"])

                # Run queue -> only j_q and j_free run; j_paid MUST NOT resend!
                app2.state.ai_worker.run_until_idle()
                self.assertEqual(c2.get(f"/v1/ai/jobs/{j_q['id']}").json()["status"], "succeeded")
                self.assertEqual(c2.get(f"/v1/ai/jobs/{j_free['id']}").json()["status"], "succeeded")
                self.assertEqual(c2.get(f"/v1/ai/jobs/{j_free['id']}").json()["attempts"], 2)
                self.assertEqual(c2.get(f"/v1/ai/jobs/{j_paid['id']}").json()["status"], "pending_reconcile")
                self.assertEqual(len(calls), 2)


class TestCard30Routing(unittest.TestCase):
    def test_model_key_shared_provider_cooldown_permission_safety_and_max_attempts(self):
        with TemporaryDirectory() as directory:
            clock = {"ts": 1798250000}
            _create_phase1_db(directory, now_ts=clock["ts"])
            key_file = Path(directory) / "master.key"
            attempts_log: list[tuple[str, str]] = []
            behavior = {"fn": None}

            def mock_transport(url, payload, headers):
                model = payload["model"]
                auth = headers.get("Authorization", "")
                attempts_log.append((model, auth))
                return behavior["fn"](url, model, auth)

            with TestClient(
                create_app(directory, now=lambda: clock["ts"], ai_transport=mock_transport, secret_key_path=key_file)
            ) as c:
                _login(c)
                topo = _setup_routing_topology(c)

                # 1. Single-model quota exhausted on doubao-a -> failover to doubao-b (same Key1)
                def case1(url, model, auth):
                    if model == "doubao-a" and "KEY-1" in auth:
                        return _err_resp(url, 429, "model_quota_exhausted", "model A quota exhausted")
                    return _ok_resp(url, "B 接替成功")

                behavior["fn"] = case1
                attempts_log.clear()
                r1 = c.post("/v1/posts/15/ai/title-translate")
                self.assertEqual(r1.status_code, 200, r1.text)
                self.assertEqual(r1.json()["model_id"], "doubao-b")
                self.assertEqual(len(attempts_log), 2)
                self.assertIn("KEY-1", attempts_log[0][1])
                self.assertIn("KEY-1", attempts_log[1][1])

                # Reset health
                c.post("/v1/ai/health/reset", json={})

                # 2. Key1 invalid (401) -> disables Key1 (both A & B skipped), tries Key2 -> A succeeds
                def case2(url, model, auth):
                    if "KEY-1" in auth:
                        return _err_resp(url, 401, "invalid_api_key", "key revoked")
                    return _ok_resp(url, "Key2 接替成功")

                behavior["fn"] = case2
                attempts_log.clear()
                r2 = c.post("/v1/posts/14/ai/title-translate")
                self.assertEqual(r2.status_code, 200, r2.text)
                self.assertEqual(len(attempts_log), 2)
                self.assertIn("KEY-2", attempts_log[1][1])

                # Replacing Key1 restores its health
                c.patch(f"/v1/ai/keys/{topo['k1']['id']}", json={"api_key": "SYNTH-VOLC-KEY-1-NEW"})
                c.post("/v1/ai/health/reset", json={})

                # 3. Shared quota exhausted -> skips entire volc_pool (Key1+Key2), lands on Zhipu
                def case3(url, model, auth):
                    if "ark.example" in url:
                        return _err_resp(url, 429, "shared_quota_exhausted", "pool exhausted")
                    return _ok_resp(url, "智谱接替成功")

                behavior["fn"] = case3
                attempts_log.clear()
                r3 = c.post("/v1/posts/13/ai/title-translate")
                self.assertEqual(r3.status_code, 200, r3.text)
                self.assertEqual(r3.json()["model_id"], "glm-free")
                # Exactly 2 calls: first volc_pool error cools whole group, skips B1 and A2, straight to glm-free!
                self.assertEqual(len(attempts_log), 2)

                c.post("/v1/ai/health/reset", json={})

                # 4. Provider 5xx -> skips entire Volcengine provider, lands on Zhipu
                def case4(url, model, auth):
                    if "ark.example" in url:
                        return _err_resp(url, 503, "server_error", "upstream down")
                    return _ok_resp(url, "跨平台接替成功")

                behavior["fn"] = case4
                attempts_log.clear()
                r4 = c.post("/v1/posts/12/ai/title-translate")
                self.assertEqual(r4.status_code, 200, r4.text)
                self.assertEqual(r4.json()["model_id"], "glm-free")
                self.assertEqual(len(attempts_log), 2)

                c.post("/v1/ai/health/reset", json={})

                # 5. Rate limit with Retry-After -> cools down until expiry, then single half-open probe recovers
                def case5_rl(url, model, auth):
                    if model == "doubao-a" and "KEY-1" in auth:
                        return _err_resp(url, 429, "rate_limit", "slow down", headers={"Retry-After": "45"})
                    return _ok_resp(url, "冷却切换")

                behavior["fn"] = case5_rl
                r5 = c.post("/v1/posts/11/ai/title-translate")
                self.assertEqual(r5.status_code, 200)
                health = c.get("/v1/ai/health").json()
                b_a1_h = next(h for h in health if h["scope_type"] == "binding" and h["scope_id"] == str(topo["b_a1"]["id"]))
                self.assertEqual(b_a1_h["state"], "cooldown")
                self.assertEqual(b_a1_h["cooldown_remaining_sec"], 45)

                # Advance past Retry-After -> half-open probe succeeds on a fresh post and recovers to healthy
                clock["ts"] += 46
                behavior["fn"] = lambda url, model, auth: _ok_resp(url, "小流量恢复成功")
                r5_rec = c.post("/v1/posts/11/ai/title-translate", json={"force": True})
                self.assertEqual(r5_rec.status_code, 200)
                self.assertEqual(r5_rec.json()["model_id"], "doubao-a")
                health_after = c.get("/v1/ai/health").json()
                b_a1_after = next(h for h in health_after if h["scope_type"] == "binding" and h["scope_id"] == str(topo["b_a1"]["id"]))
                self.assertEqual(b_a1_after["state"], "healthy")

                # 6. Permission denied (403) disables ONLY affected binding
                def case6(url, model, auth):
                    if model == "doubao-a" and "KEY-1" in auth:
                        return _err_resp(url, 403, "permission_denied", "no access to model A")
                    return _ok_resp(url, "B 仍可用")

                behavior["fn"] = case6
                r6 = c.post("/v1/posts/10/ai/title-translate")
                self.assertEqual(r6.status_code, 200)
                self.assertEqual(r6.json()["model_id"], "doubao-b")

                c.post("/v1/ai/health/reset", json={})

                # 7. Content safety rejection stops immediately (no failover, 1 call total)
                behavior["fn"] = lambda url, model, auth: _err_resp(url, 400, "1301", "SensitiveContentDetected")
                attempts_log.clear()
                r7 = c.post("/v1/posts/9/ai/title-translate")
                self.assertEqual(r7.status_code, 422)
                self.assertEqual(len(attempts_log), 1)

                # 8. Max attempts capped at 3 (including initial call) even with 4 bindings
                behavior["fn"] = lambda url, model, auth: _err_resp(url, 429, "model_quota_exhausted", "always exhausted")
                attempts_log.clear()
                r8 = c.post("/v1/posts/8/ai/title-translate")
                self.assertEqual(r8.status_code, 429)
                self.assertEqual(len(attempts_log), 3)

    def test_paid_uncertain_failure_never_fails_over_or_retries(self):
        with TemporaryDirectory() as directory:
            _create_phase1_db(directory, now_ts=1798250000)
            key_file = Path(directory) / "master.key"
            calls = []

            def mock_transport(url, payload, headers):
                calls.append(payload["model"])
                raise TimeoutError("billing uncertain timeout")

            with TestClient(
                create_app(directory, now=lambda: 1798250000, ai_transport=mock_transport, secret_key_path=key_file)
            ) as c:
                _login(c)
                c.put("/v1/ai/settings", json={"enabled": True, "paid_enabled": True})
                p = c.post("/v1/ai/providers", json={"name": "Paid", "kind": "openai_compat", "base_url": "https://paid.example/v1"}).json()
                k = c.post(f"/v1/ai/providers/{p['id']}/keys", json={"name": "K", "api_key": "SYNTH-PAID"}).json()
                m1 = c.post(f"/v1/ai/providers/{p['id']}/models", json={"model_id": "paid-1", "pricing_tier": "paid", "input_price_micro_per_1k": 1000, "output_price_micro_per_1k": 2000}).json()
                m2 = c.post(f"/v1/ai/providers/{p['id']}/models", json={"model_id": "paid-2", "pricing_tier": "paid", "input_price_micro_per_1k": 1000, "output_price_micro_per_1k": 2000}).json()
                c.post("/v1/ai/bindings", json={"key_id": k["id"], "model_row_id": m1["id"], "priority": 1})
                c.post("/v1/ai/bindings", json={"key_id": k["id"], "model_row_id": m2["id"], "priority": 2})

                r = c.post("/v1/posts/15/ai/title-translate")
                self.assertEqual(r.status_code, 504)
                self.assertEqual(calls, ["paid-1"])  # Stopped immediately, did NOT call paid-2!
                pending = c.get("/v1/ai/ledger?status=pending_reconcile").json()["items"]
                self.assertEqual(len(pending), 1)


class TestCard31Providers(unittest.TestCase):
    def test_four_platforms_probe_usage_reasoning_and_error_mapping(self):
        with TemporaryDirectory() as directory:
            _create_phase1_db(directory, now_ts=1798250000)
            key_file = Path(directory) / "master.key"
            mode = {"fn": None}

            def mock_transport(url, payload, headers):
                return mode["fn"](url, payload, headers)

            with TestClient(
                create_app(directory, now=lambda: 1798250000, ai_transport=mock_transport, secret_key_path=key_file)
            ) as c:
                _login(c)
                c.put("/v1/ai/settings", json={"enabled": True, "paid_enabled": False})

                specs = c.get("/v1/ai/provider-specs").json()
                self.assertEqual({s["kind"] for s in specs}, {"volcengine", "zhipu", "sensetime", "openai_compat"})
                self.assertTrue(all(s["supports_balance_query"] is False for s in specs))

                configs = [
                    ("火山引擎", "volcengine", "https://ark.cn-beijing.volces.com/api/v3", ["doubao-lite", "ep-2026-demo"]),
                    ("智谱 GLM", "zhipu", "https://open.bigmodel.cn/api/paas/v4", ["glm-4-flash"]),
                    ("商汤日日新", "sensetime", "https://token.sensenova.cn/v1", ["sensenova-flash"]),
                    ("自定义兼容", "openai_compat", "https://compat.example/v1", ["gpt-compat"]),
                ]
                mode["fn"] = lambda url, payload, headers: _ok_resp(url, "OK", in_tok=12, out_tok=8, reason_tok=5)
                for name, kind, base_url, model_ids in configs:
                    p = c.post("/v1/ai/providers", json={"name": name, "kind": kind, "base_url": base_url}).json()
                    self.assertEqual(p["balance_status"], "unknown")
                    k = c.post(f"/v1/ai/providers/{p['id']}/keys", json={"name": "K1", "api_key": f"SYNTH-{kind}"}).json()
                    for mid in model_ids:
                        m = c.post(
                            f"/v1/ai/providers/{p['id']}/models",
                            json={"model_id": mid, "is_endpoint": mid.startswith("ep-"), "pricing_tier": "free_verified"},
                        ).json()
                        b = c.post("/v1/ai/bindings", json={"key_id": k["id"], "model_row_id": m["id"], "priority": 1}).json()
                        pr = c.post(f"/v1/ai/bindings/{b['id']}/probe")
                        self.assertEqual(pr.status_code, 200, pr.text)
                        body = pr.json()
                        self.assertEqual(body["provider_kind"], kind)
                        self.assertEqual(body["balance_status"], "unknown")
                        self.assertEqual(body["usage"]["reasoning_tokens"], 5)

                # Platform-specific error mapping unit checks
                e_zhipu_rl = ai_providers._map_http_error("zhipu", 429, {}, json.dumps({"error": {"code": "1302", "message": "速率限制"}}).encode())
                self.assertEqual(e_zhipu_rl.category, "rate_limit")
                e_zhipu_bal = ai_providers._map_http_error("zhipu", 429, {}, json.dumps({"error": {"code": "1113", "message": "余额不足"}}).encode(), quota_group="zp_pool")
                self.assertEqual(e_zhipu_bal.category, "shared_quota_exhausted")
                e_zhipu_sec = ai_providers._map_http_error("zhipu", 400, {}, json.dumps({"error": {"code": "1301", "message": "敏感内容"}}).encode())
                self.assertEqual(e_zhipu_sec.category, "content_filtered")
                e_sense_auth = ai_providers._map_http_error("sensetime", 401, {}, json.dumps({"error": {"code": 16, "message": "Authorization Not Found"}}).encode())
                self.assertEqual(e_sense_auth.category, "key_invalid")
                e_volc_sec = ai_providers._map_http_error("volcengine", 400, {}, json.dumps({"error": {"code": "SensitiveContentDetected", "message": "blocked"}}).encode())
                self.assertEqual(e_volc_sec.category, "content_filtered")


class TestCard32Controls(unittest.TestCase):
    def test_policies_priority_master_switch_and_free_exhausted_consent(self):
        with TemporaryDirectory() as directory:
            _create_phase1_db(directory, now_ts=1798250000)
            key_file = Path(directory) / "master.key"
            calls = []

            def mock_transport(url, payload, headers):
                calls.append(payload["model"])
                return _ok_resp(url, f"ok:{payload['model']}")

            app = create_app(directory, now=lambda: 1798250000, ai_transport=mock_transport, secret_key_path=key_file)
            with TestClient(app) as c:
                _login(c)
                topo = _setup_routing_topology(c)

                # Change priority -> next call honors new priority
                c.patch(f"/v1/ai/bindings/{topo['b_b1']['id']}", json={"priority": 1})
                r = c.post("/v1/posts/15/ai/title-translate")
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.json()["model_id"], "doubao-b")

                # Disable translate feature via policy -> zero outbound
                c.put("/v1/ai/policies/translate", json={"mode": "disabled"})
                calls.clear()
                self.assertEqual(c.post("/v1/posts/14/ai/title-translate").status_code, 409)
                self.assertEqual(calls, [])

                # Pinned policy selects Zhipu explicitly
                c.put("/v1/ai/policies/translate", json={"mode": "pinned", "primary_binding_id": topo["bz"]["id"], "fallback_binding_ids": []})
                r_pin = c.post("/v1/posts/14/ai/title-translate")
                self.assertEqual(r_pin.status_code, 200)
                self.assertEqual(r_pin.json()["model_id"], "glm-free")

                # Turn OFF master switch -> queued jobs, retries, probes all send ZERO outbound, cache still readable
                c.post("/v1/ai/jobs", json={"post_id": 13, "task_type": "title_translate"})
                c.put("/v1/ai/settings", json={"enabled": False})
                calls.clear()
                self.assertIsNone(app.state.ai_worker.step())
                self.assertEqual(c.post(f"/v1/ai/bindings/{topo['bz']['id']}/probe").status_code, 409)
                self.assertEqual(calls, [])
                # Cached result on post 15 still readable
                self.assertIsNotNone(c.get("/v1/posts/15").json()["ai_title"])

                # Free exhausted + paid option available -> overview flags free_exhausted=True, requires explicit consent
                c.put("/v1/ai/settings", json={"enabled": True, "paid_enabled": False})
                c.put("/v1/ai/policies/translate", json={"mode": "auto"})
                for bid in (topo["b_a1"]["id"], topo["b_b1"]["id"], topo["b_a2"]["id"], topo["bz"]["id"]):
                    c.patch(f"/v1/ai/bindings/{bid}", json={"enabled": False})
                m_paid = c.post(
                    f"/v1/ai/providers/{topo['volc']['id']}/models",
                    json={"model_id": "doubao-paid-only", "pricing_tier": "paid", "input_price_micro_per_1k": 1000, "output_price_micro_per_1k": 2000},
                ).json()
                c.post("/v1/ai/bindings", json={"key_id": topo["k1"]["id"], "model_row_id": m_paid["id"], "priority": 1})

                ov = c.get("/v1/ai/overview").json()
                self.assertTrue(ov["free_exhausted"])
                self.assertEqual(c.post("/v1/posts/12/ai/title-translate").status_code, 402)

                # Explicit consent enables paid within budget
                c.put("/v1/ai/settings", json={"paid_enabled": True, "monthly_budget_micro_yuan": 100_000})
                r_paid = c.post("/v1/posts/12/ai/title-translate")
                self.assertEqual(r_paid.status_code, 200)
                self.assertEqual(r_paid.json()["model_id"], "doubao-paid-only")


class TestCard33TaskCenter(unittest.TestCase):
    def test_status_stats_pause_background_cancel_and_safe_retry(self):
        with TemporaryDirectory() as directory:
            _create_phase1_db(directory, now_ts=1798250000)
            key_file = Path(directory) / "master.key"
            calls = []

            def mock_transport(url, payload, headers):
                calls.append(payload["messages"][-1]["content"])
                return _ok_resp(url, "已完成")

            app = create_app(directory, now=lambda: 1798250000, ai_transport=mock_transport, secret_key_path=key_file)
            with TestClient(app) as c:
                _login(c)
                _setup_routing_topology(c)

                j_bg = c.post("/v1/ai/jobs", json={"post_id": 1, "task_type": "title_translate"}).json()["job"]
                j_cancel = c.post("/v1/ai/jobs", json={"post_id": 2, "task_type": "title_translate"}).json()["job"]
                j_int = c.post("/v1/ai/jobs", json={"post_id": 3, "task_type": "title_translate", "interactive": True}).json()["job"]
                j_safe = c.post("/v1/ai/jobs", json={"post_id": 4, "task_type": "title_translate"}).json()["job"]
                j_unsafe = c.post("/v1/ai/jobs", json={"post_id": 5, "task_type": "title_translate"}).json()["job"]
                j_pend = c.post("/v1/ai/jobs", json={"post_id": 6, "task_type": "title_translate"}).json()["job"]

                with database(directory) as db:
                    db.execute("UPDATE ai_jobs SET status='failed', safe_to_retry=1, error_code='rate_limit' WHERE id=?", (j_safe["id"],))
                    db.execute("UPDATE ai_jobs SET status='failed', safe_to_retry=0, error_code='content_filtered' WHERE id=?", (j_unsafe["id"],))
                    db.execute("UPDATE ai_jobs SET status='pending_reconcile', safe_to_retry=0, error_code='timeout' WHERE id=?", (j_pend["id"],))

                # Pause background -> interactive STILL executes, background stays queued
                c.post("/v1/ai/jobs/pause")
                app.state.ai_worker.run_until_idle()
                self.assertEqual(c.get(f"/v1/ai/jobs/{j_int['id']}").json()["status"], "succeeded")
                self.assertEqual(c.get(f"/v1/ai/jobs/{j_bg['id']}").json()["status"], "queued")

                # Cancel waiting job
                c.post(f"/v1/ai/jobs/{j_cancel['id']}/cancel")
                self.assertEqual(c.get(f"/v1/ai/jobs/{j_cancel['id']}").json()["status"], "cancelled")

                # Direct retry on pending_reconcile is FORBIDDEN (409)
                self.assertEqual(c.post(f"/v1/ai/jobs/{j_pend['id']}/retry").status_code, 409)

                # Batch retry-safe ONLY retries j_safe (skips pending_reconcile & content_filtered)
                rs = c.post("/v1/ai/jobs/retry-safe").json()
                self.assertEqual(rs["retried"], 1)
                self.assertEqual(rs["skipped_pending_reconcile"], 1)
                self.assertEqual(rs["skipped_unsafe"], 1)

                # Resume background -> j_bg and j_safe succeed
                c.post("/v1/ai/jobs/resume")
                app.state.ai_worker.run_until_idle()
                summary = c.get("/v1/ai/jobs").json()["summary"]
                self.assertEqual(summary["succeeded"], 3)
                self.assertEqual(summary["cancelled"], 1)
                self.assertEqual(summary["failed"], 1)
                self.assertEqual(summary["pending_reconcile"], 1)
                self.assertEqual(summary["queued"], 0)


if __name__ == "__main__":
    unittest.main()
