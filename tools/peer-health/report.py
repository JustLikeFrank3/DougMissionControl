"""Read local Linux telemetry for the deck. No network input or command arguments."""
import json
from pathlib import Path
import subprocess
import time


def read(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ''


def laptop():
    r = {}
    memory = {line.split(':')[0]: int(line.split()[1])
              for line in read('/proc/meminfo').splitlines() if line.startswith(('MemAvailable:', 'MemTotal:'))}
    if len(memory) == 2:
        r['memory_pct'] = round(100 * (1 - memory['MemAvailable'] / memory['MemTotal']))
    for hw in Path('/sys/class/hwmon').glob('hwmon*'):
        if read(hw / 'name') == 'coretemp':
            temps = [int(read(p)) for p in hw.glob('temp*_input') if read(p).isdigit()]
            if temps:
                r['temp_c'] = round(max(temps) / 1000)
    bat = Path('/sys/class/power_supply/BAT0')
    if read(bat / 'capacity').isdigit():
        r['battery_pct'] = int(read(bat / 'capacity'))
        r['battery'] = read(bat / 'status').lower()
    jobs = {read(p) for p in Path('/proc').glob('[0-9]*/comm')}
    r['research'] = int('dougacq-researc' in jobs)
    r['recovery'] = int(bool(jobs & {'ddrescue', 'photorec', 'testdisk', 'dougacq-recover'}))
    smart = Path('/run/deck-ssd.json')
    if smart.exists() and time.time() - smart.stat().st_mtime < 700:
        r.update(json.loads(smart.read_text()))
    return r


def scan(data, fresh):
    drives = list(data['drives'].values())
    r = {'skipped': len(data['skipped'])}
    if not fresh and not data['done']:
        return r
    r['test_errors'] = sum(d['state'] not in ('passed', 'running', 'starting') for d in drives)
    r['warnings'] = sum(d['now']['health'] is False or d['state'].startswith('FAILED')
                        or any((d['now'].get(k) or 0) > 0 for k in ('pending', 'uncorrectable', 'realloc'))
                        for d in drives)
    if fresh:
        temps = [d['now']['temp'] for d in drives if d['now']['temp'] is not None]
        if temps:
            r['drive_c'] = max(temps)
        if not data['done']:
            r['testing'] = sum(d['state'] in ('running', 'starting') for d in drives)
    return r


def archive():
    disks = json.loads(subprocess.check_output(['lsblk', '-dnJbo', 'NAME,SIZE,TYPE,SERIAL']))['blockdevices']
    data = [d for d in disks if d['type'] == 'disk' and d['serial'] != 'OW1711241003AFCD6']
    r = {'raw_tb': round(sum(d['size'] for d in data) / 1e12, 1), 'drives': len(data)}
    arrays = list(Path('/sys/block').glob('md*/md'))
    r['arrays'] = len(arrays)
    r['degraded'] = sum(int(read(a / 'degraded') or 0) for a in arrays)
    r['syncing'] = sum(read(a / 'sync_action') not in ('', 'idle', 'frozen') for a in arrays)
    def sectors():
        return sum(int(fields[2]) + int(fields[6]) for d in data
                   if len(fields := read('/sys/block/' + d['name'] + '/stat').split()) >= 7)
    start, before = time.monotonic(), sectors()
    reports = sorted((Path.home() / 'silent-partner-test').glob('run-*-scan/results.json'))
    if reports:
        path = reports[-1]
        r.update(scan(json.loads(path.read_text()), 0 <= time.time() - path.stat().st_mtime < 900))
    time.sleep(.5)
    r['io_mbps'] = round(max(0, sectors() - before) * 512 / (time.monotonic() - start) / 1e6, 1)
    return r


if __name__ == '__main__':
    print(json.dumps({'dougacq': laptop, 'dougsilentpartner': archive}[read('/proc/sys/kernel/hostname')]()))
