import unittest
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from server.app import create_app
from server.auth import initialize

PASSWORD = "Disposable-123"
LOGIN = dict(name="tester", password=PASSWORD, device="test")


def login(client):
    response = client.post("/v1/login", json=LOGIN)
    assert response.status_code == 200
    client.headers["Authorization"] = "Bearer " + response.json()["token"]


class Reading(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.client = TestClient(create_app(directory.name, demo=True))
        self.addCleanup(self.client.close)
        initialize(directory.name, "tester", PASSWORD)
        login(self.client)

    def test_read_first_story(self):
        first = self.client.get("/v1/posts").json()["items"][0]
        self.assertEqual(first["title"], "沿海慢车，去看一场落进海里的日落")
        detail = self.client.get(f"/v1/posts/{first['id']}").json()
        self.assertIn("过桥", detail["body"])
        self.assertEqual(
            self.client.get(detail["image"]).headers["content-type"], "image/jpeg"
        )

    def test_discussion_has_no_image(self):
        second = self.client.get("/v1/posts").json()["items"][1]
        detail = self.client.get(f"/v1/posts/{second['id']}").json()
        self.assertIsNone(detail["image"])
        self.assertIn("照片", detail["body"])

    def test_no_demo_content_in_clean_library(self):
        with (
            TemporaryDirectory() as directory,
            TestClient(create_app(directory)) as client,
        ):
            initialize(directory, "tester", PASSWORD)
            login(client)
            self.assertEqual(client.get("/v1/posts").json()["items"], [])
            self.assertEqual(client.get("/v1/coast.jpg").status_code, 404)

    def test_page_order_across_tied_times(self):
        page = self.client.get("/v1/posts").json()
        for start in [25, 15, 5]:
            self.assertEqual(
                [p["id"] for p in page["items"]],
                list(range(start, max(0, start - 10), -1)),
            )
            if start > 5:
                page = self.client.get(
                    "/v1/posts", params={"cursor": page["next"]}
                ).json()
        self.assertIsNone(page["next"])

    def test_insert_and_retry_do_not_change_snapshot(self):
        from checks.fixture import fixture

        with (
            TemporaryDirectory() as directory,
            TestClient(fixture(directory)) as client,
        ):
            login(client)
            start = client.get("/v1/posts").json()
            params = {"cursor": start["next"]}
            client.post("/fixture/fail")
            self.assertEqual(client.get("/v1/posts", params=params).status_code, 503)
            second = client.get("/v1/posts", params=params).json()
            client.post("/fixture/add")
            self.assertEqual(client.get("/v1/updates?after=25").json(), 2)
            self.assertEqual(client.get("/v1/posts", params=params).json(), second)
            last = client.get("/v1/posts", params={"cursor": second["next"]}).json()
            ids = [p["id"] for page in [start, second, last] for p in page["items"]]
            self.assertEqual(ids, list(range(25, 0, -1)))
            print("Snapshot IDs", ids)
            self.assertEqual(
                [p["id"] for p in client.get("/v1/posts").json()["items"][:2]], [27, 26]
            )


class Authentication(unittest.TestCase):
    def test_private_without_credentials(self):
        with (
            TemporaryDirectory() as directory,
            TestClient(create_app(directory, demo=True)) as client,
        ):
            for path in [
                "posts",
                "posts/25",
                "updates?after=25",
                "sessions",
                "coast.jpg",
            ]:
                with self.subTest(path=path):
                    self.assertEqual(client.get("/v1/" + path).status_code, 401)

    def test_login_expiry_and_revocation(self):
        with TemporaryDirectory() as directory:
            now = 100
            app = create_app(directory, demo=True, now=lambda: now)
            initialize(directory, "tester", PASSWORD)
            with TestClient(app) as first, TestClient(app) as second:
                self.assertEqual(
                    first.post(
                        "/v1/login", json=dict(LOGIN, password="wrong")
                    ).status_code,
                    401,
                )
                login(first)
                login(second)
                paths = [
                    "posts",
                    "posts/25",
                    "sessions",
                    "updates?after=25",
                    "coast.jpg",
                ]
                for path in paths:
                    self.assertEqual(first.get("/v1/" + path).status_code, 200)
                old = next(
                    s for s in second.get("/v1/sessions").json() if not s["current"]
                )
                self.assertEqual(
                    second.delete(f"/v1/sessions/{old['id']}").status_code, 200
                )
                self.assertEqual(first.get("/v1/posts").status_code, 401)
                login(first)
                first.delete("/v1/sessions/current")
                self.assertEqual(first.get("/v1/posts").status_code, 401)
                now += 31 * 86400
                for path in paths:
                    self.assertEqual(second.get("/v1/" + path).status_code, 401)

    def test_reset_invalidates_existing_sessions(self):
        with (
            TemporaryDirectory() as directory,
            TestClient(create_app(directory)) as client,
        ):
            initialize(directory, "tester", PASSWORD)
            login(client)
            with self.assertRaises(ValueError):
                initialize(directory, "tester", "another-test-value")
            initialize(directory, "tester", "another-test-value", reset=True)
            self.assertEqual(client.get("/v1/posts").status_code, 401)
            self.assertEqual(client.post("/v1/login", json=LOGIN).status_code, 401)
            self.assertEqual(
                client.post(
                    "/v1/login", json=dict(LOGIN, password="another-test-value")
                ).status_code,
                200,
            )


class Subscription(unittest.TestCase):
    def test_refresh_repopulates_evicted_feed_despite_unchanged_etag(self):
        from server.net import FetchResponse
        from server.maintenance import cleanup

        clock = [1_800_000_000]

        def fetch(url, headers=None):
            if headers.get("If-None-Match"):
                return FetchResponse(304, url, {}, b"")
            feed = _rss("<item><title>Archive</title><guid>old</guid><link>https://example.org/one</link></item>")
            return FetchResponse(200, url, {"etag": "v1"}, feed)

        with TemporaryDirectory() as directory:
            app = create_app(directory, now=lambda: clock[0], fetch=fetch)
            initialize(directory, "tester", PASSWORD)
            with TestClient(app) as client:
                login(client)
                self.assertEqual(client.post("/v1/refresh").json(), 1)
                cleanup(directory, now=lambda: clock[0] + 35 * 86400)
                self.assertEqual(client.get("/v1/status").json()["usable"], 0)
                self.assertEqual(client.post("/v1/refresh").json(), 1)

    def test_refresh(self):
        feed = b"""<rss><channel><item><title>Monday</title><guid>1</guid>
        <link>https://www.nasa.gov/news-release/one/</link>
        <pubDate>Wed, 23 Dec 2026 00:00:00 +0000</pubDate>
        <description><![CDATA[<p>Space <b>news</b></p>]]></description>
        </item></channel></rss>"""
        with TemporaryDirectory() as directory:
            app = create_app(directory, fetch=lambda: feed)
            initialize(directory, "tester", PASSWORD)
            with TestClient(app) as client:
                self.assertEqual(client.post("/v1/refresh").status_code, 401)
                login(client)
                self.assertEqual(client.post("/v1/refresh").json(), 1)
                row = client.get("/v1/posts").json()["items"][0]
                self.assertEqual(row["source"], "NASA")
                self.assertEqual(row["title"], "Monday")
                self.assertEqual(row["published"], 1797984000)
                self.assertEqual(row["link"], "https://www.nasa.gov/news-release/one/")
                self.assertEqual(row["body"], "Space news")
                self.assertEqual(client.post("/v1/refresh").json(), 0)
                item = b"<item><title>Monday</title><guid>2</guid><link>https://www.nasa.gov/news-release/two/</link></item>"
                feed = feed.replace(b"</channel>", item + b"</channel>")
                self.assertEqual(client.post("/v1/refresh").json(), 1)
                feed = b"<html>unavailable</html>"
                self.assertEqual(client.post("/v1/refresh").status_code, 502)
                self.assertEqual(len(client.get("/v1/posts").json()["items"]), 2)

    def test_timeout_keeps_library(self):
        def timeout():
            raise TimeoutError

        with TemporaryDirectory() as directory:
            app = create_app(directory, demo=True, fetch=timeout)
            initialize(directory, "tester", PASSWORD)
            with TestClient(app) as client:
                login(client)
                before = client.get("/v1/posts").json()
                self.assertEqual(client.post("/v1/refresh").status_code, 504)
                self.assertEqual(client.get("/v1/posts").json(), before)

    def test_non_public_destination_rejected(self):
        from server.source import download

        with TemporaryDirectory() as directory:
            app = create_app(directory, fetch=lambda: download("127.0.0.1"))
            initialize(directory, "tester", PASSWORD)
            with TestClient(app) as client:
                login(client)
                response = client.post("/v1/refresh")
                self.assertEqual(response.status_code, 502)
                self.assertIn("公网", response.json()["detail"])


class Deployment(unittest.TestCase):
    def test_healthz_is_public_and_minimal(self):
        with (
            TemporaryDirectory() as directory,
            TestClient(create_app(directory)) as client,
        ):
            response = client.get("/healthz")
            self.assertEqual(response.status_code, 200)
            data = response.json()
            self.assertEqual(data["ok"], True)
            self.assertEqual(data["version"], "1.0.1")
            self.assertTrue(data["arch"])
            self.assertNotIn("account", data)

    def test_restart_preserves_account_session_and_posts(self):
        feed = b"""<rss><channel><item><title>Survive Restart</title><guid>r1</guid>
        <link>https://www.nasa.gov/news-release/restart/</link>
        <pubDate>Thu, 24 Dec 2026 00:00:00 +0000</pubDate>
        <description>Persisted body</description></item></channel></rss>"""
        with TemporaryDirectory() as directory:
            initialize(directory, "tester", PASSWORD)
            with TestClient(create_app(directory, fetch=lambda: feed)) as first:
                login(first)
                token = first.headers["Authorization"]
                self.assertEqual(first.post("/v1/refresh").json(), 1)
                post_id = first.get("/v1/posts").json()["items"][0]["id"]
            # Simulate container recreation against the same mounted volume
            with TestClient(create_app(directory, fetch=lambda: b"")) as second:
                second.headers["Authorization"] = token
                story = second.get(f"/v1/posts/{post_id}").json()
                self.assertEqual(story["title"], "Survive Restart")
                self.assertEqual(story["body"], "Persisted body")
                self.assertEqual(second.get("/v1/sessions").status_code, 200)

    def test_migrate_is_idempotent_on_m1_schema(self):
        from server.storage import database, migrate

        with TemporaryDirectory() as directory:
            with database(directory) as db:
                db.execute("""CREATE TABLE posts (
                    id INTEGER PRIMARY KEY, title TEXT, body TEXT, author TEXT,
                    source TEXT, topic TEXT, published INTEGER, image TEXT, link TEXT)""")
                db.execute("""CREATE TABLE entries (
                    source TEXT, guid TEXT, post INTEGER REFERENCES posts(id),
                    PRIMARY KEY(source, guid))""")
                db.execute(
                    "INSERT INTO posts VALUES (1,'Old','Body','A','NASA','太空',100,NULL,'https://www.nasa.gov/a')"
                )
                db.execute("INSERT INTO entries VALUES ('NASA','g1',1)")
            migrate(directory)
            migrate(directory)
            with database(directory) as db:
                row = db.execute("SELECT title, content_kind FROM posts WHERE id=1").fetchone()
                self.assertEqual(row["title"], "Old")
                self.assertEqual(row["content_kind"], "summary")
                self.assertEqual(db.execute("SELECT count(*) FROM sources").fetchone()[0], 1)

    def test_net_rejects_non_public_and_bad_redirects(self):
        from server.net import FetchError, validate_public_url, is_public_ip

        for bad in [
            "file:///etc/passwd",
            "ftp://example.com/a",
            "http://127.0.0.1/feed",
            "http://localhost/feed",
            "http://192.168.1.10/feed",
            "http://10.0.0.1/feed",
            "http://169.254.169.254/latest/meta-data/",
            "http://[::1]/feed",
            "https://user:pass@example.com/feed",
            "http://printer.local/feed",
        ]:
            with self.subTest(url=bad):
                with self.assertRaises(FetchError):
                    validate_public_url(bad)
        self.assertFalse(is_public_ip("100.64.0.1"))
        self.assertFalse(is_public_ip("192.0.2.1"))
        self.assertTrue(is_public_ip("192.0.66.108"))


def _rss(items_xml):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<rss version=\"2.0\" xmlns:content=\"http://purl.org/rss/1.0/modules/content/\">"
        f"<channel><title>Feed</title>{items_xml}</channel></rss>"
    ).encode("utf-8")


