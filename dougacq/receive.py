"""Single-flight upload receiver. Only this process speaks the local Retro protocol."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import threading
import time
from transport import serve

ROOT = Path(os.environ.get('STATE_DIRECTORY', '.'))
PART = ROOT / 'staged.img'
STATE = ROOT / 'job.json'
BLOCK = 1 << 20
LOCK = threading.Lock()


def retro(op, **fields):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(45)
        s.connect('/run/douglas-retro/owner.sock')
        s.sendall(json.dumps(dict(op=op, **fields)).encode()+b'\n')
        response = json.loads(s.makefile('rb').readline(2_000_000))
    if not response.get('ok'):
        raise ValueError(op)
    return response


def save(job):
    tmp = STATE.with_suffix('.new')
    with tmp.open('w') as f:
        json.dump(job, f)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(STATE)


def publish(job):
    try:
        digest = hashlib.sha256()
        with PART.open('rb') as f:
            for index, expected in enumerate(job['hashes']):
                data = f.read(min(job['extent'], job['size'] - index*job['extent']))
                if hashlib.sha256(data).hexdigest() != expected:
                    raise ValueError('extent mismatch')
                digest.update(data)
            if f.tell() != job['size'] or f.read(1):
                raise ValueError('size')
            job['sha256'] = digest.hexdigest()
            if job['trial']:
                job['state'] = 'verified'
                save(job)
                PART.unlink()
                return
            if 'upload' not in job:
                job['upload'] = retro('upload_begin', name='dougacq-'+job['id']+'.img',
                                      size=job['size'], sha256=job['sha256'])['upload']
                save(job)
            if 'archive_job' not in job:
                offset = retro('upload_status', id=job['upload'])['received']
                f.seek(offset)
                while data := f.read(BLOCK):
                    got = retro('upload_piece', id=job['upload'], offset=offset,
                                data=base64.b64encode(data).decode())
                    offset += len(data)
                    if got['received'] != offset:
                        raise ValueError('offset')
                job['archive_job'] = retro('upload_end', id=job['upload'], machine='DougAcq',
                                           label=job['label'])['job']
                save(job)
        while True:
            status = retro('job', id=job['archive_job'])['job']
            if status['state'] not in ('queued', 'running'):
                break
            time.sleep(5)
        if status['state'] != 'done' or status['result'].get('sha256') != job['sha256']:
            raise ValueError('import')
        job.update(state='archived', image=status['result']['image'])
        save(job)
        PART.unlink()
    except Exception as exc:
        print('publish failed', type(exc).__name__, flush=True)
        job['state'] = 'held'
        save(job)
    finally:
        LOCK.release()


def request(msg):
    op = msg['op']
    if op == 'capacity':
        free = retro('storage')['storage']['left']
        return {'max_bytes': max(0, min(free, shutil.disk_usage(ROOT).free) - (2 << 30)) // 3}
    ident = msg['id']
    if not re.fullmatch('[a-f0-9]{32}', ident):
        raise ValueError()
    job = json.loads(STATE.read_text()) if STATE.exists() else {}
    if op == 'begin' and job.get('id') != ident:
        if LOCK.locked() or job.get('state') not in (None, 'archived', 'verified'):
            return {'error':'another job is pending'}
        size, extent = int(msg['size']), int(msg['extent'])
        if not 0 < size <= request({'op':'capacity'})['max_bytes'] or not BLOCK <= extent <= 1 << 28:
            return {'error':'insufficient space or invalid size'}
        if PART.exists():
            raise ValueError()
        job = dict(id=ident, size=size, extent=extent, state='receiving', hashes=[],
                   label=str(msg['label'])[:100], trial=bool(msg.get('trial')))
        save(job)
    if job.get('id') != ident:
        raise ValueError()
    if op == 'status' or op == 'begin':
        return {k: job[k] for k in ('state','size','extent','sha256','image','archive_job','trial') if k in job}
    if LOCK.locked() or job['state'] not in ('receiving','held'):
        raise ValueError()
    if op == 'finish':
        total = (job['size'] + job['extent'] - 1) // job['extent']
        if len(job['hashes']) != total or not all(job['hashes']):
            raise ValueError()
        LOCK.acquire()
        job['state'] = 'publishing'
        save(job)
        threading.Thread(target=publish, args=(job,), daemon=True).start()
        return {'state':'publishing'}
    if job['state'] != 'receiving':
        raise ValueError()
    i = int(msg['index'])
    start = i * job['extent']
    if not 0 <= start < job['size']:
        raise ValueError()
    length = min(job['extent'], job['size']-start)
    if op == 'check':
        return {'digest': job['hashes'][i] if i < len(job['hashes']) else None}
    if i < len(job['hashes']) and job['hashes'][i]:
        raise ValueError('sealed')
    with PART.open('r+b' if PART.exists() else 'x+b') as f:
        if op == 'piece':
            data = base64.b64decode(msg['data'], validate=True)
            offset = int(msg['offset'])
            if not 0 < len(data) <= BLOCK or not 0 <= offset <= length-len(data):
                raise ValueError()
            f.seek(start+offset)
            f.write(data)
            return {'received': len(data)}
        if op != 'seal':
            raise ValueError()
        f.flush()
        os.fsync(f.fileno())
        f.seek(start)
        data = f.read(length)
        if len(data) != length or hashlib.sha256(data).hexdigest() != msg['digest']:
            raise ValueError('bad extent')
    while len(job['hashes']) <= i:
        job['hashes'].append(None)
    job['hashes'][i] = msg['digest']
    save(job)
    return {'digest': msg['digest']}


if __name__ == '__main__':
    if STATE.exists():
        job = json.loads(STATE.read_text())
        if job['state'] == 'publishing':
            job['state'] = 'held'
            save(job)
    serve('/acquire', 9137, request, 1500000)
