from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi.testclient import TestClient

from server.app import create_app
from server.auth import initialize
from server.net import FetchResponse
from server.test_m6 import PASSWORD, _login


class SubscriptionFixture(TestCase):
    def setUp(self):
        self.root = self.enterContext(TemporaryDirectory())
        initialize(self.root, "tester", PASSWORD)
        self.calls = []
        self.on_fetch = None
        self.now = 1800000000
        self.items = []

        def fetch(url, headers=None):
            self.calls.append((url, headers))
            if self.on_fetch:
                self.on_fetch()
            rss = "<rss version='2.0'><channel><title>News</title>" + "".join(self.items) + "</channel></rss>"
            return FetchResponse(200, url, {}, rss.encode())

        self.model_calls = []

        def transport(url, payload, headers):
            self.model_calls.append((url, payload, headers))
            raise AssertionError("watch updates must remain local")

        self.app = create_app(self.root, now=lambda: self.now, fetch=fetch, ai_transport=transport)
        self.c = self.enterContext(TestClient(self.app))
        _login(self.c)

    def subscribe(self, name):
        result = self.c.post("/v1/sources", json={"name": name, "url": f"https://example.org/{name}"})
        result.raise_for_status()
        return "/v1/sources/" + str(result.json()["id"])

    def collect(self, path, title, body=""):
        n = len(self.items)
        self.items.append(f"<item><title>{title}</title><link>https://example.org/news{path}/{n}</link>"
                          f"<description>{body}</description></item>")
        self.c.post(path + "/refresh").raise_for_status()

    def create(self, name="苹果", aliases=("Apple", "果公司")):
        self.terms = dict(kind="公司", name=name, aliases=aliases)
        response = self.c.post("/v1/watches", json=self.terms)
        response.raise_for_status()
        return "/v1/watches/" + str(response.json()["id"])


