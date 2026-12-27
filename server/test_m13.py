"""Card 60: observable scoring requests and authenticated article features."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from server.app import create_app
from server.storage import database
from server.test_m6 import _create_phase1_db, _login
from server.test_m8 import _ok_resp, _setup_two_models


class ArticleFeatures(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        _create_phase1_db(directory)
        self.directory = directory
        with database(directory) as db:
            db.execute("""UPDATE posts SET source='PRIVATE-NAS', topic='PRIVATE-topic',
                title='SQLite 并发指南', body='公开实验对比多连接写入与读取时的性能差异和事务耗时。',
                blocks='[]', excerpt='' WHERE id IN (4, 8)""")
            db.execute("DELETE FROM entries WHERE post=5")
            db.execute("""UPDATE posts SET title='《红楼梦》人物赏析', body='', blocks='[]',
                       excerpt='', topic='人文' WHERE id=6""")
        self.calls = []
        self.timeout = self.malformed = False
        app = create_app(directory, ai_transport=self.receive, secret_key_path=Path(directory) / "master.key")
        self.client = self.enterContext(TestClient(app))
        _login(self.client, device="PRIVATE-device")
        self.path = "/v1/posts/4/ai/score"

    def receive(self, url, payload, headers):
        self.calls.append(payload)
        if self.timeout:
            raise TimeoutError("synthetic")
        if self.malformed:
            return _ok_resp(url, "not a score")
        return _ok_resp(url, json.dumps({"dimensions": {"depth": 16}, "tags": ["并发控制"]}))

    def test_score_only_sends_public_article(self):
        _setup_two_models(self.client)
        self.client.put("/v1/posts/4/state", json={"read": True}).raise_for_status()
        self.client.post(self.path).raise_for_status()
        request, = self.calls
        self.assertNotIn("PRIVATE", json.dumps(request))
        self.assertEqual(json.loads(request["messages"][-1]["content"]), {
            "title": "SQLite 并发指南", "text": "公开实验对比多连接写入与读取时的性能差异和事务耗时。",
            "post_kind": "article", "content_kind": "full",
        })

    def test_missing_article_permission_skips_both_batch_calls(self):
        _setup_two_models(self.client)
        result = self.client.post("/v1/ai/screening/run", json={"post_ids": [5]}).json()
        self.assertEqual(len(self.calls), 0)
        self.assertEqual(result["items"][0]["source_kind"], "local")

    def test_cached_score_connects_entity_to_topic_without_another_request(self):
        _setup_two_models(self.client)
        first = self.client.post(self.path).json()
        repeated = self.client.post(self.path).json()
        self.assertTrue(repeated["cached"])
        self.assertEqual(len(self.calls), 1)
        expected = {"tags": ["并发控制", "数据库"], "entities": ["SQLite"],
                    "relations": [{"entity": "SQLite", "topic": "数据库"}]}
        for result in (first, repeated, self.client.get(self.path).json()["result"]):
            self.assertEqual(result["features"], expected)

    def run_score_job(self, **options):
        self.client.post("/v1/ai/jobs", json={
            "task_type": "score", "post_id": 4, **options
        }).raise_for_status()
        self.client.app.state.ai_worker.run_until_idle()

    def test_queued_score_reads_authorized_article_and_shares_cache(self):
        _setup_two_models(self.client)
        self.run_score_job(text="PRIVATE-override")
        self.assertNotIn("PRIVATE", json.dumps(self.calls))
        self.assertTrue(self.client.post(self.path).json()["cached"])
        self.assertEqual(len(self.calls), 1)

    def test_title_alone_identifies_a_work_without_inventing_a_score(self):
        _setup_two_models(self.client)
        result = self.client.post("/v1/posts/6/ai/score").json()
        self.assertIsNone(result["total_score"])
        self.assertEqual(self.calls, [])
        self.assertIn({"entity": "红楼梦", "topic": "人文"}, result["features"]["relations"])

    def paid_only(self, budget):
        config = _setup_two_models(self.client)
        for binding in ("b1", "b2", "b3"):
            self.client.patch(f"/v1/ai/bindings/{config[binding]['id']}",
                              json={"enabled": False}).raise_for_status()
        model = self.client.post(f"/v1/ai/providers/{config['p']['id']}/models", json={
            "model_id": "paid", "pricing_tier": "paid",
            "input_price_micro_per_1k": 1000, "output_price_micro_per_1k": 2000,
        }).json()
        self.client.post("/v1/ai/bindings", json={
            "key_id": config["k1"]["id"], "model_row_id": model["id"],
        }).raise_for_status()
        self.client.put("/v1/ai/settings", json={
            "paid_enabled": True, "monthly_budget_micro_yuan": budget,
        }).raise_for_status()

    def test_paid_queue_timeout_keeps_local_classification_while_unsettled(self):
        self.paid_only(100000)
        self.timeout = True
        self.run_score_job()
        self.assertEqual(len(self.calls), 1)
        ledger, = self.client.get("/v1/ai/ledger").json()["items"]
        self.assertEqual(ledger["status"], "pending_reconcile")
        score = self.client.get(self.path).json()["result"]
        self.assertEqual(score["source_kind"], "local")
        self.assertIn("数据库", score["features"]["tags"])

    def test_denied_source_still_gets_local_features_in_queue(self):
        _setup_two_models(self.client)
        self.client.patch("/v1/sources/1", json={"allow_ai": False}).raise_for_status()
        self.run_score_job()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.client.get(self.path).json()["result"]["features"]["entities"], ["SQLite"])

    def test_zero_budget_returns_local_without_reservation(self):
        self.paid_only(0)
        score = self.client.post(self.path).json()
        self.assertEqual(score["source_kind"], "local")
        self.assertEqual(score["features"]["entities"], ["SQLite"])
        self.assertEqual(self.calls, [])
        self.assertEqual(self.client.get("/v1/ai/ledger").json()["items"], [])

    def test_features_and_cache_add_no_charge_to_one_score(self):
        self.paid_only(100000)
        self.client.post(self.path).raise_for_status()
        self.client.post(self.path).raise_for_status()
        ledger, = self.client.get("/v1/ai/ledger").json()["items"]
        # Fixture usage: 20 input and 12 output at 1 and 2 micro-yuan/token.
        self.assertEqual((ledger["task_type"], ledger["actual_micro_yuan"]), ("score", 44))

    def test_ai_off_can_read_local_features_while_queue_paused(self):
        self.client.post("/v1/ai/jobs", json={"task_type": "score", "post_id": 4}).raise_for_status()
        result = self.client.get(self.path).json()
        self.assertEqual(result["features"]["entities"], ["SQLite"])
        self.assertEqual(self.calls, [])

    def test_same_content_under_another_url_reuses_the_paid_score(self):
        self.paid_only(100000)
        first = self.client.post(self.path).json()
        second = self.client.post("/v1/posts/8/ai/score").json()
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(second["cached"])
        self.assertEqual(second["post_id"], 8)
        self.assertEqual(second["features"], first["features"])

    def test_changed_title_requires_new_job_and_discards_old_feature_tags(self):
        _setup_two_models(self.client)
        job = {"task_type": "score", "post_id": 4}
        self.run_score_job()
        # Simulate an upstream correction with unchanged body.
        with database(self.directory) as db:
            db.execute("UPDATE posts SET title='《数据库实录》' WHERE id=4")
        self.assertNotIn("并发控制", self.client.get(self.path).json()["features"]["tags"])
        self.assertFalse(self.client.post("/v1/ai/jobs", json=job).json()["deduplicated"])

    def test_malformed_answer_falls_back_without_second_request(self):
        _setup_two_models(self.client)
        self.malformed = True
        result = self.client.post(self.path).json()
        self.assertEqual(result["source_kind"], "local")
        self.assertEqual(result["features"]["entities"], ["SQLite"])
        self.assertEqual(len(self.calls), 1)
