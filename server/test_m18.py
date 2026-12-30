import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from uuid import uuid4

from fastapi.testclient import TestClient

from server.app import create_app
from server.auth import initialize
from server.net import FetchResponse
from server.storage import database
from server.test_m6 import PASSWORD, _login


class Collections(TestCase):
    def setUp(self):
        self.root = self.enterContext(TemporaryDirectory())
        self.now = 1800000000
        initialize(self.root, "tester", PASSWORD)
        self.online = True
        self.data = Path(self.root)
        self.image = base64.b64decode(
            "R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=="
        )
        self.catalog = json.loads(Path("server/square.json").read_text())
        self.nasa = next(row for row in self.catalog if row["name"] == "NASA")
        self.nasa.update(archive=True, basis="仅测试样本")
        self.start()

    def fetch(self, url, headers=None):
        if not self.online:
            raise TimeoutError()
        if url.endswith("/report.pdf"):
            return FetchResponse(
                200, url, {"content-type": "application/pdf"}, b"%PDF-1.4\n%%EOF"
            )
        if url == self.nasa["url"]:
            rss = b"""<rss version="2.0"><channel><item><title>New</title><link>https://example.org/story</link>
                <description><![CDATA[<p>Updated story</p><p>Second paragraph</p>]]></description>
                </item></channel></rss>"""
            return FetchResponse(200, url, {}, rss)
        return FetchResponse(200, url, {"content-type": "image/gif"}, self.image)

    def start(self):
        (self.data / "square.json").write_text(json.dumps(self.catalog))
        self.app = create_app(
            self.root, fetch=self.fetch, now=lambda: self.now, archives=True
        )
        self.a = self.enterContext(TestClient(self.app))
        self.b = self.enterContext(TestClient(self.app))
        _login(self.a)
        _login(self.b, "Other")
        if self.a.get("/v1/posts/1").status_code == 200:
            return
        with database(self.root) as db:
            for pid in (1, 2, 3):
                db.execute(
                    """INSERT INTO posts(id,title,source,body,author,published,collected)
                    VALUES(?,'SQLite','样本','深海星云实验记录','作者',?,?)""",
                    (pid, self.now, self.now),
                )

    def state(self, client, pid=1, **values):
        return client.put(f"/v1/posts/{pid}/state", json=values)

    def test_resume(self):
        for client, percent in [(self.a, 80), (self.b, 30)]:
            client.put(
                f"/v1/reading-sessions/{uuid4()}",
                json=dict(post_id=1, scene="latest", active_ms=4000, progress=percent),
            ).raise_for_status()
        self.assertEqual(self.b.get("/v1/posts/1").json()["progress"], 80)
        self.state(self.a, reread=True, generation=0).raise_for_status()
        self.b.put(
            f"/v1/reading-sessions/{uuid4()}",
            json=dict(
                post_id=1, scene="latest", active_ms=4000, progress=95, generation=0
            ),
        ).raise_for_status()
        self.assertEqual(self.a.get("/v1/posts/1").json()["progress"], 0)

    def test_stale_writes(self):
        for field in ("saved", "liked"):
            key = field + "_version"
            self.state(self.a, **{field: True, key: 0}).raise_for_status()
            self.state(self.b, **{field: False, key: 1}).raise_for_status()
            self.assertEqual(
                self.state(self.a, **{field: True, key: 0}).status_code, 409
            )
            self.assertFalse(self.b.get("/v1/posts/1").json()[field])
        self.state(self.a, saved=True)
        response = self.state(self.b, folder_id=9999)
        self.assertIn("重新选择", response.text)
        self.assertTrue(self.a.get("/v1/posts/1").json()["saved"])

    def test_organize(self):
        for pid in (1, 2):
            self.state(self.a, pid, saved=True)
        self.state(self.a, tags=["空间", "research"], note="待复核").raise_for_status()
        self.state(self.b, add_tags=["空间", "重点"]).raise_for_status()
        result = self.b.get(
            "/v1/saves", params=dict(tag="空间", source="样本", since=self.now)
        ).json()["items"]
        self.assertEqual([r["id"] for r in result], [1])
        self.assertEqual(result[0]["tags"], ["空间", "research", "重点"])
        self.assertEqual(result[0]["note"], "待复核")
        self.state(self.b, saved=False)
        self.assertEqual(self.state(self.a, add_tags=["过期"]).status_code, 409)

    def test_search(self):
        for pid in (1, 2):
            self.state(
                self.a, pid, saved=True, tags=["收藏夹"], note="Blue Moon"
            ).raise_for_status()
        for q in ("海星云", "星云", "SQLite", "blue moon", "收藏夹"):
            result = self.b.get(
                "/v1/search", params=dict(scope="saved", q=q, limit=1, offset=1)
            ).json()
            self.assertEqual([r["id"] for r in result["items"]], [1], q)
        self.a.post("/v1/saves/rebuild").raise_for_status()
        self.state(self.a, note="changed")
        self.state(self.a, 2, saved=False)
        self.assertEqual(self.b.get("/v1/saves?q=moon").json()["items"], [])
        self.assertEqual(
            len(self.b.get("/v1/saves?q=changed&tag=收藏夹").json()["items"]), 1
        )

    def permit(self, pid=1):
        with database(self.root) as db:
            db.execute(
                "UPDATE posts SET content_kind='full',source='NASA',image='https://example.org/img.jpg' WHERE id=?",
                (pid,),
            )
            db.execute(
                "INSERT INTO entries(source,guid,post,source_id) VALUES('NASA',?,?,1)",
                (str(pid), pid),
            )

    def test_archived_image(self):
        self.permit()
        self.state(self.a, saved=True).raise_for_status()
        self.online = False
        self.a.delete("/v1/storage/cache").raise_for_status()
        self.assertEqual(len(list((self.data / "archives/assets").iterdir())), 1)
        versions = self.b.get("/v1/archives/1").json()["versions"]
        article = self.b.get(versions[0]["url"]).json()
        self.assertEqual(article["body"], "深海星云实验记录")
        self.assertEqual(self.b.get(article["image"]).content, self.image)
        self.state(self.b, 2, saved=True)
        self.assertEqual(self.a.get("/v1/archives/2").json()["status"], "link")

    def test_retry_and_capacity(self):
        self.permit()
        self.online = False
        self.state(self.a, saved=True)
        path = "/v1/archives/1"
        self.assertEqual(self.b.get(path).json()["status"], "partial")
        self.online = True
        self.b.put("/v1/archive-storage", json={"limit": 1}).raise_for_status()
        self.assertIn("容量", self.b.post(path).json()["reason"])
        self.b.put("/v1/archive-storage", json={"limit": 1000000}).raise_for_status()
        self.assertEqual(self.a.post(path).json()["status"], "complete")
        self.assertEqual(
            self.b.get("/v1/archive-storage").json()["assets"], len(self.image)
        )
        self.assertEqual(self.a.get("/v1/saves?status=partial").json()["items"], [])
        self.assertEqual(
            self.a.get("/v1/saves?status=complete").json()["items"][0][
                "archive_status"
            ],
            "complete",
        )

    def test_versions(self):
        self.permit()
        self.state(self.a, saved=True)
        path = "/v1/archives/1"
        for n in (2, 3, 4, 4):
            with database(self.root) as db:
                db.execute("UPDATE posts SET body=? WHERE id=1", (f"内容{n}",))
            versions = self.a.post(path).json()["versions"]
        self.assertEqual([v["id"] for v in versions], [4, 3, 1])
        self.assertEqual(
            [self.b.get(v["url"]).json()["body"] for v in versions],
            ["内容4", "内容3", "深海星云实验记录"],
        )
        self.assertEqual(len(list((self.data / "archives/assets").iterdir())), 1)
        self.image = b"broken"
        self.assertEqual(self.a.post(path).json()["versions"], versions)
        (self.data / "archives/articles/4.json").write_bytes(b"bad")
        self.assertEqual(self.a.get(versions[0]["url"]).status_code, 409)
        self.assertEqual(self.a.get(versions[1]["url"]).status_code, 200)

    def test_shared_trash(self):
        for pid in (1, 2):
            self.permit(pid)
            self.state(self.a, pid, saved=True, note="保留")
        self.state(self.a, saved=False)
        path = "/v1/archive-trash"
        self.assertEqual(self.b.get(path).json()[0]["id"], 1)
        self.now += 29 * 86400
        self.state(self.b, saved=True)
        self.assertEqual(self.a.get("/v1/saves").json()["items"][0]["note"], "保留")
        self.state(self.b, saved=False)
        self.now += 30 * 86400
        _login(self.a)
        self.assertEqual(self.a.get(path).json(), [])
        self.assertEqual(self.a.get("/v1/archives/1").status_code, 404)
        self.assertEqual(
            self.a.get(self.a.get("/v1/archives/2/2").json()["image"]).content,
            self.image,
        )
        self.state(self.a, 2, saved=False)
        self.a.put(path + "/2", json={"permanent": True}).raise_for_status()
        self.now += 31 * 86400
        _login(self.b)
        _login(self.a)
        self.assertTrue(self.b.get(path).json()[0]["permanent"])
        self.assertNotEqual(self.b.delete(path).status_code, 200)
        self.b.delete(path + "?confirm=true").raise_for_status()
        self.assertEqual(len(list((self.data / "archives/assets").iterdir())), 0)

    def test_revoked(self):
        self.permit()
        self.state(self.a, saved=True)
        self.nasa.update(display="blocked", fetch="none", basis="")
        self.start()
        self.assertNotIn("深海", self.a.get("/v1/posts/1").text)
        self.assertNotIn("深海", self.a.get("/v1/saves?q=深海").text)
        self.assertEqual(self.b.get("/v1/archives/1/1").status_code, 403)
        self.assertEqual(self.b.post("/v1/archives/1").status_code, 403)
        self.assertEqual(list((self.data / "archives/assets").iterdir()), [])

    def test_unsubscribe_and_permissions(self):
        self.nasa.update(comments="read_only", attachments=True)
        self.start()
        self.permit()
        with database(self.root) as db:
            db.execute("UPDATE sources SET comment_policy='read_only' WHERE id=1")
            db.execute("""INSERT INTO post_comments(post_id,source_platform,source_name,external_id,author,body,url,fetched_at)
                VALUES(1,'example','NASA','a','读者','讨论内容','',1)""")
            db.execute(
                """INSERT INTO ai_results(post_id,task_type,content_hash,rule_version,
                source_text,result_text,status,created_at) VALUES(1,'summary','test','v1','','已有摘要','ready',?)""",
                (self.now,),
            )
            db.execute(
                "UPDATE posts SET blocks=? WHERE id=1",
                (
                    json.dumps(
                        [
                            dict(
                                type="paragraph",
                                text="资料",
                                links=[
                                    dict(
                                        url="https://example.org/file.pdf", text="附件"
                                    )
                                ],
                            )
                        ]
                    ),
                ),
            )
        self.state(self.a, saved=True)
        url = "/v1/archives/1/1"
        doc = self.a.get(url).json()
        self.assertEqual(doc["comments"][0]["body"], "讨论内容")
        self.assertEqual(doc["translations"][0]["result_text"], "已有摘要")
        self.assertEqual(doc["blocks"][0]["links"], [])
        self.a.patch(
            "/v1/sources/1", json={"comment_policy": "none"}
        ).raise_for_status()
        self.assertEqual(self.a.get(url).json()["comments"], [])
        self.state(self.a, saved=False)
        self.a.put("/v1/archive-trash/1", json={"permanent": True}).raise_for_status()
        self.a.delete("/v1/sources/1").raise_for_status()
        self.start()
        self.assertEqual(self.b.get(url).json()["body"], "深海星云实验记录")
        self.nasa["archive"] = False
        self.start()
        self.assertEqual(self.a.get(url).status_code, 403)

    def test_manual_refresh_retry(self):
        self.permit()
        with database(self.root) as db:
            db.execute("UPDATE posts SET link='https://example.org/story' WHERE id=1")
        self.state(self.a, saved=True)
        path = "/v1/archives/1"
        updated = self.a.post(path + "?refresh=true").json()["versions"]
        self.assertEqual(len(updated), 2)
        self.assertIn("Updated story", self.b.get(updated[0]["url"]).json()["body"])
        self.online = False
        self.a.post(path + "?refresh=true")
        self.online = True
        self.assertEqual(self.a.post(path).json()["versions"], updated)

    def test_sessions_and_folder(self):
        folder = self.a.post("/v1/folders", json={"name": "计划"}).json()["id"]
        self.state(self.a, saved=True, folder_id=folder, read=True)
        self.b.patch(
            f"/v1/folders/{folder}", json={"name": "已分类"}
        ).raise_for_status()
        self.assertEqual(self.a.get("/v1/folders").json()[0]["name"], "已分类")
        self.state(self.b, read=True)
        self.assertEqual(len(self.a.get("/v1/history").json()), 1)
        self.b.delete(f"/v1/folders/{folder}").raise_for_status()
        self.assertEqual(self.state(self.a, folder_id=folder).status_code, 404)
        self.assertIsNone(self.b.get("/v1/saves").json()["items"][0]["folder_id"])
        self.b.delete("/v1/sessions/current").raise_for_status()
        self.assertEqual(self.state(self.b, saved=False).status_code, 401)

    def test_backfill(self):
        from time import sleep

        self.permit()
        with database(self.root) as db:
            db.execute("INSERT INTO saves(post_id,saved_at) VALUES(1,?)", (self.now,))
        with TestClient(
            create_app(
                self.root,
                archives=True,
                background=True,
                now=lambda: self.now,
                fetch=self.fetch,
            )
        ) as c:
            _login(c)
            for _ in range(60):
                response = c.get("/v1/archives/1")
                if response.status_code == 200:
                    break
                sleep(0.05)
            self.assertEqual(response.json()["status"], "complete")
            self.state(c, saved=True)
            self.assertEqual(len(c.get("/v1/archives/1").json()["versions"]), 1)

    def test_expired_direct_link(self):
        self.permit()
        self.state(self.a, saved=True)
        url = "/v1/archives/1/1"
        image = self.a.get(url).json()["image"]
        self.state(self.b, saved=False)
        self.now += 30 * 86400
        _login(self.a)
        for path in (url, image, "/v1/archives/1"):
            self.assertEqual(self.a.get(path).status_code, 404)

    def test_pdf_grant_and_reference(self):
        self.nasa.update(attachments=True)
        self.start()
        self.permit()
        with database(self.root) as db:
            block = dict(
                type="paragraph",
                text="说明",
                links=[dict(text="报告", url="https://example.org/report.pdf")],
            )
            db.execute("UPDATE posts SET blocks=? WHERE id=1", (json.dumps([block]),))
        self.state(self.a, saved=True)
        self.online = False
        doc = self.b.get("/v1/archives/1/1").json()
        self.assertEqual(len(doc["manifest"]["assets"]), 2)
        path = doc["blocks"][0]["links"][0]["url"]
        self.assertTrue(path.startswith("/v1/archives/1/1/assets/"))
        self.assertEqual(self.b.get(path).content, b"%PDF-1.4\n%%EOF")
        self.assertNotEqual(
            self.b.get(path.replace("archives/1/", "archives/2/")).status_code, 200
        )