class SchedulerTests(unittest.TestCase):
    def test_scheduled_tick_runs_once_per_window_and_recovers_after_faults(self):
        from server.net import FetchResponse
        from server.storage import database

        clock = [1000.0]
        calls = {"a": 0, "b": 0}
        state = {"a": "timeout", "b": "ok1"}

        def fake_fetch(url, **_kwargs):
            if "source-a" in url:
                calls["a"] += 1
                if state["a"] == "timeout":
                    raise TimeoutError
                if state["a"] == "429":
                    return FetchResponse(429, url, {"retry-after": "180"}, b"")
                return FetchResponse(
                    200,
                    url,
                    {},
                    _rss(
                        "<item><title>A1</title><guid>a1</guid>"
                        "<link>https://example.org/a1</link><description>Body A</description></item>"
                    ),
                )
            calls["b"] += 1
            items = (
                "<item><title>B1</title><guid>b1</guid>"
                "<link>https://example.net/b1</link><description>Body B1</description></item>"
            )
            if state["b"] == "ok2":
                items += (
                    "<item><title>B2</title><guid>b2</guid>"
                    "<link>https://example.net/b2</link><description>Body B2</description></item>"
                )
            return FetchResponse(200, url, {}, _rss(items))

        with TemporaryDirectory() as directory:
            app = create_app(directory, now=lambda: clock[0], fetch=fake_fetch)
            initialize(directory, "tester", PASSWORD)
            with database(directory) as db:
                db.execute("DELETE FROM sources")
                db.execute(
                    """INSERT INTO sources(name,url,canonical_url,topic,interval_sec,enabled,next_due)
                    VALUES('SourceA','https://source-a.example/feed','https://source-a.example/feed','技术',300,1,1000)"""
                )
                db.execute(
                    """INSERT INTO sources(name,url,canonical_url,topic,interval_sec,enabled,next_due)
                    VALUES('SourceB','https://source-b.example/feed','https://source-b.example/feed','见闻',300,1,1000)"""
                )
            with TestClient(app) as client:
                login(client)
                # First tick: A times out, B succeeds independently
                app.state.scheduler.tick()
                self.assertEqual(calls, {"a": 1, "b": 1})
                # Calling tick again in the same window must not re-fetch
                app.state.scheduler.tick()
                self.assertEqual(calls, {"a": 1, "b": 1})
                posts = client.get("/v1/posts").json()["items"]
                self.assertEqual([p["title"] for p in posts], ["B1"])
                status = client.get("/v1/status").json()
                self.assertEqual(status["usable"], 1)
                a, b = client.get("/v1/sources").json()
                self.assertIsNone(a["sample_id"])
                self.assertEqual(client.get(f"/v1/posts/{b['sample_id']}").json()["title"], "B1")
                self.assertEqual(status["last_success"], 1000)
                self.assertEqual(status["failing"], 1)

                # Advance 300s: B runs again with new post, A backs off (300s * 1 = 300s) and gets 429
                clock[0] = 1300.0
                state["a"] = "429"
                state["b"] = "ok2"
                app.state.scheduler.tick()
                self.assertEqual(calls, {"a": 2, "b": 2})
                posts = client.get("/v1/posts").json()["items"]
                self.assertEqual(sorted(p["title"] for p in posts), ["B1", "B2"])

                # 100s later: A still waiting on Retry-After: 180
                clock[0] = 1400.0
                app.state.scheduler.tick()
                self.assertEqual(calls, {"a": 2, "b": 2})

                # 180s after 429: A recovers cleanly, no duplicates
                clock[0] = 1480.0
                state["a"] = "ok"
                app.state.scheduler.tick()
                self.assertEqual(calls["a"], 3)
                posts = client.get("/v1/posts").json()["items"]
                self.assertEqual(sorted(p["title"] for p in posts), ["A1", "B1", "B2"])
                self.assertEqual(client.get("/v1/status").json()["failing"], 0)

                # Simulate service restart after missing 10 intervals -> only 1 fetch, no storm
                clock[0] = 1480.0 + 10 * 300
                with TestClient(
                    create_app(directory, now=lambda: clock[0], fetch=fake_fetch)
                ) as restarted:
                    restarted.app.state.scheduler.tick()
                    self.assertEqual(calls, {"a": 4, "b": 3})
                    restarted.app.state.scheduler.tick()
                    self.assertEqual(calls, {"a": 4, "b": 3})

                # Verify no duplicates were introduced
                self.assertEqual(len(client.get("/v1/posts").json()["items"]), 3)


