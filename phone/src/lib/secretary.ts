/* secretary.ts — meetings: the pure half of pi/deck-ui/js/secretary.js,
   which is the specification. What a number means, what a meeting is
   called and where it stands, who has the house's microphone, and the
   sender that puts what the phone holds on Douglas in order.

   The rules that are not negotiable are kept here and in the recorder,
   not left to a screen:
     - Nothing is recorded without the word that those present have agreed:
       a hold, and douglas-secretary refuses a recording without it.
     - A recording shows on every page for as long as it goes on, counted
       from the service's clock and not the phone's.
     - The microphone is never taken by the app itself. After the app was
       closed it says what it still holds and waits to be told.
     - Something proposed for his memory goes there by a hold, and no
       other way. */

import { fmtClock } from './format';

export const RATE = 16000;         // what is sent: 16 bits, one channel, this many a second
export const PIECE_S = 20;         // a piece of sound, kept on the phone until Douglas has it
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const LETTERS = 'abcdefghijklmnopqrstuvwxyz0123456789';
// A piece the service will never take, however often it is sent.
const UNUSABLE: Record<string, 1> = { empty: 1, odd: 1, 'too long': 1, number: 1 };

export type Cls = '' | 'live' | 'bad' | 'busy' | 'warn';

/** A session's name: this phone's own, new each time, and the same if the
    asking is sent twice. */
export function sessionId(nowMs = Date.now(), rand: () => number = Math.random): string {
  let r = '';
  for (let i = 0; i < 8; i++) r += LETTERS[Math.floor(rand() * 36) % 36];
  return 'm' + Math.floor(nowMs / 1000).toString(36) + '-' + r;
}

/** 12:07, or 1:02:07 past the hour. */
export function count(s: number): string {
  s = Math.max(0, Math.floor(s || 0));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return (h ? h + ':' : '') + String(m).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0');
}

export function span(s: number): string {
  return s < 90 ? Math.round(s) + ' s' : Math.round(s / 60) + ' min';
}

export type Mark = { state: 'recording' | 'paused' | 'interrupted'; scope: string; asked: boolean; text: string };

/** The mark every page shows while a recording is under way: null when
    none is. `cur` is the service's account of it; `heardMs` is when the
    phone was told, so the count goes on between tellings without the
    phone's clock ever being taken for the service's. */
export function recMark(cur: any, heardMs: number, nowMs: number): Mark | null {
  if (!cur || (cur.state !== 'recording' && cur.state !== 'paused')) return null;
  const t = (cur.elapsed_s || 0) + (heardMs && nowMs ? Math.max(0, (nowMs - heardMs) / 1000) : 0);
  const state = cur.state === 'paused' ? 'paused' : cur.interrupted ? 'interrupted' : 'recording';
  return {
    state, scope: cur.scope || '', asked: !!cur.asked,
    text: (state === 'paused' ? 'PAUSED ' : state === 'interrupted' ? 'REC · NO SOUND ' : 'REC ') + count(t),
  };
}

export type Mic = { text: string; short: string; muted: boolean; meeting: boolean; warn: boolean; canMute: boolean;
                    press: string };

/** Who has the house's microphone, as his pipeline says (`voice.audio`).
    null where the pipeline does not say: an older one, or none. */
export function micView(audio: any): Mic | null {
  if (!audio || typeof audio.mode !== 'string') return null;
  const m = audio.mode, s = audio.session || {};
  const meeting = m === 'recording' || m === 'recording_paused', house = meeting && s.scope === 'house';
  const word = audio.word === 'on' ? 'The wake word is listened for.'
    : audio.word === 'away' ? 'The wake word is switched on, but its detector is not answering.' : '';
  let text: string, short: string;
  if (house) {
    short = m === 'recording' ? 'a meeting has it' : 'a meeting, paused';
    text = (m === 'recording' ? 'A meeting is being recorded with it.'
      : 'A meeting recorded with it is paused: it is not being listened to.') +
      (s.fed === false ? ' douglas-secretary is not taking the sound: it waits on Douglas, in memory, until it does.' : '');
  } else if (meeting) {
    short = 'silent for a meeting';
    text = 'A meeting is being recorded on a phone. Douglas says nothing in the house, and takes no press, until it is over.';
  } else if (audio.muted) {
    short = 'muted';
    text = 'Muted: no press is heard' + (word ? ', and no wake word' : '') + '.';
  } else if (m === 'listening') {
    short = 'he is listening';
    text = 'Douglas is listening.';
  } else {
    short = audio.word === 'on' ? 'the wake word' : audio.word === 'away' ? 'no detector' : 'on a press';
    text = word || 'It is heard on a press of the button, and not otherwise.';
  }
  return {
    text, short, muted: !!audio.muted, meeting,
    warn: s.fed === false || (!meeting && !audio.muted && audio.word === 'away'),
    canMute: !house,                    // a meeting that has it is paused or stopped, not muted from under
    press: meeting ? 'A MEETING IS BEING RECORDED' : audio.muted ? 'THE MICROPHONE IS MUTED' : '',
  };
}

