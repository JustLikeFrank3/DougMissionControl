"""Root-only loop on dougacq. Counts from the two job ledgers, opened read-only.

What leaves this file is numbers and a few words from fixed lists: never a
product, a query, a price or an address. deck-report.py passes it on.

The last few jobs go with the counts, each as the start of its id, its kind,
how it stands and its times: the id is what Douglas gives the owner when he
hands a job over, so the two can be put side by side on Mission Control. An id
is drawn at random by the worker and says nothing of what the job is about."""
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import time

SHOPPING = '/var/lib/private/doug-shopping/shopping.sqlite3'
RESEARCH = '/var/lib/private/dougacq-research/research.db'
OUT = Path('/run/deck-acq/now.json')
EVERY = 5
DAY = 86400
# The worker's own lists (douglas/shopping): a word that is not on one is not passed on.
MODES = ('identify', 'research', 'listings', 'prices', 'compatibility', 'listing', 'value', 'compare', 'availability',
         'study')
STAGES = ('queued', 'planning', 'search', 'retrieve', 'api', 'vision')
ENDED = {'completed': 'jobs_done_24h', 'incomplete': 'jobs_incomplete_24h', 'failed': 'jobs_failed_24h',
         'interrupted': 'jobs_failed_24h', 'cancelled': 'jobs_cancelled_24h'}
RECENT = 6                 # how many of the last jobs are listed
SHORT_ID = re.compile(r'[0-9a-f]{8}')


def clamp(value):
    return round(min(max(value, 0), 1000000), 1)


def ledger(path):
    """Read-only, and for a moment: the worker owns this file."""
    return closing(sqlite3.connect('file:%s?mode=ro' % path, uri=True, timeout=1))


def shopping(path, now):
    """The shopping worker's jobs: how many, how long, how they ended."""
    r = dict.fromkeys(set(ENDED.values()), 0)
    with ledger(path) as db:
        active = db.execute("""SELECT state, stage, json_extract(request, '$.mode'), created, started
                               FROM jobs WHERE state IN ('queued', 'running') ORDER BY created""").fetchall()
        running = [row for row in active if row[0] == 'running']
        queued = [row for row in active if row[0] == 'queued']
        r.update(jobs_running=len(running), jobs_queued=len(queued))
        if running:
            _, stage, mode, created, started = running[0]
            r['job_s'] = now - (started or created)
            if mode in MODES:
                r['job_mode'] = mode
            if stage in STAGES:
                r['job_stage'] = stage
        if queued:
            r['wait_s'] = now - queued[0][3]
        for state, n in db.execute('SELECT state, count(*) FROM jobs WHERE ended >= ? GROUP BY state', (now - DAY,)):
            if state in ENDED:
                r[ENDED[state]] += n
        last = db.execute("""SELECT state, ended, COALESCE(started, created) FROM jobs
                             WHERE ended IS NOT NULL ORDER BY ended DESC LIMIT 1""").fetchone()
        if last:
            r.update(last_ago_s=now - last[1], last_s=last[1] - last[2])
            if last[0] in ENDED:
                r['last_state'] = last[0]
        mean = db.execute("""SELECT avg(ended - started) FROM jobs
                             WHERE state = 'completed' AND started IS NOT NULL AND ended >= ?""", (now - DAY,)).fetchone()[0]
        if mean is not None:
            r['job_avg_s'] = mean
        r['jobs_kept'] = db.execute('SELECT count(*) FROM jobs').fetchone()[0]
        r['jobs'] = recent(db, now)
        r['watches'], r['watches_matched'] = db.execute(
            """SELECT count(*), COALESCE(sum(json_extract(last_result, '$.matched') = 1), 0)
               FROM watches WHERE state = 'active'""").fetchone()
    return r


def recent(db, now):
    """The last few jobs, newest first: which, what kind, how it stands, and since when."""
    # A ledger from before the worker began jobs again after a restart has no such column.
    again = 'resumed' if any(row[1] == 'resumed' for row in db.execute('PRAGMA table_info(jobs)')) else '0'
    out = []
    for ident, state, stage, mode, created, started, ended, resumed in db.execute(
            """SELECT id, state, stage, json_extract(request, '$.mode'), created, started, ended, %s
               FROM jobs ORDER BY created DESC LIMIT ?""" % again, (RECENT,)):
        if not (isinstance(ident, str) and SHORT_ID.fullmatch(ident[:8])) or not isinstance(created, (int, float)):
            continue
        if state in ('queued', 'running'):
            job = {'id': ident[:8], 'state': state, 'ago_s': clamp(now - created)}
            if stage in STAGES:
                job['stage'] = stage
            if state == 'running' and started:
                job['run_s'] = clamp(now - started)
        elif state in ENDED and ended:
            job = {'id': ident[:8], 'state': state, 'ago_s': clamp(now - created),
                   'ended_ago_s': clamp(now - ended), 'took_s': clamp(ended - (started or created))}
        else:
            continue
        if mode in MODES:
            job['mode'] = mode
        if resumed:
            job['resumed'] = 1
        out.append(job)
    return out


def research(path):
    """The lookup service: what it has counted since it was installed."""
    r = {}
    with ledger(path) as db:
        counts = dict(db.execute('SELECT kind, n FROM counts'))
        for kind in ('searches', 'refusals', 'failures'):
            r[kind] = counts.get(kind, 0)
        r['watches'], r['watches_matched'] = db.execute(
            "SELECT count(*), COALESCE(sum(state = 'matched'), 0) FROM watches").fetchone()
        r['prices'] = db.execute('SELECT count(*) FROM prices').fetchone()[0]
    return r


def services():
    try:
        said = subprocess.run(['/usr/bin/systemctl', 'is-active', 'doug-shopping', 'dougacq-research'],
                              capture_output=True, text=True, timeout=4).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        return {}
    return {key: int(state == 'active') for key, state in zip(('svc_shopping', 'svc_research'), said)}


def sample(now, shop=SHOPPING, look=RESEARCH):
    """One reading. A ledger that cannot be read is left out, not counted as empty."""
    r = {}
    for read in (lambda: shopping(shop, now), lambda: research(look)):
        try:
            got = read()
        except (sqlite3.Error, OSError):
            continue
        for key, value in got.items():
            r[key] = r.get(key, 0) + value if key.startswith('watches') else value
    return {key: (value if isinstance(value, (str, list)) else clamp(value))
            for key, value in r.items() if value is not None}


if __name__ == '__main__':
    while True:
        tmp = OUT.with_suffix('.tmp')
        tmp.write_text(json.dumps({**sample(time.time()), **services()}))
        tmp.chmod(0o644)
        tmp.replace(OUT)
        time.sleep(EVERY)
