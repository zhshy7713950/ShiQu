import json
import tempfile
import unittest
from pathlib import Path
from checks.m5_observe import summarize


class ObservationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'log'
        self.rows = [dict(ts=i*900+10, boot=1, release='rc', attempts=i+2, errors=1,
                          added=i+1, usable=[1], updated=i, peak_kib=123, cpu_pct=1,
                          overdue=0, success={'1': i*900+10}) for i in range(97)]

    def report(self):
        with self.path.open('w') as log:
            for row in self.rows:
                print(json.dumps(row), file=log)
        return summarize(self.path, 1)

    def test_counts_only_window(self):
        result = self.report()
        self.assertEqual(result['scheduled_attempts'], 96)
        self.assertEqual(result['scheduled_errors'], 0)
        self.assertEqual(result['two_round_ids'], [1])
        self.assertEqual(result['seconds_observed'], 86400)

    def test_changed_release(self):
        self.rows[50]['release'] = 'new'
        with self.assertRaises(ValueError):
            self.report()

    def test_gap(self):
        del self.rows[20:25]
        with self.assertRaises(ValueError):
            self.report()
