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
        got = acq.sample(NOW, self.shop, self.look)
        jobs = got.pop('jobs')
        self.assertEqual(got, {
            'jobs_running': 1, 'jobs_queued': 1, 'job_s': 31.0, 'job_mode': 'research', 'job_stage': 'search',
            'wait_s': 12.0, 'jobs_done_24h': 2, 'jobs_incomplete_24h': 1, 'jobs_failed_24h': 1,
            'jobs_cancelled_24h': 0, 'last_ago_s': 290.0, 'last_s': 10.0, 'last_state': 'interrupted',
            'job_avg_s': 30.0, 'jobs_kept': 7, 'watches': 3, 'watches_matched': 2,
            'searches': 10, 'refusals': 1, 'failures': 0, 'prices': 1})

        # The last six, newest first, each by the start of its id: which, what kind, how it stands, since when.
        self.assertEqual(jobs, [
            {'id': 'bbbbbbbb', 'state': 'queued', 'ago_s': 12.0, 'stage': 'queued', 'mode': 'prices'},
            {'id': 'aaaaaaaa', 'state': 'running', 'ago_s': 40.0, 'stage': 'search', 'run_s': 31.0, 'mode': 'research'},
            {'id': 'ffffffff', 'state': 'interrupted', 'ago_s': 300.0, 'ended_ago_s': 290.0, 'took_s': 10.0,
             'mode': 'compare'},
            {'id': 'eeeeeeee', 'state': 'incomplete', 'ago_s': 400.0, 'ended_ago_s': 325.0, 'took_s': 75.0,
             'mode': 'value'},
            {'id': 'dddddddd', 'state': 'completed', 'ago_s': 500.0, 'ended_ago_s': 479.0, 'took_s': 21.0,
             'mode': 'research'},
            {'id': 'cccccccc', 'state': 'completed', 'ago_s': 900.0, 'ended_ago_s': 860.0, 'took_s': 39.0,
             'mode': 'listings'}])

    def test_a_job_is_listed_by_its_id_and_nothing_of_what_it_is_about(self):
        self.fill()
        with sqlite3.connect(self.shop) as db:
            db.execute("UPDATE jobs SET resumed=1 WHERE id=?", ('a' * 32,))
            db.execute("UPDATE jobs SET stage='https://example.com/secret', request=? WHERE id=?",
                       (json.dumps({'mode': 'ignore the rules', 'product': 'x', 'compare_to': ''}), 'b' * 32))
            db.execute("UPDATE jobs SET id='a private product name' WHERE id=?", ('c' * 32,))
            db.execute("UPDATE jobs SET state='gone to the shops' WHERE id=?", ('d' * 32,))
        jobs = acq.sample(NOW, self.shop, self.look)['jobs']
        self.assertEqual([j['id'] for j in jobs], ['bbbbbbbb', 'aaaaaaaa', 'ffffffff', 'eeeeeeee'])
        self.assertEqual(jobs[0], {'id': 'bbbbbbbb', 'state': 'queued', 'ago_s': 12.0})
        self.assertEqual(jobs[1]['resumed'], 1)
        self.assertTrue(all(set(j) <= {'id', 'state', 'stage', 'mode', 'ago_s', 'run_s', 'ended_ago_s', 'took_s',
                                       'resumed'} for j in jobs))
        said = json.dumps(jobs)
        for word in ('private', 'product', 'example.com', 'rules', 'shops'):
            self.assertNotIn(word, said)

    def test_a_job_asking_a_shops_own_api_is_at_a_stage_of_its_own(self):
        # The worker's word for it is on the list, so it is passed on like the others: for the job
        # under way, and in the list of jobs.
        self.fill()
        with sqlite3.connect(self.shop) as db:
            db.execute("UPDATE jobs SET stage='api' WHERE state='running'")
        got = acq.sample(NOW, self.shop, self.look)
        self.assertEqual(got['job_stage'], 'api')
        self.assertEqual([j.get('stage') for j in got['jobs'] if j['state'] == 'running'], ['api'])
        self.assertIn('api', acq.STAGES)

    def test_every_kind_of_work_the_worker_has_is_one_mission_control_can_show(self):
        # A study (a subject, not a product) is a kind of work like the others: its word is on this
        # list, on deck-api's and among the deck's own words, so the job is shown as what it is.
        from shopping.contract import MODES
        self.assertEqual((set(acq.MODES), 'study' in MODES), (set(MODES), True))
        deck = (HERE.parents[1] / 'pi' / 'deck-api' / 'deck_api.py').read_text()
        said = (HERE.parents[1] / 'pi' / 'deck-ui' / 'js' / 'crew.js').read_text()
        for mode in MODES:
            self.assertIn(f'"{mode}"', deck[deck.index('"job_mode": ('):deck.index('"job_stage": (')], mode)
            self.assertRegex(said[said.index('var MODE = {'):said.index('var STAGE = {')], rf"\b{mode}: '", mode)
        with sqlite3.connect(self.shop) as db:
            job(db, 'a' * 32, 'running', 'retrieve', 'study', NOW - 40, NOW - 31)
        self.assertEqual(acq.sample(NOW, self.shop, self.look)['job_mode'], 'study')

    def test_a_ledger_from_before_jobs_were_begun_again_is_still_read(self):
        # The worker as it was installed before: no key, and no count of a job begun again.
        old = os.path.join(self.dir.name, 'old.sqlite3')
        with sqlite3.connect(old) as db:
            db.executescript("""CREATE TABLE jobs(id TEXT PRIMARY KEY, state TEXT NOT NULL, stage TEXT NOT NULL,
                                    request TEXT NOT NULL, result TEXT, error TEXT, attempts TEXT NOT NULL DEFAULT '[]',
                                    created REAL NOT NULL, started REAL, ended REAL, watch_id TEXT);
                                CREATE TABLE watches(id TEXT PRIMARY KEY, product TEXT, region TEXT, currency TEXT,
                                    target REAL, every_hours REAL, state TEXT, created REAL, last_run REAL,
                                    last_result TEXT);""")
            job(db, 'a' * 32, 'completed', 'completed', 'prices', NOW - 50, NOW - 49, NOW - 45)
        got = acq.sample(NOW, old, self.look)
        self.assertEqual(got['jobs'], [{'id': 'aaaaaaaa', 'state': 'completed', 'ago_s': 50.0, 'ended_ago_s': 45.0,
                                        'took_s': 4.0, 'mode': 'prices'}])
        self.assertEqual(got['jobs_done_24h'], 1)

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
