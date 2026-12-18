"""Root-only loop on dougacq. Counts from the two job ledgers, opened read-only.

What leaves this file is numbers and a few words from fixed lists: never a
product, a query, a price or an address. deck-report.py passes it on."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import time

SHOPPING = '/var/lib/private/doug-shopping/shopping.sqlite3'
RESEARCH = '/var/lib/private/dougacq-research/research.db'
OUT = Path('/run/deck-acq/now.json')
EVERY = 5
DAY = 86400
# The worker's own lists (douglas/shopping): a word that is not on one is not passed on.
MODES = ('identify', 'research', 'listings', 'prices', 'compatibility', 'listing', 'value', 'compare', 'availability')
STAGES = ('queued', 'planning', 'search', 'retrieve', 'vision')
ENDED = {'completed': 'jobs_done_24h', 'incomplete': 'jobs_incomplete_24h', 'failed': 'jobs_failed_24h',
         'interrupted': 'jobs_failed_24h', 'cancelled': 'jobs_cancelled_24h'}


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
        r['watches'], r['watches_matched'] = db.execute(
            """SELECT count(*), COALESCE(sum(json_extract(last_result, '$.matched') = 1), 0)
               FROM watches WHERE state = 'active'""").fetchone()
    return r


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
    return {key: (value if isinstance(value, str) else round(min(max(value, 0), 1000000), 1))
            for key, value in r.items() if value is not None}


if __name__ == '__main__':
    while True:
        tmp = OUT.with_suffix('.tmp')
        tmp.write_text(json.dumps({**sample(time.time()), **services()}))
        tmp.chmod(0o644)
        tmp.replace(OUT)
        time.sleep(EVERY)
