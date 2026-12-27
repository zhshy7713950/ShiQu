"""V55: all observations via the authenticated HTTP API."""
from tempfile import TemporaryDirectory
from unittest import TestCase
from uuid import uuid4

from fastapi.testclient import TestClient

from server.app import create_app
from server.test_m12 import NOW
from server.test_m6 import _create_phase1_db, _login

API = "/v1/reading-sessions"


class ReadingTests(TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        _create_phase1_db(root, NOW - 40 * 86400)
        self.client = self.enterContext(TestClient(create_app(root, now=lambda: NOW)))
        _login(self.client)

    def enable(self):
        self.client.put("/v1/interests", json={"choice": "fresh"}).raise_for_status()

    def report(self, key, ms, post=4, scene="latest", **extra):
        return self.client.put(f"{API}/{key}", json=dict(
            post_id=post, active_ms=ms, scene=scene, **extra
        ))

    def stats(self):
        result = self.client.get(API, params={"post_id": 4})
        result.raise_for_status()
        return result.json()

    def test_foreground_snapshots_are_cumulative_and_keep_furthest_progress(self):
        self.enable()
        key = uuid4()
        for ms, progress in [(20000, 45), (31000, 86), (31000, 86), (20000, 45)]:
            self.report(key, ms, scene="edition", progress=progress).raise_for_status()
        stats = self.stats()
        self.assertEqual((stats["count"], stats["active_ms"]), (1, 31000))
        self.assertEqual(stats["latest"]["scene"], "edition")
        self.assertEqual(stats["latest"]["progress"], 86)

    def test_quick_exit_does_not_count_and_only_new_valid_visits_are_rereads(self):
        self.enable()
        self.report(uuid4(), 2999, progress=100).raise_for_status()
        self.assertEqual(self.stats()["count"], 0)
        key = uuid4()
        self.report(key, 3000).raise_for_status()
        self.report(key, 4000).raise_for_status()
        self.assertEqual(self.stats()["rereads"], 0)
        self.report(uuid4(), 5000, scene="history").raise_for_status()
        stats = self.stats()
        self.assertEqual((stats["count"], stats["rereads"], stats["active_ms"]), (2, 1, 9000))

    def test_successful_share_without_open_is_not_a_read_or_reread(self):
        self.enable()
        key = uuid4()
        self.report(key, 0, shared=False).raise_for_status()
        for _ in range(2):
            self.report(key, 0, shared=True).raise_for_status()
        stats = self.stats()
        self.assertEqual((stats["shares"], stats["count"], stats["active_ms"]), (1, 0, 0))
        self.assertIsNone(stats["latest"])
        self.report(uuid4(), 5000).raise_for_status()
        self.assertEqual(self.stats()["rereads"], 0)

    def test_visit_identity_cannot_be_reassigned(self):
        self.enable()
        key = uuid4()
        self.report(key, 5000).raise_for_status()
        self.assertEqual(self.report(key, 7500, post=5).status_code, 409)
        self.assertEqual(self.report(key, 8000, scene="hot").status_code, 409)
        self.assertEqual(self.stats()["active_ms"], 5000)

    def test_no_choice_invalid_payload_and_revoked_session_leave_no_data(self):
        self.assertFalse(self.report(uuid4(), 5000).json()["recorded"])
        self.enable()
        self.assertEqual(self.report(uuid4(), 10000, progress=101).status_code, 422)
        self.assertEqual(self.report(uuid4(), 10000, scene="bad").status_code, 422)
        self.assertEqual(self.stats()["count"], 0)
        self.client.delete("/v1/sessions/current").raise_for_status()
        self.assertEqual(self.report(uuid4(), 4000).status_code, 401)
        self.assertEqual(self.client.get(API, params={"post_id": 4}).status_code, 401)

    def test_history_marker_alone_does_not_boost_recommendations_after_opt_in(self):
        self.enable()

        def top():
            page = self.client.get("/v1/posts?mode=recommend")
            page.raise_for_status()
            return page.json()["items"][0]["id"]

        self.assertEqual(top(), 15)
        self.client.put("/v1/posts/4/state", json={"read": True}).raise_for_status()
        self.report(uuid4(), 500).raise_for_status()
        self.assertEqual(top(), 15)
        self.report(uuid4(), 5000).raise_for_status()
        self.assertEqual(top(), 14)

    def test_before_choice_quick_exit_is_history_only_even_after_import(self):
        for post in (4, 6):
            self.client.put(f"/v1/posts/{post}/state",
                            json={"read": True, "preview": True}).raise_for_status()
        self.assertEqual(self.client.get("/v1/stats").json()["read"], 3)
        self.assertEqual(self.client.get("/v1/posts?mode=recommend").json()["items"][0]["id"], 15)
        self.report(uuid4(), 4000, post=6).raise_for_status()
        choice = self.client.put("/v1/interests", json={"choice": "import"}).json()
        self.assertEqual(choice["imported"]["read"], 1)
        self.assertEqual(self.stats()["count"], 0)
