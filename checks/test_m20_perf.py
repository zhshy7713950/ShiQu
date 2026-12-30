"""Run explicitly on an idle machine with python -m unittest checks.test_m20_perf."""

from tempfile import TemporaryDirectory
from time import perf_counter
from unittest import TestCase

from fastapi.testclient import TestClient

from checks.m20_load import populate
from server.app import create_app
from server.auth import initialize
from server.test_api import PASSWORD, login


class MixedLoad(TestCase):
    def test_reopen_after_seen(self):
        with TemporaryDirectory() as root, TestClient(create_app(root)) as client:
            initialize(root, "tester", PASSWORD)
            login(client)
            populate(root)
            client.put("/v1/interests", json={"choice": "fresh"}).raise_for_status()
            url = "/v1/posts?mode=recommend"
            first = client.get(url).raise_for_status().json()
            pid = first["items"][0]["id"]
            client.post(f"/v1/recommendations/seen/{pid}").raise_for_status()
            start = perf_counter()
            updated = client.get(url).raise_for_status().json()
            elapsed = perf_counter() - start
            self.assertNotEqual(updated["items"][0]["id"], pid)
            self.assertLessEqual(elapsed, 0.5)

    def test_load_contains_folded_events(self):
        with TemporaryDirectory() as root, TestClient(create_app(root)) as client:
            initialize(root, "tester", PASSWORD)
            login(client)
            populate(root, clusters=True)
            page = client.get("/v1/posts?mode=recommend").raise_for_status().json()
            self.assertEqual(page["snapshot"], 50000)
            event = [p for p in page["items"] if p["id"] in (3, 4, 5)]
            self.assertEqual([p["id"] for p in event], [3])
            self.assertEqual(event[0]["event_cluster"]["member_count"], 3)

    def test_repeated_paging_memory(self):
        import resource
        import sys

        with TemporaryDirectory() as root, TestClient(create_app(root)) as client:
            initialize(root, "tester", PASSWORD)
            login(client)
            populate(root, clusters=True)
            client.put("/v1/interests", json={"choice": "fresh"}).raise_for_status()
            url = "/v1/posts"
            for _ in range(7):
                params = {"mode": "recommend"}
                for _ in range(5):
                    page = client.get(url, params=params).raise_for_status().json()
                    pid = page["items"][0]["id"]
                    client.post(f"/v1/recommendations/seen/{pid}").raise_for_status()
                    params["cursor"] = page["next"]
                    client.get("/v1/search?q=event%2000010").raise_for_status()
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            if sys.platform == "darwin":
                peak //= 1024
            self.assertLess(peak, 512 * 1024, "peak RSS in KiB")
