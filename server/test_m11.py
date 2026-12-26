import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from fastapi.testclient import TestClient

from server import maintenance
from server.app import create_app
from server.storage import database
from server.test_m6 import _create_phase1_db, _login
from server.test_m10 import _bj_ts

DAY = 86400
NOW = _bj_ts(2026, 12, 31, 23)


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = temp.name
        _create_phase1_db(self.root, NOW)
        self.client = self.enterContext(TestClient(create_app(self.root, now=lambda: NOW)))

    def test_private_storage_and_manual_cache(self):
        c = self.client
        for url, method in [('/v1/storage', c.get), ('/v1/storage/cache', c.delete)]:
            self.assertEqual(method(url).status_code, 401)
        _login(c)
        with database(self.root) as db:
            for pid in (1, 15):
                db.execute("""INSERT INTO ai_results(post_id,task_type,content_hash,
                    source_text,result_text,created_at) VALUES(?,'title_translate','h','x','译文',?)""", (pid,NOW))
        before = c.get('/v1/storage').json()
        self.assertEqual(before['results']['count'], 2)
        self.assertGreater(before['results']['bytes'], 0)
        self.assertEqual(before['media_limit'], 2147483648)
        after = c.delete('/v1/storage/cache').json()
        self.assertEqual(after['results']['count'], 1)
        self.assertEqual(c.delete('/v1/storage/cache').json(), after)
        self.assertEqual(c.get('/v1/stats').json()['saved'], 2)
        self.assertIn('译文', c.get('/v1/posts/15').text)
        print('V49 AI cache', before['results'], after['results'])

    def test_scheduled_cycle_keeps_saved_translation_and_pending_job(self):
        with database(self.root) as db:
            db.execute("UPDATE sources SET enabled=0")
            db.execute("UPDATE posts SET collected=? WHERE id IN (1,15)", (NOW-31*DAY,))
            db.execute("""INSERT INTO ai_results(post_id,task_type,content_hash,source_text,
                result_text,created_at) VALUES(15,'title_translate','h','x','收藏译文',?)""", (NOW,))
            db.execute("""INSERT INTO ai_jobs(post_id,task_type,status,created_at,updated_at)
                VALUES(1,'summary','pending_reconcile',?,?)""", (NOW-31*DAY,NOW-31*DAY))
        with TestClient(create_app(self.root, now=lambda: NOW, background=True)) as c:
            _login(c)
            deadline = monotonic() + 3
            while c.get('/v1/posts/1').status_code != 404:
                self.assertLess(monotonic(), deadline)
                sleep(0.05)
            self.assertIn('收藏译文', c.get('/v1/posts/15').text)
            self.assertEqual(c.get('/v1/ai/jobs/1').json()['status'], 'pending_reconcile')

    def test_retention_boundaries_and_protected_records(self):
        c = self.client
        _login(c)
        with database(self.root) as db:
            db.execute('UPDATE posts SET collected=? WHERE id IN (1,15)', (NOW-31*DAY,))
            db.execute("""INSERT INTO ai_feedback(post_id,target_type,issue_type,created_at)
                VALUES(1,'title_translate','wrong',?)""", (NOW,))
            db.execute("""INSERT INTO post_comments(post_id,source_platform,source_name,
                external_id,author,body,url,fetched_at) VALUES(1,'hn','s','1','a','b','u',?)""",(NOW,))
            for age in (29,30):
                db.execute("""INSERT INTO daily_editions(date_key,created_at,updated_at)
                    VALUES(?,?,?)""",(f'2026-12-{31-age:02}',NOW,NOW))
            for status,age in [('succeeded',7*DAY),('succeeded',7*DAY+1),
                               ('failed',30*DAY),('failed',30*DAY+1),('pending_reconcile',31*DAY)]:
                db.execute("""INSERT INTO ai_jobs(post_id,task_type,status,created_at,updated_at)
                    VALUES(1,'summary',?,?,?)""",(status,NOW-age,NOW-age))
            for status in ('settled','pending_reconcile','reserved'):
                db.execute("""INSERT INTO ai_ledger(request_id,task_type,pricing_tier,is_billable,
                    status,day_key,month_key,actual_micro_yuan,input_tokens,created_at,updated_at)
                    VALUES(?,'summary','paid',1,?,'2026-12-01','2026-12',123,55,?,?)""",
                    (status,status,NOW-30*DAY-1,NOW-30*DAY-1))
        before = c.get('/v1/storage').json()
        for cycle in range(2):
            if cycle == 0:
                c.delete("/v1/storage/expired").raise_for_status()
            else:
                maintenance.cleanup(self.root, now=lambda: NOW)
            after = c.get('/v1/storage').json()
            for key, count in dict(posts=14,feedback=1,comments=0,jobs=3,ledger=2,editions=1).items():
                self.assertEqual(after[key]['count'],count,key)
            self.assertEqual(c.get('/v1/ai/jobs/5').json()['status'],'pending_reconcile')
            month = c.get('/v1/ai/overview').json()['month']
            self.assertEqual((month['settled_micro_yuan'],month['total_tokens']), (123,55))
            self.assertEqual(c.get('/v1/posts/15').status_code,200)
        print('V49 before',before,'after',after)
        feedback = c.get('/v1/ai/feedback').json()
        self.assertEqual(len(feedback),1)
        self.assertEqual(feedback[0]['post_title'],'原文已过期')
        c.delete('/v1/ai/feedback').raise_for_status()
        self.assertEqual(c.get('/v1/ai/feedback').json(),[])

    def test_saved_discussion_requires_permission(self):
        _login(self.client)
        with database(self.root) as db:
            db.execute("""INSERT INTO ai_results(post_id,task_type,content_hash,source_text,
                result_text,created_at) VALUES(15,'comment_translate','h','x','y',?)""",(NOW,))
        self.assertEqual(self.client.delete('/v1/storage/cache').json()['results']['count'],0)


    def test_revoked_saved_score_is_no_longer_readable(self):
        _login(self.client)
        with database(self.root) as db:
            db.execute("UPDATE sources SET allow_ai=0")
            db.execute("""INSERT INTO post_scores(post_id,content_hash,source_kind,
                total_score,created_at,updated_at) VALUES(15,'h','ai',90,?,?)""",(NOW,NOW))
        self.client.delete('/v1/storage/cache').raise_for_status()
        self.assertIsNone(self.client.get('/v1/posts/15/ai/score').json()['result'])

    def test_two_gib_limit_with_sparse_files(self):
        _login(self.client)
        media = Path(self.root) / 'media_cache'
        media.mkdir(exist_ok=True)
        with database(self.root) as db:
            for key,pid,size in [('saved',15,2**30),('ordinary',1,2**30+1)]:
                with (media / f'{key}.bin').open('wb') as f:
                    f.truncate(size)
                db.execute("INSERT INTO media_cache VALUES(?,?,?,'image/png',?,?)",
                           (key,'https://example.com/'+key,pid,size,NOW))
        before = self.client.get('/v1/storage').json()['media']
        self.assertEqual(before['bytes'],2147483649)
        self.client.delete('/v1/storage/expired').raise_for_status()
        after = self.client.get('/v1/storage').json()['media']
        self.assertEqual(after,dict(count=1,bytes=1073741824))
        print('V49 sparse media',before,after)


