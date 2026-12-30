"""M13 · authenticated timeline, preferences, feedback and blind comparison."""
from collections import Counter
from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi.testclient import TestClient
from server.app import create_app
from server.storage import database
from server.test_m6 import _create_phase1_db, _login

API = "/v1/recommendations"


class Personal(TestCase):
    def setUp(self):
        self.root = self.enterContext(TemporaryDirectory())
        self.now = 1798423200
        _create_phase1_db(self.root, self.now)
        self.c = self.enterContext(TestClient(create_app(self.root, now=lambda: self.now)))
        _login(self.c)
        with database(self.root) as db:
            db.execute("DELETE FROM entries")
            db.execute("DELETE FROM posts")
        self.add(1, "SQLite", "技术", "甲")
        self.add(2, "星空", "天文", "乙")

    def add(self, pid, title, topic, source):
        with database(self.root) as db:
            db.execute("""INSERT INTO posts(id,title,topic,source,body,author,published,collected,reply_count)
                VALUES(?,?,?,?,'实验记录','作者',?,?,?)""", (pid,title,topic,source,self.now,self.now,pid))

    def start(self):
        self.c.put("/v1/interests", json={"choice": "fresh"}).raise_for_status()

    def follow(self, dimension="entity", name="SQLite"):
        self.c.put("/v1/interests/profile", json=dict(dimension=dimension, name=name, strength=90)).raise_for_status()

    def page(self, mode="recommend", **params):
        return self.c.get("/v1/posts", params=dict(mode=mode, **params)).json()

    def ids(self, mode="recommend"):
        return [p["id"] for p in self.page(mode)["items"]]

    def test_follow_wins_only_in_recommend(self):
        self.assertEqual(self.ids(), [2, 1])
        self.start()
        self.follow()
        self.assertEqual(self.ids(), [1, 2])
        for mode in ("latest", "hot"):
            self.assertEqual(self.ids(mode), [2, 1])
        for action in ("disable", "resume", "reset"):
            self.c.put("/v1/interests/control", json={"action": action}).raise_for_status()
            self.assertEqual(self.ids(), [1, 2] if action == "resume" else [2, 1])

    def test_seen_penalty_and_read_exit(self):
        self.start()
        self.c.post(API + "/seen/2").raise_for_status()
        self.assertEqual(self.ids(), [1, 2])
        self.c.put("/v1/posts/1/state", json={"read": True}).raise_for_status()
        self.assertEqual(self.ids(), [2])
        self.assertEqual(self.ids("latest"), [2, 1])

    def pool(self, narrow=False):
        self.start()
        names = ["SQLite"] if narrow else ["SQLite", "Python", "Docker", "NASA", "Figma"]
        for name in names:
            self.follow("entity", name)
        for i in range(3, 63):
            channel = ("编程", "美术", "地理", "建筑", "气候")[i % 5]
            self.add(i, (names[i % len(names)] + " " if i < 23 else "") + str(i),
                     channel if i < 23 or i >= 43 else "技术", f"源{i % 7}")
        self.follow()
        self.follow("channel", "技术")

    def twenty(self):
        first = self.page()
        return first["items"] + self.page(cursor=first["next"])["items"]

    def test_balanced_pages(self):
        self.pool()
        posts = self.twenty()
        self.assertEqual(Counter(p["recommendation"]["bucket"] for p in posts),
                         {"known": 12, "related": 5, "new": 3})

    def test_styles_and_diversity(self):
        self.pool()
        for style, expected in [("focused", [16,3,1]), ("explore", [8,6,6])]:
            self.c.put(API, json={"style": style}).raise_for_status()
            posts = self.twenty()
            counts = Counter(p["recommendation"]["bucket"] for p in posts)
            self.assertEqual([counts[k] for k in ("known","related","new")], expected)
            for i in (0,10):
                page = posts[i:i+10]
                self.assertGreaterEqual(len({p["source"] for p in page}), 4)
            for i in range(18):
                self.assertGreaterEqual(len({p["source"] for p in posts[i:i+3]}), 2)

    def test_diversity_beats_excess_demand_and_records_shortages(self):
        self.pool(narrow=True)
        self.c.put(API, json={"style": "focused"}).raise_for_status()
        posts = self.twenty()
        for start in (0, 10):
            topics = Counter(p["recommendation"]["topic"] for p in posts[start:start+10])
            self.assertLessEqual(max(topics.values()), 4)
        self.assertTrue(any(p["recommendation"]["relaxed"] for p in posts))

    def test_custom_and_snapshot(self):
        self.pool()
        value = dict(style="custom", custom=[50,30,20])
        self.assertEqual(self.c.put(API, json=dict(style="custom", custom=[50,30,21])).status_code, 422)
        self.c.put(API, json=value).raise_for_status()
        self.assertEqual(self.c.get(API).json()["custom"], [50,30,20])
        before = self.twenty()
        first = self.page()
        self.add(99, "Python", "技术", "新增")
        second = self.page(cursor=first["next"])
        self.assertEqual(first["items"] + second["items"], before)
        self.assertEqual(Counter(p["recommendation"]["bucket"] for p in before),
                         {"known": 10, "related": 6, "new": 4})

    def feedback(self, pid, action):
        result = self.c.post(API + "/feedback", json=dict(post_id=pid, action=action))
        result.raise_for_status()
        return result.json()

    def test_block_survives_old_cursor_and_keeps_direct_access(self):
        self.pool()
        self.c.put("/v1/posts/1/state", json={"saved": True}).raise_for_status()
        first = self.page()
        post = first["items"][0]
        self.follow("source", post["source"])
        entry = self.feedback(post["id"], "block_source")
        for page in (self.page(), self.page(cursor=first["next"])):
            self.assertNotIn(post["source"], [p["source"] for p in page["items"]])
        self.assertIn(post["id"], [p["id"] for p in self.c.get("/v1/search?q=" + post["title"]).json()["items"]])
        self.c.delete(API + "/feedback/" + str(entry["id"])).raise_for_status()
        self.assertIn(post["source"], [p["source"] for p in self.page()["items"]])

    def test_preference_correction_decays_and_is_separate_from_quality(self):
        self.start()
        self.feedback(1, "more")
        self.assertEqual(self.ids(), [1,2])
        self.feedback(1, "less")
        self.feedback(1, "quality")
        self.assertEqual(self.ids(), [2,1])
        def correction():
            return self.page()["items"][-1]["recommendation"]["correction"]
        self.assertEqual(correction(), -10)
        self.now += 7*86400
        self.assertEqual(correction(), -5)
        entries = self.c.get(API + "/feedback").json()
        self.assertEqual({e["action"] for e in entries}, {"less", "quality"})

    def test_independent_blocks_override_follow_and_survive_reset(self):
        self.add(3, "MySQL", "技术", "乙")
        self.start()
        self.follow()
        self.c.put("/v1/posts/1/state", json={"saved": True}).raise_for_status()
        topic = self.feedback(1, "block_topic")
        self.feedback(1, "block_source")
        self.c.put("/v1/interests/control", json={"action": "reset"}).raise_for_status()
        self.assertEqual(self.ids(), [2])
        self.assertEqual(self.ids("latest"), [3,2,1])
        self.assertIn(1, [p["id"] for p in self.c.get("/v1/saves").json()["items"]])
        self.c.delete(API + "/feedback/" + str(topic["id"])).raise_for_status()
        self.assertEqual(self.ids(), [3,2])

    def test_blind_comparison_is_frozen_and_read_only_for_learning(self):
        self.pool()
        before = self.twenty()
        stats = self.c.get("/v1/stats").json()
        blind = self.c.post(API + "/comparisons").json()
        self.assertNotIn("groups", blind)
        ids = [p["id"] for p in blind["items"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(set(p) == {"id", "title", "source", "excerpt"} for p in blind["items"]))
        self.assertEqual(self.twenty(), before)
        self.assertEqual(self.c.get("/v1/stats").json(), stats)
        self.add(99, "Python", "技术", "新来源")
        url = API + "/comparisons/" + blind["sample"]
        ratings = {str(i): i % 2 == 0 for i in ids}
        result = self.c.put(url, json=ratings).json()
        self.assertEqual(result["groups"]["timeline"]["ids"], list(range(62,52,-1)))
        self.assertEqual(result["groups"]["personal"]["ids"], [p["id"] for p in before[:10]])
        self.assertEqual(result["groups"]["timeline"]["worth"], 5)
        for group in ("personal","generic","timeline"):
            self.assertEqual(result["groups"][group]["count"], 10)
        self.c.put("/v1/ai/settings", json={"enabled": False}).raise_for_status()
        self.assertEqual(self.c.put(url, json=ratings).json(), result)

    def test_secondary_topic_cannot_bypass_a_block(self):
        self.add(3, "Python SQLite", "技术", "丙")
        self.feedback(1, "block_topic")
        self.assertEqual(self.ids(), [2])

    def test_cold_diversity_with_far_candidates(self):
        for i in range(3, 145):
            self.add(i, "SQLite" if i >= 10 else ("Docker" if i == 3 else "Python"), f"栏目{i}", f"源{i}")
        topics = Counter(p["recommendation"]["topic"] for p in self.page()["items"])
        self.assertLessEqual(max(topics.values()), 4)

    def test_cold_reader_also_excludes_explicit_reads(self):
        self.c.put("/v1/posts/2/state", json={"read": True}).raise_for_status()
        self.assertEqual(self.ids(), [1])

    def test_explanation_records_actual_quality(self):
        score = self.c.post("/v1/posts/1/ai/score").json()
        item = next(p for p in self.page()["items"] if p["id"] == 1)
        self.assertEqual(item["recommendation"]["quality"], score["tier_label"])
        self.assertEqual(item["recommendation"]["qualityReason"], score["reason"])

    def test_valid_session_but_not_preview_exits_recommendations(self):
        self.start()
        self.c.put("/v1/posts/1/state", json={"read": True, "preview": True}).raise_for_status()
        self.assertIn(1, self.ids())
        self.c.put("/v1/reading-sessions/50000000-0000-4000-8000-000000000001",
                   json=dict(post_id=1, active_ms=5000, scene="recommend", progress=30)).raise_for_status()
        self.assertNotIn(1, self.ids())

    def test_event_summary_cannot_reveal_a_blocked_member(self):
        with database(self.root) as db:
            db.execute("""INSERT INTO event_clusters(id,title,summary,lead_post_id,method,window_hours,
                rule_version,created_at,updated_at) VALUES(10,'同一事件','两家报道',1,'deterministic',72,'event_v1',1,1)""")
            db.executemany("INSERT INTO event_cluster_members(cluster_id,post_id,angle,position,added_at) VALUES(10,?,'原文',?,1)",
                           [(1,0), (2,1)])
        self.feedback(1, "block_source")
        self.assertIsNone(self.page()["items"][0].get("event_cluster"))
        self.assertEqual(self.page("latest")["items"][0]["event_cluster"]["member_count"], 2)

    def test_short_sample_uses_actual_denominators_and_requires_all_votes(self):
        blind = self.c.post(API + "/comparisons").json()
        path = API + "/comparisons/" + blind["sample"]
        self.assertEqual(self.c.put(path, json={"1": True}).status_code, 422)
        result = self.c.put(path, json={"1": True, "2": False}).json()
        for group in result["groups"].values():
            self.assertEqual((group["count"], group["missing"], group["worth"], group["sources"]), (2,8,1,2))

    def test_hiding_channel_also_invalidates_issued_recommendation_page(self):
        self.pool()
        first = self.page()
        self.c.put("/v1/preferences/topic", json={"topic": "技术", "hidden": True}).raise_for_status()
        self.assertNotIn("技术", [r["topic"] for r in self.page(cursor=first["next"])["items"]])

    def test_ranking_does_not_restore_feedback_when_personalization_disabled(self):
        self.start()
        self.feedback(1, "more")
        self.c.put("/v1/interests/control", json={"action": "disable"}).raise_for_status()
        self.assertEqual(self.ids(), [2, 1])
        self.c.post(API + "/seen/2").raise_for_status()
        self.c.put("/v1/interests/control", json={"action": "reset"}).raise_for_status()
        self.c.put("/v1/interests/control", json={"action": "resume"}).raise_for_status()
        self.assertEqual(self.ids(), [2, 1])
        self.assertEqual(self.c.get(API + "/feedback").json(), [])

    def test_private_endpoints_require_a_live_session(self):
        self.c.delete("/v1/sessions/current").raise_for_status()
        for path in ("", "/feedback"):
            self.assertEqual(self.c.get(API + path).status_code, 401)
        for path in ("/comparisons", "/seen/1"):
            self.assertEqual(self.c.post(API + path).status_code, 401)

    def test_repeat_first_page_reuses_snapshot_until_write_or_expiry(self):
        self.pool()
        first = self.page()
        self.assertEqual(self.page()["next"], first["next"])
        self.add(99, "Swift", "开发", "新来源")
        updated = self.page()
        self.assertEqual(updated["snapshot"], 99)
        self.now += 31
        self.assertNotEqual(self.page()["next"], updated["next"])

    def test_reclassify_edited_articles_before_filtering(self):
        self.start()
        self.follow()
        self.assertEqual(self.ids(), [1, 2])
        with database(self.root) as db:
            db.execute("UPDATE posts SET title='新闻' WHERE id=1")
            db.execute("UPDATE posts SET body='SQLite' WHERE id=2")
        self.assertEqual(self.ids(), [2, 1])
        with database(self.root) as db:
            db.execute("UPDATE posts SET body='SQLite 限时优惠' WHERE id=2")
        self.assertEqual(self.ids(), [1])
        with database(self.root) as db:
            db.execute("""INSERT INTO post_scores(post_id,content_hash,tags_json,created_at,updated_at)
                          VALUES(2,'score','["报道"]',1,1)""")
        self.assertEqual(self.page()["items"][0]["recommendation"]["topic"], "报道")
        with database(self.root) as db:
            db.execute("""UPDATE post_scores SET tags_json='["存储"]' WHERE post_id=2""")
        self.assertEqual(self.page()["items"][0]["recommendation"]["topic"], "存储")
        self.feedback(2, "block_topic")
        self.assertEqual(self.ids(), [1])
        with database(self.root) as db:
            db.execute("UPDATE posts SET topic='存储' WHERE id=1")
        self.assertEqual(self.ids(), [])
