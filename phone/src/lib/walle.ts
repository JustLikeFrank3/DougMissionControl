/* walle.ts — WALL-E, the Shark vacuum, in the app: the pure part of his
   card. What the reading from GET /api/walle says, in words; what goes back
   to node1; and the clean that is waiting for the owner's yes.

   The reading is never live: SharkNinja is asked every five minutes while
   he is docked and every twenty seconds while he works, so every screen
   says how old it is. Room names, the error and the owner's words come from
   an account or a person: they are shown as plain text and nothing else
   (docs/agent/walle.md, docs/fleet/walle.md). */

import { fmtAgo } from './format';

export type Line = { text: string; bad: boolean };
export type Tone = '' | 'ok' | 'busy' | 'bad' | 'warn' | 'mut';

/** Is this the gateway's refusal, `{"error": "refused", "why": "…"}`? Only
    that shape: deck-api's own refusals of a token never say it. */
export function isRefusal(j: unknown): boolean {
  const o = j as any;
  return !!o && typeof o === 'object' && o.error === 'refused' && typeof o.why === 'string';
}

/** What was said back to a command, for the note under the controls:
    the gateway's own words when it refused. */
export function answerLine(a: any, done: string): Line {
  if (!a) return { text: 'node1 did not answer', bad: true };
  if (a.ok) return { text: done, bad: false };
  return { text: typeof a.why === 'string' && a.why ? 'Refused: ' + a.why
    : typeof a.error === 'string' && a.error ? 'Refused: ' + a.error : 'Refused.', bad: true };
}

const DOING: Record<string, string> = {
  docked: 'docked', cleaning: 'cleaning', paused: 'paused', returning: 'returning to the dock',
  idle: 'idle, off the dock', error: 'stopped with an error', unknown: 'not known',
};

/** What he is doing, in words. */
export function doingWord(r: any): string {
  return DOING[r && r.state] || DOING.unknown;
}

/** The battery, and whether he is charging. A missing reading is a dash. */
export function batteryLine(r: any): string {
  const b = r && typeof r.battery === 'number' && isFinite(r.battery) ? Math.round(r.battery) + ' %' : '—';
  return 'battery ' + b + (r && r.charging ? ' · charging' : r && r.charging === false ? ' · not charging' : '');
}

/** How old the reading is, in words. `extra_s` is how long ago it reached
    this phone. Never "live". */
export function ageLine(age_s: unknown, extra_s = 0): string {
  if (typeof age_s !== 'number' || !isFinite(age_s) || age_s < 0) return 'how old the reading is: not known';
  const s = Math.max(0, Math.round(age_s + Math.max(0, extra_s)));
  return 'read from SharkNinja ' + fmtAgo(1, 1 + s) + ' ago, not live';
}

/** Whether anything can be sent to him, said the way it failed: the
    sign-in ended, the bridge down, or WALL-E off the network. `why` is the
    gateway's own words, shown beside. */
export function reachLine(r: any): { text: string; why: string; bad: boolean } {
  const trouble = r && typeof r.trouble === 'string' ? r.trouble : '';
  if (r && r.reachable && !trouble && !r.needs_signin) return { text: 'reachable', why: '', bad: false };
  const bridge = r ? r.bridge : undefined;
  let text: string;
  if ((r && r.needs_signin) || bridge === 'auth_error') {
    text = 'not reachable: the sign-in to SharkNinja ended, and needs the owner to sign in again';
  } else if (bridge === 'offline' || bridge === 'no broker' || bridge === 'unknown') {
    text = 'not reachable: the bridge to SharkNinja is down' + (bridge === 'no broker' ? ' (no broker)'
      : bridge === 'unknown' ? ' (its state is not known)' : '');
  } else if (trouble) {
    text = 'not reachable: WALL-E is off the network';
  } else {
    text = 'not reachable';
  }
  return { text, why: trouble, bad: true };
}

/** The error he reports, in words; '' for none. */
export function errorLine(r: any): string {
  const e = r && r.error;
  if (!e) return '';
  if (typeof e !== 'object') return 'error: ' + String(e);
  const text = typeof e.text === 'string' && e.text ? e.text : 'no words given';
  return 'error' + (e.code != null ? ' ' + String(e.code) : '') + ': ' + text;
}

/** Installed, and his gateway on node1 did not give a reading: deck-api
    passes on its refusal, `{"error": "refused", "why", "installed": true}`.
    The words to show, or '' when there is a reading. */
export function silentLine(v: any): string {
  if (!v || !v.installed || !isRefusal(v)) return '';
  return "WALL-E's gateway on node1 gave no reading: " + v.why;
}

