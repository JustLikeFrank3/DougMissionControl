/* Meetings in the app: the same rules as the phone page's, held by the
   same cases as tests/test_deck_ui.mjs holds js/secretary.js to. */

import {
  candidateView, count, createCutter, createResampler, createSender, meetingsPill, memoryStore, micView, overviewView,
  recMark, resumePlan, sessionId, sessionLine,
} from '../src/lib/secretary';
import { cardView } from '../src/lib/card';

declare const Buffer: any;

describe('what a number means', () => {
  test('a recording is named by this phone, afresh each time', () => {
    expect(sessionId(36000 * 1000, () => 0)).toBe('m' + (36000).toString(36) + '-aaaaaaaa');
    expect(sessionId()).toMatch(/^m[0-9a-z]+-[0-9a-z]{8}$/);
    expect(sessionId()).not.toBe(sessionId());
  });
  test('the count', () => {
    expect([count(0), count(61), count(3725), count(-4)]).toEqual(['00:00', '01:01', '1:02:05', '00:00']);
  });
  test('the mark: none without a recording, counted from the service and never backwards', () => {
    expect(recMark(null, 0, 0)).toBeNull();
    expect(recMark({ state: 'stopped', elapsed_s: 40 }, 0, 0)).toBeNull();
    const cur = { state: 'recording', elapsed_s: 754, scope: 'phone' };
    expect(recMark(cur, 1000, 1000)).toEqual({ state: 'recording', scope: 'phone', asked: false, text: 'REC 12:34' });
    expect(recMark(cur, 1000, 8000)!.text).toBe('REC 12:41');
    expect(recMark(cur, 8000, 1000)!.text).toBe('REC 12:34');
    expect(recMark({ state: 'paused', elapsed_s: 61 }, 0, 0)!.text).toBe('PAUSED 01:01');
    expect(recMark({ state: 'recording', elapsed_s: 900, interrupted: true }, 0, 0)!.text).toBe('REC · NO SOUND 15:00');
  });
});

describe('who has the house\'s microphone', () => {
  test('a pipeline that does not say is not guessed at', () => {
    expect([micView(null), micView({ muted: true })]).toEqual([null, null]);
  });
  test('muted, a meeting, the wake word', () => {
    expect(micView({ mode: 'muted', muted: true, word: 'off' })!.text).toBe('Muted: no press is heard.');
    const phone = micView({ mode: 'recording', word: 'on', session: { scope: 'phone', state: 'recording' } })!;
    expect([phone.meeting, phone.canMute, phone.press]).toEqual([true, true, 'A MEETING IS BEING RECORDED']);
    const house = micView({ mode: 'recording', word: 'off', session: { scope: 'house', state: 'recording', fed: false } })!;
    expect([house.canMute, house.warn]).toEqual([false, true]);
    expect(micView({ mode: 'standby', word: 'away' })!.warn).toBe(true);
    expect(micView({ mode: 'speaking', word: 'on' })!.press).toBe('');
  });
});

describe('the list, and one meeting', () => {
  test('not installed, not answering and nothing kept are three different things', () => {
    expect(overviewView(null)).toEqual({ error: 'node1 did not answer', rows: [] });
    expect(overviewView({ ok: false, absent: true }).absent).toBe(true);
    expect(overviewView({ ok: false, text: 'no' }).error).toBe('no');
    expect(overviewView({ ok: true, sessions: [] }).rows).toEqual([]);
  });
  test('where a kept meeting stands', () => {
    expect(sessionLine({ state: 'recording', interrupted: true }).cls).toBe('bad');
    expect(sessionLine({ state: 'stopped', stage: '', awaited: 1 }).text).toBe('waiting for 1 more piece of its sound');
    expect(sessionLine({ state: 'stopped', stage: 'transcribing', progress: 0.42 }).text).toBe('being written down · 42%');
    expect(sessionLine({ state: 'stopped', stage: 'ready', summary: 'done', waiting: 2 }).text)
      .toBe('written down · summarized · 2 waiting for your yes');
  });
  test('something proposed goes to his memory only from what may be done with it', () => {
    const c = { n: 0, text: 'x', state: 'proposed', kind: 'memory' };
    expect(candidateView(c).acts).toEqual(['approve', 'reword', 'dismiss']);
    expect(candidateView({ ...c, kind: 'reminder' }).kind).toBe('TO DO');
    expect(candidateView({ ...c, state: 'approved', written: true }).acts).toEqual([]);
    expect(candidateView({ ...c, state: 'dismissed' }).acts).toEqual([]);
  });
  test('the menu: nothing where it is not installed, and a recording first', () => {
    expect(meetingsPill(null).text).toBe('—');
    expect(meetingsPill({ ok: true, current: { state: 'recording' }, waiting: 3 })).toEqual({ text: 'REC', tone: 'acc' });
    expect(meetingsPill({ ok: true, waiting: 3 }).text).toBe('3 WAITING');
    expect(meetingsPill({ ok: true, kept: 0 }).text).toBe('NONE');
  });
});

