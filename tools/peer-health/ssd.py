"""Root-only local timer on dougacq. Never start a test or wake sleeping disks."""
import json
from pathlib import Path
import subprocess

status = []
for drive in ('/dev/sda', '/dev/sdb'):
    try:
        result = subprocess.run(['/usr/sbin/smartctl', '-n', 'standby', '-j', '-H', drive],
                                capture_output=True, timeout=8)
        status.append(json.loads(result.stdout)['smart_status']['passed'])
    except (KeyError, ValueError, OSError, subprocess.TimeoutExpired):
        continue
out = Path('/run/deck-ssd.tmp')
out.write_text(json.dumps({'ssd_ok': status.count(True), 'ssd_failed': status.count(False)}))
out.replace('/run/deck-ssd.json')
