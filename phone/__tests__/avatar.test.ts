/* His face follows the voice, and never the other way. */

import {
  byLook, faceLabel, frameParser, loopFor, pickFrame, PREROLL_FRAMES, PREROLL_MAX_MS, prerollDone, presentation,
} from '../src/lib/avatar';

function record(index: number, pts: number, data: number[]): Uint8Array {
  const out = new Uint8Array(12 + data.length);
  const v = new DataView(out.buffer);
  v.setUint32(0, index);
  v.setUint32(4, pts);
  v.setUint32(8, data.length);
  out.set(data, 12);
  return out;
}

function join(...parts: Uint8Array[]): Uint8Array {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) { out.set(p, at); at += p.length; }
  return out;
}

const header = (o: object) => new TextEncoder().encode(JSON.stringify(o) + '\n');

function reader() {
  const seen = { meta: null as any, frames: [] as [number, number, number[]][], clock: [] as number[],
                 end: -1, error: '' };
  const p = frameParser({
    meta: (m) => { seen.meta = m; },
    frame: (i, pts, d) => { seen.frames.push([i, pts, Array.from(d)]); },
    clock: (ms) => { seen.clock.push(ms); },
    end: (n) => { seen.end = n; },
    error: (why) => { seen.error = why; },
  });
  return { p, seen };
}

describe('the stream of his face', () => {
  const whole = join(header({ v: 1, fps: 25 }), record(0, 0, [1, 2, 3]), record(1, 40, [4, 5]), record(2, 0, []));

  test('read whole', () => {
    const { p, seen } = reader();
    p.push(whole);
    expect(seen.meta).toEqual({ v: 1, fps: 25 });
    expect(seen.frames).toEqual([[0, 0, [1, 2, 3]], [1, 40, [4, 5]]]);
    expect(seen.end).toBe(2);
    expect(p.ended).toBe(true);
  });

  test('read a byte at a time, it is the same', () => {
    const { p, seen } = reader();
    for (let i = 0; i < whole.length; i++) p.push(whole.subarray(i, i + 1));
    expect(seen.frames).toEqual([[0, 0, [1, 2, 3]], [1, 40, [4, 5]]]);
    expect(seen.end).toBe(2);
  });

  test('nothing after the end is read', () => {
    const { p, seen } = reader();
    p.push(join(whole, record(3, 120, [9])));
    p.push(record(4, 160, [9]));
    expect(seen.frames.length).toBe(2);
  });

  test('a time from the house is a time, not the end', () => {
    const { p, seen } = reader();
    p.push(join(header({ v: 1 }), record(0xFFFFFFFF, 350, []), record(0, 0, [7])));
    expect(seen.clock).toEqual([350]);
    expect(seen.frames).toEqual([[0, 0, [7]]]);
    expect(p.ended).toBe(false);
  });

  test('a header it does not know, or none, ends it with a word', () => {
    let r = reader();
    r.p.push(header({ v: 2 }));
    expect([r.seen.error, r.p.ended]).toEqual(['unknown version', true]);
    r = reader();
    r.p.push(new TextEncoder().encode('not json\n'));
    expect(r.seen.error).toBe('bad header');
    r = reader();
    r.p.push(new Uint8Array(5000).fill(65));
    expect(r.seen.error).toBe('no header');
  });

  test('a picture too large to be one is refused', () => {
    const { p, seen } = reader();
    const big = new Uint8Array(12);
    new DataView(big.buffer).setUint32(8, 4000001);
    p.push(join(header({ v: 1 }), big));
    expect(seen.error).toBe('frame too large');
  });
});

describe('which picture goes with the sound', () => {
  test('the one whose time the voice has reached', () => {
    expect(pickFrame(0, 25, 500)).toBe(-1);
    expect([pickFrame(100, 25, 0), pickFrame(100, 25, 39), pickFrame(100, 25, 40), pickFrame(100, 25, 1000)])
      .toEqual([0, 0, 1, 25]);
  });
  test('behind the voice, the newest there is; before it, the first', () => {
    expect(pickFrame(10, 25, 1000)).toBe(9);
    expect(pickFrame(10, 25, NaN)).toBe(0);
  });
  test('the voice waits for a few pictures, and never for long', () => {
    expect(prerollDone(0, 0, false)).toBe(false);
    expect(prerollDone(PREROLL_FRAMES, 0, false)).toBe(true);
    expect(prerollDone(0, PREROLL_MAX_MS, false)).toBe(true);
    expect(prerollDone(0, 0, true)).toBe(true);
  });
});