/** The pill on the card's head. */
export function headPill(v: any): { text: string; tone: Tone } {
  if (v === undefined) return { text: '—', tone: '' };
  if (!v) return { text: '—', tone: '' };
  if (!v.installed) return { text: 'NOT INSTALLED', tone: 'mut' };
  if (isRefusal(v)) return { text: 'NO READING', tone: 'bad' };
  if (v.pending) return { text: 'WAITING FOR YOUR YES', tone: 'busy' };
  if (!v.reachable || v.trouble || v.needs_signin) return { text: v.needs_signin || v.bridge === 'auth_error' ? 'SIGN IN AGAIN' : 'NOT REACHABLE', tone: 'bad' };
  if (v.state === 'error') return { text: 'ERROR', tone: 'bad' };
  if (v.state === 'cleaning' || v.state === 'returning') return { text: v.state.toUpperCase(), tone: 'busy' };
  if (v.state === 'docked') return { text: 'DOCKED', tone: 'ok' };
  if (v.state === 'paused' || v.state === 'idle') return { text: v.state.toUpperCase(), tone: 'warn' };
  return { text: '—', tone: '' };
}

/** How often the card asks again: quicker while he moves or a clean
    waits for a yes. */
export function pollMs(v: any): number {
  return v && v.installed && (v.pending || v.state === 'cleaning' || v.state === 'returning') ? 5000 : 15000;
}

/* ── the owner's switches ───────────────────────────────────────────────── */

/** name, label, what it does when on. */
export const SWITCHES: [string, string, string][] = [
  ['on', 'WALL-E', 'commands can be sent to him at all; off, nothing is sent, from anyone'],
  ['clean', 'Cleaning', 'a clean can be started'],
  ['pause', 'Pausing', 'he can be paused'],
  ['dock', 'Back to the dock', 'he can be sent to the dock'],
  ['douglas', "Douglas's requests", 'Douglas may read him and ask for a clean, a pause or the dock'],
  ['word', 'On your word', 'a clean you ask Douglas for, naming the rooms on your own line, goes without a yes here'],
];

const SWITCH_NAME: Record<string, string> = { clean: 'Cleaning', pause: 'Pausing', dock: 'Back to the dock' };

/** Why a command cannot be sent from here, from the switches and the
    reading; '' when the gateway is the one to say. Only what is known: a
    switch that is not reported is not taken for off. */
export function blocked(v: any, what: 'clean' | 'pause' | 'dock'): string {
  if (!v || !v.installed) return 'not installed';
  if (isRefusal(v)) return 'there is no reading of him';
  const sw = v.switches || {};
  if (sw.on === false) return 'the WALL-E switch is off';
  if (sw[what] === false) return 'the ' + SWITCH_NAME[what] + ' switch is off';
  if (!v.reachable || v.trouble || v.needs_signin) return 'nothing can be sent just now';
  return '';
}

/* ── a clean ────────────────────────────────────────────────────────────── */

/** The rooms that were picked and are still on his list, in his list's
    order. */
export function picked(rooms: unknown, chosen: string[]): string[] {
  const list = Array.isArray(rooms) ? rooms.filter((x) => typeof x === 'string') as string[] : [];
  return list.filter((x) => chosen.indexOf(x) >= 0);
}

/** One room picked or put back. */
export function toggle(chosen: string[], room: string): string[] {
  return chosen.indexOf(room) >= 0 ? chosen.filter((x) => x !== room) : chosen.concat([room]);
}

/** The rooms in words: none is the whole floor. */
export function roomsWords(rooms: unknown): string {
  const list = Array.isArray(rooms) ? rooms.map((x) => String(x)) : [];
  return list.length ? list.join(', ') : 'the whole floor';
}

export function passesWords(passes: unknown): string {
  return passes === 2 ? 'two passes' : 'one pass';
}

/** What POST /api/walle/clean is sent: two passes need rooms, so with none
    picked it is one. */
export function cleanBody(rooms: string[], passes: number): { rooms: string[]; passes: number } {
  return { rooms: rooms.slice(), passes: passes === 2 && rooms.length ? 2 : 1 };
}

/** What the hold on CLEAN says it will do. */
export function cleanLabel(rooms: string[], passes: number): string {
  const b = cleanBody(rooms, passes);
  return 'HOLD TO CLEAN · ' + (b.rooms.length ? b.rooms.length + (b.rooms.length === 1 ? ' ROOM' : ' ROOMS') : 'WHOLE FLOOR') +
    (b.passes === 2 ? ' · TWICE' : '');
}

