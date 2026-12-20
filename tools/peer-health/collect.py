"""Node1 only. Poll independently of the UI and expire missing samples in deck-api."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import time


def collect(key):
    result = subprocess.check_output([
        '/usr/bin/ssh', '-F', '/dev/null', '-oBatchMode=yes', '-oIdentitiesOnly=yes',
        '-oStrictHostKeyChecking=yes', '-oUserKnownHostsFile=~/.ssh/deck-hosts',
        '-oConnectTimeout=4', '-i', str(Path.home() / '.ssh/deck-metrics'), 'fvm3@' + key,
        'report'], timeout=10)
    report = json.loads(result)
    path = Path('/run/deck-peers') / key
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps({'as_of': time.time(), 'reports': report}))
    tmp.replace(path)


with ThreadPoolExecutor(2) as pool:
    list(pool.map(collect, ['dougacq', 'dougsilentpartner']))
