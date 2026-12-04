/* avatar.ts — the pure half of Douglas's face: a port of the first half of
   pi/deck-ui/js/avatar.js, which is the specification.

   The rule everything here follows: the voice owns the clock. The picture
   shown is the one whose time the audio has reached; a face that is late,
   missing or cut off costs the voice nothing. */

export const PREROLL_FRAMES = 3;     // frames in hand before the voice is started
export const PREROLL_MAX_MS = 700;   // and the longest the voice is kept waiting for them
const HOUSE_CLOCK = 0xFFFFFFFF;      // a record that carries a time, not a picture

export type FaceState = 'off' | 'idle' | 'listening' | 'thinking' | 'speaking' | 'approval' | 'error' | 'sleeping' | 'completed' | 'offline';
export type FaceStatus = { configured?: boolean; up?: boolean; animated?: boolean; loops?: string[]; look?: string } | null | undefined;

type On = {
  meta?: (m: any) => void;
  frame?: (index: number, pts: number, data: Uint8Array) => void;
  clock?: (ms: number) => void;
  end?: (count: number) => void;
  error?: (why: string) => void;
};

/** The frame stream, as deck-api passes it on: a line of JSON, then records
    of three big-endian uint32 (index, pts in ms, length) and that many bytes
    of JPEG; a record of length 0 ends it. Bytes arrive in pieces of any
    size, so this keeps what is left over between pushes. */
export function frameParser(on: On) {
  let buf = new Uint8Array(0), meta: any = null, done = false;
  const take = (n: number) => {
    const out = buf.subarray(0, n);
    buf = buf.subarray(n);
    return out;
  };
  return {
    push(chunk: Uint8Array | null | undefined) {
      if (done || !chunk || !chunk.length) return;
      const joined = new Uint8Array(buf.length + chunk.length);
      joined.set(buf, 0);
      joined.set(chunk, buf.length);
      buf = joined;
      if (!meta) {
        const nl = buf.indexOf(10);
        if (nl < 0) {
          if (buf.length > 4096) { done = true; on.error?.('no header'); }
          return;
        }
        try {
          meta = JSON.parse(new TextDecoder().decode(take(nl)));
        } catch {
          done = true;
          on.error?.('bad header');
          return;
        }
        take(1);
        if (!meta || meta.v !== 1) { done = true; on.error?.('unknown version'); return; }
        on.meta?.(meta);
      }
      while (!done && buf.length >= 12) {
        const v = new DataView(buf.buffer, buf.byteOffset, 12);
        const index = v.getUint32(0), pts = v.getUint32(4), len = v.getUint32(8);
        if (index === HOUSE_CLOCK && len === 0) {     // the house began hearing it `pts` ms ago
          take(12);
          on.clock?.(pts);
          continue;
        }
        if (len === 0) {
          take(12);
          done = true;
          on.end?.(index);
          return;
        }
        if (len > 4000000) { done = true; on.error?.('frame too large'); return; }
        if (buf.length < 12 + len) return;            // the rest of this picture has not come
        take(12);
        on.frame?.(index, pts, take(len).slice());
      }
    },
    get ended() { return done; },
  };
}

/** Which picture goes with this moment of the sound. -1 before any has
    come. Never one from the future; and when the drawing has fallen behind
    the voice, the newest there is, which is a face a little late and not a
    frozen one. */
export function pickFrame(count: number, fps: number, ms: number): number {
  if (!count || !(ms >= 0)) return count ? 0 : -1;
  return Math.min(count - 1, Math.floor(ms * fps / 1000));
}

/** What the face should be doing. Who says so, most trusted first: this
    screen has lost the link; this screen is recording; this screen is
    playing his voice; this screen is waiting for his reply; the server says
    thinking or listening; nothing. Speech the house is hearing is not this
    phone's to mouth. A turn the server calls quiet came in on a line no
    face is part of (a chat page, a code editor): he is busy and the face is
    not in it, so it stays as it was. */
export function presentation(s: {
  on?: boolean; completed?: boolean; meeting?: boolean; pending?: boolean; error?: boolean; dropped?: boolean; recording?: boolean; playing?: boolean; awaiting?: boolean;
  server?: string; mirror?: boolean; quiet?: boolean;
} | null): FaceState {
  if (!s || !s.on) return 'off';
  if (s.dropped || s.server === 'absent') return 'offline';
  if (s.recording) return 'listening';
  if (s.playing) return 'speaking';
  if (s.error && (!s.server || s.server === 'idle')) return 'error';
  if (s.awaiting) return 'thinking';
  if (s.quiet && (s.server === 'thinking' || s.server === 'listening')) return 'idle';
  if (s.server === 'thinking' || s.server === 'listening' || s.server === 'error' || s.server === 'sleeping') return s.server;
  if (s.server === 'speaking') return s.mirror ? 'speaking' : 'idle';
  if (s.completed) return 'completed';
  return s.pending ? 'approval' : 'idle';
}

/** Whether the voice may start: enough pictures are in hand, or it has
    waited as long as it is ever made to, or there will be none. */
export function prerollDone(frames: number, waitedMs: number, failed: boolean): boolean {
  return !!failed || frames >= PREROLL_FRAMES || waitedMs >= PREROLL_MAX_MS;
}

/** The loop under the face: while he speaks it is the idle one, which is
    what shows through if the frames are late and what he returns to. ''
    when there is none to play. */
export function loopFor(state: FaceState, loops: string[] | undefined, still: boolean): string {
  if (still || state === 'off') return '';
  const name = state === 'speaking' ? 'idle' : state;
  return (loops || []).indexOf(name) < 0 ? '' : name;
}

/** The still and the loops are kept by a phone once it has them: the
    picture cache holds a picture by its address for days, and a loop is
    fetched once per run of the app. Asked for by which portrait they are
    of, a changed portrait is a different address and is fetched at once.
    An older service says nothing of it: the address is as it was. */
export function byLook(path: string, look: string | null | undefined): string {
  if (!look || !/^[0-9a-f]{1,32}$/.test(look)) return path;
  return path + (path.indexOf('?') < 0 ? '?' : '&') + 'v=' + look;
}

/** The words on the switch. '' when no workstation is set up to draw him:
    there is nothing to offer. */
export function faceLabel(on: boolean, st: FaceStatus): string {
  if (!st || !st.configured) return '';
  return on ? (st.up ? 'HIDE HIS FACE' : 'HIS FACE IS OFF (WORKSTATION)') : 'SHOW HIS FACE';
}