class BodyExtractionTests(unittest.TestCase):
    def test_inline_emoji_folded_and_tiny_icons_dropped(self):
        import json
        from server.extract import extract_blocks
        from server.source import _rewrite_blocks_for_post

        html = (
            '<p><img src="https://cdn.example.org/hero.jpg" width="739" height="415" alt="hero"/></p>'
            '<p><img src="https://s.w.org/images/core/emoji/17.0.2/72x72/1f6d2.png" alt="🛒" class="wp-smiley" style="height: 1em;"/>京东公布 2026 年年终奖</p>'
            '<p><img src="https://track.example.org/p.gif" width="1" height="1" alt=""/></p>'
            '<p><img src="https://cdn.example.org/photo.jpg" width="800" height="450" alt="photo"/></p>'
        )
        blocks = extract_blocks(html, "https://example.org/post", "Title")
        self.assertEqual([b["type"] for b in blocks], ["image", "paragraph", "image"])
        self.assertEqual(blocks[0]["url"], "https://cdn.example.org/hero.jpg")
        self.assertEqual(blocks[1]["text"], "🛒 京东公布 2026 年年终奖")
        self.assertEqual(blocks[2]["url"], "https://cdn.example.org/photo.jpg")

        # Legacy stored blocks with emoji image blocks fold on read without shifting real media slots
        legacy = json.dumps(
            [
                {"type": "image", "url": "https://cdn.example.org/hero.jpg", "alt": "hero"},
                {"type": "image", "url": "https://s.w.org/images/core/emoji/17.0.2/72x72/1f6d2.png", "alt": "🛒"},
                {"type": "paragraph", "text": "京东公布 2026 年年终奖"},
                {"type": "image", "url": "https://cdn.example.org/photo.jpg", "alt": "photo"},
            ],
            ensure_ascii=False,
        )
        rewritten = _rewrite_blocks_for_post(42, legacy)
        self.assertEqual([b["type"] for b in rewritten], ["image", "paragraph", "image"])
        self.assertEqual(rewritten[0]["url"], "/v1/posts/42/media/0")
        self.assertEqual(rewritten[1]["text"], "🛒 京东公布 2026 年年终奖")
        self.assertEqual(rewritten[2]["url"], "/v1/posts/42/media/2")

    def test_full_summary_unauthorized_failed_and_noise_filtering(self):
        from server.net import FetchError, FetchResponse
        from server.storage import database

        fetched_urls: list[str] = []
        full_html = (
            "<nav><a href='/'>Nav</a></nav>"
            "<div class='ad-banner'>Buy now</div>"
            "<script>alert('xss')</script>"
            "<h2>Section One</h2>"
            "<p>First paragraph of the full article body with enough words to count as complete content in the feed.</p>"
            "<ul><li>Item alpha</li><li>Item beta</li></ul>"
            "<img src='https://cdn.example.org/pic.png' alt='Diagram'/>"
            "<p>Closing paragraph.</p>"
        )
        article_html = (
            "<html><body><header>Site Header</header><article>"
            "<h1>Extracted Story</h1>"
            "<script>evil()</script>"
            "<div class='sidebar'>Sidebar noise</div>"
            "<p>Real extracted paragraph with plenty of readable content directly from the allowed article page.</p>"
            "<ul><li>Step 1</li></ul>"
            "<img src='/images/photo.jpg' alt='Photo'/>"
            "</article><footer>Footer</footer></body></html>"
        )
        feed_xml = _rss(
            f"<item><title>Full Story</title><guid>f1</guid><link>https://blog.example/full</link>"
            f"<description>Short desc</description><content:encoded><![CDATA[{full_html}]]></content:encoded></item>"
            "<item><title>Allowed Extract</title><guid>f2</guid><link>https://blog.example/extract</link>"
            "<description>Only summary provided here.</description></item>"
            "<item><title>Broken Extract</title><guid>f3</guid><link>https://blog.example/broken</link>"
            "<description>Fallback excerpt stays readable.</description></item>"
        )
        unauth_xml = _rss(
            "<item><title>Locked Story</title><guid>u1</guid><link>https://locked.example/post</link>"
            "<description>Authorized excerpt only.</description></item>"
        )

        def fake_fetch(url, **_kwargs):
            fetched_urls.append(url)
            if url == "https://blog.example/feed":
                return FetchResponse(200, url, {}, feed_xml)
            if url == "https://locked.example/feed":
                return FetchResponse(200, url, {}, unauth_xml)
            if url == "https://blog.example/extract":
                return FetchResponse(200, url, {"content-type": "text/html; charset=utf-8"}, article_html.encode("utf-8"))
            if url == "https://blog.example/broken":
                raise FetchError(502, "跳转被拒绝")
            if url == "https://cdn.example.org/pic.png":
                return FetchResponse(200, url, {"content-type": "image/png"}, b"\x89PNG\r\n\x1a\n")
            if url == "https://blog.example/images/photo.jpg":
                return FetchResponse(404, url, {}, b"")
            return FetchResponse(404, url, {}, b"")

        with TemporaryDirectory() as directory:
            app = create_app(directory, fetch=fake_fetch)
            initialize(directory, "tester", PASSWORD)
            with database(directory) as db:
                db.execute("DELETE FROM sources")
                db.execute(
                    """INSERT INTO sources(name,url,canonical_url,topic,interval_sec,allow_extract,enabled)
                    VALUES('Blog','https://blog.example/feed','https://blog.example/feed','技术',3600,1,1)"""
                )
                db.execute(
                    """INSERT INTO sources(name,url,canonical_url,topic,interval_sec,allow_extract,enabled)
                    VALUES('Locked','https://locked.example/feed','https://locked.example/feed','见闻',3600,0,1)"""
                )
            with TestClient(app) as client:
                login(client)
                self.assertEqual(client.post("/v1/refresh").json(), 4)
                # Unauthorized source must NEVER fetch the article URL
                self.assertNotIn("https://locked.example/post", fetched_urls)

                by_title = {p["title"]: p for p in client.get("/v1/posts").json()["items"]}

                full = client.get(f"/v1/posts/{by_title['Full Story']['id']}").json()
                self.assertEqual(full["content_kind"], "full")
                self.assertEqual(
                    [b["type"] for b in full["blocks"]],
                    ["heading", "paragraph", "list_item", "list_item", "image", "paragraph"],
                )
                joined = " ".join(b.get("text", "") for b in full["blocks"])
                for noise in ("Nav", "Buy now", "alert("):
                    self.assertNotIn(noise, joined)
                img_path = next(b["url"] for b in full["blocks"] if b["type"] == "image")
                self.assertEqual(client.get(img_path).status_code, 200)
                self.assertEqual(client.get(f"/v1/posts/{full['id']}/media/99").status_code, 404)

                extracted = client.get(f"/v1/posts/{by_title['Allowed Extract']['id']}").json()
                self.assertEqual(extracted["content_kind"], "extracted")
                ext_text = " ".join(b.get("text", "") for b in extracted["blocks"])
                self.assertIn("Real extracted paragraph", ext_text)
                self.assertNotIn("Sidebar noise", ext_text)
                self.assertNotIn("Site Header", ext_text)
                self.assertNotIn("Footer", ext_text)
                self.assertNotIn("evil()", ext_text)
                bad_img = next(b["url"] for b in extracted["blocks"] if b["type"] == "image")
                self.assertEqual(client.get(bad_img).status_code, 502)

                # Cover image rewritten to /v1/posts/{id}/media/cover, nosniff set
                cover_resp = client.get(f"/v1/posts/{full['id']}/media/cover")
                self.assertEqual(cover_resp.status_code, 200)
                self.assertEqual(cover_resp.headers.get("x-content-type-options"), "nosniff")
                self.assertEqual(full["image"], f"/v1/posts/{full['id']}/media/cover")

                broken = client.get(f"/v1/posts/{by_title['Broken Extract']['id']}").json()
                self.assertEqual(broken["content_kind"], "summary")
                self.assertIn("摘录", broken["content_note"])
                self.assertEqual(broken["link"], "https://blog.example/broken")

                locked = client.get(f"/v1/posts/{by_title['Locked Story']['id']}").json()
                self.assertEqual(locked["content_kind"], "summary")
                self.assertIn("未获", locked["content_note"])
                self.assertEqual(locked["link"], "https://locked.example/post")

    def test_atom_feed_and_redirect_to_private_ip_blocked(self):
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from server.extract import parse_feed
        from server.net import FetchError, safe_fetch

        atom = b"""<?xml version="1.0" encoding="utf-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <id>tag:example.org,2026:1</id>
            <title>Atom Post</title>
            <link rel="alternate" href="https://example.org/atom-1"/>
            <link rel="replies" href="https://forum.example.org/t/1"/>
            <updated>2026-12-25T08:00:00Z</updated>
            <content type="html">&lt;p&gt;Hello Atom content that is cleanly formatted.&lt;/p&gt;</content>
          </entry>
        </feed>"""
        parsed = parse_feed(atom, 100, "AtomSrc")
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["discussion_url"], "https://forum.example.org/t/1")
        self.assertEqual(parsed[0]["title"], "Atom Post")

        # Verify Atom XHTML serialization does not emit '<Element ...>' repr
        atom_xhtml = b"""<?xml version="1.0" encoding="utf-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <id>tag:example.org,2026:xhtml</id>
            <title>XHTML Post</title>
            <link rel="alternate" href="https://example.org/xhtml-1"/>
            <updated>2026-12-25T08:00:00Z</updated>
            <content type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml"><p>Clean XHTML body text.</p></div></content>
          </entry>
        </feed>"""
        parsed_xhtml = parse_feed(atom_xhtml, 100, "AtomX")
        self.assertIn("Clean XHTML body text.", parsed_xhtml[0]["full_html"])
        self.assertNotIn("<Element", parsed_xhtml[0]["full_html"])

        # Verify real 302 redirect to a private IP is blocked on hop 2
        from unittest.mock import patch
        from server import net

        class FakeResp:
            status = 302

            def getheaders(self):
                return [("Location", "http://127.0.0.1:9/secret")]

            def read(self, _n=-1):
                return b""

        class FakeConn:
            def __init__(self, *_args, **_kwargs):
                pass

            def request(self, *_args, **_kwargs):
                pass

            def getresponse(self):
                return FakeResp()

            def close(self):
                pass

        with patch.object(net, "_PinnedHTTPConnection", FakeConn):
            with self.assertRaises(FetchError) as ctx:
                safe_fetch(
                    "http://public.example/start",
                    resolver=lambda h, _p: "93.184.216.34" if h == "public.example" else "127.0.0.1",
                )
            self.assertEqual(ctx.exception.status_code, 400)


