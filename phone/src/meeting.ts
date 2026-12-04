/* meeting.ts — the phone's recorder for a meeting.

   A port of createRecorder in pi/deck-ui/js/secretary.js, with what the app
   can do that a page cannot: it goes on listening with the screen locked
   or another app in front (the audio background mode), and it keeps every
   piece of sound in the app's own files, which outlast the app being
   closed. It owns the microphone while a recording is under way and nothing
   else does: HOLD TO TALK is refused until it is over.

   The rules are the page's: nothing is recorded without the hold that says
   those present have agreed; a piece is dropped from the phone only once
   Douglas has said he has it; and after the app was closed it says what it
   still holds and waits to be told, never taking the microphone back by
   itself. */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AppState } from 'react-native';
import { requestRecordingPermissionsAsync, setAudioModeAsync, useAudioStream } from 'expo-audio';
import { Directory, File, Paths } from 'expo-file-system';

import type { Deck } from './deck';
import { toBase64 } from './lib/pcm';
import {
  createCutter, createResampler, createSender, memoryStore, Meta, Piece, PIECE_S, Plan, RATE, resumePlan,
  sessionId, Store, Todo,
} from './lib/secretary';

const ROUTE = '/api/douglas/secretary';

/** Whether a meeting has this phone's microphone. The voice code reads it
    so that playing a sound never takes the audio session out of recording
    from under a meeting. */
export const holding = { meeting: false };

function encode(pcm: Int16Array): string {
  return toBase64(new Uint8Array(pcm.buffer, pcm.byteOffset, pcm.byteLength));
}

/* ── the phone's own store: files that outlast the app being closed ──────── */

export function fileStore(): Store {
  let dir: Directory;
  try {
    dir = new Directory(Paths.document, 'meeting');
    if (!dir.exists) dir.create({ intermediates: true });
  } catch {
    return memoryStore();
  }
  const meta = new File(dir, 'meta.json');
  const keys = (): number[] => {
    try {
      return dir.list().map((f) => /^(\d+)\.json$/.exec(f.name)).filter(Boolean).map((m) => Number(m![1]))
        .sort((a, b) => a - b);
    } catch {
      return [];
    }
  };
  const gone = (f: File) => { try { if (f.exists) f.delete(); } catch { /* gone already */ } };
  const drop = (k: number) => { gone(new File(dir, k + '.json')); gone(new File(dir, k + '.pcm')); };
  const put = (f: File, body: string | Uint8Array) => {
    if (f.exists) f.delete();
    f.create();
    f.write(body);
  };
  return {
    kept: true,
    meta: async () => {
      try { return meta.exists ? (JSON.parse(meta.textSync()) as Meta) : null; } catch { return null; }
    },
    setMeta: async (m) => { put(meta, JSON.stringify(m)); },
    add: async (p) => {
      // The sound first: a piece whose words are there is one that can be sent.
      put(new File(dir, p.k + '.pcm'), new Uint8Array(p.pcm.buffer, p.pcm.byteOffset, p.pcm.byteLength));
      put(new File(dir, p.k + '.json'), JSON.stringify({ k: p.k, t0: p.t0, last: p.last }));
    },
    first: async () => {
      for (const k of keys()) {
        try {
          const head = JSON.parse(new File(dir, k + '.json').textSync());
          const bytes = new File(dir, k + '.pcm').bytesSync();
          const pcm = new Int16Array(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + (bytes.byteLength & ~1)));
          return { k: head.k, t0: head.t0, last: !!head.last, pcm } as Piece;
        } catch {
          drop(k);                          // half written when the app was closed: it cannot be sent
        }
      }
      return null;
    },
    drop: async (k) => { drop(k); },
    count: async () => keys().length,
    dropAll: async () => { keys().forEach(drop); },
    clear: async () => { keys().forEach(drop); gone(meta); },
  };
}

/* ── the recorder ─────────────────────────────────────────────────────────── */

export type RecState = 'idle' | 'starting' | 'recording' | 'paused' | 'stopping' | 'left';
export type RecView = { state: RecState; note: string; plan: Plan | null; left: number; failing: boolean;
                        blocked: string; kept: boolean; id: string; elapsed: number; private: boolean };

