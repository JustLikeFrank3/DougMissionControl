/* What the Retro Lab page says, from what douglas-retro gave it: the same
   words as pi/deck-ui/js/retro.js, which tests/test_deck_ui.mjs holds to. */

import { fmtAgo } from '../src/lib/format';
import { byConsole, capGroups, deviceLine, fmtBytes, gameLine, hitLine, imageLine, jobActions, jobLine, jobPct, matrixLine,
         evalLine, evalTitle, frameUrl, looksLikeRecoveryKey, machineUse, padButtons, stationLine, proofWord, screenPoint, summary } from '../src/lib/retro';

describe('Retro Lab', () => {
  test('bytes as a person says them, and a dash for a number that is not known', () => {
    expect([fmtBytes(0), fmtBytes(901120), fmtBytes(4 * 1048576), fmtBytes(1.5 * 1099511627776), fmtBytes(null),
            fmtBytes(undefined), fmtBytes('12')])
      .toEqual(['0 B', '880 KB', '4.0 MB', '1.5 TB', '—', '—', '—']);
  });

  test('a job says how far it is, how fast, how long, and what could not be read', () => {
    const j = { state: 'running', progress: { phase: 'reading the drive', done: 1073741824, total: 4294967296,
                                              rate: 20971520, eta: 153, bad: 4096, areas: 2 } };
    expect(jobPct(j)).toBe(25);
    expect(jobLine(j, 0)).toBe('reading the drive · 1.0 GB of 4.0 GB · 20.0 MB/s · 3 min to go · 4.0 KB unreadable in 2 places');
    expect(jobPct({ state: 'running', progress: {} })).toBeNull();
    expect(jobPct({ state: 'done' })).toBe(100);
    expect(jobLine({ state: 'queued' }, 0)).toBe('waiting its turn');
    expect(jobLine({ state: 'failed', error: 'ddrescue could not read the drive', ended: 100 }, 160))
      .toBe('ddrescue could not read the drive · ' + fmtAgo(100, 160) + ' ago');
    expect(jobLine({ state: 'partial', result: { bad: 8192 } }, 0)).toBe('8.0 KB could not be read: the drive is failing there');
    expect(jobLine({ state: 'done', image: 7, result: { verified: false } }, 0)).toBe('image 7 · the drive did not read the same twice');
  });

  test('what cannot be taken back is a hold, and a finished job has nothing to do', () => {
    expect(jobActions({ state: 'running' })).toEqual([['cancel', 'STOP', 'tap']]);
    expect(jobActions({ state: 'partial' }).map((a) => [a[0], a[2]])).toEqual([['retry', 'tap'], ['keep', 'hold']]);
    expect(jobActions({ state: 'cancelled' }).map((a) => a[0])).toEqual(['retry']);
    expect(jobActions({ state: 'done' })).toEqual([]);
  });

  test('an image and a drive, each in a line', () => {
    expect(imageLine({ size: 4194304, kind: 'computers', machine: 'Performa 6400', complete: true, summary: 'HFS "Performa HD"',
                       sound: true, verified: 100 }, 160))
      .toBe('4.0 MB · computers · Performa 6400 · HFS "Performa HD" · checked ' + fmtAgo(100, 160) + ' ago');
    expect(imageLine({ size: 1, kind: 'floppies', complete: false, bad_bytes: 8192, sound: false }, 0))
      .toMatch(/8\.0 KB unread · NO LONGER MATCHES ITS CHECKSUM$/);
    expect(deviceLine({ size: 4194304, interface: 'usb', serial: 'QF1', type: 'disk', parts: [{}], can_image: true }))
      .toBe('4.0 MB · USB · serial QF1 · 1 partition · can be imaged');
    expect(deviceLine({ size: 1, type: 'disk', can_image: false, why_not: 'it is mounted (/media/x)' })).toMatch(/cannot be imaged: it is mounted/);
    expect(deviceLine({ size: 1, type: 'disk', system: true })).toMatch(/the system’s own disk$/);
  });

  test('what it can do is read in order: what works, what is missing now, what is not built', () => {
    const caps = [{ id: 'games', state: 'not_built' }, { id: 'archive', state: 'ready' }, { id: 'acquire', state: 'no_hardware' }];
    expect(capGroups(caps).map(([h, rows]) => [h, rows.map((c) => c.id)]))
      .toEqual([['WORKING', ['archive']], ['NOTHING CONNECTED', ['acquire']], ['NOT BUILT YET', ['games']]]);
    expect(capGroups(null)).toEqual([]);
  });

  test('a file that was found, a row of the table, and how far a part is proven', () => {
    expect(hitLine({ type: 'TEXT', size: 289, modified: 811090000, path: 'Performa HD:School:English:Fahrenheit 451 essay',
                     label: 'Performa hard drive', machine: 'Performa 6400', state: 'recovered', words: 'plain' }))
      .toBe('TEXT · 289 B · last changed 1995-09-14 · Performa HD:School:English:Fahrenheit 451 essay · on Performa hard drive (Performa 6400)');
    expect(hitLine({ type: '', size: 1, path: 'x', label: 'y', state: 'damaged', words: 'salvaged' }))
      .toBe('no type · 1 B · x · on y · DAMAGED · words salvaged, not converted');
    expect(matrixLine({ identify: 'ready', extract: 'not_built', metadata: 'not_built', encrypted: 'not_built',
                        encrypted_how: 'FileVault 2 (Core Storage), with libfvde' }))
      .toBe('identified yes · files not built · metadata not built · encrypted not built (FileVault 2 (Core Storage), with libfvde)');
    expect([proofWord('simulated'), proofWord('physical'), proofWord(undefined)])
      .toEqual(['tested against a stand-in, not real hardware', 'verified on real hardware', '']);
    expect(capGroups([{ id: 'backup', state: 'no_setting' }]).map(([h]) => h)).toEqual(['A SETTING IS MISSING']);
  });

  test('a game in a line, the games a console at a time, and where a touch on a machine’s screen lands', () => {
    expect(gameLine({ platform: 'Super Nintendo', region: 'USA', revision: '1', size: 262144, known: 'x', saves: 2 }, 0))
      .toBe('Super Nintendo · USA · revision 1 · 256 KB · a known good copy · 2 saves');
    expect(byConsole([{ platform: 'NES', id: 1 }, { platform: 'Game Boy', id: 2 }, { platform: 'NES', id: 3 }])
      .map(([c, list]) => [c, list.map((x) => x.id)])).toEqual([['Game Boy', [2]], ['NES', [1, 3]]]);
    expect(screenPoint(180, 100, 360, 200, 720, 400)).toEqual({ x: 360, y: 200 });
    expect(screenPoint(359.9, 199.9, 360, 200, 720, 400)).toEqual({ x: 719, y: 399 });
    expect(screenPoint(360, 10, 360, 200, 720, 400)).toBeNull();
    expect(screenPoint(10, 10, 0, 0, 720, 400)).toBeNull();
  });

  test('a machine played from the phone: a controller for fingers, and where its newest picture is asked for', () => {
    expect(padButtons('amiga').map((b) => b.key)).toEqual(['up', 'left', 'right', 'down', 'select', 'start', 'b', 'a']);
    expect(padButtons('console').map((b) => b.key).slice(8)).toEqual(['y', 'x', 'l', 'r']);
    const at = padButtons('console').map((b) => [b.col, b.row, b.wide || 1]);
    const cells = at.flatMap(([c, r, w]) => Array.from({ length: w }, (_, i) => (c + i) + ',' + r));
    expect(new Set(cells).size).toBe(cells.length);                       // no button lies on another
    expect(Math.max(...at.map(([c, , w]) => c + w))).toBeLessThanOrEqual(7);
    expect(frameUrl('http://node1:8080', '0badc0de', 7)).toBe('http://node1:8080/api/douglas/retro/screen?one=1&id=0badc0de&n=7');
    expect(['ABCD-EF12-GH34-IJ56-KL78-MN90', 'correct horse battery', ''].map(looksLikeRecoveryKey)).toEqual([true, false, false]);
    expect(machineUse({ used: { cpu_s: 12.5, mb: 96 }, lent: 4 })).toBe(' · 12.5 s of the processor, 96 MB held · lent the files of image 4');
    expect(machineUse({ used: {} })).toBe('');
    const ev = { installed: true, when: '2026-12-01 10:00:00', parts: { router: { right: 57, of: 60 }, tools: { right: 49, of: 60 } } };
    expect([evalTitle(ev), evalLine(ev)]).toEqual(['Measured 2026-12-01 10:00:00', 'the router right 57 of 60 · by himself 49 of 60']);
    expect(evalTitle({ installed: true, running: true, done: 20, of: 78 })).toBe('Being measured now · 20 of 78');
    expect(evalTitle({ installed: false })).toBe('Not set up on Douglas');
    expect(stationLine({ what: 'ST3491A', phase: 'reading', done: 107 * 1048576, total: 428 * 1048576, bad: 4096 }, false))
      .toBe('ST3491A · 107 MB of 428 MB · 4.0 KB could not be read');
    expect(stationLine({ drives: 'sdc (ST3491A, 428 MB)' }, true)).toBe('sdc (ST3491A, 428 MB) · read there with tools/retro-acquire.py, and sent here');
    expect(proofWord('played')).toBe('played in the real RetroArch on a game the test makes; no cartridge from the shelf yet');
  });

  test('the pill: not read is not empty, and not installed is neither', () => {
    const st = (s: object) => ({ ok: true, storage: s });
    expect(summary(st({ images: 3 }), { jobs: [] })).toEqual({ text: '3 IMAGES', cls: 'ok' });
    expect(summary(st({ images: 1 }), null)).toEqual({ text: '1 IMAGE', cls: 'ok' });
    expect(summary(st({ images: 3 }), { jobs: [{ state: 'running' }, { state: 'partial' }] })).toEqual({ text: '1 WAITING FOR YOU', cls: 'busy' });
    expect(summary(st({ images: 3 }), { jobs: [{ state: 'running' }, { state: 'queued' }] })).toEqual({ text: '2 RUNNING', cls: 'busy' });
    expect(summary(st({ images: 3, unsound: 1 }), { jobs: [] })).toEqual({ text: '1 DAMAGED', cls: 'bad' });
    expect(summary({ ok: false, absent: true }, null)).toEqual({ text: 'NOT INSTALLED', cls: '' });
    expect(summary(null, null)).toEqual({ text: '—', cls: '' });
  });
});