class DeduplicationTests(unittest.TestCase):
    def test_cross_source_dedup_keeps_discussions_and_distinct_params(self):
        from server.extract import canonicalize_url
        from server.net import FetchResponse
        from server.storage import database

        self.assertEqual(
            canonicalize_url("http://www.example.com/post/?utm_source=x&fbclid=abc#top"),
            canonicalize_url("https://example.com/post"),
        )
        self.assertNotEqual(
            canonicalize_url("https://example.com/article?id=10"),
            canonicalize_url("https://example.com/article?id=20"),
        )

        feed_a = _rss(
            "<item><title>Shared Title</title><guid>a1</guid>"
            "<link>https://www.origin.example/story/?utm_source=feedA&amp;id=7</link>"
            "<comments>https://forum-a.example/d/100</comments>"
            "<description>Original summary A</description></item>"
            "<item><title>Same Name</title><guid>a2</guid>"
            "<link>https://origin.example/article?id=1</link>"
            "<description>Article one</description></item>"
            "<item><title>Same Name</title><guid>a3</guid>"
            "<link>https://origin.example/article?id=2</link>"
            "<description>Article two</description></item>"
        )
        feed_b = _rss(
            "<item><title>Shared Title Updated</title><guid>b1</guid>"
            "<link>http://origin.example/story?id=7&amp;fbclid=zzz#section</link>"
            "<comments>https://forum-b.example/d/200</comments>"
            "<description>Summary B</description></item>"
        )
        feeds = {"https://a.example/rss": feed_a, "https://b.example/rss": feed_b}

        def fake_fetch(url, **_kwargs):
            return FetchResponse(200, url, {}, feeds[url])

        with TemporaryDirectory() as directory:
            app = create_app(directory, fetch=fake_fetch)
            initialize(directory, "tester", PASSWORD)
            with database(directory) as db:
                db.execute("DELETE FROM sources")
                db.execute(
                    """INSERT INTO sources(name,url,canonical_url,topic,interval_sec,enabled)
                    VALUES('SourceA','https://a.example/rss','https://a.example/rss','技术',3600,1)"""
                )
                db.execute(
                    """INSERT INTO sources(name,url,canonical_url,topic,interval_sec,enabled)
                    VALUES('SourceB','https://b.example/rss','https://b.example/rss','社区',3600,1)"""
                )
            with TestClient(app) as client:
                login(client)
                self.assertEqual(client.post("/v1/refresh").json(), 3)
                items = client.get("/v1/posts").json()["items"]
                self.assertEqual(len(items), 3)
                shared = next(p for p in items if "Shared Title" in p["title"])
                detail = client.get(f"/v1/posts/{shared['id']}").json()
                disc_urls = [d["url"] for d in detail["discussions"]]
                self.assertEqual(
                    disc_urls,
                    ["https://forum-a.example/d/100", "https://forum-b.example/d/200"],
                )
                # Re-sync with renamed title from the primary source (SourceA) keeps stable ID and no duplicate discussion
                feeds["https://a.example/rss"] = feed_a.replace(b"Shared Title", b"Renamed Title")
                self.assertEqual(client.post("/v1/refresh").json(), 0)
                detail2 = client.get(f"/v1/posts/{shared['id']}").json()
                self.assertEqual(detail2["id"], shared["id"])
                self.assertEqual(detail2["title"], "Renamed Title")
                self.assertEqual(len(detail2["discussions"]), 2)


class SourceManagementTests(unittest.TestCase):
    def test_source_crud_pause_resume_and_delete_preserves_posts(self):
        from server.net import FetchResponse

        calls = {"count": 0}
        clock = [2000.0]

        def fake_fetch(url, **_kwargs):
            calls["count"] += 1
            return FetchResponse(
                200,
                url,
                {},
                _rss(
                    "<item><title>Managed Item</title><guid>m1</guid>"
                    "<link>https://news.example/m1</link><description>Hello</description></item>"
                ),
            )

        with TemporaryDirectory() as directory:
            app = create_app(directory, now=lambda: clock[0], fetch=fake_fetch)
            initialize(directory, "tester", PASSWORD)
            with TestClient(app) as client:
                self.assertEqual(client.get("/v1/sources").status_code, 401)
                self.assertEqual(
                    client.post("/v1/sources", json={"name": "X", "url": "https://news.example/rss"}).status_code,
                    401,
                )
                login(client)
                # Reject non-public URL
                self.assertEqual(
                    client.post("/v1/sources", json={"name": "Bad", "url": "http://127.0.0.1/rss"}).status_code,
                    400,
                )
                self.assertEqual(
                    client.post("/v1/sources", json={"name": "Bad2", "url": "file:///etc/passwd"}).status_code,
                    400,
                )
                # Create valid source
                created = client.post(
                    "/v1/sources",
                    json={
                        "name": "News",
                        "url": "https://news.example/rss",
                        "topic": "见闻",
                        "interval_sec": 1800,
                        "allow_extract": False,
                    },
                )
                self.assertEqual(created.status_code, 200)
                sid = created.json()["id"]
                # Duplicate canonical URL rejected
                dup = client.post(
                    "/v1/sources",
                    json={"name": "News Dup", "url": "http://www.news.example/rss/?utm_source=1"},
                )
                self.assertEqual(dup.status_code, 409)
                # Manual refresh adds item and records health
                res = client.post(f"/v1/sources/{sid}/refresh")
                self.assertEqual(res.status_code, 200)
                self.assertEqual(res.json()["added"], 1)
                self.assertEqual(res.json()["source"]["last_added"], 1)
                self.assertEqual(res.json()["source"]["last_success"], 2000)

                changed = client.patch(f"/v1/sources/{sid}", json={"url": "https://news.example/new"})
                self.assertIsNone(changed.json()["last_success"])
                current = next(s for s in client.get("/v1/sources").json() if s["id"] == sid)
                self.assertIsNone(current["sample_id"])
                client.patch(f"/v1/sources/{sid}", json={"url": "https://news.example/rss"}).raise_for_status()
                client.post(f"/v1/sources/{sid}/refresh").raise_for_status()
                # Pause -> scheduler skips it and manual refresh returns 400
                self.assertEqual(
                    client.patch(f"/v1/sources/{sid}", json={"enabled": False}).json()["enabled"],
                    False,
                )
                before_calls = calls["count"]
                clock[0] = 6000.0
                app.state.scheduler.tick()
                # Only default NASA source may tick, never the paused one
                paused_state = next(s for s in client.get("/v1/sources").json() if s["id"] == sid)
                self.assertEqual(paused_state["last_attempt"], 2000)
                self.assertEqual(client.post(f"/v1/sources/{sid}/refresh").status_code, 400)

                # Resume -> updates on next tick
                self.assertEqual(
                    client.patch(f"/v1/sources/{sid}", json={"enabled": True}).json()["enabled"],
                    True,
                )
                app.state.scheduler.tick()
                resumed_state = next(s for s in client.get("/v1/sources").json() if s["id"] == sid)
                self.assertEqual(resumed_state["last_attempt"], 6000)
                self.assertGreater(calls["count"], before_calls)

                # Edit source name/topic/interval and ensure renaming does not duplicate discussions
                edited = client.patch(
                    f"/v1/sources/{sid}",
                    json={"name": "News Renamed", "topic": "科技", "interval_sec": 3600},
                )
                self.assertEqual(edited.status_code, 200)
                self.assertEqual(edited.json()["name"], "News Renamed")
                self.assertEqual(client.post(f"/v1/sources/{sid}/refresh").json()["added"], 0)
                managed_item = next(
                    p for p in client.get("/v1/posts").json()["items"] if p["title"] == "Managed Item"
                )
                managed_detail = client.get(f"/v1/posts/{managed_item['id']}").json()
                self.assertEqual(len(managed_detail["discussions"]), 1)

                # Delete source keeps existing posts intact
                self.assertEqual(client.delete(f"/v1/sources/{sid}").status_code, 200)
                self.assertTrue(
                    all(s["id"] != sid for s in client.get("/v1/sources").json())
                )
                titles = [p["title"] for p in client.get("/v1/posts").json()["items"]]
                self.assertIn("Managed Item", titles)


