"""Explicit USB-only acquisition. No automatic imaging when a disk is plugged in."""
import argparse
import base64
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import time

ROOT = Path('/srv/recovery/dougacq')
MB = 1 << 20


def ask(op, **args):
    token = Path('/etc/dougacq/upload.token').read_text().strip()
    c = http.client.HTTPConnection('100.64.196.84', 9137, timeout=60)
    try:
        c.request('POST','/acquire',json.dumps(dict(op=op, **args)), {'Authorization':'Bearer '+token})
        response = c.getresponse()
        if response.status != 200:
            raise RuntimeError(f'{op} refused: HTTP {response.status}')
        reply = json.loads(response.read(65536))
        if 'error' in reply:
            raise RuntimeError(reply['error'])
        return reply
    finally:
        c.close()


def source(name):
    if not re.fullmatch(r'usb-[A-Za-z0-9_:.+-]+', name) or '-part' in name:
        raise ValueError('use a whole USB drive by ID')
    path = Path('/dev/disk/by-id', name).resolve(strict=True)
    disk, = json.loads(subprocess.check_output(
        ['lsblk','-bJ','-o','NAME,TYPE,SIZE,TRAN,SERIAL,MOUNTPOINTS',str(path)]))['blockdevices']
    def busy(d):
        return any(d['mountpoints'] or []) or d['type'] not in ('disk','part') or any(
            busy(child) for child in d.get('children', []))
    if disk['type'] != 'disk' or disk['tran'] != 'usb' or not disk['serial'] or busy(disk):
        raise ValueError('refusing an internal, unidentified, mounted or busy disk')
    return path, disk['size'], disk['serial']


def complete(path, start, length):
    pos = start
    for line in path.read_text().splitlines():
        fields = line.split()
        if len(fields) != 3 or not fields[0].startswith('0x') or not fields[1].startswith('0x'):
            continue
        base, n = int(fields[0],0), int(fields[1],0)
        if base+n <= start or base >= start+length:
            continue
        if fields[2] != '+' or max(start,base) != pos:
            return False
        pos = min(base+n,start+length)
    return pos == start+length


def capture(fd, job, directory, pause=False, verify=False):
    ident, size, extent = job['id'], job['size'], job['extent']
    remote = ask('begin', **job)
    if (size, extent, job['trial']) != (remote['size'], remote['extent'], remote['trial']):
        raise RuntimeError('different job')
    if remote['state'] == 'receiving':
        missing = 0
        for i,start in enumerate(range(0,size,extent)):
            length = min(extent,size-start)
            out, log = directory/f'{i}.img', directory/f'{i}.map'
            got = ask('check',id=ident,index=i)['digest']
            if not got:
                if shutil.disk_usage(directory).free < length + (2 << 30):
                    raise RuntimeError('buffer low, stopped safely')
                if not out.exists() and log.exists():
                    raise RuntimeError('partial image missing')
                subprocess.run(['/usr/bin/ddrescue','-q','-r1','-i',str(start),'-o','0','-s',str(length),
                                f'/proc/self/fd/{fd}',str(out),str(log)], pass_fds=(fd,), check=True)
                if not complete(log,start,length) or out.stat().st_size != length:
                    missing += 1
                    print('held for retry', i, flush=True)
                    continue
                with out.open('rb') as f:
                    got = hashlib.file_digest(f, 'sha256').hexdigest()
                with out.open('rb') as f:
                    while chunk := f.read(MB):
                        ask('piece',id=ident,index=i,offset=f.tell()-len(chunk),data=base64.b64encode(chunk).decode())
                if ask('seal',id=ident,index=i,digest=got)['digest'] != got:
                    raise RuntimeError('checksum mismatch')
            if verify and hashlib.sha256(os.pread(fd,length,start)).hexdigest() != got:
                raise RuntimeError('source verification failed')
            out.unlink(missing_ok=True)
            print(f'{start+length}/{size} bytes verified', flush=True)
            if pause:
                return
        if missing:
            raise RuntimeError('unread areas retained, resume with the same drive')
    if remote['state'] in ('held','receiving'):
        ask('finish',id=ident)
    while True:
        result = ask('status',id=ident)
        if result['state'] != 'publishing':
            print(result)
            if result['state'] not in ('archived','verified'):
                raise RuntimeError('receiver held this job')
            return result
        time.sleep(3)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('name',help='USB by-id basename, capacity or trial')
    parser.add_argument('--verify',action='store_true',help='read the source again to check every extent')
    parser.add_argument('--new',action='store_true',help='explicitly begin a new acquisition')
    args = parser.parse_args()
    if args.name == 'capacity':
        print(ask('capacity'))
        return
    Path('/proc/self/comm').write_text('dougacq-recover')
    if not ROOT.parent.is_mount():
        raise RuntimeError('recovery buffer is not mounted')
    ROOT.mkdir(mode=0o700,exist_ok=True)
    lock = (ROOT/'lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
    trial = args.name == 'trial'
    if trial:
        path, size, serial = ROOT/'trial.bin', 5*MB+73, 'demo'
        if not path.exists():
            path.write_bytes(os.urandom(size))
    else:
        path, size, serial = source(args.name)
    fd = os.open(path, os.O_RDONLY | os.O_EXCL | os.O_NOFOLLOW)
    if not trial and (source(args.name) != (path,size,serial) or os.fstat(fd).st_rdev != path.stat().st_rdev):
        raise RuntimeError('source changed')
    fingerprint = hashlib.sha256((args.name+':'+serial+':'+str(size)).encode()+os.pread(fd,65536,0)).hexdigest()
    pointer = ROOT/fingerprint
    if args.new and pointer.exists():
        previous = ask('status', id=pointer.read_text())
        if previous['state'] not in ('verified', 'archived'):
            raise RuntimeError('resume the pending job before starting another')
    if not pointer.exists() or args.new:
        if size > ask('capacity')['max_bytes']:
            raise RuntimeError('archive lacks staging and import space')
        pointer.write_text(secrets.token_hex(16))
    ident = pointer.read_text()
    directory = ROOT/ident
    directory.mkdir(exist_ok=True)
    job = dict(id=ident, size=size, extent=2*MB if trial else 64*MB, label='USB '+fingerprint[:12], trial=trial)
    if trial:
        capture(fd, job, directory, pause=True)
        print('Resuming after interruption')
    result = capture(fd, job, directory, verify=args.verify or trial)
    if trial:
        if result['sha256'] != hashlib.sha256(path.read_bytes()).hexdigest():
            raise RuntimeError('trial digest mismatch')
        path.unlink()
    os.close(fd)


if __name__ == '__main__':
    os.umask(0o077)
    main()