/* ── the clean that waits for the owner's yes ───────────────────────────── */

/** How long it still waits, from `left_s` and how long ago that was read. */
export function leftWords(left_s: unknown, since_s = 0): string {
  const s = Math.floor((typeof left_s === 'number' ? left_s : 0) - Math.max(0, since_s));
  if (!(s > 0)) return 'no longer waiting';
  return (s >= 60 ? Math.floor(s / 60) + ' m ' : '') + (s % 60) + ' s left';
}

/** The waiting clean as rows: label, text, and whether the text is someone's
    words, to be shown as a quotation. */
export function pendingRows(p: any, since_s = 0): [string, string, boolean][] {
  if (!p || !p.id) return [];
  const rows: [string, string, boolean][] = [
    ['ROOMS', roomsWords(p.rooms), false],
    ['PASSES', passesWords(p.passes), false],
  ];
  if (typeof p.line === 'string' && p.line) rows.push(['ASKED ON', p.line, false]);
  rows.push(['YOUR WORDS · as they were sent with it', typeof p.words === 'string' && p.words
    ? '“' + p.words + '”' : 'none were sent with it', typeof p.words === 'string' && !!p.words]);
  if (typeof p.why === 'string' && p.why) rows.push(['WHY IT WAITS', p.why, false]);
  rows.push(['TIME', leftWords(p.left_s, since_s), false]);
  return rows;
}

/** What the question after the hold on APPROVE says. */
export function approveWords(p: any): { title: string; body: string; yes: string; no: string } {
  return {
    title: 'Start this clean?',
    body: 'WALL-E will clean ' + roomsWords(p && p.rooms) + ', ' + passesWords(p && p.passes) +
      '. He moves as soon as SharkNinja passes it on.',
    yes: 'Clean', no: 'Not now',
  };
}

/* ── the journal ────────────────────────────────────────────────────────── */

const WHO: Record<string, string> = { owner: 'you', douglas: 'Douglas', walle: 'WALL-E' };

/** One line of the journal. `at` is in milliseconds. */
export function journalLine(j: any, now?: number): Line {
  const when = j && j.at ? fmtAgo(j.at / 1000, now) + ' ago' : 'when not known';
  const bits = [when, WHO[j && j.role] || 'someone', String((j && j.what) || '')];
  if (j && j.switch) bits.push(String(j.switch) + (j.after != null ? ' ' + (j.after ? 'on' : 'off') : ''));
  if (j && Array.isArray(j.rooms)) bits.push(roomsWords(j.rooms) + (j.passes === 2 ? ' · twice' : ''));
  if (j && j.screen) bits.push('from the ' + String(j.screen));
  if (j && j.line) bits.push('on ' + String(j.line));
  if (j && j.how) bits.push(String(j.how));
  if (j && j.words) bits.push('“' + String(j.words) + '”');
  const result = j && j.result ? String(j.result) : '';
  if (result && result !== 'ok') bits.push(result);
  return { text: bits.filter(Boolean).join(' · '), bad: /^refused/.test(result) };
}

/* ── the live frame ─────────────────────────────────────────────────────── */
// Where deck-api's frame carries him (`state.walle`): his state and the short
// of a clean that waits (its number, rooms, passes, why and time; never
// anybody's words). Read only where it is there: an older deck has none.

/** The clean that waits for the owner's yes, as the frame has it; null for
    none, or where the frame does not say. */
export function frameWaiting(state: any): any {
  const w = state && state.walle;
  const p = w && w.installed && w.answering ? w.pending : null;
  return p && p.id ? p : null;
}

/** What the menu says beside his page, from the frame; null for nothing. */
export function frameBadge(state: any): { text: string; tone: Tone } | null {
  const w = state && state.walle;
  if (!w || !w.installed) return null;
  if (!w.answering) return { text: 'NO READING', tone: 'bad' };
  return headPill(w);
}

/* ── the fleet list ─────────────────────────────────────────────────────── */

/** His row in the fleet list, from /api/fleet; null where it does not
    list him. */
export function fleetRow(fleet: any): { name: string; says: string; up: boolean; bad: boolean; more: Line } | null {
  const machines: any[] = fleet && Array.isArray(fleet.machines) ? fleet.machines : [];
  const m = machines.filter((x) => x && x.id === 'walle')[0];
  if (!m) return null;
  return { name: 'WALL-E', says: m.up ? 'up' : 'not reachable', up: !!m.up, bad: false,
           more: { text: typeof m.role === 'string' && m.role ? m.role : 'physical operations', bad: false } };
}
