/* face.ts — Douglas's face while he speaks: the frames, fetched and timed.

   A port of the speaking half of pi/deck-ui/js/avatar.js. It never makes a
   sound and never asks Douglas for anything: it is handed the WAV this
   phone is about to play, sends it to the workstation through deck-api, and
   shows the pictures that come back against the player's own clock. A face
   that is late, missing or cut off costs the voice nothing.

   It holds no React state. Twenty-five pictures a second would redraw
   whatever held them, so the one component that draws them watches this. */

import type { Deck } from './deck';
import { frameParser, pickFrame } from './lib/avatar';
import { toBase64 } from './lib/pcm';

type Speech = {
  turn: string; clock: () => number; ctl: AbortController; fps: number; count: number;
  total: number | null; shown: number; frames: (Uint8Array | null)[]; ended: boolean; failed: boolean; t0: number;
};

export class Face {
  /** Asked for, the workstation is up, and motion is wanted. */
  usable = false;
  private epoch = 0;                 // every stop and every new speech advances it
  private cur: Speech | null = null;
  private raf = 0;
  private watchers = new Set<(uri: string | null) => void>();

  constructor(private readonly deck: Deck) {}

  /** The picture to show over the loop, or null for none. */
  watch(fn: (uri: string | null) => void): () => void {
    this.watchers.add(fn);
    return () => { this.watchers.delete(fn); };
  }

  private show(uri: string | null) {
    this.watchers.forEach((fn) => fn(uri));
  }

  stop(quiet?: boolean) {
    this.epoch++;
    const was = this.cur;
    this.cur = null;
    if (this.raf) { cancelAnimationFrame(this.raf); this.raf = 0; }
    this.show(null);
    if (!was) return;
    try { was.ctl.abort(); } catch { /* already over */ }
    if (!quiet && !was.ended && was.turn) {
      this.deck.post('/api/avatar/cancel', { turn: was.turn }, 4000);   // best effort: it also stops when the link drops
    }
    was.frames = [];
  }

  private tick = () => {
    const s = this.cur;
    if (!s) { this.raf = 0; return; }
    this.raf = requestAnimationFrame(this.tick);
    const ms = s.clock();
    if (!(ms >= 0)) return;                              // the voice has not started
    const want = pickFrame(s.count, s.fps, ms);
    if (want < 0) return;
    let have = want;
    while (have > s.shown && !s.frames[have]) have--;    // the newest that has come, never an older one than is showing
    const data = s.frames[have];
    if (data && have !== s.shown) {
      this.show('data:image/jpeg;base64,' + toBase64(data));
      for (let j = Math.max(0, s.shown); j <= have; j++) s.frames[j] = null;   // what is behind is let go of
      s.shown = have;
    }
    if (s.ended && s.total !== null && ms > (s.total + 2) * 1000 / s.fps) this.stop(true);   // past the last picture
  };

  private async pump(s: Speech, mine: number, wav: Uint8Array | null) {
    let playbackEnd = false;
    const parser = frameParser({
      clock: (age) => {
        const start = performance.now()-age;
        s.clock = () => performance.now()-start;
      },
      meta: (m) => { if (m.fps > 0) s.fps = m.fps; playbackEnd = m.playback_end === true; },
      frame: (index, _pts, data) => {
        if (mine !== this.epoch) return;
        s.frames[index] = data;
        s.count = Math.max(s.count, index + 1);
        if (!this.raf) this.raf = requestAnimationFrame(this.tick);
      },
      end: (n) => { s.ended = true; s.total = n; if (!wav && playbackEnd && mine === this.epoch) this.stop(true); },
      error: () => { s.failed = true; },
    });
    try {
      const r = await this.deck.open(wav ? '/api/avatar/render' : '/api/avatar/house', wav ? {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ audio: toBase64(wav), turn: s.turn }),
      } : { method: 'GET' }, s.ctl.signal);
      if (!r || !r.ok || !r.body || (r.headers.get('Content-Type') || '').indexOf('douglas-frames') < 0) {
        s.failed = true;
        return;
      }
      const reader = r.body.getReader();
      for (;;) {
        const { done, value } = await reader.read();
        if (mine !== this.epoch) { try { reader.cancel(); } catch { /* gone */ } return; }
        if (done) { if (!wav && playbackEnd) { this.stop(true); return; } s.ended = true; if (s.total === null) s.total = s.count; return; }
        parser.push(value);
        if (parser.ended) return;
      }
    } catch {
      s.failed = true;
    }
  }

  /** Show him saying this WAV. clock() is the voice's own position in ms
      (NaN when it is no longer this speech's). Starts optional frame fetching; playback never waits. */
  speak(wav: Uint8Array, turn: string, clock: () => number): Promise<boolean> {
    return this.begin(wav, turn, clock);
  }

  mirror() {
    if (this.cur && !this.cur.failed) return;
    void this.begin(null, '', () => NaN);
  }

  stopMirror() {
    if (this.cur && !this.cur.turn) this.stop(true);
  }

  private begin(wav: Uint8Array | null, turn: string, clock: () => number) {
    if (!this.usable) return Promise.resolve(false);
    this.stop();
    const s: Speech = { turn, clock, ctl: new AbortController(), fps: 25, count: 0, total: null, shown: -1,
                        frames: [], ended: false, failed: false, t0: Date.now() };
    this.cur = s;
    const mine = this.epoch;
    this.pump(s, mine, wav);
    return Promise.resolve(true);
  }
}