export function whenOf(ts: number): string {
  const d = new Date(ts * 1000);
  return d.getDate() + ' ' + MONTHS[d.getMonth()] + ', ' + fmtClock(ts);
}

/** What a meeting is called: its title, or the day and hour it was begun. */
export function sessionName(s: any): string {
  return s.title || 'Meeting of ' + whenOf(s.started);
}

/** Where a kept meeting stands, in a few words. */
export function sessionLine(s: any): { text: string; cls: Cls } {
  const yes = s.waiting ? ' · ' + s.waiting + ' waiting for your yes' : '';
  if (s.state === 'recording') {
    return s.interrupted ? { text: 'recording · no sound has arrived for some time', cls: 'bad' }
      : { text: 'recording', cls: 'live' };
  }
  if (s.state === 'paused') return { text: 'paused', cls: 'live' };
  if (s.stage === 'failed') return { text: 'could not be written down' + (s.why ? ': ' + s.why : ''), cls: 'bad' };
  if (!s.stage) {
    return { text: s.awaited ? 'waiting for ' + s.awaited + ' more piece' + (s.awaited === 1 ? '' : 's') + ' of its sound'
      : 'waiting for the last of its sound', cls: 'busy' };
  }
  if (s.stage === 'preparing' || s.stage === 'transcribing') {
    return { text: 'being written down' + (s.progress != null ? ' · ' + Math.round(s.progress * 100) + '%' : ''),
             cls: 'busy' };
  }
  if (s.stage === 'summarizing') return { text: 'written down · being summarized' + yes, cls: 'busy' };
  return { text: 'written down' + (s.summary === 'done' ? ' · summarized' : '') +
                 (s.holes ? ' · ' + s.holes + ' part' + (s.holes === 1 ? '' : 's') + ' missing' : '') + yes,
           cls: s.holes ? 'warn' : '' };
}

/** How long things are kept, as the service is set. */
export function keepsText(o: any): string {
  const k = o && o.keeps, d = o && o.disk;
  if (!k) return '';
  const day = (n: number) => n + ' day' + (n === 1 ? '' : 's');
  return (k.drop_audio ? 'The sound is dropped once it has been written down'
    : 'The sound is kept ' + day(k.keep_audio_d) + ' after it has been written down') +
    ', a meeting ' + day(k.keep_d) + '. On Douglas\'s own disk, and nowhere else' +
    (d && d.quota ? ' · ' + Math.round(d.used / 1048576) + ' of ' + Math.round(d.quota / 1048576) + ' MB used' : '') + '.';
}

export type Overview = {
  error?: string; absent?: boolean; text?: string; current?: any; waiting?: number; kept?: number; full?: boolean;
  house?: boolean; model?: boolean; compute?: boolean; keeps?: string;
  rows: { id: string; name: string; line: string; cls: Cls; private: boolean; length: string }[];
  gone?: string[];
};

/** The list of meetings, ready to draw. */
export function overviewView(o: any): Overview {
  if (!o) return { error: 'node1 did not answer', rows: [] };
  if (o.absent) return { absent: true, text: o.text || 'douglas-secretary is not installed on Douglas.', rows: [] };
  if (!o.ok) return { error: o.text || 'douglas-secretary did not answer', rows: [] };
  return {
    text: o.text || '', current: o.current || null, waiting: o.waiting || 0, kept: o.kept || 0,
    full: !!(o.disk && o.disk.full), house: !!o.house, model: !!o.model, compute: !!o.compute,
    keeps: keepsText(o),
    rows: (o.sessions || []).map((s: any) => {
      const line = sessionLine(s);
      return { id: s.id, name: sessionName(s), line: line.text, cls: line.cls, private: !!s.private,
               length: s.recorded_s ? span(s.recorded_s) : '' };
    }),
    gone: (o.gone || []).map((g: any) => g.day + ': a meeting was ' + g.what),
  };
}