describe('sound', () => {
  test('48 kHz to 16 kHz is a third as long, and as long at the end as at the start', () => {
    const rs = createResampler(48000, 16000);
    let n = 0;
    for (let i = 0; i < 100; i++) n += rs(new Int16Array(4800).fill(1000)).length;
    expect(n).toBe(160000);
    expect(createResampler(16000, 16000)(Int16Array.of(1, 2, 3))).toEqual(Int16Array.of(1, 2, 3));
  });
  test('cut into pieces of one length, and what is left when it ends', () => {
    const cut = createCutter(5);
    expect(cut.push(Int16Array.of(1, 2, 3)).length).toBe(0);
    const out = cut.push(Int16Array.of(4, 5, 6, 7, 8, 9, 10, 11, 12));
    expect(out.map((p) => Array.from(p))).toEqual([[1, 2, 3, 4, 5], [6, 7, 8, 9, 10]]);
    expect(Array.from(cut.rest())).toEqual([11, 12]);
    expect(cut.held()).toBe(0);
  });
});

/* ── what the phone holds until Douglas has it ──────────────────────────── */

function rig() {
  const store = memoryStore();
  const r: any = { store, meta: { id: 'm-test-0001', t0ms: 0, made: 0, shift: 0, todo: [] }, timers: [], cleared: 0,
                   svc: { next: 0, got: [] as any[], ops: [] as any[], stage: '', down: 0, lose: 0, room: true, known: true } };
  const svc = r.svc;
  const post = (body: any): Promise<any> => {
    if (svc.down) { svc.down--; return Promise.resolve(null); }
    let a: any;
    if (!svc.known) a = { ok: false, why: 'unknown' };
    else if (body.op === 'piece') {
      if (body.n < svc.next) a = { ok: true, again: true, next: svc.next };
      else if (svc.stage) a = { ok: false, why: 'over', next: svc.next };
      else if (body.n > svc.next) a = { ok: false, why: 'out of order', next: svc.next };
      else if (!body.audio) a = { ok: false, why: 'empty', next: svc.next };
      else if (!svc.room) a = { ok: false, why: 'no room', next: svc.next, text: 'There is no room for more sound.' };
      else { svc.got.push(body); svc.next++; a = { ok: true, next: svc.next }; }
    } else {
      svc.ops.push(body);
      a = { ok: true };
      if (body.op === 'finish') svc.stage = 'preparing';
    }
    if (svc.lose) { svc.lose--; return Promise.resolve(null); }
    return Promise.resolve(a);
  };
  r.sender = createSender({
    store, post, meta: () => r.meta, save: () => store.setMeta(r.meta),
    encode: (pcm) => Buffer.from(pcm.buffer, pcm.byteOffset, pcm.byteLength).toString('base64'),
    clear: () => { r.meta = null; r.cleared++; return store.clear(); },
    later: (fn, ms) => { r.timers.push({ fn, ms }); return r.timers.length; }, cancel: () => {},
  });
  r.add = (k: number, t0: number, last?: boolean, pcm?: Int16Array) => {
    r.meta.made = Math.max(r.meta.made, k + 1);
    return store.add({ k, t0, last: !!last, pcm: pcm || Int16Array.of(k, k, k) });
  };
  r.fire = async () => { const t = r.timers.shift(); t.fn(); await new Promise((res) => setTimeout(res, 5)); return t.ms; };
  return r;
}
const b64 = (k: number) => Buffer.from(new Int16Array([k, k, k]).buffer).toString('base64');

