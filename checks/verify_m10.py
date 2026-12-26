"""End-to-end M10 verification drill covering V44, V45, V47, V48 on isolated directories (no real secrets or paid APIs)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from server import ai, maintenance
from server.app import create_app
from server.net import FetchError, FetchResponse
from server.storage import database
from server.test_m6 import _create_phase1_db, _login
from server.test_m8 import _ok_resp, _setup_two_models
from server.test_m10 import _bj_ts, _seed_post

TZ_CN = timezone(timedelta(hours=8))


def run_drill() -> int:
    # V44: Explainable selection (24h priority, 48h relaxation, source/topic/event caps, hidden, no-repeat, empty)
    clock = {"ts": _bj_ts(2026, 12, 26, 7, 0)}
    with TemporaryDirectory() as live_dir, TemporaryDirectory() as key_dir:
        _create_phase1_db(live_dir, now_ts=clock["ts"])
        key_file = Path(key_dir) / "master.key"
        ai_calls: list[dict] = []

        def mock_ai_v44(url, payload, headers):
            ai_calls.append(payload)
            data = json.loads(payload["messages"][-1]["content"])
            reasons = {
                str(it["post_id"]): f"入选理由：{it['title'][:14]}具备高信息密度。"
                for it in data["items"]
            }
            return _ok_resp(url, json.dumps({"reasons": reasons}, ensure_ascii=False))

        app = create_app(live_dir, now=lambda: clock["ts"], ai_transport=mock_ai_v44, secret_key_path=key_file)
        with TestClient(app) as c:
            _login(c, device="M10Drill44")
            _setup_two_models(c)
            with database(live_dir) as db:
                db.execute("DELETE FROM entries")
                db.execute("DELETE FROM posts")
                t = clock["ts"]
                for i in range(1, 4):
                    _seed_post(db, i, title=f"同源测试 {i}", source="SameSrc", topic=f"主题{i}", published=t - i * 600)
                for i in range(4, 8):
                    _seed_post(db, i, title=f"同主题测试 {i}", source=f"SrcT{i}", topic="技术", published=t - i * 600)
                _seed_post(db, 8, title="事件报道甲", source="EvA", topic="动手做", published=t - 5000)
                _seed_post(db, 9, title="事件报道乙", source="EvB", topic="动手做", published=t - 5100)
                _seed_post(db, 10, title="限时优惠推广", body="优惠码 SAVE50 立即下单", source="Ad", topic="见闻", published=t - 5200)
                _seed_post(db, 11, title="屏蔽频道文章", source="HidS", topic="娱乐", published=t - 5300)
                _seed_post(db, 12, title="48小时候选文章", source="OldS", topic="科学", published=t - 30 * 3600)
                db.execute("INSERT INTO hidden_topics(topic, hidden_at) VALUES('娱乐', ?)", (t,))
                db.execute(
                    "INSERT INTO event_clusters(id, title, summary, lead_post_id, method, window_hours, created_at, updated_at) VALUES(1, '事件1', '同事件', 8, 'ai', 72, ?, ?)",
                    (t, t),
                )
                db.execute(
                    "INSERT INTO event_cluster_members(cluster_id, post_id, angle, position, added_at) VALUES(1, 8, '公告', 0, ?), (1, 9, '解读', 1, ?)",
                    (t, t),
                )
            ed = c.get("/v1/editions/today?auto_tick=true").json()["edition"]
            assert ed["window_hours"] == 48  # <10 qualified in 24h -> relaxed to 48h
            assert ed["item_count"] <= 10 and ed["generation_mode"] == "ai"
            assert len(ai_calls) == 1
            st = ed["selection_stats"]
            assert st["excluded_counts"]["source_cap"] == 1
            assert st["excluded_counts"]["topic_cap"] == 1
            assert st["excluded_counts"]["same_event"] == 1
            assert st["excluded_counts"]["below_quality"] == 1
            assert st["excluded_counts"]["hidden_topic"] == 1
            assert all(v <= 2 for v in st["source_counts"].values())
            assert all(v <= 3 for v in st["topic_counts"].values())
            print(
                f"V44_PASS: window={ed['window_hours']}h selected={ed['item_count']} "
                f"excluded={st['excluded_counts']} batched_ai_calls={len(ai_calls)}"
            )

    # V45: Schedule 06:30/06:45/07:00, timeout fallback, idempotency, backfill today only, supplement
    clock = {"ts": _bj_ts(2026, 12, 26, 6, 30)}
    with TemporaryDirectory() as live_dir, TemporaryDirectory() as key_dir:
        _create_phase1_db(live_dir, now_ts=clock["ts"])
        key_file = Path(key_dir) / "master.key"
        ai_mode = {"fail": True}

        def mock_ai_v45(url, payload, headers):
            if ai_mode["fail"]:
                raise FetchError(504, "模拟超时")
            sys_msg = payload["messages"][0]["content"]
            if "short_summary" in sys_msg:
                return _ok_resp(url, json.dumps({"short_summary": "恢复后补充的短摘要。", "key_points": [{"kind": "fact", "text": "要点一"}]}, ensure_ascii=False))
            return _ok_resp(url, json.dumps({"title": "恢复后补充译文标题", "excerpt": "译文摘录"}, ensure_ascii=False))

        app = create_app(live_dir, now=lambda: clock["ts"], ai_transport=mock_ai_v45, secret_key_path=key_file)
        with TestClient(app) as c:
            _login(c, device="M10Drill45")
            _setup_two_models(c)
            with database(live_dir) as db:
                db.execute("DELETE FROM entries")
                db.execute("DELETE FROM posts")
                _seed_post(db, 1, title="Foreign Article For Supplement", body="Complete technical walkthrough with 5 reproducible benchmarks and measurements.", source="TechBlog", topic="技术", published=clock["ts"] - 3600)
            assert c.post("/v1/editions/tick", json={}).json()["action"] == "preparing"
            clock["ts"] = _bj_ts(2026, 12, 26, 6, 45)
            assert c.post("/v1/editions/tick", json={}).json()["action"] == "curating"
            clock["ts"] = _bj_ts(2026, 12, 26, 7, 0)
            pub = c.post("/v1/editions/tick", json={}).json()
            assert pub["action"] == "published" and pub["edition"]["generation_mode"] == "local_rule"
            eid = pub["edition"]["id"]
            order_before = [it["original_post_id"] for it in pub["edition"]["items"]]
            assert c.post("/v1/editions/tick", json={"force_publish": True}).json()["edition"]["id"] == eid
            ai_mode["fail"] = False
            c.post("/v1/ai/health/reset", json={})
            sup = c.post("/v1/editions/2026-12-26/supplement").json()
            assert sup["supplemented_titles"] == 1 and sup["supplemented_summaries"] == 1
            assert [it["original_post_id"] for it in sup["edition"]["items"]] == order_before
            # Skip Dec 27 -> wake Dec 28 09:30 -> backfill Dec 28 only
            clock["ts"] = _bj_ts(2026, 12, 28, 9, 30)
            with database(live_dir) as db:
                _seed_post(db, 2, title="补刊测试文章", source="BF", topic="工具", published=clock["ts"] - 1200)
            bf = c.get("/v1/editions/today?auto_tick=true").json()["edition"]
            assert bf["backfilled"] is True and c.get("/v1/editions/2026-12-27").status_code == 404
            print(f"V45_PASS: id={eid} local_fallback=ok idempotent=ok supplement=1t/1s backfill_today_only=ok")

    # V47: 30-day archive boundary, frozen order, live read progress, expired post index preserved & save protected
    clock = {"ts": _bj_ts(2026, 11, 26, 7, 0)}
    with TemporaryDirectory() as live_dir:
        _create_phase1_db(live_dir, now_ts=clock["ts"])
        app = create_app(live_dir, now=lambda: clock["ts"])
        with TestClient(app) as c:
            _login(c, device="M10Drill47")
            with database(live_dir) as db:
                db.execute("DELETE FROM entries")
                db.execute("DELETE FROM posts")
                _seed_post(db, 1, title="超30天旧刊文章", source="Old", topic="历史", published=clock["ts"] - 1200)
            c.get("/v1/editions/today?auto_tick=true")
            clock["ts"] = _bj_ts(2026, 11, 27, 7, 0)
            with database(live_dir) as db:
                _seed_post(db, 2, title="待清理索引文章", source="ExpS", topic="技术", published=clock["ts"] - 1200, link="https://exp.example/2")
                _seed_post(db, 3, title="收藏保护文章", source="SavS", topic="工具", published=clock["ts"] - 1800, link="https://sav.example/3")
            c.get("/v1/editions/today?auto_tick=true")
            c.put("/v1/posts/3/state", json={"saved": True})
            clock["ts"] = _bj_ts(2026, 12, 26, 7, 0)
            _login(c, device="M10Drill47Today")
            with database(live_dir) as db:
                _seed_post(db, 4, title="今日测试文章", source="CurS", topic="科学", published=clock["ts"] - 1200)
            c.get("/v1/editions/today?auto_tick=true")
            c.put("/v1/posts/4/state", json={"read": True})
            assert c.get("/v1/editions/2026-12-26").json()["read_count"] == 1
            assert c.get("/v1/editions/2026-11-26").status_code == 404
            assert len(c.get("/v1/editions?days=30").json()["editions"]) == 2
            maintenance.cleanup(live_dir, now=lambda: clock["ts"], retention_days=28)
            nov27 = c.get("/v1/editions/2026-11-27").json()
            it_exp = next(it for it in nov27["items"] if it["original_post_id"] == 2)
            it_sav = next(it for it in nov27["items"] if it["original_post_id"] == 3)
            assert not it_exp["article_available"] and it_exp["post_id"] is None and it_exp["link"] == "https://exp.example/2"
            assert it_sav["article_available"] and it_sav["saved"]
            print("V47_PASS: boundary_30d=ok live_progress=1/1 expired_index_kept=ok saved_protected=ok")

    # V48: 4-failure degradation matrix (AI off, timeout, free exhausted, budget cap) + 0 outbound + inflight settle
    clock = {"ts": _bj_ts(2026, 12, 26, 7, 0)}
    with TemporaryDirectory() as live_dir, TemporaryDirectory() as key_dir:
        _create_phase1_db(live_dir, now_ts=clock["ts"])
        key_file = Path(key_dir) / "master.key"
        state = {"mode": "ok", "calls": 0}

        def mock_ai_v48(url, payload, headers):
            state["calls"] += 1
            if state["mode"] == "timeout":
                raise FetchError(504, "超时")
            if state["mode"] == "quota":
                return FetchResponse(429, url, {"content-type": "application/json"}, json.dumps({"error": {"code": "quota_exceeded", "message": "exhausted"}}).encode())
            return _ok_resp(url, "OK")

        app = create_app(live_dir, now=lambda: clock["ts"], ai_transport=mock_ai_v48, secret_key_path=key_file)
        with TestClient(app) as c:
            _login(c, device="M10Drill48")
            ids = _setup_two_models(c)
            with database(live_dir) as db:
                db.execute("DELETE FROM entries")
                db.execute("DELETE FROM posts")
                _seed_post(db, 1, title="Degrade Test 1", source="S1", topic="技术", published=clock["ts"] - 1200)
                b_row = ai._load_binding_full(db, ids["b1"]["id"])
            inflight = ai.reserve_budget(live_dir, binding_row=b_row, post_id=1, task_type="title_translate", est_input_tokens=30, est_output_tokens=30, now=lambda: clock["ts"])
            # 1) AI off
            c.put("/v1/ai/settings", json={"enabled": False})
            state["calls"] = 0
            ed1 = c.get("/v1/editions/today?auto_tick=true").json()["edition"]
            c.post("/v1/editions/2026-12-26/supplement")
            assert ed1["generation_mode"] == "local_rule" and state["calls"] == 0
            assert ai.settle_ledger(live_dir, inflight["id"], input_tokens=20, output_tokens=10, now=lambda: clock["ts"])["status"] == "settled"
            # 2) Timeout
            clock["ts"] = _bj_ts(2026, 12, 27, 7, 0)
            c.put("/v1/ai/settings", json={"enabled": True})
            with database(live_dir) as db:
                _seed_post(db, 2, title="Degrade Test 2", source="S2", topic="工具", published=clock["ts"] - 1200)
            state["mode"] = "timeout"
            assert c.get("/v1/editions/today?auto_tick=true").json()["edition"]["generation_mode"] == "local_rule"
            # 3) Free exhausted
            clock["ts"] = _bj_ts(2026, 12, 28, 7, 0)
            c.post("/v1/ai/health/reset", json={})
            with database(live_dir) as db:
                _seed_post(db, 3, title="Degrade Test 3", source="S3", topic="科学", published=clock["ts"] - 1200)
            state["mode"] = "quota"
            assert c.get("/v1/editions/today?auto_tick=true").json()["edition"]["generation_mode"] == "local_rule"
            # 4) Budget cap
            clock["ts"] = _bj_ts(2026, 12, 29, 7, 0)
            c.post("/v1/ai/health/reset", json={})
            for bk in ("b1", "b2", "b3"):
                c.patch(f"/v1/ai/bindings/{ids[bk]['id']}", json={"enabled": False})
            m_paid = c.post(
                f"/v1/ai/providers/{ids['p']['id']}/models",
                json={"model_id": "paid-cap", "pricing_tier": "paid", "input_price_micro_per_1k": 100000, "output_price_micro_per_1k": 100000, "priority": 50},
            ).json()
            c.post("/v1/ai/bindings", json={"key_id": ids["k1"]["id"], "model_row_id": m_paid["id"], "priority": 50})
            c.put("/v1/ai/settings", json={"paid_enabled": True, "monthly_budget_micro_yuan": 0})
            with database(live_dir) as db:
                _seed_post(db, 4, title="Degrade Test 4", source="S4", topic="见闻", published=clock["ts"] - 1200)
            state["mode"] = "ok"
            assert c.get("/v1/editions/today?auto_tick=true").json()["edition"]["generation_mode"] == "local_rule"
            print("V48_PASS: ai_off_0calls=ok inflight_settled=ok timeout=ok free_exhausted=ok budget_cap=ok")

    print("M10_DRILL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(run_drill())