/** What the menu and the page's pill say of meetings, from his frame's
    `secretary` (null where douglas-secretary is not installed). */
export function meetingsPill(sec: any): { text: string; tone: '' | 'ok' | 'busy' | 'bad' | 'acc' } {
  if (!sec) return { text: '—', tone: '' };
  if (!sec.ok) return { text: 'NO ANSWER', tone: '' };
  if (sec.current) return { text: sec.current.state === 'paused' ? 'PAUSED' : 'REC', tone: 'acc' };
  if (sec.waiting) return { text: sec.waiting + ' WAITING', tone: 'busy' };
  if (sec.working) return { text: 'WRITING', tone: 'busy' };
  return sec.kept ? { text: sec.kept + ' KEPT', tone: '' } : { text: 'NONE', tone: '' };
}

/** What is known of one meeting besides what was said in it. */
export function sessionFacts(a: any): string[] {
  const s = a.session || {}, out: string[] = [], c = a.consent || {};
  const marks = (a.timeline || []).filter((e: any) => e.kind === 'bookmark').length;
  out.push('begun ' + whenOf(s.started) + (s.recorded_s ? ' · ' + span(s.recorded_s) + ' of sound' : ''));
  if (c.confirmed) {
    out.push('those present agreed to it: confirmed on the ' + (c.by || 'screen that began it') +
             (c.at ? ' at ' + fmtClock(c.at) : ''));
  }
  if (a.gaps) out.push(a.gaps + ' gap' + (a.gaps === 1 ? '' : 's') + ' in the sound, ' + span(a.gaps_s || 0) + ' in all');
  if (marks) out.push(marks + ' place' + (marks === 1 ? '' : 's') + ' marked');
  if (s.private) out.push('private: written down on Douglas only, and nothing is proposed from it');
  if (!s.audio) out.push('its sound has been dropped: the words are what is kept');
  return out;
}

export type Candidate = { n: number; text: string; stamp: string; due: string; kind: string; state: string;
                          said: string; acts: ('approve' | 'reword' | 'dismiss')[] };

/** One thing proposed for his memory, and what may be done about it. */
export function candidateView(c: any): Candidate {
  const state = c.written ? 'written' : c.state;
  return {
    n: c.n, text: c.text, stamp: c.stamp || '', due: c.due || '',
    kind: c.kind === 'reminder' ? 'TO DO' : 'TO REMEMBER',
    state,
    said: state === 'written' ? 'in his memory' : state === 'dismissed' ? 'dismissed'
      : state === 'approved' ? 'approved, and not in his memory yet' : '',
    acts: state === 'proposed' ? ['approve', 'reword', 'dismiss'] : state === 'approved' ? ['approve', 'dismiss'] : [],
  };
}

/* ── sound: from what the microphone gives to what is sent ──────────────── */

/** 16-bit sound at the phone's rate as 16-bit at 16 kHz. Each sample out is
    the mean of what it spans; it carries over from one buffer to the next,
    so that an hour is as long at the end as at the start. */
export function createResampler(from: number, to: number) {
  const step = from / to;
  let pos = 0, sum = 0, n = 0;
  return (chunk: Int16Array): Int16Array => {
    if (step === 1) return chunk.slice();
    const out = new Int16Array(Math.ceil((chunk.length + pos) / step) + 1);
    let k = 0;
    for (let i = 0; i < chunk.length; i++) {
      sum += chunk[i];
      n++;
      pos++;
      if (pos >= step) {
        out[k++] = Math.max(-32768, Math.min(32767, Math.round(sum / n)));
        pos -= step;
        sum = 0;
        n = 0;
      }
    }
    return out.subarray(0, k);
  };
}

/** Sound cut into pieces of `size` samples; `rest()` gives what is left. */
export function createCutter(size: number) {
  let buf = new Int16Array(size), at = 0;
  return {
    push(pcm: Int16Array): Int16Array[] {
      const out: Int16Array[] = [];
      let i = 0;
      while (i < pcm.length) {
        const take = Math.min(size - at, pcm.length - i);
        buf.set(pcm.subarray(i, i + take), at);
        at += take;
        i += take;
        if (at === size) {
          out.push(buf);
          buf = new Int16Array(size);
          at = 0;
        }
      }
      return out;
    },
    rest(): Int16Array {
      const r = buf.slice(0, at);
      at = 0;
      return r;
    },
    held: () => at,
  };
}

