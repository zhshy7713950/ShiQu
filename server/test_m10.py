"""Unit and API tests for Phase 2 M10 (Cards 44, 45, 47, 48): daily edition selection, Beijing schedule, 30-day archive, and full degradation/recovery."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from server import ai, ai_edition, ai_reading, ai_runtime, maintenance
from server.app import create_app
from server.net import FetchError, FetchResponse
from server.storage import database, migrate
from server.test_m6 import _create_phase1_db, _login
from server.test_m8 import _ok_resp, _setup_two_models

TZ_CN = timezone(timedelta(hours=8))


def _bj_ts(year: int, month: int, day: int, hour: int = 7, minute: int = 0, second: int = 0) -> int:
    return int(datetime(year, month, day, hour, minute, second, tzinfo=TZ_CN).timestamp())


def _seed_post(
    db,
    pid: int,
    *,
    title: str,
    body: str = "",
    source: str = "SrcA",
    topic: str = "技术",
    published: int,
    content_kind: str = "full",
    post_kind: str = "article",
    image: str | None = None,
    link: str | None = None,
    discussion_url: str | None = None,
    reply_count: int | None = None,
):
    body_text = body or (
        f"{title} 是一篇包含完整分析、实测数据与工程实践步骤的深度文章，数值对比达 42% 提升，适合个人技术阅读。"
    )
    url = link or f"https://example.com/posts/{pid}"
    db.execute(
        """INSERT INTO posts(
            id, title, body, excerpt, author, source, topic,
            content_kind, post_kind, published, collected,
            canonical_url, link, discussion_url, image, reply_count
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            pid,
            title,
            body_text,
            body_text[:160],
            source,
            source,
            topic,
            content_kind,
            post_kind,
            published,
            published,
            url,
            url,
            discussion_url,
            image,
            reply_count,
        ),
    )


class TestM10MigrationAndCapabilities(unittest.TestCase):
    def test_m10_migration_rollback_idempotency_and_capabilities_upgrade(self):
        with TemporaryDirectory() as tmpdir:
            ts = _bj_ts(2026, 12, 26, 7, 0)
            _create_phase1_db(tmpdir, now_ts=ts)
            # First run up to M9 by failing inside M10 step
            with self.assertRaises(RuntimeError):
                migrate(tmpdir, now=lambda: ts, _on_m10_step=lambda _c: (_ for _ in ()).throw(RuntimeError("boom")))

            with database(tmpdir) as db:
                # m10_v1 must not be recorded and daily_editions must be rolled back
                self.assertIsNone(
                    db.execute("SELECT 1 FROM schema_migrations WHERE version='m10_v1'").fetchone()
                )
                self.assertIsNone(
                    db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily_editions'").fetchone()
                )
                # Insert legacy default models across M6/M8/M9 capability shapes
                db.execute(
                    "INSERT INTO ai_providers(id, name, kind, base_url, enabled, priority, created_at, updated_at) VALUES(1, 'P1', 'openai_compat', 'https://mock.example/v1', 1, 10, ?, ?)",
                    (ts, ts),
                )
                db.execute(
                    """INSERT INTO ai_models(provider_id, model_id, display_name, capabilities, pricing_tier, created_at, updated_at)
                    VALUES
                    (1, 'm-m6', 'M6', '["title_translate"]', 'free_verified', ?, ?),
                    (1, 'm-m8', 'M8', '["full_translate","summary","title_translate","translate"]', 'free_verified', ?, ?),
                    (1, 'm-m9', 'M9', '["comments","events","full_translate","score","summary","title_translate","translate"]', 'free_verified', ?, ?),
                    (1, 'm-custom', 'Custom', '["score"]', 'free_verified', ?, ?)""",
                    (ts, ts, ts, ts, ts, ts, ts, ts),
                )

            # Retry cleanly + run a second time for idempotency
            migrate(tmpdir, now=lambda: ts)
            migrate(tmpdir, now=lambda: ts)

            with database(tmpdir) as db:
                self.assertIsNotNone(
                    db.execute("SELECT 1 FROM schema_migrations WHERE version='m10_v1'").fetchone()
                )
                caps = {
                    r["model_id"]: json.loads(r["capabilities"])
                    for r in db.execute("SELECT model_id, capabilities FROM ai_models").fetchall()
                }
                for mid in ("m-m6", "m-m8", "m-m9"):
                    self.assertIn("edition", caps[mid])
                self.assertEqual(caps["m-custom"], ["score"])


