"""Unit and API tests for Phase 2 M9 (Cards 39–43): scoring, explainable recommend, authorized comments, discussion overview, and event clustering."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from server import ai_comments, ai_scoring
from server.app import create_app
from server.net import FetchError, FetchResponse
from server.storage import database
from server.test_m6 import _create_phase1_db, _login
from server.test_m8 import _ok_resp, _setup_two_models


class TestCard39QualityAndScoring(unittest.TestCase):
    def test_weights_boundaries_and_short_post_fairness(self):
        self.assertEqual(sum(ai_scoring.SCORE_WEIGHTS.values()), 100)
        self.assertEqual(ai_scoring.tier_for_score(None), "insufficient_evidence")
        self.assertEqual(ai_scoring.tier_for_score(100), "top_candidate")
        self.assertEqual(ai_scoring.tier_for_score(85), "top_candidate")
        self.assertEqual(ai_scoring.tier_for_score(84), "priority")
        self.assertEqual(ai_scoring.tier_for_score(70), "priority")
        self.assertEqual(ai_scoring.tier_for_score(69), "normal")
        self.assertEqual(ai_scoring.tier_for_score(50), "normal")
        self.assertEqual(ai_scoring.tier_for_score(49), "demoted")
        self.assertEqual(ai_scoring.tier_for_score(30), "demoted")
        self.assertEqual(ai_scoring.tier_for_score(29), "low")
        self.assertEqual(ai_scoring.tier_for_score(0), "low")

        clock = {"ts": 1799000000}
        with TemporaryDirectory() as live_dir, TemporaryDirectory() as key_dir:
            _create_phase1_db(live_dir, now_ts=clock["ts"])
            key_file = Path(key_dir) / "master.key"
            with database(live_dir) as db:
                # Ensure posts 1..6 don't carry stale blocks from Phase 1 demo seed.
                db.execute("UPDATE posts SET blocks='[]', excerpt='' WHERE id IN (1,2,3,4,5,6)")
                db.execute(
                    "UPDATE posts SET title='深度工程实践：SQLite WAL 并发调优指南', body=?, content_kind='full', post_kind='article', canonical_url='https://eng.example/wal' WHERE id=1",
                    ("本文通过 12 组基准测试说明 SQLite WAL 在 512MB 容器上的写入吞吐与内存占用。\n\n## 测试方法\n使用固定脚本复现 1000 次事务。",),
                )
                db.execute(
                    "UPDATE posts SET title='Ask HN: Favorite self-hosted reader?', body='Looking for lightweight RSS readers with offline reading.', content_kind='full', post_kind='discussion', reply_count=28, canonical_url='https://news.ycombinator.com/item?id=9001' WHERE id=2",
                )
                db.execute(
                    "UPDATE posts SET title='限时优惠！领券购买云主机', body='使用优惠码 SAVE50 立即下单享受五折推广活动。', content_kind='summary', post_kind='article', canonical_url='https://ad.example/deal' WHERE id=3",
                )
                db.execute(
                    "UPDATE posts SET title='转载自某站的一则短讯', body='转载自某站：今日发布了一个小更新。欢迎关注。', content_kind='summary', post_kind='article', reply_count=NULL, canonical_url='https://reprint.example/a' WHERE id=4",
                )
                db.execute(
                    "UPDATE posts SET title='Duplicate WAL Guide', body='Short copy of the same URL.', content_kind='summary', post_kind='article', canonical_url='https://eng.example/wal' WHERE id=5",
                )
                db.execute(
                    "UPDATE posts SET title='无文占位条目', body='', excerpt='', content_kind='summary', post_kind='article', reply_count=NULL, canonical_url='https://empty.example/x' WHERE id=6",
                )

            ai_calls: list[dict] = []

            def mock_ai(url, payload, headers):
                sys_msg = payload["messages"][0]["content"]
                ai_calls.append({"sys": sys_msg, "user": payload["messages"][-1]["content"]})
                if "short_summary" in sys_msg:
                    return _ok_resp(
                        url,
                        json.dumps(
                            {
                                "short_summary": "测试展示了 SQLite WAL 在小内存容器下的稳定表现。",
                                "key_points": [{"kind": "fact", "text": "包含 12 组基准测试"}],
                            },
                            ensure_ascii=False,
                        ),
                    )
                return _ok_resp(
                    url,
                    json.dumps(
                        {
                            "dimensions": {
                                "info_value": 23,
                                "depth": 18,
                                "credibility": 18,
                                "novelty": 12,
                                "utility": 9,
                                "expression": 8,
                            },
                            "tags": ["工程实践", "数据库", "多余标签"],
                            "reason": "提供可复现测试与具体数据",
                        },
                        ensure_ascii=False,
                    ),
                )

            app = create_app(live_dir, now=lambda: clock["ts"], ai_transport=mock_ai, secret_key_path=key_file)
            with TestClient(app) as c:
                _login(c, device="M9Test")
                # AI OFF: local screening & scoring still works with 0 outbound calls.
                res_off = c.post("/v1/ai/screening/run", json={"post_ids": [1, 2, 3, 4, 5, 6], "include_summary": True}).json()
                self.assertEqual(len(ai_calls), 0)
                self.assertEqual(res_off["rule_version"], "score_v1")
                self.assertEqual(res_off["candidates"], 2)
                self.assertEqual(res_off["skipped_promo"], 1)
                self.assertEqual(res_off["skipped_reprint"], 1)
                self.assertEqual(res_off["skipped_duplicate"], 1)
                self.assertEqual(res_off["skipped_insufficient"], 1)
                self.assertEqual(res_off["summary_calls_saved"], 4)

                by_id = {it["post_id"]: it for it in res_off["items"]}
                # Missing body -> insufficient_evidence, total_score is None (NOT 0!)
                self.assertIsNone(by_id[6]["total_score"])
                self.assertEqual(by_id[6]["tier"], "insufficient_evidence")
                # Short forum post -> NOT auto-demoted just for short length
                self.assertGreaterEqual(by_id[2]["total_score"], 50)
                self.assertTrue(by_id[2]["is_candidate"])
                # Promo & duplicate -> low tier
                self.assertEqual(by_id[3]["tier"], "low")
                self.assertEqual(by_id[5]["tier"], "low")
                # Reprint -> demoted tier
                self.assertEqual(by_id[4]["tier"], "demoted")

                # AI ON: only candidate posts call AI summary/score; tags capped at 2.
                _setup_two_models(c)
                ai_calls.clear()
                res_on = c.post("/v1/ai/screening/run", json={"post_ids": [1, 2, 3, 4, 5, 6], "include_summary": True, "force": True}).json()
                self.assertEqual(res_on["summary_calls_saved"], 4)
                self.assertEqual(res_on["ai_scored"], 2)
                on_by_id = {it["post_id"]: it for it in res_on["items"]}
                self.assertEqual(on_by_id[1]["total_score"], 88)
                self.assertEqual(on_by_id[1]["tier"], "top_candidate")
                self.assertLessEqual(len(on_by_id[1]["tags"]), 2)
                self.assertEqual(on_by_id[1]["tags"], ["工程实践", "数据库"])


class TestCard40ExplainableRecommendAndPaging(unittest.TestCase):
    def test_snapshot_stability_tags_low_score_and_modes(self):
        clock = {"ts": 1799000000}
        with TemporaryDirectory() as live_dir, TemporaryDirectory() as key_dir:
            _create_phase1_db(live_dir, now_ts=clock["ts"])
            key_file = Path(key_dir) / "master.key"
            app = create_app(live_dir, now=lambda: clock["ts"], secret_key_path=key_file)
            with database(live_dir) as db:
                # Clear demo posts and insert 15 controlled posts spanning multiple sources & timestamps.
                db.execute("DELETE FROM entries")
                db.execute("DELETE FROM posts")
                for i in range(1, 16):
                    src = ["SrcA", "SrcB", "SrcC"][(i - 1) % 3]
                    topic = ["技术", "见闻", "工具"][(i - 1) % 3]
                    db.execute(
                        """INSERT INTO posts(id, title, body, author, source, topic, published, collected, reply_count)
                        VALUES(?, ?, '实质性内容足够参与评分与推荐排序演示。', '作者', ?, ?, ?, ?, ?)""",
                        (i, f"Post {i}", src, topic, 1000 + i * 10, 1000 + i * 10, i * 3),
                    )
                # Pre-score Post 1 as low (20) and Post 2 as top_candidate (90)
                db.execute(
                    """INSERT INTO post_scores(
                        post_id, content_hash, rule_version, screen_status, screen_reason,
                        is_candidate, source_kind, total_score, tier,
                        tags_json, reason, created_at, updated_at
                    ) VALUES(1, 'h1', 'score_v1', 'filtered_promo', '推广', 0, 'local', 20, 'low', '["推广"]', '推广内容降权', 1000, 1000)"""
                )
                db.execute(
                    """INSERT INTO post_scores(
                        post_id, content_hash, rule_version, screen_status, screen_reason,
                        is_candidate, source_kind, total_score, tier,
                        tags_json, reason, created_at, updated_at
                    ) VALUES(2, 'h2', 'score_v1', 'candidate', '通过', 1, 'ai', 90, 'top_candidate', '["深度","精选"]', '高价值深度分析', 1000, 1000)"""
                )

            with TestClient(app) as c:
                _login(c, device="M9Rank")
                p1 = c.get("/v1/posts?mode=recommend").json()
                self.assertEqual(p1["items"][0]["id"], 2)
                self.assertEqual(p1["items"][0]["ai_score"]["reason"], "高价值深度分析")
                self.assertLessEqual(len(p1["items"][0]["ai_score"]["tags"]), 2)
                cursor_p2 = p1["next"]
                self.assertEqual(len(cursor_p2.split(".")), 4)

                # Mutate scores mid-pagination: Post 3 becomes top_candidate=95; Post 14 becomes low=15.
                with database(live_dir) as db:
                    db.execute(
                        """INSERT INTO post_scores(
                            post_id, content_hash, rule_version, screen_status, screen_reason,
                            is_candidate, source_kind, total_score, tier,
                            tags_json, reason, created_at, updated_at
                        ) VALUES(3, 'h3', 'score_v1', 'candidate', '通过', 1, 'ai', 95, 'top_candidate', '["新榜首"]', '中途新增评分', 1100, 1100)"""
                    )
                    db.execute(
                        """INSERT INTO post_scores(
                            post_id, content_hash, rule_version, screen_status, screen_reason,
                            is_candidate, source_kind, total_score, tier,
                            tags_json, reason, created_at, updated_at
                        ) VALUES(14, 'h14', 'score_v1', 'filtered_promo', '推广', 0, 'local', 15, 'low', '["推广"]', '中途降权', 1100, 1100)"""
                    )

                # Page 2 MUST use frozen snapshot token: no duplicates, no omissions!
                p2 = c.get(f"/v1/posts?mode=recommend&cursor={cursor_p2}").json()
                p1_ids = [x["id"] for x in p1["items"]]
                p2_ids = [x["id"] for x in p2["items"]]
                self.assertEqual(len(set(p1_ids) & set(p2_ids)), 0)
                self.assertEqual(set(p1_ids + p2_ids), set(range(2, 16)))  # Post 1 excluded from recommend

                # Explicit refresh picks up new scores!
                refreshed = c.get("/v1/posts?mode=recommend").json()
                self.assertEqual(refreshed["items"][0]["id"], 3)
                self.assertNotIn(14, [x["id"] for x in refreshed["items"]])

                # Low-score posts remain reachable in latest and search!
                latest_ids = [x["id"] for x in c.get("/v1/posts?mode=latest").json()["items"]]
                self.assertIn(14, latest_ids)
                search_ids = [x["id"] for x in c.get("/v1/search?q=Post%201").json()["items"]]
                self.assertIn(1, search_ids)

                # Hidden topic applies to recommend too.
                c.put("/v1/preferences/topic", json={"topic": "见闻", "hidden": True})
                rec_hidden = c.get("/v1/posts?mode=recommend").json()["items"]
                self.assertTrue(all(x["topic"] != "见闻" for x in rec_hidden))


class TestCards41And42CommentsAndDiscussion(unittest.TestCase):
    def test_policies_fetch_revoke_translation_and_dissent_overview(self):
        clock = {"ts": 1799000000}
        with TemporaryDirectory() as live_dir, TemporaryDirectory() as key_dir:
            _create_phase1_db(live_dir, now_ts=clock["ts"])
            key_file = Path(key_dir) / "master.key"
            fail_remote = {"on": False}

            def mock_fetch(url, headers=None):
                if fail_remote["on"]:
                    raise FetchError(502, "remote down")
                if "hn.algolia.com/api/v1/items/12345" in url:
                    data = {
                        "children": [
                            {"id": 101, "author": "alice", "text": "<p>Great launch, the latency numbers look solid in production.</p>", "points": None, "children": [{"id": 999}]},
                            {"id": 102, "author": "bob", "text": "<p>However, I disagree about the memory overhead on small ARM boards.</p>", "points": None, "children": []},
                            {"id": 103, "author": "carol", "text": "<p>The documentation is clear and migration took ten minutes.</p>", "points": None, "children": []},
                            {"id": 104, "author": "dave", "text": "<p>Actually, the downside is SQLite lock contention under bulk writes.</p>", "points": None, "children": []},
                        ]
                    }
                    return FetchResponse(200, url, {"content-type": "application/json"}, json.dumps(data).encode("utf-8"))
                if "lobste.rs/s/abc123.json" in url:
                    data = {
                        "comments": [
                            {"short_id": "l1", "commenting_user": {"username": "lob1"}, "comment_plain": "Solid engineering writeup on WAL checkpoints.", "url": "https://lobste.rs/c/l1", "score": 14},
                            {"short_id": "l2", "commenting_user": {"username": "lob2"}, "comment_plain": "However, I question whether this scales beyond one writer.", "url": "https://lobste.rs/c/l2", "score": 7},
                        ]
                    }
                    return FetchResponse(200, url, {"content-type": "application/json"}, json.dumps(data).encode("utf-8"))
                raise FetchError(404, "unexpected url")

            ai_calls: list[dict] = []

            def mock_ai(url, payload, headers):
                user_msg = payload["messages"][-1]["content"]
                sys_msg = payload["messages"][0]["content"]
                ai_calls.append({"sys": sys_msg, "user": user_msg})
                if "translations" in sys_msg:
                    return _ok_resp(
                        url,
                        json.dumps(
                            {
                                "translations": {
                                    "101": "发布不错，生产环境延迟数据看起来很稳。",
                                    "102": "不过我不同意它在小内存 ARM 板上的开销表现。",
                                    "103": "文档清晰，迁移只花了十分钟。",
                                    "104": "实际上，批量写入时的 SQLite 锁竞争是个缺点。",
                                }
                            },
                            ensure_ascii=False,
                        ),
                    )
                return _ok_resp(
                    url,
                    json.dumps(
                        {
                            "summary": "基于 4 条采样评论，读者对文档和延迟持肯定态度，但也质疑小内存与写入锁竞争。",
                            "has_dissent": True,
                            "viewpoints": [
                                {"stance": "support", "point": "延迟与文档获得认可"},
                                {"stance": "dissent", "point": "担忧 ARM 内存开销与锁竞争"},
                            ],
                        },
                        ensure_ascii=False,
                    ),
                )

            app = create_app(live_dir, fetch=mock_fetch, now=lambda: clock["ts"], ai_transport=mock_ai, secret_key_path=key_file)
            with TestClient(app) as c:
                _login(c, device="M9Comments")
                # Register HN (read_and_ai), Lobsters (read_only), V2EX (none)
                s_hn = c.post("/v1/sources", json={"name": "HN", "url": "https://hn.algolia.com/api/v1/search?tags=front_page", "topic": "社区"}).json()
                s_lob = c.post("/v1/sources", json={"name": "Lobsters", "url": "https://lobste.rs/hottest.json", "topic": "社区"}).json()
                s_v2 = c.post("/v1/sources", json={"name": "V2EX", "url": "https://www.v2ex.com/api/topics/hot.json", "topic": "社区"}).json()
                self.assertEqual(s_hn["comment_policy"], "read_and_ai")
                self.assertEqual(s_lob["comment_policy"], "read_only")
                self.assertEqual(s_v2["comment_policy"], "none")

                with database(live_dir) as db:
                    db.execute("UPDATE posts SET source='HN', discussion_url='https://news.ycombinator.com/item?id=12345' WHERE id=1")
                    db.execute("INSERT OR REPLACE INTO entries(source, guid, post, source_id, source_name, discussion_url) VALUES('HN', '12345', 1, ?, 'HN', 'https://news.ycombinator.com/item?id=12345')", (s_hn["id"],))
                    db.execute("UPDATE posts SET source='Lobsters', discussion_url='https://lobste.rs/s/abc123/test' WHERE id=2")
                    db.execute("INSERT OR REPLACE INTO entries(source, guid, post, source_id, source_name, discussion_url) VALUES('Lobsters', 'abc123', 2, ?, 'Lobsters', 'https://lobste.rs/s/abc123/test')", (s_lob["id"],))
                    db.execute("UPDATE posts SET source='V2EX', discussion_url='https://www.v2ex.com/t/777' WHERE id=3")
                    db.execute("INSERT OR REPLACE INTO entries(source, guid, post, source_id, source_name, discussion_url) VALUES('V2EX', '777', 3, ?, 'V2EX', 'https://www.v2ex.com/t/777')", (s_v2["id"],))

                # V2EX unauthorized -> zero fetch, fallback URL intact
                r_v2 = c.post("/v1/posts/3/comments/refresh").json()
                self.assertEqual(r_v2["status"], "unauthorized")
                self.assertEqual(r_v2["discussion_url"], "https://www.v2ex.com/t/777")
                self.assertEqual(r_v2["comments"], [])

                # Lobsters read_only -> platform_hot with likes, AI calls STRICTLY forbidden (403)
                r_lob = c.post("/v1/posts/2/comments/refresh").json()
                self.assertEqual(r_lob["status"], "ready")
                self.assertEqual(r_lob["signal_mode"], "platform_hot")
                self.assertEqual(r_lob["comments"][0]["likes"], 14)
                _setup_two_models(c)
                ai_calls.clear()
                self.assertEqual(c.post("/v1/posts/2/ai/comments-translate").status_code, 403)
                self.assertEqual(c.post("/v1/posts/2/ai/discussion-overview").status_code, 403)
                self.assertEqual(len(ai_calls), 0)

                # HN read_and_ai -> local_selected with likes=None (hidden)
                r_hn = c.post("/v1/posts/1/comments/refresh").json()
                self.assertEqual(r_hn["status"], "ready")
                self.assertEqual(r_hn["signal_mode"], "local_selected")
                self.assertEqual(len(r_hn["comments"]), 4)
                self.assertTrue(all(cm["likes"] is None for cm in r_hn["comments"]))

                # AI off -> original comments remain readable, translate/overview return 409
                c.put("/v1/ai/settings", json={"enabled": False})
                self.assertEqual(c.post("/v1/posts/1/ai/comments-translate").status_code, 409)
                self.assertEqual(len(c.get("/v1/posts/1/comments").json()["comments"]), 4)

                # AI on -> translate comments & generate dissent-preserving overview
                c.put("/v1/ai/settings", json={"enabled": True})
                tr = c.post("/v1/posts/1/ai/comments-translate").json()
                self.assertEqual(tr["translations"]["102"], "不过我不同意它在小内存 ARM 板上的开销表现。")
                ov = c.post("/v1/posts/1/ai/discussion-overview").json()
                self.assertEqual(ov["sample_count"], 4)
                self.assertTrue(ov["has_dissent"])
                self.assertIn("4", ov["summary"])

                # Feedback on discussion overview NEVER leaks note into regenerate
                secret_note = "PRIVATE-DISCUSSION-FEEDBACK-99"
                c.post("/v1/ai/feedback", json={"post_id": 1, "target_type": "comments", "issue_type": "inaccurate", "note": secret_note})
                ai_calls.clear()
                self.assertEqual(c.post("/v1/posts/1/ai/regenerate", json={"target_type": "comments"}).status_code, 200)
                self.assertFalse(any(secret_note in x["user"] for x in ai_calls))

                # Revoking HN comment_policy purges cache and returns revoked
                c.patch(f"/v1/sources/{s_hn['id']}", json={"comment_policy": "none"})
                rev = c.get("/v1/posts/1/comments").json()
                self.assertEqual(rev["status"], "revoked")
                self.assertEqual(rev["comments"], [])

                # Remote failure falls back cleanly with discussion_url
                fail_remote["on"] = True
                r_fail = c.post("/v1/posts/2/comments/refresh").json()
                self.assertEqual(r_fail["status"], "failed")
                self.assertEqual(r_fail["discussion_url"], "https://lobste.rs/s/abc123/test")

                # Insufficient sample (<2 comments) returns zero-call notice
                with database(live_dir) as db:
                    c.patch(f"/v1/sources/{s_hn['id']}", json={"comment_policy": "read_and_ai"})
                    db.execute(
                        """INSERT INTO post_comments(post_id, source_platform, source_name, external_id, author, body, url, likes, signal_kind, selection_reason, fetched_at)
                        VALUES(1, 'hacker_news', 'HN', 'single1', 'solo', 'Only one comment here so far.', 'https://news.ycombinator.com/item?id=single1', NULL, 'local_selected', '本地选取', 1000)"""
                    )
                ai_calls.clear()
                ov_small = c.post("/v1/posts/1/ai/discussion-overview").json()
                self.assertFalse(ov_small["sufficient_sample"])
                self.assertIn("样本不足", ov_small["notice"])
                self.assertEqual(len(ai_calls), 0)


class TestCard43EventClusteringAndSplit(unittest.TestCase):
    def test_deterministic_ai_folding_and_persistent_split(self):
        clock = {"ts": 1799000000}
        with TemporaryDirectory() as live_dir, TemporaryDirectory() as key_dir:
            _create_phase1_db(live_dir, now_ts=clock["ts"])
            key_file = Path(key_dir) / "master.key"
            with database(live_dir) as db:
                db.execute("DELETE FROM entries")
                db.execute("DELETE FROM posts")
                # Same canonical URL (deterministic merge)
                db.execute("INSERT INTO posts(id, title, body, author, source, topic, published, canonical_url) VALUES(1, 'Orion Launch Confirmed', 'Body 1', 'A', 'NASA', '太空', 1799000000, 'https://nasa.gov/orion')")
                db.execute("INSERT INTO posts(id, title, body, author, source, topic, published, canonical_url) VALUES(2, 'NASA Confirms Orion Launch', 'Body 2', 'B', 'HN', '社区', 1798999000, 'https://nasa.gov/orion')")
                # Different links, same event within 72h (AI merge)
                db.execute("INSERT INTO posts(id, title, body, author, source, topic, published, canonical_url, excerpt) VALUES(3, 'Radio Globe launches city search update', 'Body 3', 'C', 'SiteC', '工具', 1799000000, 'https://sitec.example/rg', 'Radio Globe adds city search')")
                db.execute("INSERT INTO posts(id, title, body, author, source, topic, published, canonical_url, excerpt) VALUES(4, 'Review: Radio Globe city search works well', 'Body 4', 'D', 'SiteD', '见闻', 1798995000, 'https://sited.example/rg-rev', 'Hands-on with Radio Globe city search')")
                # Same broad topic, different event (must NOT merge)
                db.execute("INSERT INTO posts(id, title, body, author, source, topic, published, canonical_url, excerpt) VALUES(5, 'Weather station build with e-ink', 'Body 5', 'E', 'SiteE', '工具', 1799000000, 'https://sitee.example/w', 'DIY Kindle display')")

            ai_calls: list[dict] = []

            def mock_ai(url, payload, headers):
                user_msg = payload["messages"][-1]["content"]
                ai_calls.append({"user": user_msg})
                if "Radio Globe" in user_msg:
                    return _ok_resp(
                        url,
                        json.dumps(
                            {
                                "same_event": True,
                                "event_title": "Radio Globe 新增城市搜索",
                                "event_summary": "同一更新的公告与评测视角",
                                "angle_a": "公告",
                                "angle_b": "评测",
                            },
                            ensure_ascii=False,
                        ),
                    )
                return _ok_resp(url, json.dumps({"same_event": False}))

            app = create_app(live_dir, now=lambda: clock["ts"], ai_transport=mock_ai, secret_key_path=key_file)
            with TestClient(app) as c:
                _login(c, device="M9Events")
                # AI OFF: deterministic URL grouping works, 0 AI calls.
                r_off = c.post("/v1/events/cluster").json()
                self.assertEqual(r_off["ai_calls"], 0)
                self.assertEqual(r_off["deterministic_merges"], 1)
                self.assertEqual(len(r_off["clusters"]), 1)

                # AI ON: clusters posts 3 & 4 too; folds in recommend, keeps all separate in latest.
                _setup_two_models(c)
                r_on = c.post("/v1/events/cluster").json()
                self.assertEqual(r_on["ai_merges"], 1)
                self.assertEqual(len(r_on["clusters"]), 2)
                rec_ids = [x["id"] for x in c.get("/v1/posts?mode=recommend").json()["items"]]
                latest_ids = [x["id"] for x in c.get("/v1/posts?mode=latest").json()["items"]]
                self.assertEqual(len(rec_ids), 3)  # (1,2), (3,4), (5)
                self.assertEqual(set(latest_ids), {1, 2, 3, 4, 5})

                # Bookmark & mark read post 4, then split its cluster and re-run clustering.
                c.put("/v1/posts/4/state", json={"saved": True, "read": True})
                rg_cluster = next(cl for cl in r_on["clusters"] if {m["post_id"] for m in cl["members"]} == {3, 4})
                split_res = c.post(f"/v1/events/{rg_cluster['cluster_id']}/split", json={}).json()
                self.assertTrue(split_res["ok"])

                # Re-running clustering MUST respect persistent split override!
                ai_calls.clear()
                r_rerun = c.post("/v1/events/cluster").json()
                self.assertEqual(r_rerun["ai_merges"], 0)
                self.assertEqual(len(r_rerun["clusters"]), 1)
                # Saved & read state on post 4 untouched.
                p4 = c.get("/v1/posts/4").json()
                self.assertTrue(p4["saved"])
                self.assertIsNotNone(p4["read_at"])
                # V61 keeps reads out of recommendations. Check the split on both details.
                self.assertIsNone(c.get("/v1/posts/3").json().get("event_cluster"))
                self.assertIsNone(p4.get("event_cluster"))
                rec_after = [x["id"] for x in c.get("/v1/posts?mode=recommend").json()["items"]]
                self.assertIn(3, rec_after)
                self.assertNotIn(4, rec_after)


class TestTranslatedTitlesEverywhere(unittest.TestCase):
    def test_translated_title_returned_across_all_lists_and_search(self):
        clock = {"ts": 1799000000}
        with TemporaryDirectory() as live_dir, TemporaryDirectory() as key_dir:
            _create_phase1_db(live_dir, now_ts=clock["ts"])
            key_file = Path(key_dir) / "master.key"
            app = create_app(live_dir, now=lambda: clock["ts"], secret_key_path=key_file)
            with database(live_dir) as db:
                db.execute(
                    "UPDATE posts SET title='Global Radio City Search', source='Hacker News', published=1799000010, collected=1799000010, reply_count=42, canonical_url='https://rg.example/1' WHERE id=1"
                )
                db.execute(
                    "INSERT INTO posts(id, title, body, author, source, topic, published, collected, canonical_url) VALUES(99, 'Mirror Radio Search', 'Body', 'B', 'Mirror', '见闻', 1799000000, 1799000000, 'https://rg.example/1')"
                )
                db.execute(
                    """INSERT INTO ai_results(
                        post_id, task_type, target_lang, content_hash, rule_version,
                        source_text, result_text, result_json, status,
                        total_segments, completed_segments, input_basis,
                        provider_name, model_id, ledger_id, created_at, updated_at
                    ) VALUES(1, 'title_translate', 'zh-Hans', 'h1', 'title_v1',
                        'Global Radio City Search', '全球电台城市搜索上线', ?, 'ready', 1, 1, 'title',
                        'mock', 'mock-model', NULL, ?, ?)""",
                    (
                        json.dumps(
                            {
                                "original_title": "Global Radio City Search",
                                "translated_title": "全球电台城市搜索上线",
                            },
                            ensure_ascii=False,
                        ),
                        clock["ts"],
                        clock["ts"],
                    ),
                )
                db.execute(
                    "INSERT INTO event_clusters(id, title, summary, lead_post_id, method, window_hours, rule_version, created_at, updated_at) VALUES(10, 'Radio Event', 'Summary', 1, 'deterministic', 72, 'event_v1', ?, ?)",
                    (clock["ts"], clock["ts"]),
                )
                db.execute(
                    "INSERT INTO event_cluster_members(cluster_id, post_id, angle, position, added_at) VALUES(10, 1, '原文', 0, ?), (10, 99, '同链', 1, ?)",
                    (clock["ts"], clock["ts"]),
                )
            with TestClient(app) as c:
                _login(c, device="TitleSync")
                expected = "全球电台城市搜索上线"
                recommended = c.get("/v1/posts?mode=recommend").json()["items"]
                self.assertEqual(next(p for p in recommended if p["id"] == 1)["ai_title"]["translated_title"], expected)
                c.put("/v1/posts/1/state", json={"liked": True, "saved": True, "read": True})
                self.assertNotIn(1, [p["id"] for p in c.get("/v1/posts?mode=recommend").json()["items"]])
                self.assertEqual(c.get("/v1/posts/1").json()["ai_title"]["translated_title"], expected)
                for path, extract in (
                    ("/v1/posts?mode=latest", lambda r: r["items"]),
                    ("/v1/likes", lambda r: r),
                    ("/v1/saves", lambda r: r["items"]),
                    ("/v1/history", lambda r: r),
                    ("/v1/discover/hot?limit=10", lambda r: r["items"]),
                    ("/v1/search?q=全球电台城市搜索", lambda r: r["items"]),
                ):
                    items = extract(c.get(path).json())
                    hit = next((x for x in items if x["id"] == 1), None)
                    self.assertIsNotNone(hit, f"Missing post 1 in {path}")
                    self.assertEqual(hit["ai_title"]["translated_title"], expected, f"Mismatch in {path}")
                ev = c.get("/v1/events/10").json()
                m1 = next(m for m in ev["members"] if m["post_id"] == 1)
                self.assertEqual(m1["translated_title"], expected)


if __name__ == "__main__":
    unittest.main()
