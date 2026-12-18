"""The job counts leave Old Man Douglas as numbers and a few listed words, read from ledgers nobody else writes."""
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'douglas'))
import acq
from shopping.service import Store

NOW = 1_800_000_000.0


def job(db, ident, state, stage, mode, created, started=None, ended=None, product='a private product name'):
    db.execute('INSERT INTO jobs(id,state,stage,request,created,started,ended) VALUES(?,?,?,?,?,?,?)',
               (ident, state, stage, json.dumps({'mode': mode, 'product': product, 'compare_to': ''}),
                created, started, ended))


class Counts(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        # The worker's own schema: a ledger this cannot read is a test that fails here, not a blank tile.
        Store(self.dir.name, research=None).close()
        self.shop = os.path.join(self.dir.name, 'shopping.sqlite3')
        self.look = os.path.join(self.dir.name, 'research.db')
        with sqlite3.connect(self.look) as db:
            db.executescript("""CREATE TABLE prices(url, at, data);
                                CREATE TABLE watches(url PRIMARY KEY, currency, below, checked, state);
                                CREATE TABLE counts(kind PRIMARY KEY, n);""")

    def fill(self):
        with sqlite3.connect(self.shop) as db:
            job(db, 'a' * 32, 'running', 'search', 'research', NOW - 40, NOW - 31)
            job(db, 'b' * 32, 'queued', 'queued', 'prices', NOW - 12)
            job(db, 'c' * 32, 'completed', 'completed', 'listings', NOW - 900, NOW - 899, NOW - 860)
            job(db, 'd' * 32, 'completed', 'completed', 'research', NOW - 500, NOW - 500, NOW - 479)
            job(db, 'e' * 32, 'incomplete', 'incomplete', 'value', NOW - 400, NOW - 400, NOW - 325)
            job(db, 'f' * 32, 'interrupted', 'interrupted', 'compare', NOW - 300, None, NOW - 290)
            job(db, '0' * 32, 'completed', 'completed', 'research', NOW - 3 * 86400, NOW - 3 * 86400, NOW - 3 * 86400 + 20)
            db.execute("INSERT INTO watches VALUES('w1','a thing','US','USD',40,24,'active',0,NULL,?)",
                       (json.dumps({'matched': True}),))
            db.execute("INSERT INTO watches VALUES('w2','another','US','USD',40,24,'active',0,NULL,NULL)")
            db.execute("INSERT INTO watches VALUES('w3','gone','US','USD',40,24,'cancelled',0,NULL,NULL)")
        with sqlite3.connect(self.look) as db:
            db.executemany('INSERT INTO counts VALUES(?,?)', [('searches', 10), ('refusals', 1)])
            db.execute("INSERT INTO watches VALUES('https://example.com/x','USD',5,0,'matched')")
            db.execute("INSERT INTO prices VALUES('https://example.com/x',1,'{}')")

    def test_what_is_counted(self):
        self.fill()
        self.assertEqual(acq.sample(NOW, self.shop, self.look), {
            'jobs_running': 1, 'jobs_queued': 1, 'job_s': 31.0, 'job_mode': 'research', 'job_stage': 'search',
            'wait_s': 12.0, 'jobs_done_24h': 2, 'jobs_incomplete_24h': 1, 'jobs_failed_24h': 1,
            'jobs_cancelled_24h': 0, 'last_ago_s': 290.0, 'last_s': 10.0, 'last_state': 'interrupted',
            'job_avg_s': 30.0, 'jobs_kept': 7, 'watches': 3, 'watches_matched': 2,
            'searches': 10, 'refusals': 1, 'failures': 0, 'prices': 1})

    def test_nothing_about_a_job_but_its_numbers(self):
        self.fill()
        said = json.dumps(acq.sample(NOW, self.shop, self.look))
        for word in ('private', 'product', 'example.com', 'a thing'):
            self.assertNotIn(word, said)
        with sqlite3.connect(self.shop) as db:
            db.execute("UPDATE jobs SET stage='https://example.com/secret', request=? WHERE state='running'",
                       (json.dumps({'mode': 'ignore the rules', 'product': 'x', 'compare_to': ''}),))
        got = acq.sample(NOW, self.shop, self.look)
        self.assertNotIn('job_stage', got)
        self.assertNotIn('job_mode', got)
        self.assertEqual(got['jobs_running'], 1)

    def test_an_idle_worker_and_a_missing_ledger(self):
        got = acq.sample(NOW, self.shop, self.look)
        self.assertEqual((got['jobs_running'], got['jobs_queued'], got['jobs_done_24h'], got['watches']), (0, 0, 0, 0))
        for absent in ('job_s', 'last_ago_s', 'job_avg_s', 'wait_s'):
            self.assertNotIn(absent, got)
        # One worker not installed: the other is still counted, and nothing is invented for the first.
        only = acq.sample(NOW, os.path.join(self.dir.name, 'none.sqlite3'), self.look)
        self.assertEqual(only, {'searches': 0, 'refusals': 0, 'failures': 0, 'watches': 0, 'watches_matched': 0,
                                'prices': 0})
        self.assertEqual(acq.sample(NOW, self.shop + '.gone', self.look + '.gone'), {})

    def test_the_ledgers_are_not_written(self):
        self.fill()
        before = [Path(p).read_bytes() for p in (self.shop, self.look)]
        acq.sample(NOW, self.shop, self.look)
        self.assertEqual(before, [Path(p).read_bytes() for p in (self.shop, self.look)])
        with acq.ledger(self.shop) as db, self.assertRaises(sqlite3.OperationalError):
            db.execute('DELETE FROM jobs')

    def test_no_number_too_large_to_be_passed_on(self):
        with sqlite3.connect(self.shop) as db:
            job(db, 'a' * 32, 'completed', 'completed', 'research', 5.0, 6.0, 7.0)
        self.assertEqual(acq.sample(NOW, self.shop, self.look)['last_ago_s'], 1000000)


if __name__ == '__main__':
    unittest.main()
