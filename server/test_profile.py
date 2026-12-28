"""V56–59, via the same authenticated API as the phone."""
from tempfile import TemporaryDirectory
from unittest import TestCase
from uuid import uuid4

from fastapi.testclient import TestClient

from server.app import create_app
from server.storage import database
from server.test_m6 import _create_phase1_db, _login

BASE = "/v1/interests"
DAY = 86400


class ProfileTests(TestCase):
    def setUp(self):
        self.root = self.enterContext(TemporaryDirectory())
        self.now = 1798423200
        _create_phase1_db(self.root, self.now - 40 * DAY)
        self.restart()
        self.c.put(BASE, json={"choice": "fresh"}).raise_for_status()

    def restart(self):
        self.c = self.enterContext(TestClient(create_app(self.root, now=lambda: self.now)))
        _login(self.c)

    def state(self, post, **fields):
        self.c.put(f"/v1/posts/{post}/state", json=fields).raise_for_status()

    def read(self, post, ms=3000, progress=0, shared=False, key=None, scene="latest"):
        self.c.put(f"/v1/reading-sessions/{key or uuid4()}", json=dict(
            post_id=post, active_ms=ms, scene=scene, progress=progress, shared=shared
        )).raise_for_status()

    def score(self, post):
        response = self.c.get(f"{BASE}/signals/{post}")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_save_beats_open(self):
        self.state(4, saved=True)
        self.read(6)
        self.assertEqual(self.score(4)["total"], 10)
        self.assertEqual(self.score(6)["total"], 0.5)

    def test_strict_thresholds_repeat_cap_and_reversals(self):
        key = uuid4()
        for _ in range(3):
            self.read(4, 30000, 80, key=key)
        self.assertEqual(self.score(4)["points"], {"read": 0.5})
        self.read(4, 30001, 81, key=key)
        self.assertEqual(self.score(4)["total"], 5.5)
        self.read(4, 0, shared=True)
        self.state(4, liked=True, saved=True)
        for _ in range(4):
            self.read(4, 61000, 95)
        self.assertEqual(self.score(4), {
            "points": {"saved": 10, "liked": 8, "shared": 5, "reread": 4,
                       "progress": 3, "duration": 2, "read": 0.5},
            "total": 30.5
        })
        self.state(4, saved=False, liked=False)
        self.assertEqual(self.score(4)["total"], 12.5)

    def test_import_respects_existing_state_and_undo(self):
        root = self.enterContext(TemporaryDirectory())
        _create_phase1_db(root, self.now)
        self.root = root
        self.restart()
        self.c.put(BASE, json={"choice": "import"}).raise_for_status()
        self.assertEqual(self.score(15)["total"], 18.5)
        self.state(15, saved=False, liked=False)
        self.restart()
        self.assertEqual(self.score(15)["total"], 0.5)

    def items(self):
        response = self.c.get(BASE + "/profile")
        response.raise_for_status()
        return {(item["dimension"], item["name"]): item for item in response.json()["items"]}

    def follow(self, name="摄影"):
        self.c.put(BASE + "/profile", json=dict(dimension="topic", name=name, strength=85)).raise_for_status()

    def test_four_dimensions_decay_and_expire_but_follow_stays(self):
        self.follow()
        self.c.put("/v1/preferences/topic", json={"topic": "太空", "hidden": True}).raise_for_status()
        self.state(15, saved=False)
        self.state(15, saved=True)
        items = self.items()
        for key in [("channel", "太空"), ("topic", "数据库"), ("entity", "SQLite"), ("source", "ExampleEng")]:
            item = items[key]
            self.assertFalse(item["manual"])
            self.assertEqual(item["basis"], {"saved": 1})
            self.assertEqual(item["score"], 10)
        self.now += DAY
        item = self.items()["entity", "SQLite"]
        self.assertEqual(item["day"], 0)
        self.assertAlmostEqual(item["score"], 8.7524, places=3)
        self.now += 13 * DAY
        item = self.items()["entity", "SQLite"]
        self.assertEqual(item["recent"], 0)
        self.assertAlmostEqual(item["score"], 5.5333, places=3)
        self.now += 166 * DAY
        self.restart()
        self.assertEqual(self.c.get("/v1/preferences").json()["hidden_topics"], ["太空"])
        self.assertEqual(list(self.items()), [("topic", "摄影")])
        self.assertEqual(self.items()["topic", "摄影"]["strength"], 85)

    def test_delete_one_dimension_survives_restart_and_allows_new_evidence(self):
        self.state(4, liked=True)
        key = ("channel", "技术")
        self.assertIn(key, self.items())
        self.c.request("DELETE", BASE + "/profile", json=dict(dimension="channel", name="技术")).raise_for_status()
        self.restart()
        self.assertNotIn(key, self.items())
        self.state(4, liked=True)
        self.assertNotIn(key, self.items())
        self.assertIn(("source", "ExampleEng"), self.items())
        self.state(4, saved=True)
        self.assertEqual(self.items()[key]["basis"], {"saved": 1})

    def control(self, action):
        result = self.c.put(BASE + "/control", json={"action": action})
        result.raise_for_status()
        return result.json()

    def top(self):
        return self.c.get("/v1/posts?mode=recommend").json()["items"][0]["id"]

    def test_pause_disable_and_reset_never_replay_legacy_preferences(self):
        self.assertEqual(self.top(), 15)
        self.state(4, liked=True)
        self.assertEqual(self.top(), 14)
        self.control("pause")
        self.state(6, saved=True)
        self.read(6, 60000, 95)
        self.assertEqual(self.top(), 14)
        self.control("disable")
        self.assertEqual(self.top(), 15)
        self.state(8, liked=True)
        self.control("resume")
        self.assertEqual(self.score(6)["total"], 0)
        self.assertEqual(self.score(8)["total"], 0)
        self.assertEqual(self.top(), 14)
        self.follow()
        self.c.put("/v1/preferences/topic", json={"topic": "科学", "hidden": True}).raise_for_status()
        before = self.c.get("/v1/stats").json()
        self.control("reset")
        self.restart()
        self.assertEqual(self.top(), 15)
        self.assertEqual(self.c.get("/v1/stats").json(), before)
        self.assertEqual(self.c.get("/v1/preferences").json()["hidden_topics"], ["科学"])
        self.assertEqual(list(self.items()), [("topic", "摄影")])
        self.read(10)
        self.assertEqual(self.top(), 14)

    def test_export_clear_and_revocation(self):
        self.follow()
        self.read(4, 35000, 90)
        self.state(4, saved=True)
        export = BASE + "/export"
        result = self.c.get(export)
        self.assertEqual(result.status_code, 200)
        self.assertIn("摄影", result.text)
        self.assertIn("收藏", result.text)
        self.assertNotIn("private-marker-body", result.text)
        self.control("clear")
        self.assertEqual(self.score(4)["total"], 0)
        self.assertEqual(self.c.get("/v1/reading-sessions?post_id=4").json()["count"], 0)
        self.assertIn(("topic", "摄影"), self.items())
        self.assertEqual(self.c.get("/v1/stats").json()["saved"], 3)
        self.c.delete("/v1/sessions/current").raise_for_status()
        for url in (BASE + "/profile", export, BASE + "/signals/4"):
            self.assertEqual(self.c.get(url).status_code, 401)

    def test_a_new_visit_after_forgetting_can_relearn_but_a_retry_cannot(self):
        old = uuid4()
        self.read(4, key=old)
        self.read(4)
        self.c.request("DELETE", BASE + "/profile", json=dict(dimension="channel", name="技术")).raise_for_status()
        self.read(4, key=old)
        self.assertNotIn(("channel", "技术"), self.items())
        self.read(4)
        self.assertIn(("channel", "技术"), self.items())

    def test_week_month_midnight_and_unknown_duration(self):
        def stats(days=7):
            result = self.c.get(f"/v1/reading-stats?days={days}")
            result.raise_for_status()
            return result.json()

        self.assertIsNone(stats()["saved"])
        self.assertIsNone(stats()["active_ms"])
        self.state(3, read=True)
        self.assertEqual(stats()["count"], 1)
        self.assertIsNone(stats()["active_ms"])
        self.now += 8 * DAY
        self.now = (self.now + 28800) // DAY * DAY - 28800 + DAY - 1
        visit = uuid4()
        self.read(4, key=visit)
        self.now += 3
        self.read(4, 5000, key=visit)
        self.read(5, 0, shared=True)
        self.read(7, 5000)
        self.state(4, saved=True)
        week = stats()
        self.assertEqual((week["count"], week["saved"], week["active_ms"]), (2, 50, 10000))
        self.assertEqual(week["calendar"][-2:], [1, 1])
        self.assertEqual(sum(week["daily"]), 2)
        self.assertEqual(week["times"][-2:], [5000, 5000])
        self.assertEqual(week["sources"], {"ExampleEng": 2})
        self.assertEqual(week["topics"], {"太空": 1, "技术": 1})
        self.assertEqual(week["previous"], {"太空": 1})
        self.assertEqual(week["unfamiliar"], 50)
        self.assertEqual(stats(30)["count"], 3)
        self.assertIsNone(stats(30)["active_ms"])
        self.assertEqual(self.c.get("/v1/reading-stats?days=0").status_code, 422)


    def test_late_delivery_cannot_undo_pause_reset_or_clear(self):
        key = uuid4()
        self.control("pause")
        self.read(6, key=key)
        self.control("resume")
        self.read(6, key=key)
        self.assertEqual(self.score(6)["total"], 0)
        for action in ("reset", "clear"):
            key = uuid4()
            self.read(6, key=key)
            self.control(action)
            self.restart()
            self.read(6, key=key)
            self.assertEqual(self.score(6)["total"], 0)


    def test_upgrade_pre_signals_database_once(self):
        self.root = self.enterContext(TemporaryDirectory())
        _create_phase1_db(self.root, self.now - DAY)
        self.restart()
        self.c.put(BASE, json={"choice": "import"}).raise_for_status()
        self.now += 1
        self.state(4, liked=True)
        self.state(15, saved=False)
        self.read(6, 31000)
        # Recreate the V55 schema using public writes for all user data.
        with database(self.root) as db:
            db.execute("DROP TABLE learning_signals")
        self.restart()
        self.assertEqual(self.score(15)["total"], 8.5)
        self.assertEqual(self.score(4)["total"], 8)
        self.assertEqual(self.score(6)["total"], 2.5)
        self.control("reset")
        self.restart()
        self.assertEqual(self.items(), {})


    def test_retention_drops_body_but_keeps_local_windows(self):
        self.read(4)
        self.state(4, liked=True)
        self.now += 31 * DAY
        self.restart()
        self.c.delete("/v1/storage/expired").raise_for_status()
        self.restart()
        self.assertIn(("channel", "技术"), self.items())

        def calendar():
            return self.c.get("/v1/reading-stats").json()["calendar"]

        self.assertEqual(calendar()[-32], 1)
        self.now += 149 * DAY
        self.restart()
        self.assertEqual(self.items(), {})
        self.assertEqual(calendar()[-181], 1)
        self.control("clear")
        self.assertEqual(calendar()[-181], 0)  # Legacy history remains.


    def test_new_read_after_deletion_is_independent_of_prior_deep_reads(self):
        self.read(4, 60000, 90)
        self.read(4, 60000, 90)
        self.c.request("DELETE", BASE + "/profile", json=dict(dimension="channel", name="技术")).raise_for_status()
        self.read(4)
        channel = self.items()["channel", "技术"]
        self.assertEqual(channel["score"], 0.5)
        self.read(4)
        self.assertEqual(self.items()["channel", "技术"]["score"], 4.5)


    def test_disabled_mode_cannot_be_overwritten_by_stale_pause(self):
        self.state(4, liked=True)
        self.control("disable")
        self.assertEqual(self.c.put(BASE + "/control", json={"action": "pause"}).status_code, 409)
        self.assertEqual(self.top(), 15)
        self.control("reset")
        self.assertEqual(self.c.get(BASE + "/profile").json()["mode"], "disabled")


    def test_upgrade_fresh_choice_does_not_guess_same_second_old_actions(self):
        self.root = self.enterContext(TemporaryDirectory())
        _create_phase1_db(self.root, self.now)
        self.restart()
        self.c.put(BASE, json={"choice": "fresh"}).raise_for_status()
        with database(self.root) as db:
            db.execute("DROP TABLE learning_signals")
        self.restart()
        self.assertEqual(self.score(15)["total"], 0)
