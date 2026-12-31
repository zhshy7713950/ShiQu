"""Discovery through authenticated HTTP on an upgraded disposable library."""
from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi.testclient import TestClient

from server.app import create_app
from server.storage import database
from server.test_m6 import _create_phase1_db, _login


class Discovery(TestCase):
    def setUp(self):
        self.root = self.enterContext(TemporaryDirectory())
        self.now = 1798423200
        _create_phase1_db(self.root, self.now)
        self.c = self.enterContext(TestClient(create_app(self.root, now=lambda: self.now)))
        _login(self.c)
        with database(self.root) as db:
            db.execute("DELETE FROM entries WHERE post>6")
            db.execute("DELETE FROM posts WHERE id>6")
            for pid, name in enumerate("技术 科技 生活 人文 讨论 科学".split(), 1):
                db.execute("UPDATE posts SET topic=? WHERE id=?", (name, pid))
        self.c.put("/v1/interests", json={"choice": "fresh"}).raise_for_status()

    def draw(self, mode="roam"):
        response = self.c.post("/v1/discover/" + mode)
        response.raise_for_status()
        return [item["id"] for item in response.json()["items"]]

    def block(self, pid):
        self.c.post("/v1/recommendations/feedback",
                    json={"post_id": pid, "action": "block_topic"}).raise_for_status()

    def test_one_stranger_then_empty(self):
        self.c.put("/v1/posts/1/state", json={"read": True}).raise_for_status()
        self.block(2)
        self.c.put("/v1/interests/profile", json={
            "dimension": "channel", "name": "生活", "strength": 90}).raise_for_status()
        with database(self.root) as db:
            db.execute("DELETE FROM entries WHERE post=4")
            db.execute("INSERT INTO event_clusters(id,title,created_at,updated_at) VALUES(1,'新闻',1,1)")
            db.executemany("INSERT INTO event_cluster_members(cluster_id,post_id,added_at) VALUES(1,?,1)",
                           [(1,), (5,)])
        self.assertEqual(self.draw(), [6])
        self.assertEqual(self.draw(), [])

        # Only the familiar channel remains eligible when explicitly requested.
        self.assertEqual(self.draw("roam?include_familiar=true"), [3])
        self.assertEqual(self.draw("roam?include_familiar=true"), [])

    def test_cold_channel_preserves_recommendation_cursor(self):
        with database(self.root) as db:
            db.executemany("""INSERT INTO posts(id,title,topic,source,body,author,published)
                VALUES(?,'sample','other','local','body','a',1)""", [(n,) for n in range(7, 32)])

        def page(**params):
            return self.c.get("/v1/posts", params=dict(mode="recommend", **params)).json()
        cursor = page()["next"]
        self.assertTrue(cursor)
        before = page(cursor=cursor)
        first, = self.draw("channel")
        self.assertNotIn(first, self.draw("channel"))
        self.assertEqual(before["items"], page(cursor=cursor)["items"])
        self.c.post("/v1/recommendations/feedback",
                    json={"post_id": 1, "action": "block_source"}).raise_for_status()
        self.assertEqual(self.draw("channel"), [])

    def test_daily_box_revalidates_without_refilling(self):
        box = self.draw("box")
        self.assertEqual(len(set(box)), 5)
        self.c.put(f"/v1/posts/{box[1]}/state", json={"read": True}).raise_for_status()
        self.assertEqual(self.draw("box"), box)
        self.block(box[0])
        self.assertEqual(self.draw("box"), box[1:])
        self.assertEqual(self.c.get(f"/v1/posts/{box[0]}?explore=true").status_code, 404)
        self.assertEqual(self.c.get(f"/v1/posts/{box[0]}").status_code, 200)
        with database(self.root) as db:
            db.execute("UPDATE sources SET enabled=0")
        self.assertEqual(self.draw("box"), [])

    def test_exploration_credit_and_normal_visit(self):
        from uuid import uuid4

        def visit(scene, ms, progress):
            self.c.put(f"/v1/reading-sessions/{uuid4()}", json=dict(
                post_id=1, scene=scene, active_ms=ms, progress=progress)).raise_for_status()
            return self.c.get("/v1/interests/signals/1").json()["total"]

        self.assertEqual(visit("explore", 30000, 80), 0)
        self.assertEqual(visit("explore", 30001, 81), 1.5)
        profile = self.c.get("/v1/interests/profile").json()["items"]
        self.assertEqual(next(i["score"] for i in profile if i["name"] == "技术"), 1.5)
        self.assertEqual(self.c.get("/v1/reading-sessions?post_id=1").json()["latest"]["scene"], "explore")
        self.assertEqual(visit("latest", 30001, 81), 5.5)
        self.assertEqual(visit("explore", 31000, 90), 5.5)
        self.c.put("/v1/posts/1/state", json={"saved": True, "liked": True}).raise_for_status()
        self.assertEqual(visit("explore", 31000, 90), 23.5)
        self.c.put("/v1/interests/control", json={"action": "pause"}).raise_for_status()
        self.assertEqual(visit("explore", 31000, 90), 23.5)

    def test_regroup_after_drawing(self):
        box = self.draw("box")
        with database(self.root) as db:
            db.execute("INSERT INTO event_clusters(id,title,created_at,updated_at) VALUES(1,'新闻',1,1)")
            db.executemany("INSERT INTO event_cluster_members(cluster_id,post_id,added_at) VALUES(1,?,1)",
                           [(pid,) for pid in box[:2]])
        self.assertEqual(self.draw("box"), box[:1] + box[2:])

    def test_map_only_offers_other_eligible_channels(self):
        self.block(1)
        page = self.c.post("/v1/discover/channel").json()
        current = page["items"][0]["topic"]
        self.assertEqual(set(page["stations"]), {"科技", "生活", "人文", "讨论", "科学"} - {current})
        target = page["stations"][0]
        result = self.c.post("/v1/discover/channel", params={"topic": target}).json()
        self.assertEqual([item["topic"] for item in result["items"]], [target])

    def test_five_distinct_subtopics_within_one_channel(self):
        with database(self.root) as db:
            db.executemany("UPDATE posts SET topic='资讯', title=? WHERE id=?",
                           [(t, i) for i, t in enumerate(("SQLite", "MySQL", "Python", "NASA", "Figma", "iOS"), 1)])
        box = self.draw("box")
        self.assertEqual(len(box), 5)
        self.assertTrue({3, 4, 5, 6}.issubset(box))

    def test_draw_window_and_empty_channel(self):
        for pid in range(1, 6):
            self.block(pid)
        self.assertEqual(self.c.post("/v1/discover/channel", params={"topic": "技术"}).json()["items"], [])
        self.assertEqual(self.draw(), [6])
        self.now += 86399
        self.assertEqual(self.draw("box"), [])
        self.now += 1
        self.assertEqual(self.draw("box"), [6])