class HistoryAndLikesTests(unittest.TestCase):
    def test_auth_required_for_m3_personal_routes(self):
        with (
            TemporaryDirectory() as directory,
            TestClient(create_app(directory, demo=True)) as client,
        ):
            for method, path, body in [
                ("PUT", "/v1/posts/25/state", {"read": True}),
                ("GET", "/v1/stats", None),
                ("GET", "/v1/history", None),
                ("GET", "/v1/likes", None),
                ("GET", "/v1/saves", None),
                ("GET", "/v1/folders", None),
                ("POST", "/v1/folders", {"name": "A"}),
                ("GET", "/v1/search?q=慢车", None),
                ("GET", "/v1/channels", None),
                ("GET", "/v1/preferences", None),
                ("PUT", "/v1/preferences/topic", {"topic": "在路上", "hidden": True}),
                ("PUT", "/v1/preferences/hidden-topics", {"hidden_topics": []}),
                ("GET", "/v1/discover/hot", None),
            ]:
                with self.subTest(path=path):
                    r = client.request(method, path, json=body)
                    self.assertEqual(r.status_code, 401)

    def test_read_history_and_likes_idempotent_across_sessions(self):
        clock = [1000.0]
        with TemporaryDirectory() as directory:
            app = create_app(directory, demo=True, now=lambda: clock[0])
            initialize(directory, "tester", PASSWORD)
            with TestClient(app) as s1, TestClient(app) as s2:
                login(s1)
                login(s2)
                # Listing or viewing detail does NOT automatically mark read
                self.assertEqual(len(s1.get("/v1/posts").json()["items"]), 10)
                self.assertEqual(s1.get("/v1/posts/25").status_code, 200)
                self.assertEqual(s1.get("/v1/stats").json(), {"read": 0, "saved": 0, "liked": 0})
                self.assertEqual(s1.get("/v1/history").json(), [])

                # Explicit read updates timestamp without duplicating entries
                r1 = s1.put("/v1/posts/25/state", json={"read": True})
                self.assertEqual(r1.status_code, 200)
                self.assertEqual(r1.json()["read_at"], 1000)
                clock[0] = 1050.0
                s2.put("/v1/posts/24/state", json={"read": True})
                clock[0] = 1100.0
                r2 = s2.put("/v1/posts/25/state", json={"read": True})
                self.assertEqual(r2.json()["read_at"], 1100)
                self.assertEqual(r2.json()["stats"]["read"], 2)
                hist = s1.get("/v1/history").json()
                self.assertEqual([p["id"] for p in hist], [25, 24])

                # Explicit like/unlike is idempotent across retries and sessions
                s1.put("/v1/posts/25/state", json={"liked": True})
                s2.put("/v1/posts/25/state", json={"liked": True})
                self.assertEqual(s2.get("/v1/stats").json()["liked"], 1)
                self.assertEqual([p["id"] for p in s2.get("/v1/likes").json()], [25])
                s1.put("/v1/posts/25/state", json={"liked": False})
                self.assertEqual(s2.get("/v1/stats").json()["liked"], 0)
                self.assertEqual(s2.get("/v1/likes").json(), [])
                # Missing post returns 404
                self.assertEqual(s1.put("/v1/posts/9999/state", json={"liked": True}).status_code, 404)


class SavesAndFoldersTests(unittest.TestCase):
    def test_saves_persist_across_restart_and_folders_organize(self):
        clock = [2000.0]
        with TemporaryDirectory() as directory:
            initialize(directory, "tester", PASSWORD)
            with TestClient(create_app(directory, demo=True, now=lambda: clock[0])) as client:
                login(client)
                token = client.headers["Authorization"]
                # Save 3 posts at distinct times, repeated save stays single record
                client.put("/v1/posts/25/state", json={"saved": True})
                client.put("/v1/posts/25/state", json={"saved": True})
                clock[0] = 2010.0
                client.put("/v1/posts/24/state", json={"saved": True})
                clock[0] = 2020.0
                client.put("/v1/posts/23/state", json={"saved": True})
                self.assertEqual(client.get("/v1/stats").json()["saved"], 3)
                self.assertEqual(
                    [p["id"] for p in client.get("/v1/saves?order=newest").json()["items"]],
                    [23, 24, 25],
                )
                self.assertEqual(
                    [p["id"] for p in client.get("/v1/saves?order=oldest").json()["items"]],
                    [25, 24, 23],
                )
                self.assertEqual(client.get("/v1/saves?order=invalid").status_code, 400)

                # Create two folders, test empty/duplicate name errors, rename & move
                self.assertEqual(client.post("/v1/folders", json={"name": "  "}).status_code, 400)
                f1 = client.post("/v1/folders", json={"name": "旅行"}).json()["id"]
                f2 = client.post("/v1/folders", json={"name": "工具"}).json()["id"]
                self.assertEqual(client.post("/v1/folders", json={"name": "旅行"}).status_code, 409)
                self.assertEqual(
                    client.patch(f"/v1/folders/{f1}", json={"name": "世界见闻"}).json()["name"],
                    "世界见闻",
                )
                self.assertEqual(
                    client.patch(f"/v1/folders/{f1}", json={"name": "工具"}).status_code, 409
                )
                self.assertEqual(
                    client.put("/v1/posts/25/state", json={"folder_id": 9999}).status_code, 404
                )
                client.put("/v1/posts/25/state", json={"saved": True, "folder_id": f1})
                client.put("/v1/posts/24/state", json={"folder_id": f2})
                client.put("/v1/posts/23/state", json={"folder_id": f2})

                folders = {f["name"]: f["count"] for f in client.get("/v1/folders").json()}
                self.assertEqual(folders, {"世界见闻": 1, "工具": 2})
                self.assertEqual(
                    [p["id"] for p in client.get(f"/v1/saves?folder_id={f2}").json()["items"]],
                    [23, 24],
                )

            # Restart against same directory: saves & folders persist
            with TestClient(create_app(directory, demo=True, now=lambda: clock[0])) as client2:
                client2.headers["Authorization"] = token
                self.assertEqual(client2.get("/v1/stats").json()["saved"], 3)
                # Delete folder keeps posts in all saves
                self.assertEqual(client2.delete(f"/v1/folders/{f2}").status_code, 200)
                saves_all = client2.get("/v1/saves").json()
                self.assertEqual(saves_all["total"], 3)
                self.assertEqual(len(saves_all["items"]), 3)
                # Unsave decrements folder count and total
                client2.put("/v1/posts/25/state", json={"saved": False})
                self.assertEqual(client2.get("/v1/stats").json()["saved"], 2)
                self.assertEqual(client2.get("/v1/folders").json()[0]["count"], 0)


class SearchTests(unittest.TestCase):
    def test_search_all_and_saved_scopes(self):
        from server.storage import database

        with TemporaryDirectory() as directory:
            app = create_app(directory, demo=True)
            initialize(directory, "tester", PASSWORD)
            with database(directory) as db:
                db.execute(
                    """INSERT INTO posts(
                        id, title, body, author, source, topic, published, collected, image, link,
                        excerpt, content_kind, content_note, blocks
                    ) VALUES (
                        31, '把旧 Kindle 改成天气站',
                        '普通摘要', '阿木', 'V2EX', '动手做', 1798105000, 1798105000, NULL, NULL,
                        '普通摘要', 'full', '', ?
                    )""",
                    ('[{"type":"paragraph","text":"正文独有词：磁悬浮笔记"}]',),
                )
            with TestClient(app) as client:
                login(client)
                self.assertEqual(client.get("/v1/search?q=Kindle&scope=bad").status_code, 400)
                self.assertEqual(client.get("/v1/search?q=  &scope=all").json()["items"], [])
                # Case-insensitive English, Chinese, and body-only block keyword
                res_en = client.get("/v1/search?q=kindle&scope=all").json()["items"]
                self.assertEqual([p["id"] for p in res_en], [31])
                res_zh = client.get("/v1/search?q=慢车&scope=all").json()["items"]
                self.assertEqual([p["id"] for p in res_zh], [25])
                res_body = client.get("/v1/search?q=磁悬浮笔记&scope=all").json()["items"]
                self.assertEqual([p["id"] for p in res_body], [31])
                res_source = client.get("/v1/search?q=V2EX&scope=all").json()["items"]
                self.assertEqual([p["id"] for p in res_source], [31])
                res_topic = client.get("/v1/search?q=家庭实验室&scope=all").json()["items"]
                self.assertEqual([p["id"] for p in res_topic], [24])
                # Saved scope excludes unsaved articles until saved
                self.assertEqual(client.get("/v1/search?q=kindle&scope=saved").json()["items"], [])
                client.put("/v1/posts/31/state", json={"saved": True})
                self.assertEqual(
                    [p["id"] for p in client.get("/v1/search?q=kindle&scope=saved").json()["items"]],
                    [31],
                )
                client.put("/v1/posts/31/state", json={"saved": False})
                self.assertEqual(client.get("/v1/search?q=kindle&scope=saved").json()["items"], [])


class ChannelsAndMaskingTests(unittest.TestCase):
    def test_channels_hide_restore_and_all_hidden_flag(self):
        with TemporaryDirectory() as directory:
            initialize(directory, "tester", PASSWORD)
            with TestClient(create_app(directory, demo=True)) as client:
                login(client)
                token = client.headers["Authorization"]
                ch = client.get("/v1/channels").json()
                topics = {c["topic"]: c["count"] for c in ch["channels"]}
                self.assertEqual(topics["在路上"], 1)
                self.assertEqual(topics["家庭实验室"], 1)
                self.assertEqual(topics["动手做"], 23)

                # Hide a topic: excluded from feed & discover hot, still visible when querying that topic directly
                client.put("/v1/preferences/topic", json={"topic": "在路上", "hidden": True})
                client.put("/v1/posts/25/state", json={"saved": True})
                feed = client.get("/v1/posts?mode=latest").json()
                self.assertNotIn(25, [p["id"] for p in feed["items"]])
                self.assertEqual(client.get("/v1/stats").json()["saved"], 1)
                self.assertEqual(
                    [p["id"] for p in client.get("/v1/posts?topic=在路上").json()["items"]], [25]
                )
                hot_disc = client.get("/v1/discover/hot").json()
                self.assertNotIn(25, [p["id"] for p in hot_disc["items"]])

                # Hide all topics -> all_hidden is True
                all_topics = list(topics.keys())
                client.put("/v1/preferences/hidden-topics", json={"hidden_topics": all_topics})
                empty_feed = client.get("/v1/posts?mode=latest").json()
                self.assertEqual(empty_feed["items"], [])
                self.assertTrue(empty_feed["all_hidden"])

            # Persistence across restart
            with TestClient(create_app(directory, demo=True)) as client2:
                client2.headers["Authorization"] = token
                self.assertEqual(
                    set(client2.get("/v1/preferences").json()["hidden_topics"]),
                    {"在路上", "家庭实验室", "动手做", "太空"},
                )
                # Restore all
                client2.put("/v1/preferences/hidden-topics", json={"hidden_topics": []})
                restored = client2.get("/v1/posts?mode=latest").json()
                self.assertFalse(restored["all_hidden"])
                self.assertIn(25, [p["id"] for p in restored["items"]])


