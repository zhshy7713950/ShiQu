"""V54 · Synthetic library, fixed clock, authenticated user-visible results."""
import unittest
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from server.app import create_app
from server.storage import database
from server.test_m6 import _create_phase1_db, _login

NOW = 1798362000
DAY = 86400
PROFILE = "/v1/interests"


def make_sample(root):
    _create_phase1_db(root, NOW - 40 * DAY)
    with database(root) as db:
        db.executemany("INSERT INTO read_history(post_id,read_at) VALUES (?, ?)", [
            (1, NOW - 30 * DAY), (2, NOW - 30 * DAY - 1), (3, NOW - DAY)
        ])


def library_ids(client):
    def get(path):
        response = client.get(path)
        response.raise_for_status()
        return response.json()

    return {
        "history": [item["id"] for item in get("/v1/history")],
        "saved": [item["id"] for item in get("/v1/saves")["items"]],
        "liked": [item["id"] for item in get("/v1/likes")],
    }


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        self.root = self.enterContext(TemporaryDirectory())
        make_sample(self.root)
        with TestClient(create_app(self.root, now=lambda: NOW)) as old:
            self.token = _login(old)
            self.cursor = old.get("/v1/posts").json()["next"]

    def restart(self):
        client = TestClient(create_app(self.root, now=lambda: NOW))
        client.headers["Authorization"] = f"Bearer {self.token}"
        return client

    def test_no_learning_before_choice_across_two_starts(self):
        for _ in range(2):
            with self.restart() as c:
                response = c.get(PROFILE)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), {
                    "choice": None, "imported": {"read": 0, "liked": 0, "saved": 0}
                })
                self.assertEqual(c.get("/v1/stats").json(), {"read": 4, "liked": 1, "saved": 2})
                page = c.get("/v1/posts", params={"cursor": self.cursor}).json()
                self.assertEqual([p["id"] for p in page["items"]], [5, 4, 3, 2, 1])

    def test_import_once_includes_old_likes_and_saves_but_only_recent_reads(self):
        expected = {"choice": "import", "imported": {"read": 2, "liked": 1, "saved": 2}}
        with self.restart() as c:
            response = c.put(PROFILE, json={"choice": "import"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), expected)
            c.put("/v1/posts/4/state", json={"read": True}).raise_for_status()
        with self.restart() as c:
            self.assertEqual(c.put(PROFILE, json={"choice": "import"}).json(), expected)
            self.assertEqual(c.get(PROFILE).json(), expected)
            self.assertEqual(c.get("/v1/stats").json(), {"read": 5, "liked": 1, "saved": 2})

    def test_start_fresh_preserves_library_and_rejects_later_import(self):
        with self.restart() as c:
            before = library_ids(c)
            self.assertEqual(before, {"history": [3, 1, 2, 15], "saved": [15, 14], "liked": [15]})
            self.assertEqual(c.put(PROFILE, json={"choice": "fresh"}).status_code, 200)
        with self.restart() as c:
            _login(c, "SecondPhone")
            self.assertEqual(c.put(PROFILE, json={"choice": "import"}).status_code, 409)
            self.assertEqual(c.get(PROFILE).json(), {
                "choice": "fresh", "imported": {"read": 0, "liked": 0, "saved": 0}
            })
            self.assertEqual(library_ids(c), before)

    def test_revoked_session_cannot_read_or_confirm(self):
        with self.restart() as c:
            c.delete("/v1/sessions/current").raise_for_status()
            self.assertEqual(c.get(PROFILE).status_code, 401)
            self.assertEqual(c.put(PROFILE, json={"choice": "import"}).status_code, 401)
            _login(c, "SecondPhone")
            self.assertIsNone(c.get(PROFILE).json()["choice"])