describe('what the face is doing', () => {
  test('off until asked for', () => {
    expect([presentation(null), presentation({ on: false, playing: true })]).toEqual(['off', 'off']);
  });
  test('this phone is believed before the server', () => {
    expect(presentation({ on: true, dropped: true, recording: true })).toBe('offline');
    expect(presentation({ on: true, recording: true, playing: true, server: 'thinking' })).toBe('listening');
    expect(presentation({ on: true, playing: true, server: 'idle' })).toBe('speaking');
    expect(presentation({ on: true, awaiting: true, server: 'idle' })).toBe('thinking');
    expect(presentation({ on: true, server: 'listening' })).toBe('listening');
  });
  test('concurrent signals preserve activity', () => {
    expect(presentation({ on: true, pending: true })).toBe('approval');
    expect(presentation({ on: true, completed: true })).toBe('completed');
    expect(presentation({ on: true, pending: true, server: 'thinking' })).toBe('thinking');
    expect(presentation({ on: true, pending: true, meeting: true, playing: true })).toBe('speaking');
    expect(presentation({ on: true, server: 'sleeping' })).toBe('sleeping');
    expect(presentation({ on: true, server: 'error' })).toBe('error');
    expect(presentation({ on: true, server: 'idle', error: true })).toBe('error');
  });
  test('speech the house is hearing is not this phone\'s to mouth', () => {
    expect(presentation({ on: true, server: 'speaking' })).toBe('idle');
    expect(presentation({ on: true, server: 'speaking', mirror: true })).toBe('speaking');
    // A turn typed somewhere else (a chat page, a code editor) is not this face's: it stays as it was.
    expect([presentation({ on: true, server: 'thinking', quiet: true }), presentation({ on: true, server: 'listening', quiet: true })])
      .toEqual(['idle', 'idle']);
    expect(presentation({ on: true, awaiting: true, server: 'thinking', quiet: true })).toBe('thinking');   // its own turn is its own
  });
  test('the loop under him: idle while he speaks, none where there is none', () => {
    const all = ['idle', 'listening', 'thinking'];
    expect([loopFor('speaking', all, false), loopFor('thinking', all, false), loopFor('off', all, false)])
      .toEqual(['idle', 'thinking', '']);
    expect([loopFor('listening', ['idle'], false), loopFor('idle', all, true), loopFor('idle', undefined, false)])
      .toEqual(['', '', '']);
  });
  test('the portrait and the loops are asked for by which portrait they are of', () => {
    expect(byLook('/api/avatar/portrait', '70592be3d5dd2470')).toBe('/api/avatar/portrait?v=70592be3d5dd2470');
    expect(byLook('/api/avatar/loop?state=idle', 'abc123')).toBe('/api/avatar/loop?state=idle&v=abc123');
    // An older service says nothing of it: the address is as it was.
    expect([byLook('/api/avatar/portrait', ''), byLook('/api/avatar/portrait', undefined)])
      .toEqual(['/api/avatar/portrait', '/api/avatar/portrait']);
    // Only what a look can be goes into an address.
    expect(byLook('/api/avatar/portrait', 'x&token=1')).toBe('/api/avatar/portrait');
  });
  test('the switch says what touching it will do, and is not offered without a workstation', () => {
    expect([faceLabel(false, null), faceLabel(true, { configured: false })]).toEqual(['', '']);
    expect(faceLabel(false, { configured: true, up: false })).toBe('SHOW HIS FACE');
    expect(faceLabel(true, { configured: true, up: true })).toBe('HIDE HIS FACE');
    expect(faceLabel(true, { configured: true, up: false })).toBe('HIS FACE IS OFF (WORKSTATION)');
  });
});