class ForumDiscussionTests(unittest.TestCase):
    def test_hn_json_distinguishes_link_text_zero_unknown_and_dedup(self):
        import json
        from server.net import FetchResponse
        from server.storage import database

        hn_payload = json.dumps(
            {
                "hits": [
                    {
                        "objectID": "1001",
                        "title": "External Article on HN",
                        "author": "alice",
                        "url": "https://origin.example/deep-dive?utm_source=hn",
                        "num_comments": 45,
                        "points": 120,
                        "created_at_i": 1798110000,
                    },
                    {
                        "objectID": "1002",
                        "title": "Ask HN: Best local tools?",
                        "author": "bob",
                        "url": None,
                        "story_text": "<p>What self-hosted tools do you love?</p>",
                        "num_comments": 0,
                        "points": 3,
                        "created_at_i": 1798109000,
                    },
                    {
                        "objectID": "1003",
                        "title": "Unknown Comment Count",
                        "author": "carol",
                        "url": "https://origin.example/unknown-count",
                        "num_comments": None,
                        "points": None,
                        "created_at_i": 1798108000,
                    },
                ]
            }
        ).encode("utf-8")
        other_rss = _rss(
            "<item xmlns:slash=\"http://purl.org/rss/1.0/modules/slash/\">"
            "<title>External Article Copied</title><guid>other-1</guid>"
            "<link>http://www.origin.example/deep-dive/</link>"
            "<comments>https://lobste.rs/s/abc123</comments>"
            "<slash:comments>9</slash:comments>"
            "<description>Cross-posted discussion.</description></item>"
        )

        def fake_fetch(url, **_kwargs):
            if "hn.algolia.com" in url:
                return FetchResponse(200, url, {"content-type": "application/json"}, hn_payload)
            return FetchResponse(200, url, {}, other_rss)

        with TemporaryDirectory() as directory:
            app = create_app(directory, fetch=fake_fetch)
            initialize(directory, "tester", PASSWORD)
            with database(directory) as db:
                db.execute("DELETE FROM sources")
                db.execute(
                    """INSERT INTO sources(name,url,canonical_url,topic,interval_sec,enabled)
                    VALUES('Hacker News','https://hn.algolia.com/api/v1/search?tags=front_page','https://hn.algolia.com/api/v1/search?tags=front_page','技术',1800,1)"""
                )
                db.execute(
                    """INSERT INTO sources(name,url,canonical_url,topic,interval_sec,enabled)
                    VALUES('Lobsters','https://lobste.rs/rss','https://lobste.rs/rss','技术',1800,1)"""
                )
            with TestClient(app) as client:
                login(client)
                self.assertEqual(client.post("/v1/refresh").json(), 3)
                items = {p["title"]: p for p in client.get("/v1/posts").json()["items"]}

                ext = client.get(f"/v1/posts/{items['External Article on HN']['id']}").json()
                self.assertEqual(ext["post_kind"], "article")
                self.assertEqual(ext["link"], "https://origin.example/deep-dive?utm_source=hn")
                self.assertEqual(ext["discussion_url"], "https://news.ycombinator.com/item?id=1001")
                self.assertEqual(ext["reply_count"], 45)
                # Ensure dedup merge keeps primary source reply count instead of summing cross-source counts
                self.assertEqual(ext["reply_count"], 45)
                self.assertEqual(
                    [(d["url"], d["reply_count"]) for d in ext["discussions"]],
                    [
                        ("https://news.ycombinator.com/item?id=1001", 45),
                        ("https://lobste.rs/s/abc123", 9),
                    ],
                )

                ask = client.get(f"/v1/posts/{items['Ask HN: Best local tools?']['id']}").json()
                self.assertEqual(ask["post_kind"], "discussion")
                self.assertEqual(ask["reply_count"], 0)
                self.assertEqual(ask["discussion_url"], "https://news.ycombinator.com/item?id=1002")
                self.assertIn("self-hosted tools", ask["body"])
                hn = next(s for s in client.get("/v1/sources").json() if s["name"] == "Hacker News")
                self.assertEqual(hn["sample_id"], ask["id"])

                unk = client.get(f"/v1/posts/{items['Unknown Comment Count']['id']}").json()
                self.assertIsNone(unk["reply_count"])


class RankingTests(unittest.TestCase):
    def test_recommend_latest_hot_paging_and_discover_consistency(self):
        from server.storage import database

        with TemporaryDirectory() as directory:
            app = create_app(directory)
            initialize(directory, "tester", PASSWORD)
            rows = [
                # Source A dominates newest timestamps
                (1, "A1", "SrcA", "技术", 5000, 5000, 10),
                (2, "A2", "SrcA", "技术", 4900, 4900, 200),
                (3, "A3", "SrcA", "技术", 4800, 4800, None),
                # Source B has fewer items
                (4, "B1", "SrcB", "见闻", 4700, 4700, 50),
                (5, "B2", "SrcB", "见闻", 4600, 4600, 0),
                # Missing published falls back to collected
                (6, "C1", "SrcC", "工具", None, 4850, 80),
            ]
            with database(directory) as db:
                for pid, title, src, topic, pub, col, rc in rows:
                    db.execute(
                        """INSERT INTO posts(id, title, body, author, source, topic, published, collected, reply_count)
                        VALUES(?, ?, 'body', 'author', ?, ?, ?, ?, ?)""",
                        (pid, title, src, topic, pub, col, rc),
                    )
            with TestClient(app) as client:
                login(client)
                latest = client.get("/v1/posts?mode=latest").json()
                self.assertEqual([p["id"] for p in latest["items"]], [1, 2, 6, 3, 4, 5])

                # Recommend alternates sources instead of stacking A1, A2, A3
                rec = client.get("/v1/posts?mode=recommend").json()
                rec_sources = [p["source"] for p in rec["items"]]
                self.assertNotEqual(rec_sources[0], rec_sources[1])
                self.assertNotEqual(rec_sources[1], rec_sources[2])
                self.assertEqual(len(rec["items"]), 6)

                # Hot excludes reply_count=None (id 3), keeps 0 (id 5), and matches /v1/discover/hot
                hot = client.get("/v1/posts?mode=hot").json()
                hot_ids = [p["id"] for p in hot["items"]]
                self.assertNotIn(3, hot_ids)
                self.assertIn(5, hot_ids)
                disc1 = client.get("/v1/discover/hot?offset=0&limit=3").json()
                disc2 = client.get("/v1/discover/hot?offset=3&limit=3").json()
                self.assertEqual([p["id"] for p in disc1["items"] + disc2["items"]], hot_ids)
                self.assertTrue(disc1["has_more"])
                self.assertFalse(disc2["has_more"])

                # Invalid mode & mismatched mode cursor rejected
                self.assertEqual(client.get("/v1/posts?mode=random").status_code, 400)
                self.assertEqual(
                    client.get("/v1/posts?mode=latest&cursor=hot.6.10").status_code, 400
                )
                # Discover hot snapshot pins batch pagination even after new posts arrive
                disc_snap = disc1["snapshot"]
                with database(directory) as db:
                    db.execute(
                        """INSERT INTO posts(id, title, body, author, source, topic, published, collected, reply_count)
                        VALUES(99, 'LateHot', 'body', 'author', 'SrcD', '工具', 9000, 9000, 999)"""
                    )
                disc2_pinned = client.get(
                    f"/v1/discover/hot?offset=3&limit=3&snapshot={disc_snap}"
                ).json()
                self.assertEqual([p["id"] for p in disc2_pinned["items"]], [p["id"] for p in disc2["items"]])
                self.assertNotIn(99, [p["id"] for p in disc2_pinned["items"]])

                # Hidden topic applies consistently across all modes and discover
                client.put("/v1/preferences/topic", json={"topic": "见闻", "hidden": True})
                hot_hidden = [p["id"] for p in client.get("/v1/posts?mode=hot").json()["items"]]
                disc_hidden = [p["id"] for p in client.get("/v1/discover/hot?limit=10").json()["items"]]
                self.assertEqual(hot_hidden, disc_hidden)
                self.assertNotIn(4, hot_hidden)
                self.assertNotIn(5, hot_hidden)