/* ── what the phone holds until Douglas has it ──────────────────────────── */

export type Piece = { k: number; t0: number; last: boolean; pcm: Int16Array };
export type Todo = { op: string; at?: number; note?: string };
export type Meta = { id: string; started?: number; t0ms: number; made: number; shift: number; todo: Todo[];
                     private?: boolean; stopped?: boolean; cancelled?: boolean };

export type Store = {
  kept: boolean;
  meta(): Promise<Meta | null>;
  setMeta(m: Meta): Promise<void>;
  add(p: Piece): Promise<void>;
  first(): Promise<Piece | null>;
  drop(k: number): Promise<void>;
  count(): Promise<number>;
  dropAll(): Promise<void>;
  clear(): Promise<void>;
};

/** A store that lasts no longer than the app: for tests, and for a phone
    that will not let the app keep files. */
export function memoryStore(): Store {
  let meta: Meta | null = null, pieces: Piece[] = [];
  const copy = (m: Meta | null) => (m ? JSON.parse(JSON.stringify(m)) : null);
  return {
    kept: false,
    meta: async () => copy(meta),
    setMeta: async (m) => { meta = copy(m); },
    add: async (p) => { pieces.push(p); pieces.sort((a, b) => a.k - b.k); },
    first: async () => pieces[0] || null,
    drop: async (k) => { pieces = pieces.filter((p) => p.k !== k); },
    count: async () => pieces.length,
    dropAll: async () => { pieces = []; },
    clear: async () => { meta = null; pieces = []; },
  };
}

export type SenderState = { blocked: string; failing: boolean; left: number; done: boolean; id: string;
                            cancelled: boolean; text: string };

/**
 * What the phone holds, sent to Douglas in order: first what was done (a
 * pause, a place marked, the stop), then the sound, a piece at a time, and
 * when a stopped recording has nothing left here, the word that this is all.
 * A piece is dropped from the phone only when the service has said it has
 * it. A hole does not stop what follows: the pieces after it are numbered
 * down, and their times say where they belong.
 */
export function createSender(opts: {
  meta: () => Meta | null; save: () => Promise<unknown>; clear: () => Promise<unknown>; store: Store;
  post: (body: Record<string, unknown>) => Promise<any>; encode: (pcm: Int16Array) => string;
  later: (fn: () => void, ms: number) => any; cancel?: (t: any) => void; changed?: (s: SenderState) => void;
}) {
  let busy = false, timer: any = null, tries = 0, again = false;
  const st: SenderState = { blocked: '', failing: false, left: 0, done: false, id: '', cancelled: false, text: '' };

  function retry() {
    tries++;
    st.failing = true;
    if (!timer) timer = opts.later(() => { timer = null; pump(); }, Math.min(30000, 1000 * Math.pow(2, Math.min(tries, 5))));
  }
  function good() { tries = 0; st.failing = false; return true; }
  function block(why: string, text?: string) { st.blocked = why; st.text = text || ''; return false; }
  function over(meta: Meta, cancelled: boolean) {
    st.done = true;
    st.id = meta.id;
    st.cancelled = cancelled;
    st.left = 0;
    return opts.clear();
  }

  // One thing sent. True when there is more to do at once, false when there
  // is nothing more for now; throws when it is to be tried later.
  async function step(): Promise<boolean> {
    const meta = opts.meta();
    if (!meta) return false;
    const t = (meta.todo || [])[0];
    if (t) {
      const ask: Record<string, unknown> = { op: t.op, id: meta.id };
      if (t.at != null) ask.at = t.at;
      if (t.note) ask.note = t.note;
      if (t.op === 'stop') ask.pieces = Math.max(0, (meta.made || 0) - (meta.shift || 0));
      const a = await opts.post(ask);
      // Done, or never to be done (stopped already, not there): either way it
      // is not asked again. No answer is.
      if (!a || (!a.ok && !a.why)) throw new Error('later');
      if (t.op === 'cancel') { await over(meta, true); return false; }
      if (a.why === 'unknown') {
        await over(meta, true);
        return block('gone', 'That recording is no longer on Douglas.');
      }
      meta.todo = (meta.todo || []).filter((x) => x !== t);
      await opts.save();
      return good();
    }
    const p = await opts.store.first();
    if (!p) {
      if (!meta.stopped) return false;
      const a = await opts.post({ op: 'finish', id: meta.id });
      if (!a || (!a.ok && !a.why)) throw new Error('later');
      good();
      await over(meta, false);
      return false;
    }
    const shift = meta.shift || 0;
    const a = await opts.post({ op: 'piece', id: meta.id, n: p.k - shift, t0: p.t0, last: !!p.last,
                                audio: opts.encode(p.pcm) });
    if (a && a.ok) { await opts.store.drop(p.k); return good(); }
    const why = a && a.why;
    if (why === 'out of order' && typeof a.next === 'number' && p.k - a.next > shift) {
      meta.shift = p.k - a.next;
      await opts.save();
      return true;
    }
    if (why && UNUSABLE[why]) { await opts.store.drop(p.k); return true; }
    if (why === 'over') return block('over', a.text);
    if (why === 'unknown' || why === 'door') return block('gone', 'That recording is no longer on Douglas.');
    if (why === 'no room') return block('no room', a.text);
    throw new Error('later');
  }

  async function pump(): Promise<void> {
    if (busy) { again = true; return; }
    if (timer || st.blocked) return;
    busy = true;
    try {
      while (await step()) { /* more at once */ }
    } catch {
      retry();
    }
    busy = false;
    st.left = await opts.store.count();
    if (opts.changed) opts.changed(st);
    if (again) { again = false; return pump(); }
  }

  return {
    pump,
    state: () => st,
    /** What stopped it has been dealt with: try again. */
    unblock() { st.blocked = ''; st.text = ''; return pump(); },
    /** Now, not when the wait is over: the phone is back on the network. */
    now() {
      if (timer && opts.cancel) { opts.cancel(timer); timer = null; }
      return pump();
    },
  };
}