class TestCard44ExplainableSelection(unittest.TestCase):
    def test_24h_priority_caps_event_dedup_hidden_privacy_and_48h_relaxation(self):
        clock = {"ts": _bj_ts(2026, 12, 26, 7, 0)}
        with TemporaryDirectory() as live_dir, TemporaryDirectory() as key_dir:
            _create_phase1_db(live_dir, now_ts=clock["ts"])
            key_file = Path(key_dir) / "master.key"
            ai_payloads: list[dict] = []

            def mock_ai(url, payload, headers):
                ai_payloads.append(payload)
                user_data = json.loads(payload["messages"][-1]["content"])
                reasons = {
                    str(it["post_id"]): f"深度解析 {it['title'][:12]}，值得今日优先阅读。"
                    for it in user_data["items"]
                }
                return _ok_resp(url, json.dumps({"reasons": reasons}, ensure_ascii=False))

            app = create_app(live_dir, now=lambda: clock["ts"], ai_transport=mock_ai, secret_key_path=key_file)
            with TestClient(app) as c:
                _login(c, device="M10Test44")
                _setup_two_models(c)

                # Create a source with allow_ai = False
                no_ai_src = c.post(
                    "/v1/sources",
                    json={"name": "NoAISrc", "url": "https://noai.example/feed.xml", "topic": "见闻", "allow_ai": False},
                ).json()
                self.assertFalse(no_ai_src["allow_ai"])

                with database(live_dir) as db:
                    db.execute("DELETE FROM entries")
                    db.execute("DELETE FROM posts")
                    # 24h candidates:
                    # - Src1 has 3 posts (cap=2 -> 3rd excluded by source_cap)
                    # - Topic "技术" has 4 posts across different sources (cap=3 -> 4th excluded by topic_cap)
                    # - Posts 10 & 11 belong to same event cluster (same_event -> 1 excluded)
                    # - Post 12 is promo (below_quality)
                    # - Post 13 is missing body (below_quality / insufficient_evidence)
                    # - Post 14 is in hidden topic "娱乐" (hidden_topic)
                    # - Post 15 is from NoAISrc (allow_ai=0 -> selected, NOT sent to AI!)
                    # - Posts 21..25 are in 48h window (30h ago)
                    t_now = clock["ts"]
                    _seed_post(db, 1, title="SQLite WAL 512MB 容器实践", source="Src1", topic="技术", published=t_now - 3600, image="https://img.example/1.jpg")
                    _seed_post(db, 2, title="Linux 内核调度器深度解读", source="Src1", topic="技术", published=t_now - 3700)
                    _seed_post(db, 3, title="Src1 第三篇应触达同源上限", source="Src1", topic="工具", published=t_now - 3800)
                    _seed_post(db, 4, title="ARM64 编译器优化实战", source="Src2", topic="技术", published=t_now - 3900)
                    _seed_post(db, 5, title="技术主题第四篇应触达主题上限", source="Src3", topic="技术", published=t_now - 4000)
                    _seed_post(db, 6, title="开源自托管笔记工具评测", source="Src4", topic="工具", published=t_now - 4100)
                    _seed_post(db, 7, title="个人家庭存储备份方案", source="Src5", topic="工具", published=t_now - 4200)
                    _seed_post(db, 8, title="太空望远镜新观测数据", source="Src6", topic="太空", published=t_now - 4300)
                    _seed_post(db, 9, title="深海科考机器人新进展", source="Src7", topic="科学", published=t_now - 4400)
                    _seed_post(db, 10, title="Kindle 天气站发布公告", source="Src8", topic="动手做", published=t_now - 4500)
                    _seed_post(db, 11, title="Kindle 天气站续航实测", source="Src9", topic="动手做", published=t_now - 4600)
                    _seed_post(db, 12, title="限时优惠码 SAVE50 立即下单", body="使用优惠码 SAVE50 领券购买推广活动。", source="AdSrc", topic="见闻", published=t_now - 4700)
                    _seed_post(db, 13, title="无正文占位文章", body="短", source="EmptySrc", topic="见闻", published=t_now - 4800, content_kind="summary")
                    _seed_post(db, 14, title="屏蔽频道测试文章", source="EntSrc", topic="娱乐", published=t_now - 4900)
                    _seed_post(db, 15, title="受限来源见闻报道", source="NoAISrc", topic="见闻", published=t_now - 5000)
                    _seed_post(db, 16, title="建筑设计极简美学案例", source="Src10", topic="设计", published=t_now - 5100)
                    _seed_post(db, 17, title="欧洲铁路夜间卧铺体验", source="Src11", topic="见闻", published=t_now - 5200)
                    # 48h window posts (should NOT be pulled when 24h already fills 10)
                    _seed_post(db, 21, title="36小时前旧文 A", source="OldSrc1", topic="历史", published=t_now - 36 * 3600)
                    _seed_post(db, 22, title="36小时前旧文 B", source="OldSrc2", topic="经济", published=t_now - 36 * 3600)

                    # Set explicit scores for deterministic ordering on top items (leave others unscored to test local scoring!)
                    for pid, sc in [(1, 95), (2, 92), (3, 91), (4, 90), (5, 89), (10, 88), (11, 87), (15, 86)]:
                        db.execute(
                            """INSERT INTO post_scores(
                                post_id, content_hash, rule_version, screen_status, screen_reason,
                                is_candidate, source_kind, total_score, tier,
                                tags_json, reason, evidence_note, created_at, updated_at
                            ) VALUES(?, 'h', 'score_v1', 'candidate', 'ok', 1, 'local', ?, 'top_candidate', '[]', '高信息密度', 'local', ?, ?)""",
                            (pid, sc, t_now, t_now),
                        )

                    # Cluster posts 10 & 11 as same event
                    db.execute(
                        "INSERT INTO event_clusters(id, title, summary, lead_post_id, method, window_hours, created_at, updated_at) VALUES(1, 'Kindle 天气站', '同事件', 10, 'ai', 72, ?, ?)",
                        (t_now, t_now),
                    )
                    db.execute(
                        "INSERT INTO event_cluster_members(cluster_id, post_id, angle, position, added_at) VALUES(1, 10, '公告', 0, ?), (1, 11, '实测', 1, ?)",
                        (t_now, t_now),
                    )
                    # Add personal state (saved, liked, read) and feedback to verify ZERO personal data leaks to AI
                    db.execute("INSERT INTO hidden_topics(topic, hidden_at) VALUES('娱乐', ?)", (t_now,))
                    db.execute("INSERT INTO saves(post_id, saved_at) VALUES(1, ?)", (t_now,))
                    db.execute("INSERT INTO likes(post_id, liked_at) VALUES(1, ?)", (t_now,))
                    db.execute("INSERT INTO read_history(post_id, read_at) VALUES(1, ?)", (t_now,))
                    db.execute(
                        "INSERT INTO ai_feedback(post_id, target_type, issue_type, note, created_at) VALUES(1, 'summary', 'inaccurate', 'SECRET_PRIVATE_FEEDBACK_NOTE', ?)",
                        (t_now,),
                    )

                res = c.get("/v1/editions/today?auto_tick=true")
                self.assertEqual(res.status_code, 200)
                body = res.json()
                self.assertTrue(body["today_published"])
                self.assertEqual(body["date_key"], "2026-12-26")
                self.assertEqual(body["beijing_time"], "07:00")
                ed = body["edition"]
                self.assertEqual(ed["date_label"], "12 月 26 日")
                self.assertEqual(ed["weekday_label"], "周六")
                self.assertEqual(ed["window_hours"], 24)
                self.assertEqual(ed["generation_mode"], "ai")
                self.assertEqual(ed["item_count"], 10)
                self.assertEqual(len(ed["items"]), 10)
                self.assertEqual([it["position"] for it in ed["items"]], list(range(1, 11)))

                selected_ids = [it["post_id"] for it in ed["items"]]
                self.assertEqual(selected_ids[0], 1)  # highest score lead
                self.assertNotIn(3, selected_ids)   # source_cap
                self.assertNotIn(5, selected_ids)   # topic_cap
                self.assertIn(10, selected_ids)
                self.assertNotIn(11, selected_ids)  # same_event
                self.assertNotIn(12, selected_ids)  # promo
                self.assertNotIn(13, selected_ids)  # insufficient_evidence
                self.assertNotIn(14, selected_ids)  # hidden_topic
                self.assertIn(15, selected_ids)     # allow_ai=0 still selected
                self.assertNotIn(21, selected_ids)  # 48h not needed

                # Verify event_cluster attached to post 10
                it10 = next(it for it in ed["items"] if it["post_id"] == 10)
                self.assertIsNotNone(it10["event_cluster"])
                self.assertEqual(it10["event_cluster"]["member_count"], 2)

                # Verify allow_ai=0 item used local_rule reason and was NEVER sent to AI
                it15 = next(it for it in ed["items"] if it["post_id"] == 15)
                self.assertEqual(it15["reason_source"], "local_rule")
                self.assertEqual(len(ai_payloads), 1)
                sent_text = json.dumps(ai_payloads[0], ensure_ascii=False)
                self.assertNotIn("受限来源见闻报道", sent_text)
                self.assertNotIn("SECRET_PRIVATE_FEEDBACK_NOTE", sent_text)
                self.assertNotIn("saved", sent_text)
                self.assertNotIn("read_at", sent_text)

                stats = ed["selection_stats"]
                self.assertEqual(stats["excluded_counts"]["source_cap"], 1)
                self.assertEqual(stats["excluded_counts"]["topic_cap"], 1)
                self.assertEqual(stats["excluded_counts"]["same_event"], 1)
                self.assertGreaterEqual(stats["excluded_counts"]["below_quality"], 2)
                self.assertEqual(stats["excluded_counts"]["hidden_topic"], 1)
                self.assertTrue(all(v <= 2 for v in stats["source_counts"].values()))
                self.assertTrue(all(v <= 3 for v in stats["topic_counts"].values()))

                # Day 2: advance clock by 24h; add only 2 new 24h posts -> must relax to 48h, exclude already_published, prioritize 24h over 48h
                clock["ts"] = _bj_ts(2026, 12, 27, 7, 0)
                with database(live_dir) as db:
                    _seed_post(db, 31, title="次日24h新文甲", source="Day2SrcA", topic="科技", published=clock["ts"] - 3600)
                    _seed_post(db, 32, title="次日24h新文乙", source="Day2SrcB", topic="科学", published=clock["ts"] - 7200)
                res2 = c.get("/v1/editions/today?auto_tick=true").json()
                ed2 = res2["edition"]
                self.assertEqual(ed2["date_key"], "2026-12-27")
                self.assertEqual(ed2["window_hours"], 48)
                ids2 = [it["post_id"] for it in ed2["items"]]
                # No overlap with Day 1 published posts!
                self.assertEqual(set(ids2) & set(selected_ids), set())
                self.assertGreater(ed2["selection_stats"]["excluded_counts"]["already_published"], 0)
                # 24h posts (31, 32) appear before 48h posts (e.g. 3, 5, 11)
                self.assertEqual(set(ids2[:2]), {31, 32})

    def test_fewer_when_quality_insufficient_and_empty_explanation(self):
        clock = {"ts": _bj_ts(2026, 12, 26, 7, 0)}
        with TemporaryDirectory() as live_dir:
            _create_phase1_db(live_dir, now_ts=clock["ts"])
            app = create_app(live_dir, now=lambda: clock["ts"])
            with TestClient(app) as c:
                _login(c, device="M10Empty")
                with database(live_dir) as db:
                    db.execute("DELETE FROM entries")
                    db.execute("DELETE FROM posts")
                    # Only promo & insufficient posts -> 0 selected with clear empty_reason
                    _seed_post(db, 1, title="限时优惠码推广", body="领券下单优惠码 PROMO99", source="Ad", topic="见闻", published=clock["ts"] - 1000)
                    _seed_post(db, 2, title="空正文条目", body="短", source="Empty", topic="见闻", published=clock["ts"] - 2000, content_kind="summary")

                ed = c.get("/v1/editions/today?auto_tick=true").json()["edition"]
                self.assertEqual(ed["item_count"], 0)
                self.assertEqual(ed["items"], [])
                self.assertTrue(len(ed["empty_reason"]) > 10)
                self.assertIn("质量", ed["empty_reason"])

                # Next day: 2 good posts + 1 promo -> selects only 2 (never pads)
                clock["ts"] = _bj_ts(2026, 12, 27, 7, 0)
                with database(live_dir) as db:
                    _seed_post(db, 10, title="优质工程文章一", source="GoodA", topic="技术", published=clock["ts"] - 1000)
                    _seed_post(db, 11, title="优质工程文章二", source="GoodB", topic="工具", published=clock["ts"] - 2000)
                    _seed_post(db, 12, title="推广软文", body="点击购买限时优惠码", source="AdB", topic="见闻", published=clock["ts"] - 3000)

                ed2 = c.get("/v1/editions/today?auto_tick=true").json()["edition"]
                self.assertEqual(ed2["item_count"], 2)
                self.assertEqual(ed2["empty_reason"], "")