class RestoreTests(unittest.TestCase):
    def test_upgrade_and_rebuild_without_master_key(self):
        from fastapi import FastAPI
        from server.auth import protected_routes
        from server.test_m8 import _setup_two_models

        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        old, live, copy, backup = [Path(root.name)/p for p in ('old','live','copy','backup.tar.gz')]
        old.mkdir()
        _create_phase1_db(old, NOW)
        legacy = FastAPI()
        protected_routes(legacy, old, now=lambda: NOW)
        with TestClient(legacy) as previous:
            token = _login(previous)
        previous_backup = old/'baseline.tar.gz'
        original = maintenance.backup_library(old, previous_backup, version='0.5.0')
        restored = maintenance.restore_library(previous_backup, live)
        for table, count in original['counts'].items():
            self.assertEqual(restored['counts'][table], count)
        with TestClient(create_app(live,now=lambda:NOW,secret_key_path=old/'master')) as c:
            c.headers['Authorization']='Bearer '+token
            self.assertEqual(c.get('/v1/stats').json()['saved'],2)
            c.put('/v1/posts/3/state',json=dict(saved=True,read=True,folder_id=1)).raise_for_status()
            key = _setup_two_models(c)['k1']['id']
            with database(live) as db:
                db.execute("""INSERT INTO ai_ledger(request_id,post_id,task_type,pricing_tier,
                    is_billable,status,day_key,month_key,created_at,updated_at)
                    VALUES('pending',3,'summary','paid',1,'pending_reconcile','2026-12-31',
                    '2026-12',?,?)""",(NOW,NOW))
                db.execute("""INSERT INTO ai_jobs(post_id,task_type,status,last_ledger_id,
                    created_at,updated_at) VALUES(3,'summary','pending_reconcile',1,?,?)""",(NOW,NOW))
                db.execute("""INSERT INTO ai_results(post_id,task_type,content_hash,source_text,
                    result_text,created_at) VALUES(3,'title_translate','h','x','译文',?)""",(NOW,))
            manifest = maintenance.backup_library(live,backup)
            self.assertEqual(manifest['counts']['ai_jobs'],1)
            with self.assertRaises(ValueError):
                maintenance.restore_library(previous_backup,live)
        result = maintenance.restore_library(backup,copy)
        self.assertEqual(result['counts'],manifest['counts'])
        print('V50 phase1',original['counts'],'restored',result['counts'],'sha256',manifest['sha256'])
        for attempt in range(2):
            with TestClient(create_app(copy,now=lambda:NOW,secret_key_path=old/'replacement')) as c:
                c.headers['Authorization']='Bearer '+token
                self.assertEqual(c.get('/v1/stats').json(),dict(saved=3,read=2,liked=1))
                self.assertEqual(len(c.get('/v1/sources').json()),1)
                self.assertEqual(c.get('/v1/folders').json()[0]['id'],1)
                self.assertIn('译文',c.get('/v1/posts/3').text)
                self.assertEqual(c.get('/v1/ai/jobs/1').json()['status'],'pending_reconcile')
                ov = c.get('/v1/ai/overview').json()
                self.assertEqual(ov['month']['pending_count'],1)
                if not attempt:
                    self.assertFalse(ov['secret_material']['available'])
                    c.put('/v1/ai/settings',json={'enabled':False}).raise_for_status()
                    c.patch(f'/v1/ai/keys/{key}',json={'api_key':'SYNTH-REPLACEMENT'}).raise_for_status()
                else:
                    self.assertFalse(ov['settings']['enabled'])
                    self.assertEqual(ov['secret_material']['ready_keys'],1)

    def test_incomplete_phase2_schema_is_rejected(self):
        with TemporaryDirectory() as root:
            archive = Path(root)/'broken.tar.gz'
            target = Path(root)/'copy'
            _create_phase1_db(root, NOW)
            create_app(root)
            with database(root) as db:
                db.execute("DROP TABLE ai_monthly_archive")
            maintenance.backup_library(root, archive)
            with self.assertRaises(ValueError):
                maintenance.restore_library(archive, target)
            self.assertFalse((target/'reader.sqlite').exists())

    def test_unknown_version_cannot_install(self):
        with TemporaryDirectory() as root:
            archive = Path(root)/'new.tar.gz'
            target = Path(root)/'copy'
            _create_phase1_db(root, NOW)
            maintenance.backup_library(root, archive, version='9.0.0')
            with self.assertRaises(ValueError):
                maintenance.restore_library(archive, target)
            self.assertFalse((target/'reader.sqlite').exists())