export type Meeting = {
  view: RecView;
  begin: (title: string, priv: boolean) => Promise<void>;
  pause: (why?: string) => Promise<void>;
  resume: () => Promise<void>;
  mark: (note: string) => Promise<void>;
  stop: () => Promise<void>;
  discard: () => Promise<void>;
  forget: () => Promise<void>;
  retry: () => Promise<void>;
  /** Every frame of his: a recording stopped from another screen is
      stopped here too, and the microphone let go. */
  heard: (cur: any) => void;
  /** Set by the meetings page: a recording was closed and all of it is on Douglas. */
  onDone: React.MutableRefObject<((id: string) => void) | null>;
};

export function useMeeting(deck: Deck): Meeting {
  const [, setTick] = useState(0);
  const draw = useCallback(() => setTick((n) => n + 1), []);
  const store = useMemo(() => fileStore(), []);
  const r = useRef({
    meta: null as Meta | null, writes: Promise.resolve() as Promise<unknown>, since: 0, away: 0, quiet: 0,
    live: false, lastMs: 0, resample: null as ((c: Int16Array) => Int16Array) | null,
    cut: createCutter(RATE * PIECE_S),
    st: { state: 'idle' as RecState, note: '', plan: null as Plan | null, left: 0, failing: false, blocked: '' },
  }).current;
  const onDone = useRef<((id: string) => void) | null>(null);

  // Everything written to the phone goes in one line, in the order it was
  // asked: a piece is never numbered before the one before it is kept.
  const queue = useCallback((fn: () => unknown) => {
    r.writes = r.writes.then(fn, fn);
    return r.writes;
  }, [r]);
  const save = useCallback(() => {
    const m = r.meta;
    return queue(() => (m && r.meta === m ? store.setMeta(m) : null));
  }, [queue, r, store]);
  const at = () => (r.meta ? Math.max(0, (Date.now() - r.meta.t0ms) / 1000) : 0);

  const keep = useCallback((pcm: Int16Array, endMs: number, last: boolean) => {
    const m = r.meta;
    if (!m || !pcm.length) return r.writes;
    const p: Piece = { k: m.made++, t0: Math.max(0, (endMs - m.t0ms) / 1000 - pcm.length / RATE), last, pcm };
    return queue(() => store.add(p).then(() => (r.meta === m ? store.setMeta(m) : null)).then(() => {
      r.st.left++;
      sender.pump();
    }, () => {
      r.st.note = 'This phone would not keep a piece of the recording: it has no room left.';
      draw();
    }));
  }, [queue, r, store, draw]); // eslint-disable-line react-hooks/exhaustive-deps

  const { stream } = useAudioStream({
    sampleRate: RATE, channels: 1, encoding: 'int16',
    onBuffer: (b) => {
      if (!r.live || r.st.state !== 'recording') return;
      const now = Date.now();
      let pcm = new Int16Array(b.data, 0, b.data.byteLength >> 1);
      if (b.channels > 1) {
        const mono = new Int16Array(Math.floor(pcm.length / b.channels));
        for (let i = 0; i < mono.length; i++) {
          let sum = 0;
          for (let c = 0; c < b.channels; c++) sum += pcm[i * b.channels + c];
          mono[i] = Math.round(sum / b.channels);
        }
        pcm = mono;
      }
      if (!r.resample) r.resample = createResampler(b.sampleRate || RATE, RATE);
      // The sound broke off (a call, the phone's own doing): what was held
      // belongs before the break, and what comes now after it.
      if (r.lastMs && now - r.lastMs > 1500) keep(r.cut.rest(), r.lastMs, false);
      r.lastMs = now;
      r.quiet = 0;
      r.cut.push(r.resample(pcm)).forEach((piece) => keep(piece, now, false));
    },
  });

  const micOff = useCallback(() => {
    const was = r.live;
    r.live = false;
    holding.meeting = false;
    if (was) { try { stream.stop(); } catch { /* stopped already */ } }
    setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true, shouldRouteThroughEarpiece: false,
                        allowsBackgroundRecording: false }).catch(() => {});
    return was;
  }, [r, stream]);

  const micOn = useCallback(async (): Promise<boolean> => {
    try {
      const may = await requestRecordingPermissionsAsync();
      if (!may.granted) throw new Error('denied');
      // It goes on with the screen locked, and plays nothing of his here.
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true, allowsBackgroundRecording: true,
                                shouldPlayInBackground: true });
      r.resample = null;
      r.lastMs = 0;
      r.quiet = 0;
      r.cut = createCutter(RATE * PIECE_S);
      holding.meeting = true;
      r.live = true;
      await stream.start();
      return true;
    } catch (e) {
      r.live = false;
      holding.meeting = false;
      r.st.note = e instanceof Error && e.message === 'denied'
        ? 'This app is not allowed the microphone. Allow it in Settings, under Doug, then try again.'
        : 'The microphone would not start on this phone.';
      return false;
    }
  }, [r, stream]);

  const sender = useMemo(() => createSender({
    store, encode,
    post: (body) => deck.post(ROUTE, body, 45000),     // a piece is twenty seconds of sound: given longer than a question
    meta: () => r.meta,
    save,
    clear: () => { r.meta = null; return queue(() => store.clear()); },
    later: (fn, ms) => setTimeout(fn, ms),
    cancel: (t) => clearTimeout(t),
    changed: (s) => {
      r.st.left = s.left;
      r.st.failing = s.failing;
      r.st.blocked = s.blocked;
      if (s.done) {
        s.done = false;
        micOff();
        r.st.state = 'idle';
        r.st.plan = null;
        if (s.blocked) {
          r.st.note = s.text;
          s.blocked = r.st.blocked = '';
        } else if (!s.cancelled && onDone.current) {
          onDone.current(s.id);
        }
      } else if (s.blocked) {
        // Douglas takes no more of it: there is no use in listening on.
        micOff();
        r.st.state = 'left';
        plan();
      }
      draw();
    },
  }), [deck, store, save, queue, micOff, draw]); // eslint-disable-line react-hooks/exhaustive-deps

  function plan(): Promise<void> {
    const m = r.meta;
    if (!m) { r.st.plan = null; return Promise.resolve(); }
    return Promise.all([store.count(), deck.get(ROUTE + '?op=session&id=' + encodeURIComponent(m.id))]).then(([n, a]) => {
      if (r.meta !== m || r.st.state !== 'left') return;
      r.st.left = n;
      const answer = a && (a.ok || a.why === 'unknown') ? a : null;
      r.st.plan = resumePlan(m, n, answer, sender.state().blocked);
      if (r.st.plan && r.st.plan.kind === 'done') {
        r.meta = null;
        r.st.plan = null;
        r.st.state = 'idle';
        return queue(() => store.clear()).then(() => undefined);
      }
    }).then(draw);
  }

  const todo = useCallback((t: Todo) => {
    if (!r.meta) return Promise.resolve();
    r.meta.todo = (r.meta.todo || []).concat([t]);
    return save().then(() => { sender.pump(); });
  }, [r, save, sender]);

  const flush = useCallback((endMs: number, last: boolean) => keep(r.cut.rest(), endMs, last), [keep, r]);

  const api = {
    async begin(title: string, priv: boolean) {
      if (r.st.state !== 'idle') return;
      const id = sessionId();
      r.st.state = 'starting';
      r.st.note = '';
      draw();
      const a = await deck.post(ROUTE, { op: 'start', id, scope: 'phone', consent: true, by: 'phone',
                                         title: title || '', private: !!priv });
      if (!a || !a.ok || !a.session) {
        r.st.state = 'idle';
        r.st.note = (a && (a.text || a.message)) || 'Douglas did not answer: nothing is being recorded.';
        draw();
        return;
      }
      r.meta = { id, started: a.session.started, t0ms: Date.now() - (a.session.elapsed_s || 0) * 1000,
                 made: 0, shift: 0, todo: [], private: !!priv };
      await save();
      if (!(await micOn())) {
        // Nothing was heard: the recording is taken back, so that no screen
        // goes on saying one is under way.
        r.meta.cancelled = true;
        r.meta.todo = [{ op: 'cancel' }];
        r.st.state = 'left';
        r.st.plan = resumePlan(r.meta, 0, null, '');
        await save();
        sender.pump();
        draw();
        return;
      }
      r.since = Date.now();
      r.st.state = 'recording';
      draw();
    },

    async pause(why?: string) {
      if (r.st.state !== 'recording') return;
      const now = Date.now();
      micOff();
      r.st.state = 'paused';
      r.st.note = why || '';
      draw();
      flush(now, false);
      await todo({ op: 'pause', at: at() });
    },

    /** A touch: the microphone is taken again, by the owner's hand. */
    async resume() {
      if (!r.meta || r.live) return;
      if (r.st.state !== 'paused' && !(r.st.state === 'left' && r.st.plan && r.st.plan.kind === 'live')) return;
      r.st.note = '';
      if (!(await micOn())) { draw(); return; }
      r.since = Date.now();
      r.st.state = 'recording';
      r.st.plan = null;
      draw();
      await todo({ op: 'resume', at: at() });
    },

    async mark(note: string) {
      if (r.st.state !== 'recording' && r.st.state !== 'paused') return;
      await todo({ op: 'bookmark', at: at(), note: note || '' });
    },

    /** Over: the microphone is let go at once, and what is left is sent. */
    async stop() {
      if (!r.meta || r.meta.stopped || r.meta.cancelled) return;
      const now = Date.now();
      micOff();
      r.st.state = 'stopping';
      r.st.plan = null;
      draw();
      flush(now, true);
      r.meta.stopped = true;
      await todo({ op: 'stop' });
    },

    /** Thrown away: here at once, and on Douglas as soon as he can be told. */
    async discard() {
      if (!r.meta) return;
      micOff();
      r.meta.cancelled = true;
      r.meta.stopped = false;
      r.meta.todo = [{ op: 'cancel' }];
      r.st.state = 'left';
      r.st.plan = resumePlan(r.meta, 0, null, '');
      draw();
      queue(() => store.dropAll());
      await save();
      await sender.unblock();
    },

    /** What is here has nowhere to go: forgotten, on this phone only. */
    async forget() {
      micOff();
      r.meta = null;
      r.st.state = 'idle';
      r.st.plan = null;
      r.st.note = '';
      sender.state().blocked = r.st.blocked = '';
      await queue(() => store.clear());
      draw();
    },

    async retry() {
      r.st.state = r.meta && r.meta.stopped ? 'stopping' : 'left';
      await sender.unblock();
      if (r.st.state === 'left') await plan();
    },

    heard(cur: any) {
      if (!r.meta || r.meta.stopped || (r.st.state !== 'recording' && r.st.state !== 'paused') ||
          Date.now() - r.since < 6000) {
        r.away = 0;
        return;
      }
      const mine = cur && cur.id === r.meta.id && (cur.state === 'recording' || cur.state === 'paused');
      r.away = mine || cur === undefined ? 0 : r.away + 1;
      if (r.away >= 2) {
        r.away = 0;
        r.st.note = 'The recording was stopped from another screen.';
        api.stop();
      }
    },
  };
  const live = useRef(api);
  live.current = api;

  // What the phone still holds, read once when the app opens. Sound already
  // recorded goes on being sent; the microphone stays shut.
  useEffect(() => {
    store.meta().then((m) => {
      r.meta = m;
      if (!m) return;
      r.st.state = 'left';
      if (m.stopped || m.cancelled) sender.pump();
      return plan();
    });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Back in front: what is still here is sent now.
  useEffect(() => {
    const sub = AppState.addEventListener('change', (s) => {
      if (s !== 'active') return;
      if (r.meta) sender.now();
      if (r.st.state === 'left') plan();
    });
    return () => sub.remove();
  }, [sender]); // eslint-disable-line react-hooks/exhaustive-deps

  // The count goes on, and a microphone that went quiet (a phone call, the
  // phone taking it away) is a pause, said so.
  useEffect(() => {
    const id = setInterval(() => {
      if (r.st.state === 'recording') {
        r.quiet++;
        if (r.quiet >= 4 && !stream.isStreaming) live.current.pause('The microphone was taken away: a call, or another app.');
        draw();
      }
    }, 1000);
    return () => clearInterval(id);
  }, [r, stream, draw]);

  return {
    view: { state: r.st.state, note: r.st.note, plan: r.st.plan, left: r.st.left, failing: r.st.failing,
            blocked: r.st.blocked, kept: store.kept, id: r.meta ? r.meta.id : '', elapsed: at(),
            private: !!(r.meta && r.meta.private) },
    ...api,
    onDone,
  };
}