class TestCard45ScheduleAndBackfill(unittest.TestCase):
    def test_schedule_0630_0645_0700_timeout_fallback_backfill_and_supplement(self):
        clock = {"ts": _bj_ts(2026, 12, 26, 6, 15)}
        with TemporaryDirectory() as live_dir, TemporaryDirectory() as key_dir:
            _create_phase1_db(live_dir, now_ts=clock["ts"])
            key_file = Path(key_dir) / "master.key"
            ai_state = {"mode": "timeout", "calls": 0}

            def mock_ai(url, payload, headers):
                ai_state["calls"] += 1
                if ai_state["mode"] == "timeout":
                    raise FetchError(504, "上游超时")
                sys_msg = payload["messages"][0]["content"]
                if "short_summary" in sys_msg:
                    return _ok_resp(
                        url,
                        json.dumps(
                            {
                                "short_summary": "这是一篇关于单进程高可靠架构的详尽工程实践总结。",
                                "key_points": [
                                    {"kind": "fact", "text": "采用 SQLite WAL 与单并发后台调度"},
                                    {"kind": "opinion", "text": "适合 512MB 容器环境"},
                                ],
                            },
                            ensure_ascii=False,
                        ),
                    )
                if "Translate" in sys_msg:
                    return _ok_resp(url, json.dumps({"title": "构建可靠的单节点精选引擎", "excerpt": "译文摘录"}, ensure_ascii=False))
                return _ok_resp(url, "OK")

            app = create_app(live_dir, now=lambda: clock["ts"], ai_transport=mock_ai, secret_key_path=key_file)
            with TestClient(app) as c:
                _login(c, device="M10Sched")
                _setup_two_models(c)
                with database(live_dir) as db:
                    db.execute("DELETE FROM entries")
                    db.execute("DELETE FROM posts")
                    _seed_post(
                        db,
                        1,
                        title="Building a Reliable Single-Node Daily Edition Engine",
                        body="Detailed architectural guide with 12 reproducible benchmarks and exact latency measurements for ARM64 single-container deployments.",
                        source="EngBlog",
                        topic="技术",
                        published=clock["ts"] - 3600,
                    )
                    _seed_post(
                        db,
                        2,
                        title="中文深度文章：NAS 存储备份实践",
                        body="详细记录了极空间设备上的快照备份、校验和验证与异地隔离演练步骤，包含 8 组数据对比。",
                        source="NASNote",
                        topic="工具",
                        published=clock["ts"] - 7200,
                    )

                # 06:15 before_schedule
                t0 = c.get("/v1/editions/today?auto_tick=true").json()
                self.assertFalse(t0["today_published"])
                self.assertEqual(t0["pending_status"], "before_schedule")
                self.assertIsNone(t0["edition"])
                self.assertEqual(ai_state["calls"], 0)

                # 06:30 preparing (0 outbound AI calls)
                clock["ts"] = _bj_ts(2026, 12, 26, 6, 30)
                tk1 = c.post("/v1/editions/tick", json={}).json()
                self.assertEqual(tk1["action"], "preparing")
                self.assertFalse(tk1["today_published"])
                self.assertEqual(ai_state["calls"], 0)
                self.assertEqual(c.get("/v1/editions/2026-12-26").status_code, 404)

                # 06:45 curating (AI times out -> stays curating, not published yet)
                clock["ts"] = _bj_ts(2026, 12, 26, 6, 45)
                tk2 = c.post("/v1/editions/tick", json={}).json()
                self.assertEqual(tk2["action"], "curating")
                self.assertFalse(tk2["today_published"])
                self.assertGreaterEqual(ai_state["calls"], 1)

                # 07:00 publish -> AI still times out -> local_rule fallback, published once, backfilled=False
                clock["ts"] = _bj_ts(2026, 12, 26, 7, 0)
                tk3 = c.post("/v1/editions/tick", json={}).json()
                self.assertEqual(tk3["action"], "published")
                self.assertTrue(tk3["today_published"])
                ed1 = tk3["edition"]
                self.assertEqual(ed1["generation_mode"], "local_rule")
                self.assertFalse(ed1["backfilled"])
                self.assertTrue(len(ed1["fallback_note"]) > 0)
                frozen_id = ed1["id"]
                frozen_order = [it["original_post_id"] for it in ed1["items"]]

                # Other reading tabs completely unaffected
                self.assertEqual(c.get("/v1/posts?mode=latest").status_code, 200)
                self.assertEqual(c.get("/v1/posts?mode=recommend").status_code, 200)

                # Repeated tick / force_publish / today GET are strictly idempotent (0 extra AI calls)
                calls_before = ai_state["calls"]
                tk4 = c.post("/v1/editions/tick", json={"force_publish": True}).json()
                self.assertEqual(tk4["action"], "already_published")
                self.assertEqual(tk4["edition"]["id"], frozen_id)
                self.assertEqual([it["original_post_id"] for it in tk4["edition"]["items"]], frozen_order)
                self.assertEqual(ai_state["calls"], calls_before)

                # AI recovers: reset health & supplement ONLY missing translations & summaries; order & ID frozen!
                ai_state["mode"] = "ok"
                c.post("/v1/ai/health/reset", json={})
                sup = c.post("/v1/editions/2026-12-26/supplement").json()
                self.assertEqual(sup["supplemented_titles"], 1)
                self.assertEqual(sup["supplemented_summaries"], 2)
                self.assertEqual(sup["edition"]["id"], frozen_id)
                self.assertEqual([it["original_post_id"] for it in sup["edition"]["items"]], frozen_order)
                it1 = next(it for it in sup["edition"]["items"] if it["post_id"] == 1)
                self.assertTrue(it1["is_translated"])
                self.assertEqual(it1["translated_title"], "构建可靠的单节点精选引擎")
                # Second supplement hits cache (0 new supplements)
                sup2 = c.post("/v1/editions/2026-12-26/supplement").json()
                self.assertEqual(sup2["supplemented_titles"], 0)
                self.assertEqual(sup2["supplemented_summaries"], 0)

                # Simulate power outage skipping 2026-12-27 and waking up 2026-12-28 at 09:30 -> backfill today ONLY!
                clock["ts"] = _bj_ts(2026, 12, 28, 9, 30)
                with database(live_dir) as db:
                    _seed_post(db, 3, title="断电恢复后新收录文章", source="PowerSrc", topic="科学", published=clock["ts"] - 1800)
                res_bf = c.get("/v1/editions/today?auto_tick=true").json()
                self.assertTrue(res_bf["today_published"])
                self.assertEqual(res_bf["edition"]["date_key"], "2026-12-28")
                self.assertTrue(res_bf["edition"]["backfilled"])
                # Yesterday (2026-12-27) MUST NOT be backfilled
                self.assertEqual(c.get("/v1/editions/2026-12-27").status_code, 404)


