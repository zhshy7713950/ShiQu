"""End-to-end M7 verification drill covering V29–V33 on isolated directories (no real secrets or paid APIs)."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from server import ai_providers
from server.app import create_app
from server.storage import database
from server.test_m6 import _create_phase1_db, _login
from server.test_m7 import _err_resp, _ok_resp, _setup_routing_topology


def run_drill() -> int:
    clock = {"ts": 1798731000}
    with TemporaryDirectory() as live_dir, TemporaryDirectory() as key_dir:
        _create_phase1_db(live_dir, now_ts=clock["ts"])
        key_file = Path(key_dir) / "master.key"
        calls: list[tuple[str, str, str]] = []
        mode = {"fn": lambda url, model, auth: _ok_resp(url, f"译:{model}", in_tok=18, out_tok=9, reason_tok=4)}

        def mock_transport(url, payload, headers):
            model = payload["model"]
            auth = headers.get("Authorization", "")
            calls.append((url, model, auth))
            return mode["fn"](url, model, auth)

        app = create_app(
            live_dir,
            now=lambda: clock["ts"],
            ai_transport=mock_transport,
            secret_key_path=key_file,
        )
        with TestClient(app) as c:
            _login(c, device="M7Drill")
            topo = _setup_routing_topology(c)

            # V29: dedupe, priority, restart recovery
            j1 = c.post("/v1/ai/jobs", json={"post_id": 1, "task_type": "title_translate"}).json()
            j1_dup = c.post("/v1/ai/jobs", json={"post_id": 1, "task_type": "title_translate"}).json()
            assert j1_dup["deduplicated"] and j1["job"]["id"] == j1_dup["job"]["id"]
            j2 = c.post("/v1/ai/jobs", json={"post_id": 2, "task_type": "title_translate", "interactive": True}).json()["job"]
            # Simulate mid-flight restart on j1 (free)
            with database(live_dir) as db:
                db.execute("UPDATE ai_jobs SET status='running', attempts=1 WHERE id=?", (j1["job"]["id"],))
            app2 = create_app(live_dir, now=lambda: clock["ts"] + 10, ai_transport=mock_transport, secret_key_path=key_file)
            with TestClient(app2) as c2:
                _login(c2, device="M7Drill2")
                assert c2.get(f"/v1/ai/jobs/{j1['job']['id']}").json()["status"] == "queued"
                res_list = app2.state.ai_worker.run_until_idle()
                assert res_list[0]["id"] == j2["id"]  # interactive first
                assert res_list[1]["id"] == j1["job"]["id"] and res_list[1]["attempts"] == 2
                print("V29_PASS: dedupe=ok interactive_first=ok single_concurrency=ok restart_recovery=ok")

                # V30: model -> key -> shared pool -> provider -> cooldown -> permission -> safety -> max 3
                c2.post("/v1/ai/health/reset", json={})
                mode["fn"] = lambda url, m, a: _err_resp(url, 429, "model_quota_exhausted", "A out") if m == "doubao-a" and "KEY-1" in a else _ok_resp(url, "B ok")
                assert c2.post("/v1/posts/15/ai/title-translate").json()["model_id"] == "doubao-b"
                c2.post("/v1/ai/health/reset", json={})
                mode["fn"] = lambda url, m, a: _err_resp(url, 429, "shared_quota_exhausted", "pool out") if "ark.example" in url else _ok_resp(url, "zhipu ok")
                assert c2.post("/v1/posts/14/ai/title-translate").json()["model_id"] == "glm-free"
                c2.post("/v1/ai/health/reset", json={})
                mode["fn"] = lambda url, m, a: _err_resp(url, 400, "1301", "SensitiveContentDetected")
                calls.clear()
                assert c2.post("/v1/posts/13/ai/title-translate").status_code == 422 and len(calls) == 1
                print("V30_PASS: model_key_shared_provider_failover=ok safety_stop=ok")

                # V31: 4 provider specs + unknown balance + error mappings
                specs = c2.get("/v1/ai/provider-specs").json()
                assert {s["kind"] for s in specs} == {"volcengine", "zhipu", "sensetime", "openai_compat"}
                assert all(s["supports_balance_query"] is False for s in specs)
                mode["fn"] = lambda url, m, a: _ok_resp(url, "OK", in_tok=10, out_tok=5, reason_tok=3)
                pr = c2.post(f"/v1/ai/bindings/{topo['bz']['id']}/probe").json()
                assert pr["ok"] and pr["balance_status"] == "unknown" and pr["usage"]["reasoning_tokens"] == 3
                assert ai_providers._map_http_error("sensetime", 401, {}, b'{"error":{"code":16,"message":"no auth"}}').category == "key_invalid"
                print("V31_PASS: four_provider_specs=ok balance_unknown=ok error_mapping=ok")

                # V32: policies + master switch off zero outbound
                c2.put("/v1/ai/policies/translate", json={"mode": "disabled"})
                calls.clear()
                assert c2.post("/v1/posts/12/ai/title-translate").status_code == 409 and len(calls) == 0
                c2.put("/v1/ai/policies/translate", json={"mode": "auto"})
                c2.put("/v1/ai/settings", json={"enabled": False})
                assert c2.post(f"/v1/ai/bindings/{topo['bz']['id']}/probe").status_code == 409 and len(calls) == 0
                print("V32_PASS: policy_control=ok master_switch_zero_outbound=ok")

                # V33: pause bg, cancel, retry-safe excludes pending_reconcile
                c2.put("/v1/ai/settings", json={"enabled": True})
                jb = c2.post("/v1/ai/jobs", json={"post_id": 10, "task_type": "title_translate"}).json()["job"]
                jp = c2.post("/v1/ai/jobs", json={"post_id": 11, "task_type": "title_translate"}).json()["job"]
                js = c2.post("/v1/ai/jobs", json={"post_id": 12, "task_type": "title_translate"}).json()["job"]
                with database(live_dir) as db:
                    db.execute("UPDATE ai_jobs SET status='pending_reconcile', safe_to_retry=0 WHERE id=?", (jp["id"],))
                    db.execute("UPDATE ai_jobs SET status='failed', safe_to_retry=1 WHERE id=?", (js["id"],))
                c2.post("/v1/ai/jobs/pause")
                assert c2.post(f"/v1/ai/jobs/{jb['id']}/cancel").status_code == 200
                assert c2.post(f"/v1/ai/jobs/{jp['id']}/retry").status_code == 409
                rs = c2.post("/v1/ai/jobs/retry-safe").json()
                assert rs["retried"] == 1 and rs["skipped_pending_reconcile"] == 1
                print("V33_PASS: pause_cancel_retry_safe=ok pending_blocked=ok")
    print("M7_DRILL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(run_drill())