class CatalogAndProtocolTests(unittest.TestCase):
    def test_rss1_rdf_v2ex_and_lobsters_json_parsing(self):
        import gzip
        import json

        from server.extract import parse_feed
        from server.net import FetchError, _decompress_body

        rdf_feed = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"'
            b' xmlns="http://purl.org/rss/1.0/"'
            b' xmlns:dc="http://purl.org/dc/elements/1.1/">'
            b'<channel><title>RDF Feed</title><link>https://rdf.example/</link></channel>'
            b'<item rdf:about="https://rdf.example/1">'
            b'<title>RDF Article</title>'
            b'<link>https://rdf.example/1</link>'
            b'<description><![CDATA[<p>RDF summary text.</p>]]></description>'
            b'<dc:date>2026-12-25T10:00:00Z</dc:date>'
            b'<dc:creator>rdf-author</dc:creator>'
            b'</item></rdf:RDF>'
        )
        rdf_items = parse_feed(b"\xef\xbb\xbf  " + rdf_feed, 1000, "RDFSite", "https://rdf.example/rss")
        self.assertEqual(len(rdf_items), 1)
        self.assertEqual(rdf_items[0]["title"], "RDF Article")
        self.assertEqual(rdf_items[0]["author"], "rdf-author")
        self.assertEqual(rdf_items[0]["link"], "https://rdf.example/1")

        v2ex_payload = json.dumps(
            [
                {
                    "id": 99001,
                    "title": "NAS 折腾记录",
                    "url": "https://www.v2ex.com/t/99001",
                    "replies": 18,
                    "created": 1798112000,
                    "content_rendered": "<p>分享我的轻量容器配置</p>",
                    "member": {"username": "zhou"},
                }
            ]
        ).encode("utf-8")
        v2ex_items = parse_feed(v2ex_payload, 1000, "V2EX")
        self.assertEqual(len(v2ex_items), 1)
        self.assertEqual(v2ex_items[0]["post_kind"], "discussion")
        self.assertEqual(v2ex_items[0]["reply_count"], 18)
        self.assertEqual(v2ex_items[0]["author"], "zhou")
        self.assertEqual(v2ex_items[0]["discussion_url"], "https://www.v2ex.com/t/99001")
        self.assertIn("轻量容器配置", v2ex_items[0]["full_html"])

        lobsters_payload = json.dumps(
            [
                {
                    "short_id": "abc123",
                    "title": "Minimal SQLite Tips",
                    "url": "https://sqlite.example/tips?utm_source=lb",
                    "comments_url": "https://lobste.rs/s/abc123/minimal_sqlite_tips",
                    "comment_count": 24,
                    "score": 55,
                    "created_at": "2026-12-25T09:00:00Z",
                    "submitter_user": {"username": "alice"},
                },
                {
                    "short_id": "def456",
                    "title": "What RSS reader do you use?",
                    "url": "",
                    "comments_url": "https://lobste.rs/s/def456/what_rss_reader",
                    "comment_count": 12,
                    "score": 9,
                    "created_at": "2026-12-25T08:00:00Z",
                    "submitter_user": "bob",
                },
            ]
        ).encode("utf-8")
        lb_items = parse_feed(lobsters_payload, 1000, "Lobsters")
        self.assertEqual(len(lb_items), 2)
        self.assertEqual(lb_items[0]["post_kind"], "article")
        self.assertEqual(lb_items[0]["reply_count"], 24)
        self.assertEqual(lb_items[0]["score"], 55)
        self.assertEqual(lb_items[0]["author"], "alice")
        self.assertEqual(lb_items[0]["discussion_url"], "https://lobste.rs/s/abc123/minimal_sqlite_tips")
        self.assertEqual(lb_items[1]["post_kind"], "discussion")
        self.assertEqual(lb_items[1]["link"], "https://lobste.rs/s/def456/what_rss_reader")
        self.assertEqual(lb_items[1]["author"], "bob")

        # gzip decompression respects max_bytes (blocks gzip bombs)
        raw = b"<rss>" + (b"a" * 2000) + b"</rss>"
        compressed = gzip.compress(raw)
        self.assertEqual(_decompress_body(compressed, "gzip", 5000), raw)
        with self.assertRaises(FetchError) as ctx:
            _decompress_body(compressed, "gzip", 500)
        self.assertEqual(ctx.exception.status_code, 502)

    def test_catalog_import_idempotent_rejects_private_and_keeps_paused_state(self):
        from server.net import FetchResponse
        from server.storage import database

        clock = [5000.0]
        feeds = {
            f"https://src{i}.example/rss": _rss(
                f"<item><title>Story {i}</title><guid>g{i}</guid>"
                f"<link>https://src{i}.example/p/{i}</link><description>Item {i}</description></item>"
            )
            for i in range(1, 6)
        }

        def fake_fetch(url, **_kwargs):
            return FetchResponse(200, url, {}, feeds[url])

        batch = {
            "sources": [
                {"name": f"Src{i}", "url": f"https://src{i}.example/rss", "topic": "技术", "interval_sec": 1800}
                for i in range(1, 6)
            ]
        }

        with TemporaryDirectory() as directory:
            app = create_app(directory, now=lambda: clock[0], fetch=fake_fetch)
            initialize(directory, "tester", PASSWORD)
            with database(directory) as db:
                db.execute("DELETE FROM sources")
            with TestClient(app) as client:
                self.assertEqual(client.post("/v1/sources/import", json=batch).status_code, 401)
                login(client)

                # Reject entire batch when any URL points to loopback/private host
                bad_batch = {
                    "sources": batch["sources"][:2]
                    + [{"name": "BadLocal", "url": "http://127.0.0.1/rss", "topic": "技术"}]
                }
                self.assertEqual(client.post("/v1/sources/import", json=bad_batch).status_code, 400)
                self.assertEqual(client.get("/v1/sources").json(), [])

                # Initial import adds all 5
                first = client.post("/v1/sources/import", json=batch)
                self.assertEqual(first.status_code, 200)
                self.assertEqual(first.json(), {"added": 5, "skipped": 0, "total": 5})

                # Pause source 1, re-import same batch (plus a tracking-param duplicate) -> idempotent, keeps paused state
                sources = client.get("/v1/sources").json()
                s1_id = next(s["id"] for s in sources if s["name"] == "Src1")
                client.patch(f"/v1/sources/{s1_id}", json={"enabled": False})
                dup_batch = {
                    "sources": batch["sources"]
                    + [{"name": "Src2Dup", "url": "http://www.src2.example/rss?utm_source=test", "topic": "技术"}]
                }
                second = client.post("/v1/sources/import", json=dup_batch)
                self.assertEqual(second.status_code, 200)
                self.assertEqual(second.json(), {"added": 0, "skipped": 6, "total": 5})

                s1_after = next(s for s in client.get("/v1/sources").json() if s["id"] == s1_id)
                self.assertFalse(s1_after["enabled"])

                # Scheduler refreshes the remaining 4 enabled sources while skipping paused Src1
                app.state.scheduler.tick()
                titles = {p["title"] for p in client.get("/v1/posts").json()["items"]}
                self.assertEqual(titles, {"Story 2", "Story 3", "Story 4", "Story 5"})


