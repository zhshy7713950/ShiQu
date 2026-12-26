"""End-to-end M6 verification drill covering V24–V28 on isolated directories (no real secrets or paid APIs)."""

from __future__ import annotations

import json
import tarfile
import threading
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import HTTPException
from fastapi.testclient import TestClient

from server import ai as ai_mod
from server import maintenance
from server.app import create_app
from server.net import FetchResponse
from server.storage import database, migrate
from server.test_m6 import PASSWORD, _create_phase1_db, _login


def run_drill() -> int:
    # 2026-12-31 23:30:00 Beijing Time (UTC+8)
    clock = {"ts": 1798731000}
    synth_secret_1 = "SYNTH-DRILL-KEY-11AA22BB"
    synth_secret_2 = "SYNTH-DRILL-KEY-33CC44DD"

    with (
        TemporaryDirectory() as live_dir,
        TemporaryDirectory() as key_dir,
        TemporaryDirectory() as backup_dir,
        TemporaryDirectory() as restore_dir,
        TemporaryDirectory() as restore2_dir,
    ):
        # --- V24: Phase-1 backup, atomic rollback on failure, idempotent double start ---
        counts = _create_phase1_db(live_dir, now_ts=clock["ts"])
        pre_backup = Path(backup_dir) / "pre-m6.tar.gz"
        pre_manifest = maintenance.backup_library(live_dir, pre_backup)
        print("V24_PRE_BACKUP:", json.dumps(pre_manifest["counts"], ensure_ascii=False))

        rolled_back = False
        try:
            migrate(live_dir, now=lambda: clock["ts"], _on_m6_step=lambda _c: (_ for _ in ()).throw(RuntimeError("boom")))
        except RuntimeError:
            with database(live_dir) as db:
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                rolled_back = not any(t.startswith("ai_") for t in tables)
        assert rolled_back, "Migration rollback failed"

        outbound_calls = []
        tx_mode = {"behavior": "ok"}

        def mock_transport(url, payload, headers):
            outbound_calls.append({"url": url, "payload": payload, "headers": headers})
            if tx_mode["behavior"] == "timeout":
                raise TimeoutError("simulated timeout")
            msg = payload.get("messages", [{}])[-1].get("content", "")
            content = "OK" if msg == "Reply with OK." else "现代 SQLite 如何处理原子结构变更"
            body = json.dumps(
                {
                    "choices": [{"message": {"content": content}}],
                    "usage": {"prompt_tokens": 30, "completion_tokens": 12},
                },
                ensure_ascii=False,
            ).encode("utf-8")
            return FetchResponse(200, url, {"content-type": "application/json"}, body)

        key_file = Path(key_dir) / "master.key"
        with TestClient(create_app(live_dir, now=lambda: clock["ts"], ai_transport=mock_transport, secret_key_path=key_file)) as c1:
            _login(c1, device="LegacyClient")
            assert c1.get("/v1/stats").json()["saved"] == counts["saved_count"]
        with TestClient(create_app(live_dir, now=lambda: clock["ts"] + 60, ai_transport=mock_transport, secret_key_path=key_file)) as c:
            _login(c, device="AdminPhone")
            with database(live_dir) as db:
                mig_rows = {
                    r["version"]: r["applied_at"]
                    for r in db.execute("SELECT version, applied_at FROM schema_migrations").fetchall()
                }
                assert set(mig_rows.keys()) == {"m6_v1", "m7_v1", "m8_v1", "m9_v1", "m10_v1", "m11_v1"}
                assert mig_rows["m6_v1"] == clock["ts"] and mig_rows["m7_v1"] == clock["ts"]
                settings = db.execute("SELECT * FROM ai_settings WHERE id=1").fetchone()
                assert settings["enabled"] == 0 and settings["paid_enabled"] == 0
                assert db.execute("SELECT count(*) FROM ai_jobs").fetchone()[0] == 0
            assert len(c.get("/v1/posts?mode=latest").json()["items"]) == 10
            assert c.get("/v1/search?q=SQLite").json()["items"][0]["id"] == 15
            print("V24_PASS: rollback=ok double_start_once=ok default_ai_off=ok legacy_client=ok")

            # --- V25: Four providers, 2 keys, 2 model IDs + ep endpoint, bindings, validation ---
            volc = c.post("/v1/ai/providers", json={"name": "火山引擎", "kind": "volcengine", "base_url": "https://ark.example/api/v3"}).json()
            c.post("/v1/ai/providers", json={"name": "智谱 GLM", "kind": "zhipu", "base_url": "https://open.example/v4"}).raise_for_status()
            c.post("/v1/ai/providers", json={"name": "商汤日日新", "kind": "sensetime", "base_url": "https://sense.example/v1"}).raise_for_status()
            c.post("/v1/ai/providers", json={"name": "OpenAI 兼容", "kind": "openai_compat", "base_url": "https://compat.example/v1"}).raise_for_status()
            assert c.post("/v1/ai/providers", json={"name": " ", "kind": "zhipu", "base_url": "https://a.example/v1"}).status_code == 400
            assert c.post("/v1/ai/providers", json={"name": "智谱 glm", "kind": "zhipu", "base_url": "https://a.example/v1"}).status_code == 409

            k1 = c.post(f"/v1/ai/providers/{volc['id']}/keys", json={"name": "Key 1", "api_key": synth_secret_1}).json()
            k2 = c.post(f"/v1/ai/providers/{volc['id']}/keys", json={"name": "Key 2", "api_key": synth_secret_2}).json()
            m1 = c.post(f"/v1/ai/providers/{volc['id']}/models", json={"model_id": "doubao-lite", "pricing_tier": "free_verified"}).json()
            m2 = c.post(f"/v1/ai/providers/{volc['id']}/models", json={"model_id": "doubao-pro", "pricing_tier": "paid", "input_price_micro_per_1k": 30_000, "output_price_micro_per_1k": 30_000}).json()
            ep = c.post(f"/v1/ai/providers/{volc['id']}/models", json={"model_id": "ep-demo-01", "is_endpoint": True, "pricing_tier": "unknown"}).json()
            b1 = c.post("/v1/ai/bindings", json={"key_id": k1["id"], "model_row_id": m1["id"], "priority": 10}).json()
            c.post("/v1/ai/bindings", json={"key_id": k1["id"], "model_row_id": m2["id"], "priority": 20}).raise_for_status()
            c.post("/v1/ai/bindings", json={"key_id": k1["id"], "model_row_id": ep["id"], "priority": 30}).raise_for_status()
            b4 = c.post("/v1/ai/bindings", json={"key_id": k2["id"], "model_row_id": m2["id"], "priority": 5}).json()
            c.patch(f"/v1/ai/bindings/{b1['id']}", json={"enabled": False}).raise_for_status()
            c.delete(f"/v1/ai/keys/{k1['id']}").raise_for_status()
            volc_now = next(p for p in c.get("/v1/ai/providers").json() if p["id"] == volc["id"])
            assert [k["id"] for k in volc_now["keys"]] == [k2["id"]]
            assert len(volc_now["models"]) == 3 and [b["id"] for b in volc_now["bindings"]] == [b4["id"]]
            # Re-add Key 1 bound to free model for V28
            k1_new = c.post(f"/v1/ai/providers/{volc['id']}/keys", json={"name": "Key 1", "api_key": synth_secret_1}).json()
            b_free = c.post("/v1/ai/bindings", json={"key_id": k1_new["id"], "model_row_id": m1["id"], "priority": 1}).json()
            print("V25_PASS: providers=4 keys=2 models_and_ep=3 binding_isolation=ok validation=ok")

            # --- V28: Controlled title translation & privacy ---
            assert c.post("/v1/posts/15/ai/title-translate").status_code == 409
            assert len(outbound_calls) == 0
            c.put("/v1/ai/settings", json={"enabled": True, "paid_enabled": False, "monthly_budget_micro_yuan": 50_000, "alert_threshold_pct": 80})
            c.patch("/v1/sources/1", json={"allow_ai": False})
            assert c.post("/v1/posts/15/ai/title-translate").status_code == 403
            assert len(outbound_calls) == 0
            c.patch("/v1/sources/1", json={"allow_ai": True})
            assert c.post(f"/v1/ai/bindings/{b4['id']}/probe").status_code == 403
            tr = c.post("/v1/posts/15/ai/title-translate")
            assert tr.status_code == 200, tr.text
            sent_blob = json.dumps(outbound_calls[0]["payload"], ensure_ascii=False)
            assert "private-marker-body" not in sent_blob and "tester" not in sent_blob
            assert c.post(f"/v1/ai/bindings/{b_free['id']}/probe").status_code == 200
            tx_mode["behavior"] = "timeout"
            assert c.post("/v1/posts/14/ai/title-translate").status_code == 504
            assert c.get("/v1/posts/14").json()["title"] == "Phase 1 Story 14"
            print("V28_PASS: preflight_zero_outbound=ok minimal_payload=ok free_probe=ok timeout_fallback=ok")

            # --- V27: Concurrent budget contention, 80% alert once, duplicate settle, rollover, reconcile ---
            c.put("/v1/ai/settings", json={"paid_enabled": True})
            with database(live_dir) as db:
                row_paid = ai_mod._load_binding_full(db, b4["id"])
            barrier = threading.Barrier(2)
            outcomes = []
            lk = threading.Lock()

            def contend():
                barrier.wait()
                try:
                    r = ai_mod.reserve_budget(live_dir, binding_row=row_paid, post_id=15, task_type="title_translate", est_input_tokens=500, est_output_tokens=500, now=lambda: clock["ts"])
                    with lk:
                        outcomes.append(("ok", r["id"]))
                except HTTPException as exc:
                    with lk:
                        outcomes.append(("err", exc.status_code))

            t1, t2 = threading.Thread(target=contend), threading.Thread(target=contend)
            t1.start(); t2.start(); t1.join(); t2.join()
            assert sorted(x[0] for x in outcomes) == ["err", "ok"]
            win_id = next(x[1] for x in outcomes if x[0] == "ok")
            s1 = ai_mod.settle_ledger(live_dir, win_id, input_tokens=400, output_tokens=300, now=lambda: clock["ts"])
            s2 = ai_mod.settle_ledger(live_dir, win_id, input_tokens=900, output_tokens=900, now=lambda: clock["ts"])
            assert s1["actual_micro_yuan"] == s2["actual_micro_yuan"] == 21_000
            r2 = ai_mod.reserve_budget(live_dir, binding_row=row_paid, post_id=15, task_type="title_translate", est_input_tokens=400, est_output_tokens=300, now=lambda: clock["ts"])
            ai_mod.mark_pending_reconcile(live_dir, r2["id"], "timeout", "demo timeout", now=lambda: clock["ts"])
            assert len(c.get("/v1/ai/overview").json()["alerts"]) == 1
            clock["ts"] = 1798733400  # 2027-01-01 00:10 +08:00
            assert c.get("/v1/ai/overview").json()["month"]["committed_micro_yuan"] == 0
            rec = c.post(f"/v1/ai/ledger/{r2['id']}/reconcile", json={"actual_yuan": "0.012", "note": "核账完成"})
            assert rec.status_code == 200 and rec.json()["actual_micro_yuan"] == 12_000
            print("V27_PASS: race_1_win=ok idempotent_settle=ok alert_once=ok rollover=ok reconcile=ok")

            # --- V26: Desensitization, backup excludes master key, missing key isolation & 2 recoveries, revoked device ---
            m6_backup = Path(backup_dir) / "m6-state.tar.gz"
            maintenance.backup_library(live_dir, m6_backup)
            raw_db = (Path(live_dir) / "reader.sqlite").read_bytes()
            raw_tar = m6_backup.read_bytes()
            for marker in (synth_secret_1.encode(), synth_secret_2.encode()):
                assert marker not in raw_db and marker not in raw_tar
            with tarfile.open(m6_backup, "r:gz") as tar:
                assert set(tar.getnames()) == {"manifest.json", "reader.sqlite"}

            dev2 = _login(c, device="RevokedDevice")
            dev2_id = next(s["id"] for s in c.get("/v1/sessions").json() if s["device"] == "RevokedDevice")
            c.headers["Authorization"] = f"Bearer {dev2}"
            c.delete(f"/v1/sessions/{dev2_id}").raise_for_status()
            assert c.get("/v1/ai/overview").status_code == 401

        maintenance.restore_library(m6_backup, restore_dir)
        with TestClient(create_app(restore_dir, now=lambda: clock["ts"], secret_key_path=Path(restore_dir) / "missing.key")) as r1:
            _login(r1, device="MissingKeyRead")
            ov = r1.get("/v1/ai/overview").json()
            assert not ov["secret_material"]["available"] and ov["secret_material"]["unreadable_keys"] >= 1
            assert r1.get("/v1/posts/15").json()["ai_title"]["translated_title"] == "现代 SQLite 如何处理原子结构变更"
        with TestClient(create_app(restore_dir, now=lambda: clock["ts"], secret_key_path=key_file)) as r1_rec:
            _login(r1_rec, device="KeyRestored")
            assert r1_rec.get("/v1/ai/overview").json()["secret_material"]["unreadable_keys"] == 0

        maintenance.restore_library(m6_backup, restore2_dir)
        with TestClient(create_app(restore2_dir, now=lambda: clock["ts"], secret_key_path=Path(restore2_dir) / "fresh.key")) as r2:
            _login(r2, device="ReenterKey")
            r2.patch(f"/v1/ai/keys/{k2['id']}", json={"api_key": "SYNTH-REENTER-01"}).raise_for_status()
            r2.patch(f"/v1/ai/keys/{k1_new['id']}", json={"api_key": "SYNTH-REENTER-02"}).raise_for_status()
            assert r2.get("/v1/ai/overview").json()["secret_material"]["unreadable_keys"] == 0
        print("V26_PASS: zero_plaintext=ok key_separate=ok missing_key_readable=ok both_recoveries=ok revoked_401=ok")
        print("M6 DRILL PASS (V24–V28)")
    return 0


if __name__ == "__main__":
    raise SystemExit(run_drill())
