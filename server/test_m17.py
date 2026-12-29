from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from fastapi.testclient import TestClient

from server.test_m16 import SubscriptionFixture
from server.app import create_app
from server.storage import database
from server.test_m6 import _login


class Briefs(SubscriptionFixture):
    def today(self):
        response = self.c.get("/v1/briefs/today")
        response.raise_for_status()
        return response.json()

    def test_schedule(self):
        self.now = int(datetime.fromisoformat("2027-01-15T06:59:59+08:00").timestamp())
        with ThreadPoolExecutor(4) as workers:
            issues = list(workers.map(lambda _: self.today()["edition"], range(4)))
        self.assertEqual({i["date_key"] for i in issues}, {"2027-01-15"})
        self.assertEqual(len({i["id"] for i in issues}), 1)

    def configure(self, **changes):
        settings = dict(self.today()["settings"], **changes)
        self.c.put("/v1/briefs/settings", json=settings).raise_for_status()

    def test_disable_and_reenable(self):
        self.now = int(datetime.fromisoformat("2027-01-15T06:00:00+08:00").timestamp())
        self.configure(hour=10, minute=15)
        self.now += 4 * 3600
        self.assertIsNone(self.today()["edition"])
        self.configure(enabled=False)
        self.now += 86400 + 3600
        self.assertIsNone(self.today()["edition"])
        self.configure(enabled=True)
        self.assertEqual(self.today()["edition"]["date_key"], "2027-01-16")

    def test_sections(self):
        feed = self.subscribe("News")
        self.create()
        for title in ["甲新闻", "乙新闻", "Apple 动态", "社区讨论", "深度报道", "远方见闻"]:
            self.collect(feed, title, "现场记录" * (250 if title == "深度报道" else 10))
        with database(self.root) as db:
            db.execute("UPDATE posts SET reply_count=18 WHERE title='社区讨论'")
        items = self.today()["edition"]["items"]
        self.assertEqual([i["section"] for i in items],
                         ["今日重点", "今日重点", "关注动态", "社区热议", "深度阅读", "意外发现"])
        self.assertEqual([i["title"] for i in items[2:5]], ["Apple 动态", "社区讨论", "深度报道"])
        self.now += 86400
        self.assertEqual(self.today()["edition"]["items"], [])

    def test_count_and_sections(self):
        self.now = int(datetime.fromisoformat("2027-01-15T01:00:00+08:00").timestamp())
        self.configure(count=15, sections=["今日重点"])
        feed = self.subscribe("News")
        for n in range(16):
            self.collect(feed, f"人物专访 {n}", "描述一段历史的变迁" * 5)
        self.now += 36000
        items = self.today()["edition"]["items"]
        self.assertEqual(len(items), 15)
        self.assertEqual({i["section"] for i in items}, {"今日重点"})

    def test_local(self):
        self.create()
        self.collect(self.subscribe("News"), "Apple 发布新产品", "现场记录" * 8)
        issue = self.today()["edition"]
        self.assertIn("Apple", issue["intro"])
        self.assertTrue(80 <= len(issue["intro"]) <= 150)
        self.assertTrue(issue["items"][0]["reason"])
        self.assertTrue(issue["items"][0]["link"].startswith("https://"))
        self.assertFalse(self.model_calls)

    def test_archive(self):
        from server.maintenance import cleanup

        feed = self.subscribe("News")
        self.collect(feed, "旧闻", "来自本地的旧闻记录" * 4)
        day = self.today()["date_key"]
        url = "/v1/briefs/" + day
        self.now += 89 * 86400
        cleanup(self.root, now=lambda: self.now)
        _login(self.c)
        self.assertIn("清理", self.c.get(url).json()["items"][0]["archived_notice"])
        self.assertEqual([r["date_key"] for r in self.c.get("/v1/briefs").json()["editions"]], [day])
        self.now += 86400
        self.assertEqual(self.c.get(url).status_code, 404)
        self.assertEqual(self.c.get("/v1/briefs").json()["editions"], [])

    def test_redaction(self):
        feed = self.subscribe("News")
        self.collect(feed, "敏感测试文章", "撤权后不可再访问的文章" * 4)
        url = "/v1/briefs/" + self.today()["date_key"]
        for action in ["block_source", "block_topic"]:
            block = self.c.post("/v1/recommendations/feedback", json=dict(post_id=1, action=action))
            block.raise_for_status()
            self.assertNotIn("敏感测试文章", str(self.today()))
            self.assertNotIn("敏感测试文章", self.c.get("/v1/briefs").text)
            self.c.delete("/v1/recommendations/feedback/" + str(block.json()["id"])).raise_for_status()
        self.c.delete(feed).raise_for_status()
        self.assertNotIn("敏感测试文章", self.c.get(url).text)
        self.assertIn("撤权", self.c.get(url).text)

    def test_overlapping_roles(self):
        feed = self.subscribe("News")
        self.create()
        for name in ["甲", "乙", "丙", "Apple 快讯", "专题 Z", "Apple 专题 X"]:
            self.collect(feed, name, "实验过程和测试记录" * (100 if "专题" in name else 5))
        with database(self.root) as db:
            db.execute("UPDATE posts SET reply_count=32 WHERE title LIKE '%专题%'")
        items = self.today()["edition"]["items"]
        self.assertEqual([i["section"] for i in items],
                         ["今日重点", "今日重点", "关注动态", "社区热议", "深度阅读", "意外发现"])
        self.assertEqual(items[2]["title"], "Apple 快讯")

    def test_insufficient(self):
        self.collect(self.subscribe("News"), "缺少正文的条目", "短")
        self.assertEqual(self.today()["edition"]["items"], [])

    def test_restart_publishes_without_opening_today(self):
        import time

        self.now = int(datetime.fromisoformat("2027-01-15T06:00:00+08:00").timestamp())
        self.configure(hour=9, minute=45)
        self.now += 5 * 3600
        app = create_app(self.root, now=lambda: self.now, fetch=self.app.state.scheduler.fetch, background=True)
        with TestClient(app) as client:
            _login(client)
            for _ in range(30):
                rows = client.get("/v1/briefs").json()["editions"]
                if rows:
                    break
                time.sleep(0.05)
            self.assertEqual([r["date_key"] for r in rows], ["2027-01-15"])
            self.assertEqual(client.get("/v1/briefs/today").json()["settings"]["minute"], 45)

    def test_filters_and_live_state(self):
        feed = self.subscribe("News")
        self.c.put("/v1/interests", json={"choice": "fresh"}).raise_for_status()
        self.c.put("/v1/interests/control", json={"action": "disable"}).raise_for_status()
        for name in ["通用刊", "已读", "同事件甲", "同事件乙", "其他"]:
            self.collect(feed, name, "这是一段独立的新闻报道" * 6)
        self.c.put("/v1/posts/2/state", json={"read": True}).raise_for_status()
        with database(self.root) as db:
            db.execute("""INSERT INTO daily_editions(id,date_key,status,created_at,updated_at)
                VALUES(1,'2027-01-15','published',1,1)""")
            db.execute("""INSERT INTO daily_edition_items(edition_id,position,post_id,original_post_id,title,created_at)
                VALUES(1,1,1,1,'通用刊',1)""")
            db.execute("""INSERT INTO event_clusters(id,title,lead_post_id,created_at,updated_at)
                VALUES(1,'同事件',3,1,1)""")
            db.execute("""INSERT INTO event_cluster_members(cluster_id,post_id,position,added_at)
                VALUES(1,3,0,1),(1,4,1,1)""")
        issue = self.today()["edition"]
        ids = [i["post_id"] for i in issue["items"]]
        self.assertIn(set(ids), [{3, 5}, {4, 5}])
        for _ in range(2):
            for pid in ids:
                self.c.put(f"/v1/posts/{pid}/state", json={"saved": True}).raise_for_status()
        self.c.put("/v1/posts/5/state", json={"read": True}).raise_for_status()
        reopened = self.c.get("/v1/briefs/" + issue["date_key"]).json()
        self.assertEqual([i["post_id"] for i in reopened["items"]], ids)
        self.assertEqual(reopened["read_count"], 1)
        self.assertTrue(all(i["saved"] for i in reopened["items"]))
        self.assertEqual(len(self.c.get("/v1/saves").json()["items"]), 2)

    def test_summary_cache_and_revocation(self):
        from server import ai_reading

        self.collect(self.subscribe("News"), "城市夜车", "城市的夜班公交如何安排站点与换乘。" * 8)
        with database(self.root) as db:
            db.execute("UPDATE sources SET allow_ai=1 WHERE name='News'")
            db.execute("UPDATE ai_settings SET enabled=1")
            post = db.execute("SELECT * FROM posts WHERE id=1").fetchone()
            db.execute("""INSERT INTO ai_results(post_id,task_type,content_hash,rule_version,
                source_text,result_text,status,created_at) VALUES(1,'summary',?,?,'','夜班车延长了服务时间。','ready',?)""",
                       (ai_reading.compute_content_hash(post, "summary"), ai_reading.SUMMARY_RULE_VERSION, self.now))
        self.assertIn("夜班车延长", self.today()["edition"]["intro"])
        with database(self.root) as db:
            db.execute("UPDATE sources SET allow_ai=0")
        self.assertNotIn("夜班车延长", self.today()["edition"]["intro"])
        self.assertEqual(self.model_calls, [])

    def test_public_summary_faults_never_trigger_private_retries(self):
        from pathlib import Path
        from server.test_m8 import _setup_two_models, _err_resp

        feed = self.subscribe("News")
        self.collect(feed, "城市夜车", "城市的夜班公交如何安排站点与换乘。" * 60)
        self.create("私有标记", ["城市"])
        with database(self.root) as db:
            db.execute("UPDATE sources SET allow_ai=1 WHERE name='News'")
        calls = []

        def transport(url, payload, headers):
            calls.append(payload)
            if failure == "timeout":
                raise TimeoutError()
            return _err_resp(url, 500, "internal_error", "unavailable")

        app = create_app(self.root, now=lambda: self.now, ai_transport=transport,
                                  secret_key_path=Path(self.root, "test.key"))
        with TestClient(app) as client:
            _login(client)
            _setup_two_models(client)
            for failure in ("over_budget", "failed", "timeout"):
                self.now += 86400
                if failure != "over_budget":
                    self.collect(feed, "城市夜车" + failure, "新的班次路线信息" * 50)
                client.put("/v1/ai/settings", json={"daily_request_limit": 0 if failure == "over_budget" else 100}).raise_for_status()
                calls.clear()
                response = client.post(f"/v1/posts/{len(self.items)}/ai/summary")
                self.assertGreaterEqual(response.status_code, 400, response.text)
                self.assertEqual(bool(calls), failure != "over_budget", response.text)
                self.assertNotIn("私有标记", str(calls))
                calls.clear()
                intro = client.get("/v1/briefs/today").json()["edition"]["intro"]
                self.assertIn("城市夜车", intro)
                self.assertTrue(80 <= len(intro) <= 150)
                self.assertEqual(calls, [])

    def test_no_sections_and_limits(self):
        self.now = int(datetime.fromisoformat("2027-01-15T01:00:00+08:00").timestamp())
        self.collect(self.subscribe("News"), "新闻", "可以阅读的文章" * 10)
        for changes in (dict(count=2), dict(count=16), dict(hour=24), dict(minute=60),
                        dict(sections=["未知"]), dict(sections=["今日重点"] * 2)):
            self.assertEqual(self.c.put("/v1/briefs/settings", json=changes).status_code, 422)
        self.configure(count=3, sections=[])
        self.now += 36000
        self.assertEqual(self.today()["edition"]["items"], [])
        self.assertEqual(self.c.get("/v1/briefs/2027-01-14").status_code, 404)
        self.c.headers.pop("Authorization")
        for route in ["", "/today", "/2027-01-15"]:
            self.assertEqual(self.c.get("/v1/briefs" + route).status_code, 401)
        self.assertEqual(self.c.put("/v1/briefs/settings", json={}).status_code, 401)