class MaintenanceAndRestoreTests(unittest.TestCase):
    def test_retention_cleanup_prunes_old_ordinary_posts_preserves_saves_and_caps_media(self):
        from server import maintenance
        from server.net import FetchResponse
        from server.storage import database

        now_ts = [1_800_000_000.0]
        old_ts = int(now_ts[0]) - 35 * 86400
        fresh_ts = int(now_ts[0]) - 5 * 86400
        img_saved = b"S" * 400
        img_old = b"O" * 400
        img_new = b"N" * 400
        media_map = {
            "https://img.example/saved.png": img_saved,
            "https://img.example/old.png": img_old,
            "https://img.example/new.png": img_new,
        }

        def fake_fetch(url, **_kwargs):
            return FetchResponse(200, url, {"content-type": "image/png"}, media_map[url])

        with TemporaryDirectory() as directory:
            app = create_app(
                directory,
                now=lambda: now_ts[0],
                fetch=fake_fetch,
                media_max_bytes=900,
            )
            initialize(directory, "tester", PASSWORD)
            with database(directory) as db:
                db.execute("DELETE FROM sources")
                db.executemany(
                    """INSERT INTO posts(id, title, body, author, source, topic, published, collected, image, blocks, content_kind)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    [
                        (1, "Old Ordinary", "old", "a", "RemovedSrc", "技术", old_ts, old_ts, "https://img.example/old.png", "[]", "summary"),
                        (2, "Old Saved", "saved body", "a", "RemovedSrc", "技术", old_ts, old_ts, "https://img.example/saved.png", '[{"type":"paragraph","text":"保留全文"}]', "full"),
                        (3, "Fresh Story", "fresh", "a", "LiveSrc", "见闻", old_ts, fresh_ts, "https://img.example/new.png", "[]", "summary"),
                    ],
                )
                db.executemany(
                    "INSERT INTO entries(source, guid, post, source_name) VALUES(?,?,?,?)",
                    [("RemovedSrc", "g1", 1, "RemovedSrc"), ("RemovedSrc", "g2", 2, "RemovedSrc"), ("LiveSrc", "g3", 3, "LiveSrc")],
                )
                db.execute("INSERT INTO saves(post_id, saved_at) VALUES(2, ?)", (old_ts,))
                db.execute("INSERT INTO read_history(post_id, read_at) VALUES(1, ?)", (old_ts,))
                db.execute("INSERT INTO likes(post_id, liked_at) VALUES(1, ?)", (old_ts,))

            with TestClient(app) as client:
                login(client)
                # Fetch saved image first, then old image, then fresh image (exceeds 900B cap)
                self.assertEqual(client.get("/v1/posts/2/media/cover").status_code, 200)
                now_ts[0] += 10
                self.assertEqual(client.get("/v1/posts/1/media/cover").status_code, 200)
                now_ts[0] += 10
                self.assertEqual(client.get("/v1/posts/3/media/cover").status_code, 200)

                report = maintenance.cleanup(
                    directory, now=lambda: now_ts[0], retention_days=30, media_max_bytes=900
                )
                self.assertEqual(report["posts_deleted"], 1)
                self.assertEqual(report["entries_deleted"], 1)
                self.assertEqual(report["posts_remaining"], 2)
                self.assertEqual(report["saves_remaining"], 1)
                self.assertLessEqual(report["media_bytes"], 900)

                # Verify orphan personal rows are cascaded on cleanup
                self.assertEqual(client.get("/v1/history").json(), [])
                self.assertEqual(client.get("/v1/likes").json(), [])
                # Old ordinary post gone, saved post & full blocks survive even after source removal
                self.assertEqual(client.get("/v1/posts/1").status_code, 404)
                saved_detail = client.get("/v1/posts/2")
                self.assertEqual(saved_detail.status_code, 200)
                self.assertEqual(saved_detail.json()["blocks"][0]["text"], "保留全文")
                self.assertEqual([p["id"] for p in client.get("/v1/saves").json()["items"]], [2])
                # Saved post cover image stayed cached even though it was accessed earliest
                self.assertIsNotNone(
                    maintenance.get_cached_media(directory, "https://img.example/saved.png", now=lambda: now_ts[0])
                )

    def test_consistent_backup_restore_to_isolated_dir_and_reject_corrupt_or_existing(self):
        from pathlib import Path
        from server import maintenance

        with TemporaryDirectory() as src_dir, TemporaryDirectory() as out_dir, TemporaryDirectory() as dst_dir:
            app = create_app(src_dir, demo=True)
            initialize(src_dir, "tester", PASSWORD)
            with TestClient(app) as client:
                login(client)
                token = client.headers["Authorization"]
                folder_id = client.post("/v1/folders", json={"name": "精选"}).json()["id"]
                client.put("/v1/posts/25/state", json={"read": True, "liked": True, "saved": True, "folder_id": folder_id})
                client.put("/v1/preferences/topic", json={"topic": "家庭实验室", "hidden": True})
                src_count = len(client.get("/v1/sources").json())

            backup_file = Path(out_dir) / "shiqu-backup.tar.gz"
            manifest = maintenance.backup_library(src_dir, backup_file)
            self.assertEqual(manifest["counts"]["saves"], 1)
            self.assertEqual(manifest["counts"]["folders"], 1)
            self.assertEqual(manifest["counts"]["read_history"], 1)
            self.assertEqual(manifest["counts"]["likes"], 1)
            self.assertEqual(manifest["counts"]["sources"], src_count)

            # Corrupt backup rejected safely without creating target DB
            bad_file = Path(out_dir) / "corrupt.tar.gz"
            bad_file.write_bytes(b"not-a-valid-tar-archive")
            with self.assertRaises(ValueError):
                maintenance.restore_library(bad_file, Path(dst_dir) / "bad_target")
            self.assertFalse((Path(dst_dir) / "bad_target" / "reader.sqlite").exists())

            # Existing volume rejected safely without overwriting
            with self.assertRaises(ValueError):
                maintenance.restore_library(backup_file, src_dir)

            # Isolated empty directory restores cleanly and preserves everything
            restored_dir = Path(dst_dir) / "isolated"
            result = maintenance.restore_library(backup_file, restored_dir)
            self.assertEqual(result["counts"]["saves"], 1)
            with TestClient(create_app(restored_dir)) as restored_client:
                login(restored_client)
                self.assertEqual(restored_client.get("/v1/stats").json(), {"read": 1, "saved": 1, "liked": 1})
                self.assertEqual([p["id"] for p in restored_client.get("/v1/saves").json()["items"]], [25])
                self.assertEqual(restored_client.get("/v1/folders").json()[0]["name"], "精选")
                self.assertEqual(restored_client.get("/v1/preferences").json()["hidden_topics"], ["家庭实验室"])
                self.assertEqual(len(restored_client.get("/v1/sources").json()), src_count)
            # Original service volume remains intact
            with TestClient(create_app(src_dir)) as orig_client:
                orig_client.headers["Authorization"] = token
                self.assertEqual(orig_client.get("/v1/stats").json(), {"read": 1, "saved": 1, "liked": 1})

    def test_resolve_public_ip_doh_fallback(self):
        from unittest.mock import patch

        from server import net

        # Fake-IP from system DNS falls back to DoH and returns the public IP
        with patch.object(net, "_getaddrinfo_bounded", return_value=["198.18.0.38"]), patch.object(
            net, "_doh_resolve_public_ip", return_value="192.0.66.108"
        ) as doh_mock:
            ip = net.resolve_public_ip("www.nasa.gov", 443)
            self.assertEqual(ip, "192.0.66.108")
            doh_mock.assert_called_once()

        # Non-public system DNS with DoH returning None or private IP still rejects
        with patch.object(net, "_getaddrinfo_bounded", return_value=["198.18.0.38"]), patch.object(
            net, "_doh_resolve_public_ip", return_value=None
        ):
            with self.assertRaises(net.FetchError) as ctx:
                net.resolve_public_ip("www.nasa.gov", 443)
            self.assertEqual(ctx.exception.detail, "订阅地址没有解析到公网")

        with patch.object(net, "_getaddrinfo_bounded", return_value=["10.0.0.1"]), patch.object(
            net, "_doh_resolve_public_ip", return_value="127.0.0.1"
        ):
            with self.assertRaises(net.FetchError) as ctx:
                net.resolve_public_ip("internal.example", 443)
            self.assertEqual(ctx.exception.detail, "订阅地址没有解析到公网")

        # IP literals MUST NEVER call DoH
        for literal in ("127.0.0.1", "198.18.0.38"):
            with patch.object(net, "_doh_resolve_public_ip") as doh_mock:
                with self.assertRaises(net.FetchError) as ctx:
                    net.resolve_public_ip(literal, 443)
                self.assertEqual(ctx.exception.detail, "订阅地址没有解析到公网")
                doh_mock.assert_not_called()

    def test_source_icon_discovery_cache_and_hydration(self):
        from server import source
        from server.net import FetchResponse

        self.assertEqual(
            source.source_site_origin("https://hn.algolia.com/api/v1/search?tags=front_page"),
            "https://news.ycombinator.com",
        )
        self.assertEqual(
            source.source_site_origin("https://feeds.arstechnica.com/arstechnica/index"),
            "https://arstechnica.com",
        )
        self.assertEqual(
            source.source_site_origin("https://rss.example.com/feed"),
            "https://example.com",
        )

        valid_png = b"\x89PNG\r\n\x1a\n" + (b"\x01\x02\x03\x04" * 40)
        tiny_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 20
        calls: list[str] = []

        def fake_fetch(url, headers=None):
            calls.append(url)
            if url == "https://news.example/":
                html = (
                    b"<html><head>"
                    b'<link rel="icon" type="image/svg+xml" href="/logo.svg">'
                    b'<link rel="icon" sizes="16x16" href="/tiny.png">'
                    b'<link rel="apple-touch-icon" sizes="128x128" href="/apple.png">'
                    b"</head></html>"
                )
                return FetchResponse(200, url, {"content-type": "text/html"}, html)
            if url == "https://news.example/logo.svg":
                return FetchResponse(200, url, {"content-type": "image/svg+xml"}, b"<svg>" + b"x" * 200)
            if url == "https://news.example/tiny.png":
                return FetchResponse(200, url, {"content-type": "image/png"}, tiny_png)
            if url == "https://news.example/apple.png":
                return FetchResponse(200, url, {"content-type": "image/png"}, valid_png)
            return FetchResponse(404, url, {}, b"")

        with TemporaryDirectory() as directory:
            app = create_app(directory, demo=True, fetch=fake_fetch)
            initialize(directory, LOGIN["name"], LOGIN["password"])
            with TestClient(app) as client:
                login(client)
                created = client.post(
                    "/v1/sources",
                    json={"name": "样本 · 海岸手记", "url": "https://feeds.news.example/rss", "topic": "在路上"},
                )
                created.raise_for_status()
                sid = created.json()["id"]

                # Posts hydrate with source_icon
                items = client.get("/v1/posts").json()["items"]
                post25 = next(p for p in items if p["id"] == 25)
                self.assertEqual(post25["source_icon"], f"/v1/sources/{sid}/icon")

                # First fetch discovers apple-touch-icon and skips svg/tiny images
                r1 = client.get(f"/v1/sources/{sid}/icon")
                self.assertEqual(r1.status_code, 200)
                self.assertEqual(r1.headers["content-type"], "image/png")
                self.assertEqual(r1.content, valid_png)
                self.assertNotIn("https://news.example/logo.svg", calls)
                self.assertEqual(len(calls), 2)

                # Second fetch hits media_cache without calling fake_fetch again
                r2 = client.get(f"/v1/sources/{sid}/icon")
                self.assertEqual(r2.status_code, 200)
                self.assertEqual(r2.content, valid_png)
                self.assertEqual(len(calls), 2)
                from server.storage import database
                with database(directory) as writer:
                    writer.execute("BEGIN IMMEDIATE")
                    self.assertEqual(client.get(f"/v1/sources/{sid}/icon").content, valid_png)
                from server.maintenance import prune_media_cache
                prune_media_cache(directory, max_bytes=0)
                with database(directory) as writer:
                    writer.execute("BEGIN IMMEDIATE")
                    self.assertEqual(client.get(f"/v1/sources/{sid}/icon").content, valid_png)