describe('sending what the phone holds', () => {
  test('in order, and a piece leaves the phone only when Douglas has said he has it', async () => {
    const r = rig();
    await r.add(0, 0); await r.add(1, 20); await r.add(2, 40);
    await r.sender.pump();
    expect(r.svc.got.map((g: any) => [g.n, g.t0, g.audio])).toEqual([[0, 0, b64(0)], [1, 20, b64(1)], [2, 40, b64(2)]]);
    expect([await r.store.count(), r.cleared]).toEqual([0, 0]);
  });
  test('Douglas not answering: kept here, tried again later and later', async () => {
    const r = rig();
    await r.add(0, 0); await r.add(1, 20);
    r.svc.down = 3;
    await r.sender.pump();
    expect([await r.store.count(), r.sender.state().failing, r.timers.length]).toEqual([2, true, 1]);
    expect([await r.fire(), await r.fire(), await r.fire()]).toEqual([2000, 4000, 8000]);
    expect([await r.store.count(), r.svc.got.map((g: any) => g.n)]).toEqual([0, [0, 1]]);
  });
  test('an answer lost on the way back: sent again, and there once', async () => {
    const r = rig();
    await r.add(0, 0); await r.add(1, 20);
    r.svc.lose = 1;
    await r.sender.pump();
    expect([r.svc.got.length, await r.store.count()]).toEqual([1, 2]);
    await r.fire();
    expect([r.svc.got.map((g: any) => g.n), await r.store.count()]).toEqual([[0, 1], 0]);
  });
  test('a hole does not stop the rest, and a stop says how many pieces there are', async () => {
    const r = rig();
    await r.add(0, 0); await r.add(1, 20); await r.add(3, 60, true);
    r.meta.todo = [{ op: 'bookmark', at: 18, note: 'the quote' }, { op: 'stop' }];
    r.meta.stopped = true;
    await r.sender.pump();
    expect(r.svc.ops).toEqual([{ op: 'bookmark', id: 'm-test-0001', at: 18, note: 'the quote' },
                               { op: 'stop', id: 'm-test-0001', pieces: 4 }, { op: 'finish', id: 'm-test-0001' }]);
    expect(r.svc.got.map((g: any) => [g.n, g.t0, g.last])).toEqual([[0, 0, false], [1, 20, false], [2, 60, true]]);
    expect([r.meta, r.cleared, await r.store.meta()]).toEqual([null, 1, null]);
  });
  test('closed, no room, or gone: the sending stops, says which, and loses nothing by itself', async () => {
    let r = rig();
    await r.add(0, 0);
    r.svc.stage = 'transcribing';
    await r.sender.pump();
    expect([r.sender.state().blocked, await r.store.count()]).toEqual(['over', 1]);
    r = rig();
    await r.add(0, 0);
    r.svc.room = false;
    await r.sender.pump();
    expect([r.sender.state().blocked, await r.store.count()]).toEqual(['no room', 1]);
    r.svc.room = true;
    await r.sender.unblock();
    expect([r.sender.state().blocked, await r.store.count()]).toEqual(['', 0]);
    r = rig();
    await r.add(0, 0);
    r.svc.known = false;
    await r.sender.pump();
    expect(r.sender.state().blocked).toBe('gone');
  });
  test('thrown away: taken back on Douglas as soon as he can be told', async () => {
    const r = rig();
    r.meta.cancelled = true;
    r.meta.todo = [{ op: 'cancel' }];
    r.svc.down = 1;
    await r.sender.pump();
    expect(r.meta).not.toBeNull();
    await r.fire();
    expect([r.svc.ops, r.meta, r.sender.state().cancelled]).toEqual([[{ op: 'cancel', id: 'm-test-0001' }], null, true]);
  });
});

describe('after the app was closed', () => {
  test('it says what it holds and waits to be told: the microphone is never one of its own acts', () => {
    const meta: any = { id: 'm1', made: 5, todo: [] };
    expect(resumePlan(null, 0, null, '')).toBeNull();
    const live = { ok: true, session: { id: 'm1', state: 'recording', stage: '' } };
    expect(resumePlan(meta, 3, live, '')!.acts).toEqual(['resume', 'finish', 'discard']);
    expect(resumePlan(meta, 3, null, '')!.kind).toBe('unasked');
    expect(resumePlan(meta, 0, { ok: true, session: { state: 'stopped', stage: 'ready' } }, '')!.kind).toBe('done');
    expect(resumePlan(meta, 2, { ok: true, session: { state: 'stopped', stage: 'ready' } }, '')!.kind).toBe('late');
    expect(resumePlan(meta, 2, null, 'no room')!.acts).toEqual(['retry', 'discard']);
    expect(resumePlan({ ...meta, stopped: true }, 2, null, '')!.acts).toEqual([]);
  });
});

describe('the workstation\'s card', () => {
  test('not installed is nothing; not answering is said', () => {
    expect(cardView(null)).toBeNull();
    expect(cardView({ ok: false })!.rows[0]).toEqual({ k: 'card', v: 'douglas-compute did not answer', bad: true });
  });
  test('free, in use for a game, away, and switched off', () => {
    const base = { ok: true, card_on: true, worker: { known: true, present: true, os: 'windows' }, lane: { open: true } };
    expect(cardView(base)!.pill).toEqual({ text: 'FREE', cls: 'ok' });
    expect(cardView(base)!.title).toBe('THE CARD · WINDOWS');
    const game = cardView({ ...base, lane: { open: false, why: 'yield', yielding_to: ['msfs.exe'] } })!;
    expect([game.pill.text, game.rows[1].v]).toEqual(['IN USE', 'not to be had: a game or the simulator is running (msfs.exe)']);
    const away = cardView({ ...base, worker: { known: true, present: false, away_s: 900, os: 'linux' } })!;
    expect([away.pill, away.rows[0].bad]).toEqual([{ text: 'AWAY', cls: 'bad' }, true]);
    expect(cardView({ ...base, card_on: false })!.switches[0].state).toBe('off');
  });
});
