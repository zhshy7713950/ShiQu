import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from checks.m5_observe import summarize


class LoadTests(unittest.TestCase):
    def test_same_build_load_and_reading_baseline(self):
        with TemporaryDirectory() as root:
            path = Path(root)/'log'
            rows = [dict(ts=10+i*900, boot=1, release='rc', attempts=i, errors=0,
                         added=i, usable=[], updated=i, peak_kib=123, cpu_pct=2,
                         overdue=0, success={}, ai_enabled=bool(i), queue=i%3,
                         disk_bytes=100+i, read_ms={'on':[12,16]} if i else {'off':[10]})
                    for i in range(97)]
            path.write_text(''.join(json.dumps(r)+'\n' for r in rows))
            report = summarize(path,10)
            self.assertEqual(report['disk_growth_bytes'],96)
            self.assertEqual(report['max_queue'],2)
            self.assertEqual(report['load']['off']['max_queue'],0)
            self.assertEqual(report['load']['on']['max_queue'],2)
            self.assertEqual(report['read_median_ms'],{'off':10,'on':14})

    def test_observed_detail_has_no_article_or_session_content(self):
        from fastapi.testclient import TestClient
        from server.app import create_app
        from server.observation import Observation
        from server.test_m6 import _create_phase1_db, _login

        with TemporaryDirectory() as directory:
            root = Path(directory)
            _create_phase1_db(directory)
            app = create_app(directory,now=lambda:1798248000)
            (root/'m5-imported').touch()
            observer = Observation(root,root/'unused')
            app.state.observation = observer
            with TestClient(app) as c:
                token = _login(c)
                detail = c.get('/v1/posts/1').json()
                observer.record([])
            data = (root/'m5.jsonl').read_text()
            self.assertNotIn(token,data)
            self.assertNotIn(detail['title'],data)
            self.assertEqual(len(json.loads(data)['read_ms']['off']),1)


class TrialTests(unittest.TestCase):
    def test_week_is_contiguous_same_release_and_weighted(self):
        from checks.m11_trial import summarize_week
        rows = [dict(date=f'2026-12-{i:02}',release='rc',decisions_ms=[100,200],
                     views=10,duplicates=1,saves=1,requests=1,tokens=3,
                     paid=None,credit=None,pending=None,currency='CNY',
                     errors={},worth=1,comment_basis=None,reason=None,review=None)
                for i in range(1,8)]
        rows[-1].update(views=40,decisions_ms=[800])
        report = summarize_week(rows)
        self.assertEqual(report['median_ms'],200)
        self.assertEqual(report['duplicates'],[7,100])
        self.assertIsNone(report['paid'])
        self.assertEqual(report['tokens'],21)
        for r in rows:
            r.update(paid='0.10',credit='0.01',pending='0',estimated='0.09')
            r['errors'] = {'translation':[1,2],'events':[0,0]}
        report = summarize_week(rows)
        self.assertEqual(report['paid'],'0.70')
        self.assertEqual(report['paid_minus_estimated'],'0.07')
        self.assertEqual(report['errors']['translation'],[7,14])
        self.assertIsNone(report['errors']['events'])
        with self.assertRaises(ValueError):
            summarize_week(rows[:-1])
        rows[-1]['date']='2026-12-08'
        with self.assertRaises(ValueError):
            summarize_week(rows)
        rows[-1].update(date='2026-12-07',release='rc2')
        with self.assertRaises(ValueError):
            summarize_week(rows)


class ReleaseTests(unittest.TestCase):
    def test_unbuilt_or_mixed_package_cannot_pass(self):
        from checks.m11_release import verify
        with TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                verify(Path(directory)/'app.ipa',Path(directory)/'server.tar.gz')