class TestCard47ArchiveProgressAndExpiredPosts(unittest.TestCase):
    def test_30day_boundary_frozen_order_live_progress_and_retention_cleanup(self):
        day0 = _bj_ts(2026, 11, 26, 7, 0)  # will be 30 days ago on 2026-12-26 (OUTSIDE 30-day inclusive window)
        day1 = _bj_ts(2026, 11, 27, 7, 0)  # will be 29 days ago on 2026-12-26 (INSIDE 30-day inclusive window)
        day_today = _bj_ts(2026, 12, 26, 7, 0)
        clock = {"ts": day0}

        with TemporaryDirectory() as live_dir:
            _create_phase1_db(live_dir, now_ts=clock["ts"])
            app = create_app(live_dir, now=lambda: clock["ts"])
            with TestClient(app) as c:
                _login(c, device="M10Arch1")
                with database(live_dir) as db:
                    db.execute("DELETE FROM entries")
                    db.execute("DELETE FROM posts")
                    _seed_post(db, 100, title="30天外归档文章", source="OldS", topic="历史", published=day0 - 1800)
                self.assertTrue(c.get("/v1/editions/today?auto_tick=true").json()["today_published"])

                # Day 1 (2026-11-27): 2 posts, one saved (protected from cleanup), one unsaved with translated title
                clock["ts"] = day1
                with database(live_dir) as db:
                    _seed_post(
                        db,
                        201,
                        title="Expired Foreign Article Title",
                        source="ExtBlog",
                        topic="技术",
                        published=day1 - 1800,
                        image="https://img.example/201.jpg",
                        link="https://ext.example/201",
                        discussion_url="https://news.ycombinator.com/item?id=201",
                    )
                    _seed_post(
                        db,
                        202,
                        title="Saved Protected Article",
                        source="KeepBlog",
                        topic="工具",
                        published=day1 - 2400,
                        image="https://img.example/202.jpg",
                        link="https://keep.example/202",
                    )
                    # Add a cached title translation for post 201 BEFORE publishing
                    db.execute(
                        """INSERT INTO ai_results(
                            post_id, task_type, target_lang, content_hash, rule_version,
                            source_text, result_text, status, provider_name, model_id, created_at, updated_at
                        ) VALUES(201, 'title_translate', 'zh-Hans', 'h201', 'title_v1',
                            'Expired Foreign Article Title', '已清理外文的中文标题快照', 'ready', 'P', 'M', ?, ?)""",
                        (day1, day1),
                    )
                ed_nov27 = c.get("/v1/editions/today?auto_tick=true").json()["edition"]
                self.assertEqual(ed_nov27["date_key"], "2026-11-27")
                self.assertEqual([it["original_post_id"] for it in ed_nov27["items"]], [201, 202])
                c.put("/v1/posts/202/state", json={"saved": True})

                # Jump to Today (2026-12-26) and re-login (previous session aged 30 days)
                clock["ts"] = day_today
                _login(c, device="M10ArchToday")
                with database(live_dir) as db:
                    _seed_post(db, 301, title="今日头条文章", source="TopA", topic="技术", published=day_today - 1800)
                    _seed_post(db, 302, title="今日次条文章", source="TopB", topic="科学", published=day_today - 2400)
                    db.execute(
                        """INSERT INTO post_scores(
                            post_id, content_hash, rule_version, screen_status, is_candidate,
                            source_kind, total_score, tier, tags_json, reason, created_at, updated_at
                        ) VALUES
                        (301, 'h1', 'score_v1', 'candidate', 1, 'local', 90, 'top_candidate', '[]', '头条', ?, ?),
                        (302, 'h2', 'score_v1', 'candidate', 1, 'local', 75, 'priority', '[]', '次条', ?, ?)""",
                        (day_today, day_today, day_today, day_today),
                    )

                ed_today = c.get("/v1/editions/today?auto_tick=true").json()["edition"]
                self.assertEqual([it["post_id"] for it in ed_today["items"]], [301, 302])
                self.assertEqual(ed_today["read_count"], 0)
                self.assertGreaterEqual(ed_today["total_minutes"], 2)

                # Flip post_scores AFTER publishing -> edition order MUST remain frozen [301, 302]
                with database(live_dir) as db:
                    db.execute("UPDATE post_scores SET total_score=55, tier='normal' WHERE post_id=301")
                    db.execute("UPDATE post_scores SET total_score=99, tier='top_candidate' WHERE post_id=302")
                ed_after_rescore = c.get("/v1/editions/2026-12-26").json()
                self.assertEqual([it["post_id"] for it in ed_after_rescore["items"]], [301, 302])
                self.assertEqual(ed_after_rescore["items"][0]["score_snapshot"], 90)

                # Mark post 301 read -> live read_count updates to 1 and persists across fresh client/re-login
                c.put("/v1/posts/301/state", json={"read": True, "liked": True})
                with TestClient(app) as c2:
                    _login(c2, device="M10Arch2")
                    ed_relogin = c2.get("/v1/editions/2026-12-26").json()
                    self.assertEqual(ed_relogin["read_count"], 1)
                    self.assertIsNotNone(ed_relogin["items"][0]["read_at"])
                    self.assertTrue(ed_relogin["items"][0]["liked"])
                    self.assertIsNone(ed_relogin["items"][1]["read_at"])

                # 30-day archive boundary checks
                self.assertEqual(c.get("/v1/editions?days=31").status_code, 400)
                self.assertEqual(c.get("/v1/editions/not-a-date").status_code, 400)
                self.assertEqual(c.get("/v1/editions/2026-11-26").status_code, 404)
                self.assertEqual(c.get("/v1/editions/2026-11-27").status_code, 200)
                arch = c.get("/v1/editions?days=30").json()
                self.assertEqual([e["date_key"] for e in arch["editions"]], ["2026-12-26", "2026-11-27"])

                # Advance 2 more days so Nov 27 post 201 is >30d old; run retention cleanup
                # (set retention_days=28 at current clock so Nov 27 is inside 30-day edition archive while post 201 expires!)
                cl = maintenance.cleanup(live_dir, now=lambda: day_today, retention_days=28)
                self.assertGreaterEqual(cl["posts_deleted"], 1)
                self.assertEqual(c.get("/v1/posts/201").status_code, 404)
                self.assertEqual(c.get("/v1/posts/202").status_code, 200)  # saved post protected!

                # Inspect Nov 27 edition after cleanup: index preserved for 201, live & saved for 202
                ed_nov27_after = c.get("/v1/editions/2026-11-27").json()
                it201, it202 = ed_nov27_after["items"]
                self.assertIsNone(it201["post_id"])
                self.assertEqual(it201["original_post_id"], 201)
                self.assertFalse(it201["article_available"])
                self.assertEqual(it201["archived_notice"], "原文已按保留策略清理，可前往原站查看")
                self.assertEqual(it201["title"], "Expired Foreign Article Title")
                self.assertEqual(it201["translated_title"], "已清理外文的中文标题快照")
                self.assertTrue(it201["is_translated"])
                self.assertEqual(it201["link"], "https://ext.example/201")
                self.assertEqual(it201["discussion_url"], "https://news.ycombinator.com/item?id=201")
                self.assertIsNone(it201["image"])
                self.assertFalse(it201["saved"])
                self.assertFalse(it201["liked"])
                self.assertIsNone(it201["read_at"])

                self.assertEqual(it202["post_id"], 202)
                self.assertTrue(it202["article_available"])
                self.assertTrue(it202["saved"])
                self.assertEqual(it202["archived_notice"], "")