export type Plan = { kind: string; acts: ('resume' | 'finish' | 'discard' | 'forget' | 'retry')[]; text: string };

/** After the app was closed, or Douglas refusing more: what the phone still
    holds of a recording, and what may be done about it. Never the
    microphone taken back by itself. */
export function resumePlan(meta: Meta | null, left: number, answer: any, blocked: string): Plan | null {
  if (!meta) return null;
  const n = left + ' piece' + (left === 1 ? '' : 's'), are = left === 1 ? ' is ' : ' are ';
  if (blocked === 'no room') {
    return { kind: 'full', acts: ['retry', 'discard'],
             text: 'Douglas has no room for more sound' + (left ? ', and ' + n + ' of this recording' + are + 'kept here' : '') +
                   '. Delete a meeting, then try again.' };
  }
  if (blocked === 'over') {
    return { kind: 'late', acts: ['forget'],
             text: 'Douglas closed that recording before the last ' + n + ' arrived. What did not arrive is still on this ' +
                   'phone, and cannot be added to it.' };
  }
  if (blocked === 'gone') {
    return { kind: 'gone', acts: ['forget'],
             text: 'A recording begun on this phone is no longer on Douglas' +
                   (left ? ': ' + n + ' of its sound' + are + 'here, with nowhere to go.' : '.') };
  }
  if (meta.stopped || meta.cancelled) {
    return { kind: 'sending', acts: [],
             text: meta.cancelled ? 'The recording is being thrown away.'
               : left ? 'The last ' + n + ' of a recording' + are + 'being sent to Douglas.' : 'A recording is being closed on Douglas.' };
  }
  if (!answer) {
    return { kind: 'unasked', acts: left ? ['discard'] : [],
             text: 'A recording was begun on this phone' + (left ? ', and ' + n + ' of it' + are + 'still here' : '') +
                   '. Douglas cannot be asked about it right now.' };
  }
  const s = answer.ok && answer.session;
  if (!s) return resumePlan(meta, left, null, 'gone');
  if (s.state === 'recording' || s.state === 'paused') {
    return { kind: 'live', acts: ['resume', 'finish', 'discard'],
             text: 'A recording begun on this phone is still open on Douglas, and the app is not listening. ' +
                   (left ? n + ' of it' + are + 'here, not yet sent. ' : '') +
                   'Record on, send what there is and finish, or throw it away.' };
  }
  if (s.stage) return left ? resumePlan(meta, left, null, 'over') : { kind: 'done', acts: [], text: '' };
  return { kind: 'unsent', acts: ['finish', 'discard'],
           text: 'A recording begun on this phone was stopped' +
                 (left ? ', and ' + n + ' of it' + are + 'here, not yet sent.' : '.') +
                 ' Send what there is and finish, or throw it away.' };
}