class Watches(SubscriptionFixture):
    def test_terms(self):
        path = self.create()
        for word, aliases in [(" ", []), ("x", [" "]), ("One", ["ＯＮＥ"]), ("Two", ["A", "a"])]:
            res = self.c.put(path, json=dict(kind="人物", name=word, aliases=aliases))
            self.assertEqual(res.status_code, 400)
        self.c.put(path, json=dict(kind="产品", name="拾趣", aliases=["Shiqu", "拾趣阅读"])).raise_for_status()
        self.assertEqual(self.c.get("/v1/watches").json()[0]["aliases"], ["Shiqu", "拾趣阅读"])

    def test_subscribed_matches(self):
        old = self.subscribe("Old")
        self.collect(old, "Apple 新闻")
        self.c.delete(old).raise_for_status()
        self.items.clear()
        feed = self.subscribe("News")
        self.collect(feed, "APPLE 与果公司", "红苹果上市")
        self.collect(feed, "Pineapple Appleton")
        path = self.create()

        def matches():
            result = self.c.get(path + "/matches")
            result.raise_for_status()
            return [(r["post"]["title"], r["reasons"]) for r in result.json()["items"]]

        expected = [("APPLE 与果公司", ["标题 · Apple", "标题 · 果公司", "正文 · 苹果"])]
        self.assertEqual(matches(), expected)
        self.collect(feed, "新产品", "来自 Apple")
        self.c.post(feed + "/refresh").raise_for_status()
        self.assertEqual(matches(), [("新产品", ["正文 · Apple"]), *expected])
        self.c.put(path, json=dict(self.terms, aliases=["Appleton"])).raise_for_status()
        self.assertEqual(matches(), [("Pineapple Appleton", ["标题 · Appleton"]),
                                     ("APPLE 与果公司", ["正文 · 苹果"])])
        self.c.patch(feed, json={"enabled": False}).raise_for_status()
        self.assertEqual(matches(), [])

    def test_paging_and_pause(self):
        feed = self.subscribe("News")
        path = self.create()
        self.collect(feed, "Apple one")
        self.collect(feed, "Apple two")
        self.c.put("/v1/posts/1/state", json={"saved": True}).raise_for_status()
        self.c.patch(path, json={"paused": True}).raise_for_status()
        self.collect(feed, "Apple hidden")
        self.c.patch(path, json={"paused": False}).raise_for_status()
        self.collect(feed, "Apple three")
        self.c.put(path, json=self.terms).raise_for_status()
        first = self.c.get(path + "/matches?limit=2").json()
        self.assertEqual([x["post"]["id"] for x in first["items"]], [4, 2])
        self.collect(feed, "Apple four")
        last = self.c.get(path + "/matches", params={"before": first["next"]}).json()
        self.assertEqual([x["post"]["id"] for x in last["items"]], [1])
        self.assertIsNone(last["next"])
        self.c.delete(path).raise_for_status()
        self.assertEqual(self.c.get(path + "/matches").status_code, 404)
        self.assertEqual(self.c.get("/v1/saves").json()["items"][0]["title"], "Apple one")

    def test_private_updates(self):
        from uuid import uuid4
        marker = uuid4().hex
        feed = self.subscribe("News")
        path = self.create(marker, ["Apple"])
        cutoff = self.now
        self.collect(feed, "Apple old")
        self.now += 86400
        self.collect(feed, "Apple read")
        self.c.put("/v1/posts/2/state", json={"read": True}).raise_for_status()
        self.collect(feed, "Apple new")

        def updates():
            response = self.c.get("/v1/watches/updates", params={"since": cutoff})
            response.raise_for_status()
            return [row["post"]["id"] for row in response.json()["items"]]

        self.assertNotIn(marker, str(self.calls))
        self.assertEqual([url for url, _ in self.calls], ["https://example.org/News"] * 3)
        self.assertEqual(updates(), [3])
        self.assertEqual(updates(), [3])
        self.c.patch(path, json={"paused": True}).raise_for_status()
        self.assertEqual(updates(), [])
        self.c.patch(path, json={"paused": False}).raise_for_status()
        other = self.create("Apple", [])
        self.assertEqual(updates(), [3])
        self.c.delete(other).raise_for_status()
        self.assertEqual(updates(), [3])
        for action in ["block_source", "block_topic"]:
            block = self.c.post("/v1/recommendations/feedback", json=dict(post_id=3, action=action))
            block.raise_for_status()
            self.assertEqual(updates(), [])
            self.assertEqual(self.c.get(path + "/matches").json()["items"], [])
            self.c.delete("/v1/recommendations/feedback/" + str(block.json()["id"])).raise_for_status()
            self.assertEqual(updates(), [3])
        for route in ["/v1/watches", path + "/matches", "/v1/watches/updates?since=0"]:
            res = self.c.get(route, headers={"Authorization": "Bearer invalid"})
            self.assertEqual(res.status_code, 401)
            self.assertNotIn(marker, res.text)
        self.c.delete(path).raise_for_status()
        self.assertEqual(updates(), [])
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.model_calls, [])

    def test_counts_and_reenabled_history(self):
        feed = self.subscribe("News")
        self.collect(feed, "Apple one")
        self.c.patch(feed, json={"enabled": False}).raise_for_status()
        path = self.create()
        def unread():
            return self.c.get(path + "/matches").json()["unread"]
        self.assertEqual(unread(), 0)
        self.c.patch(feed, json={"enabled": True}).raise_for_status()
        self.assertEqual(unread(), 1)
        self.c.patch(path, json={"paused": True}).raise_for_status()
        self.collect(feed, "Apple two")
        self.assertEqual(unread(), 1)
        self.c.put("/v1/posts/1/state", json={"read": True}).raise_for_status()
        self.assertEqual(unread(), 0)

    def test_changed_title_while_paused(self):
        feed = self.subscribe("News")
        path = self.create()
        self.collect(feed, "Apple")
        self.c.patch(path, json={"paused": True}).raise_for_status()
        self.items[0] = self.items[0].replace("Apple", "Pear")
        self.c.post(feed + "/refresh").raise_for_status()
        self.c.patch(path, json={"paused": False}).raise_for_status()
        self.assertEqual(self.c.get(path + "/matches").json()["items"], [])

    def test_rename_cannot_unblock(self):
        feed = self.subscribe("News")
        self.create()
        self.collect(feed, "Apple")
        self.c.post("/v1/recommendations/feedback", json=dict(post_id=1, action="block_source")).raise_for_status()
        self.c.patch(feed, json={"name": "Renamed"}).raise_for_status()
        self.assertEqual(self.c.get("/v1/watches/updates?since=0").json()["items"], [])

    def test_delete_during_collection(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        path = self.create()
        feed = self.subscribe("News")
        started, release = Event(), Event()

        def wait_for_delete():
            started.set()
            self.assertTrue(release.wait(5))

        self.on_fetch = wait_for_delete
        with ThreadPoolExecutor(1) as executor:
            pending = executor.submit(self.collect, feed, "Apple")
            try:
                self.assertTrue(started.wait(5))
                self.c.delete(path).raise_for_status()
            finally:
                release.set()
            pending.result()
        self.assertEqual(self.c.get("/v1/watches").json(), [])
        self.assertEqual(self.c.get("/v1/watches/updates?since=0").json()["items"], [])
        self.assertEqual(self.c.get("/v1/posts/1").json()["title"], "Apple")

    def test_revoked_after_restart(self):
        import json
        from pathlib import Path

        path = self.create()
        self.collect("/v1/sources/1", "Apple")
        self.assertEqual(self.c.get(path + "/matches").json()["unread"], 1)
        rows = self.c.get("/v1/square").json()
        catalog = [{k: v for k, v in row.items() if k not in ("source", "admitted", "rounds")} for row in rows]
        next(r for r in catalog if r["name"] == "NASA").update(fetch="none", display="blocked", basis="")
        Path(self.root, "square.json").write_text(json.dumps(catalog))
        with TestClient(create_app(self.root, now=lambda: self.now)) as client:
            _login(client)
            self.assertEqual(client.get(path + "/matches").json()["items"], [])
            self.assertEqual(client.get("/v1/watches/updates?since=0").json()["items"], [])
