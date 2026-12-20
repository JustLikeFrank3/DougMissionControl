"""Read local Linux telemetry for the deck. No network input or command arguments."""
import json
import os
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
    # The job counts, from the root loop that may read the two ledgers (acq.py). One that
    # has stopped writing is left out: an old count of running jobs is worse than none.
    acq = Path('/run/deck-acq/now.json')
    try:
        if time.time() - acq.stat().st_mtime < 30:
            r.update(json.loads(acq.read_text()))
    except (OSError, ValueError):
        pass
    r.update(machine())
    return r


def busy():
    fields = [int(n) for n in read('/proc/stat').splitlines()[0].split()[1:9]]
    return sum(fields), fields[3] + fields[4]


def machine():
    """How hard the laptop is working, and how full it is."""
    r = {'cores': os.cpu_count()}
    try:
        total, idle = busy()
        time.sleep(.25)
        after, idle_after = busy()
        if after > total:
            r['cpu_pct'] = round(100 * (1 - (idle_after - idle) / (after - total)))
        r['load'] = float(read('/proc/loadavg').split()[0])
        r['up_h'] = round(float(read('/proc/uptime').split()[0]) / 3600, 1)
    except (ValueError, IndexError):
        pass
    for key, mount in (('disk_pct', '/'), ('recovery_pct', '/srv/recovery')):
        try:
            if key == 'disk_pct' or os.path.ismount(mount):
                fs = os.statvfs(mount)
                used = fs.f_blocks - fs.f_bfree           # as df counts it: of what a user may fill
                r[key] = round(100 * used / (used + fs.f_bavail))
        except (OSError, ZeroDivisionError):
            pass
    return r


def scan(data, fresh, present=None):
    """What the last scan found, of the drives still attached.

    `present` is the serial numbers attached now. A drive that failed its test,
    or was left out of the scan, and has since gone from the machine is nothing
    to look at any more, so it is not counted. None means it is not known what
    is attached, and then every drive in the results counts."""
    def here(serial):
        return present is None or serial in present
    drives = [d for serial, d in data['drives'].items() if here(serial)]
    r = {'skipped': sum(here(serial) for serial in data['skipped'])}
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


def attached(disks):
    """The serial numbers of the disks attached, or None when one of them gives
    none: then a drive in the results cannot be told from one that has gone."""
    serials = [d.get('serial') for d in disks if d['type'] == 'disk']
    return set(serials) if all(serials) else None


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
        r.update(scan(json.loads(path.read_text()), 0 <= time.time() - path.stat().st_mtime < 900, attached(disks)))
    time.sleep(.5)
    r['io_mbps'] = round(max(0, sectors() - before) * 512 / (time.monotonic() - start) / 1e6, 1)
    return r


if __name__ == '__main__':
    print(json.dumps({'dougacq': laptop, 'dougsilentpartner': archive}[read('/proc/sys/kernel/hostname')]()))
