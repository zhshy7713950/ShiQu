from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi.testclient import TestClient

from server.app import create_app
from server.auth import initialize
from server.net import FetchResponse
from server.test_m6 import PASSWORD, _login

RSS = b"""<rss version="2.0"><channel><title>Sample</title>
<item><title>Open source</title><link>https://example.org/story</link>
<description>Private body</description></item></channel></rss>"""


class Square(TestCase):
    def setUp(self):
        self.root = self.enterContext(TemporaryDirectory())
        initialize(self.root, "tester", PASSWORD)
        self.calls = []
        self.now = 1800000000

        def fetch(url, headers=None):
            self.calls.append(url)
            return FetchResponse(200, url, {}, RSS)

        self.app = create_app(self.root, fetch=fetch, now=lambda: self.now)
        self.c = self.enterContext(TestClient(self.app))
        _login(self.c)

    def test_editor_permissions(self):
        listings = {x["name"]: x for x in self.c.get("/v1/square").json()}
        for name in ("Hackaday", "Cloudflare Blog", "Hacker News", "Lobsters"):
            options = ["none", "read_only"] if name in ("Hacker News", "Lobsters") else ["none"]
            if name == "Hacker News":
                options.append("read_and_ai")
            data = dict(name=name, url=listings[name]["url"])
            result = self.c.post("/v1/sources", json=data)
            result.raise_for_status()
            item = result.json()
            self.assertTrue(item["allow_ai"])
            self.assertEqual(item["comment_options"], options)
            self.assertFalse(item["can_extract"])
            path = f"/v1/sources/{item['id']}"
            self.c.patch(path, json={"comment_policy": options[-1]}).raise_for_status()
            if name == "Hacker News":
                self.c.patch(path, json={"comment_policy": "read_only"}).raise_for_status()
            else:
                self.assertEqual(self.c.patch(path, json={"comment_policy": "read_and_ai"}).status_code, 403)
            if name == "Cloudflare Blog":
                self.c.post(path + "/refresh").raise_for_status()
                self.assertTrue(self.c.get("/v1/posts/1").json()["source_allows_ai"])

    def test_subscription_only(self):
        url = "https://community.home-assistant.io/latest.rss"
        result = self.c.post("/v1/sources", json=dict(name="HA", url=url))
        result.raise_for_status()
        source = result.json()
        self.assertFalse(source["allow_ai"])
        path = f"/v1/sources/{source['id']}"
        self.assertEqual(self.c.patch(path, json={"allow_extract": True}).status_code, 403)
        self.c.post(path + "/refresh").raise_for_status()
        self.assertEqual(self.calls, [url])
        post = self.c.get("/v1/posts/1").json()
        self.assertEqual(post["source"], "HA")
        self.assertNotIn("Private body", str(post))

    def test_preview_does_not_subscribe(self):
        initial = self.c.get("/v1/sources").json()
        listing = next(x for x in self.c.get("/v1/square").json() if x["name"] == "Home Assistant")
        self.assertIsNone(listing["source"])
        preview = self.c.post("/v1/square/preview", json={"url": listing["url"]})
        self.assertEqual(preview.json()["items"][0]["title"], "Open source")
        self.assertEqual(initial, self.c.get("/v1/sources").json())

    def test_repeat_topic_and_custom(self):
        urls = ["https://www.nasa.gov/news-release/feed/", "https://community.home-assistant.io/latest.rss",
                "http://127.0.0.1/", "https://COMMUNITY.home-assistant.io/latest.rss?utm_source=xx"]
        def add():
            response = self.c.post("/v1/square/subscribe", json={"urls": urls})
            response.raise_for_status()
            return [r["status"] for r in response.json()]
        self.assertEqual(add(), ["existing", "added", "failed", "existing"])
        self.assertEqual(add(), ["existing", "existing", "failed", "existing"])
        self.assertEqual(len(self.c.get("/v1/sources").json()), 2)

    def test_pause_cancel_preserve_article_and_restrict_model(self):
        url = "https://example.org/rss"
        self.c.post("/v1/square/subscribe", json={"urls": [url]}).raise_for_status()
        source = self.c.get("/v1/sources").json()[-1]
        path = f"/v1/sources/{source['id']}"
        self.c.post(path + "/refresh").raise_for_status()
        self.c.patch(path, json={"enabled": False}).raise_for_status()
        self.c.post("/v1/square/subscribe", json={"urls": [url]}).raise_for_status()
        self.assertEqual(self.c.post(path + "/refresh").status_code, 400)
        self.c.put("/v1/posts/1/state", json={"saved": True}).raise_for_status()
        self.c.delete(path).raise_for_status()
        self.assertEqual([p["id"] for p in self.c.get("/v1/saves").json()["items"]], [1])
        self.assertEqual(self.c.get("/v1/posts/1").json()["title"], "Open source")
        self.c.put("/v1/ai/settings", json={"enabled": True, "paid_enabled": False}).raise_for_status()
        res = self.c.post("/v1/posts/1/ai/title-translate")
        self.assertIn("来源", res.text)

    def test_two_round_metrics_and_discussion(self):
        url = "https://community.home-assistant.io/latest.rss"
        self.c.post("/v1/square/subscribe", json={"urls": [url]}).raise_for_status()
        source = self.c.get("/v1/sources").json()[-1]
        path = f"/v1/sources/{source['id']}/refresh"
        first = self.c.post(path).json()
        self.assertEqual((first["received"], first["added"]), (1, 1))
        self.now += 7200
        again = self.c.post(path).json()
        self.assertEqual((again["received"], again["added"]), (1, 0))
        self.assertEqual(self.c.get("/v1/posts/1").json()["discussion_url"], "https://example.org/story")

        row = next(r for r in self.c.get("/v1/square").json() if r["url"] == url)
        self.assertEqual([(r["ts"], r["sample"], r["status"]) for r in row["rounds"]],
                         [(1800000000, 1, 200), (1800007200, 1, 200)])

    def test_census_excludes_mirrors_and_incomplete_evidence(self):
        from checks.m15_census import census
        sample = dict(publisher="one", content="feed A", z2s=[
            {"ts": 10000, "status": 200, "sample": "a"},
            {"ts": 18000, "status": 304}], iphone="a", opened=True, reviewed=True)
        records = {"Home Assistant": sample, "Swift Forums": dict(sample, publisher="mirror"),
                   "GitHub Blog": dict(sample, publisher="other", content="B", iphone=""),
                   "Hugging Face": dict(sample, publisher="unverified", content="C")}
        report = census(self.c.get("/v1/square").json(), records)
        self.assertEqual(report["effective"], ["Home Assistant"])
        self.assertEqual(report["shortfall"], 49)

    def test_revoke_and_broken_update(self):
        import json
        from pathlib import Path

        rows = self.c.get("/v1/square").json()
        data = [{k: v for k, v in row.items() if k not in ("source", "admitted", "rounds")} for row in rows]
        nasa = next(r for r in data if r["name"] == "NASA")
        nasa.update(fetch="none", basis="", display="blocked")
        override = Path(self.root, "square.json")
        override.write_text(json.dumps(data))
        for broken in (False, True):
            if broken:
                override.write_text("[")
            with TestClient(create_app(self.root, now=lambda: self.now, fetch=self.app.state.scheduler.fetch)) as client:
                _login(client)
                self.assertFalse(client.get("/v1/sources").json()[0]["enabled"])
                self.assertEqual(client.patch("/v1/sources/1", json={"enabled": True}).status_code, 403)
                self.assertEqual(client.get("/v1/sources/1/icon").status_code, 404)
                self.assertEqual(self.calls, [])

    def test_upgrade_bundled_catalog_and_preserve_opt_out(self):
        import json
        from server import square
        from server.storage import database

        url = "https://blog.cloudflare.com/rss/"
        self.c.post("/v1/square/subscribe", json={"urls": [url]}).raise_for_status()
        with database(self.root) as db:
            snapshot = json.loads(db.execute("SELECT value FROM meta WHERE key='square'").fetchone()[0])
            for row in snapshot:
                row["model"] = False
            db.execute("UPDATE meta SET value=? WHERE key='square'", (json.dumps(snapshot),))
            db.execute("UPDATE sources SET allow_ai=0")
        square.install(self.root)
        source = next(x for x in self.c.get("/v1/sources").json() if x["url"] == url)
        self.assertTrue(source["allow_ai"])
        path = f"/v1/sources/{source['id']}"
        self.c.patch(path, json={"topic": "技术"}).raise_for_status()
        self.c.patch(path, json={"allow_ai": False}).raise_for_status()
        square.install(self.root)
        self.assertFalse(next(x for x in self.c.get("/v1/sources").json() if x["url"] == url)["allow_ai"])

    def test_manual_and_import_default_to_no_model(self):
        item = dict(name="One", url="https://one.example/rss")
        self.c.post("/v1/sources", json=item).raise_for_status()
        self.c.post("/v1/sources/import", json={"sources": [
            dict(name="Two", url="https://two.example/rss")]}).raise_for_status()
        for source in self.c.get("/v1/sources").json():
            self.assertEqual(source["allow_ai"], source["url"] == "https://www.nasa.gov/news-release/feed/", source["name"])

    def test_concurrent_previews_share_host_and_two_slots(self):
        import threading
        import time
        from concurrent.futures import ThreadPoolExecutor
        from urllib.parse import urlsplit

        active, totals = set(), []
        lock = threading.Lock()

        def fetch(url, headers=None):
            host = urlsplit(url).hostname
            with lock:
                self.assertNotIn(host, active)
                active.add(host)
                totals.append(len(active))
            time.sleep(0.08)
            with lock:
                active.remove(host)
            return FetchResponse(200, url, {}, RSS)

        with TestClient(create_app(self.root, fetch=fetch, now=lambda: self.now)) as client:
            _login(client)
            urls = [r["url"] for r in client.get("/v1/square").json() if r["category"] == "海外社区" and r["admitted"]]
            def preview(url):
                client.post("/v1/square/preview", json={"url": url}).raise_for_status()
            with ThreadPoolExecutor(5) as pool:
                list(pool.map(preview, urls[:4] + urls[:1]))
        self.assertEqual(max(totals), 2)

    def test_restricted_and_malformed_items_do_not_abort_batch(self):
        urls = ["https://longreads.com/feed/", "https://example.org:bad/feed", "https://example.org/feed"]
        results = self.c.post("/v1/square/subscribe", json={"urls": urls}).json()
        self.assertEqual([r["status"] for r in results], ["failed", "failed", "added"])
        self.assertEqual(self.calls, [urls[2]])
        source = self.c.get("/v1/sources").json()[-1]
        self.c.post(f"/v1/sources/{source['id']}/refresh").raise_for_status()
        self.assertNotIn("Private body", self.c.get("/v1/posts/1").text)