class TestCard48DegradationAndRecovery(unittest.TestCase):
    def test_four_failure_matrix_zero_outbound_when_off_inflight_settle_and_recovery(self):
        clock = {"ts": _bj_ts(2026, 12, 26, 7, 0)}
        with TemporaryDirectory() as live_dir, TemporaryDirectory() as key_dir:
            _create_phase1_db(live_dir, now_ts=clock["ts"])
            key_file = Path(key_dir) / "master.key"
            behavior = {"mode": "ok", "calls": 0}

            def mock_ai(url, payload, headers):
                behavior["calls"] += 1
                if behavior["mode"] == "timeout":
                    raise FetchError(504, "模拟平台超时")
                if behavior["mode"] == "quota":
                    return FetchResponse(
                        429,
                        url,
                        {"content-type": "application/json"},
                        json.dumps({"error": {"code": "quota_exceeded", "message": "free quota exhausted"}}).encode("utf-8"),
                    )
                sys_msg = payload["messages"][0]["content"]
                if "Translate" in sys_msg:
                    return _ok_resp(url, json.dumps({"title": "缓存译文标题", "excerpt": "缓存摘录"}, ensure_ascii=False))
                if "reasons" in sys_msg:
                    user_data = json.loads(payload["messages"][-1]["content"])
                    return _ok_resp(
                        url,
                        json.dumps({"reasons": {str(it["post_id"]): "AI 精选理由" for it in user_data["items"]}}, ensure_ascii=False),
                    )
                return _ok_resp(url, "OK")

            app = create_app(live_dir, now=lambda: clock["ts"], ai_transport=mock_ai, secret_key_path=key_file)
            with TestClient(app) as c:
                _login(c, device="M10Degrade")
                ids = _setup_two_models(c)
                s_hn = c.post(
                    "/v1/sources",
                    json={"name": "HN", "url": "https://hn.algolia.com/api/v1/search?tags=front_page", "topic": "技术"},
                ).json()
                with database(live_dir) as db:
                    db.execute("DELETE FROM entries")
                    db.execute("DELETE FROM posts")
                    _seed_post(
                        db,
                        1,
                        title="Cached Foreign Story About SQLite",
                        body="Deep guide covering SQLite WAL tuning, benchmarks, and container memory limits under 512MB.",
                        source="HN",
                        topic="技术",
                        published=clock["ts"] - 1800,
                        discussion_url="https://news.ycombinator.com/item?id=1001",
                    )
                    _seed_post(
                        db,
                        2,
                        title="Same Event Story Followup",
                        body="Followup report on SQLite WAL tuning benchmarks and production measurements.",
                        source="BlogB",
                        topic="技术",
                        published=clock["ts"] - 2400,
                    )
                    # Seed an authorized HN entry, original comment, and existing event cluster
                    db.execute(
                        "INSERT OR REPLACE INTO entries(source, guid, post, source_id, source_name, discussion_url) VALUES('HN', '1001', 1, ?, 'HN', 'https://news.ycombinator.com/item?id=1001')",
                        (s_hn["id"],),
                    )
                    db.execute(
                        """INSERT INTO post_comment_sync(post_id, status, policy, source_platform, discussion_url, total_sampled, displayed_count, fetched_at)
                        VALUES(1, 'ready', 'read_and_ai', 'hn', 'https://news.ycombinator.com/item?id=1001', 1, 1, ?)""",
                        (clock["ts"],),
                    )
                    db.execute(
                        """INSERT INTO post_comments(post_id, source_platform, source_name, external_id, author, body, url, fetched_at)
                        VALUES(1, 'hn', 'HN', 'c1', 'alice', 'Great benchmark numbers.', 'https://news.ycombinator.com/item?id=9991', ?)""",
                        (clock["ts"],),
                    )
                    db.execute(
                        "INSERT INTO event_clusters(id, title, summary, lead_post_id, method, window_hours, created_at, updated_at) VALUES(1, 'SQLite 调优', '同事件', 1, 'ai', 72, ?, ?)",
                        (clock["ts"], clock["ts"]),
                    )
                    db.execute(
                        "INSERT INTO event_cluster_members(cluster_id, post_id, angle, position, added_at) VALUES(1, 1, '原文', 0, ?), (1, 2, '补充', 1, ?)",
                        (clock["ts"], clock["ts"]),
                    )

                # Generate cached translation, save post 1, and reserve an in-flight ledger entry BEFORE turning AI off
                c.put("/v1/posts/1/state", json={"saved": True})
                tr = c.post("/v1/posts/1/ai/title-translate").json()
                self.assertEqual(tr["translated_title"], "缓存译文标题")
                with database(live_dir) as db:
                    b_row = ai._load_binding_full(db, ids["b1"]["id"])
                inflight = ai.reserve_budget(
                    live_dir,
                    binding_row=b_row,
                    post_id=1,
                    task_type="title_translate",
                    est_input_tokens=50,
                    est_output_tokens=50,
                    now=lambda: clock["ts"],
                )
                # Enqueue a queued job and a failed safe-to-retry job before turning AI off
                c.post("/v1/ai/jobs", json={"post_id": 2, "task_type": "title_translate", "text": "Queued test"})

                # === Failure Mode 1: AI Master Switch OFF ===
                c.put("/v1/ai/settings", json={"enabled": False})
                behavior["calls"] = 0

                # Publish Day 1 edition while AI is OFF -> local_rule, 0 outbound calls
                ed_off = c.get("/v1/editions/today?auto_tick=true").json()["edition"]
                self.assertEqual(ed_off["generation_mode"], "local_rule")
                self.assertEqual(behavior["calls"], 0)
                frozen_order = [it["original_post_id"] for it in ed_off["items"]]

                # All trigger paths emit 0 outbound calls while AI is OFF
                self.assertIsNone(app.state.ai_worker.step())
                c.post("/v1/ai/jobs/retry-safe")
                self.assertIsNone(app.state.ai_worker.step())
                self.assertEqual(c.post(f"/v1/ai/bindings/{ids['b1']['id']}/probe").status_code, 409)
                sup_off = c.post("/v1/editions/2026-12-26/supplement").json()
                self.assertEqual(sup_off["supplemented_titles"], 0)
                self.assertEqual(sup_off["supplemented_summaries"], 0)
                c.post("/v1/ai/screening/run", json={"post_ids": [1, 2]})
                c.post("/v1/events/cluster", json={"post_ids": [1, 2]})
                self.assertEqual(behavior["calls"], 0)

                # Core reading, search, saves, cached translation, original comments, existing cluster all readable
                p1 = c.get("/v1/posts/1").json()
                self.assertEqual(p1["ai_title"]["translated_title"], "缓存译文标题")
                self.assertTrue(p1["saved"])
                self.assertEqual(len(c.get("/v1/search?q=SQLite").json()["items"]), 2)
                self.assertEqual(len(c.get("/v1/saves").json()["items"]), 1)
                self.assertEqual(len(c.get("/v1/posts/1/comments").json()["comments"]), 1)
                self.assertEqual(len(c.get("/v1/events").json()["items"]), 1)

                # In-flight ledger settles normally even after AI is switched OFF!
                settled = ai.settle_ledger(
                    live_dir, inflight["id"], input_tokens=40, output_tokens=20, now=lambda: clock["ts"]
                )
                self.assertEqual(settled["status"], "settled")

                # === Failure Mode 2: Provider Timeout ===
                clock["ts"] = _bj_ts(2026, 12, 27, 7, 0)
                c.put("/v1/ai/settings", json={"enabled": True})
                # Verify ai_enabled_at refreshed on 0->1 transition
                ov = c.get("/v1/ai/overview").json()
                self.assertEqual(ov["settings"]["ai_enabled_at"], clock["ts"])
                with database(live_dir) as db:
                    _seed_post(db, 3, title="超时降级测试文章", source="SrcT", topic="工具", published=clock["ts"] - 1200)
                behavior["mode"] = "timeout"
                ed_to = c.get("/v1/editions/today?auto_tick=true").json()["edition"]
                self.assertEqual(ed_to["generation_mode"], "local_rule")
                self.assertTrue(len(ed_to["fallback_note"]) > 0)

                # === Failure Mode 3: Free Quota Exhausted (paid_enabled=False) ===
                clock["ts"] = _bj_ts(2026, 12, 28, 7, 0)
                c.post("/v1/ai/health/reset", json={})
                c.put("/v1/ai/settings", json={"paid_enabled": False})
                with database(live_dir) as db:
                    _seed_post(db, 4, title="免费耗尽降级测试文章", source="SrcQ", topic="科学", published=clock["ts"] - 1200)
                behavior["mode"] = "quota"
                ed_quota = c.get("/v1/editions/today?auto_tick=true").json()["edition"]
                self.assertEqual(ed_quota["generation_mode"], "local_rule")
                self.assertTrue(len(ed_quota["fallback_note"]) > 0)

                # === Failure Mode 4: Monthly Budget Reached ===
                clock["ts"] = _bj_ts(2026, 12, 29, 7, 0)
                c.post("/v1/ai/health/reset", json={})
                # Disable free bindings and add a paid model with budget=0
                for bk in ("b1", "b2", "b3"):
                    c.patch(f"/v1/ai/bindings/{ids[bk]['id']}", json={"enabled": False})
                m_paid = c.post(
                    f"/v1/ai/providers/{ids['p']['id']}/models",
                    json={
                        "model_id": "model-paid",
                        "pricing_tier": "paid",
                        "input_price_micro_per_1k": 100000,
                        "output_price_micro_per_1k": 100000,
                        "priority": 50,
                    },
                ).json()
                c.post("/v1/ai/bindings", json={"key_id": ids["k1"]["id"], "model_row_id": m_paid["id"], "priority": 50})
                c.put("/v1/ai/settings", json={"paid_enabled": True, "monthly_budget_micro_yuan": 0})
                with database(live_dir) as db:
                    _seed_post(db, 5, title="预算耗尽降级测试文章", source="SrcB", topic="见闻", published=clock["ts"] - 1200)
                behavior["mode"] = "ok"
                calls_pre_budget = behavior["calls"]
                ed_budget = c.get("/v1/editions/today?auto_tick=true").json()["edition"]
                self.assertEqual(ed_budget["generation_mode"], "local_rule")
                self.assertEqual(behavior["calls"], calls_pre_budget)  # 0 paid calls over budget!

                # === Recovery: Re-enable free model -> published Day 1 edition NEVER reordered ===
                c.patch(f"/v1/ai/bindings/{ids['b1']['id']}", json={"enabled": True})
                c.put("/v1/ai/settings", json={"monthly_budget_micro_yuan": 10_000_000})
                c.post("/v1/editions/2026-12-26/supplement")
                ed_day1_after = c.get("/v1/editions/2026-12-26").json()
                self.assertEqual([it["original_post_id"] for it in ed_day1_after["items"]], frozen_order)


if __name__ == "__main__":
    unittest.main()
