/* retro.ts — Retro Lab: the pure part of pi/deck-ui/js/retro.js. Every line
   is what douglas-retro said, and what could not be read is said so, never
   shown as empty. */

import { fmtAgo } from './format';
import type { Tone } from './workstation';

export const RETRO_ROUTE = '/api/douglas/retro';
export const RETRO_TABS: [string, string][] = [['overview', 'OVERVIEW'], ['hardware', 'HARDWARE'], ['archive', 'ARCHIVE'],
                                               ['games', 'GAMES'], ['machines', 'MACHINES'], ['jobs', 'JOBS']];
export const NAMED_KEYS = ['enter', 'esc', 'tab', 'up', 'down', 'left', 'right', 'backspace', 'f1', 'ctrl+alt+delete'];
export const VERB: Record<string, string> = { import: 'bringing in', acquire: 'imaging', verify: 'checking',
                                              recover: 'recovering the files of', backup: 'backing up', check_backup: 'checking', export: 'exporting',
                                              cartridge: 'reading the cartridge in',
                                              convert: 'converting the documents of', bundle: 'putting together' };
const PROOF: Record<string, string> = { synthetic: 'tested on images the tests make', reference: 'tested on volumes other programs made',
                                        checked: 'tested on a volume Apple\u2019s fsck passes, against The Sleuth Kit',
                                        partly: 'tested with LibreOffice on Word and RTF; no Macintosh word processor\u2019s file yet',
                                        booted: 'run with the real QEMU on a test boot disk; no old system started in it yet',
                                        untried: 'the emulator starts; no Macintosh system has been booted in it',
  started: 'run in the real FS-UAE as far as its built-in Kickstart’s Workbench screen',
  osx: 'tested on a volume made here that Apple’s fsck passes; no volume a Macintosh wrote yet',
  played: 'played in the real RetroArch on a game the test makes; no cartridge from the shelf yet',
  realtool: 'run with the real programs on files those programs made',
                                        simulated: 'tested against a stand-in, not real hardware',
                                        physical: 'verified on real hardware' };
const CELL: Record<string, string> = { ready: 'yes', not_built: 'not built', na: 'n/a' };
export const STATE: Record<string, string> = { queued: 'WAITING', running: 'RUNNING', done: 'DONE', partial: 'NOT WHOLE',
                                               failed: 'FAILED', cancelled: 'STOPPED' };
export const STATE_TONE: Record<string, Tone | 'warn'> = { partial: 'warn', failed: 'bad' };
const CAP_HEAD: Record<string, string> = { ready: 'WORKING', no_software: 'A PROGRAM IS MISSING',
                                           no_hardware: 'NOTHING CONNECTED', no_permission: 'NOT ALLOWED',
                                           no_setting: 'A SETTING IS MISSING', not_built: 'NOT BUILT YET' };
const CAP_ORDER = ['ready', 'no_software', 'no_hardware', 'no_permission', 'no_setting', 'not_built'];

/** A number of bytes as a person says it. "—" for one that is not known. */
export function fmtBytes(n: unknown): string {
  if (n == null || typeof n !== 'number' || isNaN(n)) return '—';
  const units: [string, number][] = [['TB', 1099511627776], ['GB', 1073741824], ['MB', 1048576], ['KB', 1024]];
  for (const [unit, size] of units) {
    if (n >= size) {
      const v = n / size;
      return (v >= 100 ? v.toFixed(0) : v.toFixed(1)) + ' ' + unit;
    }
  }
  return Math.round(n) + ' B';
}

/** How long, in the few characters a row has. */
export function fmtSpan(s: unknown): string {
  if (typeof s !== 'number' || isNaN(s) || s < 0) return '';
  if (s < 90) return Math.round(s) + ' s';
  if (s < 5400) return Math.round(s / 60) + ' min';
  return (s / 3600).toFixed(1) + ' h';
}

/** How far a job is, 0 to 100, or null where it does not say. */
export function jobPct(j: any): number | null {
  const p = (j && j.progress) || {};
  if (j && j.state === 'done') return 100;
  return p.total > 0 && p.done != null ? Math.max(0, Math.min(100, Math.floor((100 * p.done) / p.total))) : null;
}

/** One line under a job's name: where it is, how fast, what could not be read. */
export function jobLine(j: any, now: number): string {
  const p = j.progress || {}, parts: string[] = [];
  if (j.state === 'running') {
    if (p.phase) parts.push(p.phase);
    if (p.total > 0 && p.done != null) parts.push(fmtBytes(p.done) + ' of ' + fmtBytes(p.total));
    if (p.rate > 0) parts.push(fmtBytes(p.rate) + '/s');
    if (p.eta > 0) parts.push(fmtSpan(p.eta) + ' to go');
    if (p.bad > 0) parts.push(fmtBytes(p.bad) + ' unreadable in ' + (p.areas || 1) + (p.areas === 1 ? ' place' : ' places'));
  } else if (j.state === 'queued') {
    parts.push('waiting its turn');
  } else {
    if (j.state === 'failed' && j.error) parts.push(j.error);
    if (j.state === 'partial' && j.result && j.result.bad) {
      parts.push(fmtBytes(j.result.bad) + ' could not be read: the drive is failing there');
    }
    if (j.state === 'done' && j.image) parts.push('image ' + j.image);
    if (j.state === 'done' && j.result && j.result.duplicate) parts.push('the archive already had it');
    if (j.result && j.result.verified === false) parts.push('the drive did not read the same twice');
    if (j.ended) parts.push(fmtAgo(j.ended, now) + ' ago');
  }
  return parts.join(' · ');
}

/** What can be done with a job, by its state: [op, words, how]. A hold for
    what cannot be taken back. */
export function jobActions(j: any): [string, string, 'tap' | 'hold'][] {
  if (j.state === 'running' || j.state === 'queued') return [['cancel', 'STOP', 'tap']];
  if (j.state === 'partial') return [['retry', 'TRY AGAIN', 'tap'], ['keep', 'HOLD TO KEEP', 'hold']];
  if (j.state === 'failed' || j.state === 'cancelled') return [['retry', 'TRY AGAIN', 'tap']];
  return [];
}

/** An image, in one line under its name. */
export function imageLine(i: any, now: number): string {
  const parts = [fmtBytes(i.size), i.kind];
  if (i.machine) parts.push(i.machine);
  if (i.summary) parts.push(i.summary);
  if (!i.complete) parts.push(fmtBytes(i.bad_bytes) + ' unread');
  parts.push(i.sound === false ? 'NO LONGER MATCHES ITS CHECKSUM'
    : i.verified ? 'checked ' + fmtAgo(i.verified, now) + ' ago' : 'not checked yet');
  return parts.join(' · ');
}

/** A drive, in one line under its name. */
export function deviceLine(d: any): string {
  const parts = [fmtBytes(d.size)];
  if (d.interface) parts.push(String(d.interface).toUpperCase());
  if (d.serial) parts.push('serial ' + d.serial);
  if (d.type === 'rom') parts.push('optical');
  if (d.parts && d.parts.length) parts.push(d.parts.length + (d.parts.length === 1 ? ' partition' : ' partitions'));
  parts.push(d.system ? 'the system’s own disk' : d.can_image ? 'can be imaged' : 'cannot be imaged: ' + d.why_not);
  return parts.join(' · ');
}

/** What Retro Lab can do, in the order it is read: what works, what is
    missing now and why, what is not built. */
export function capGroups(caps: any[] | null | undefined): [string, any[]][] {
  const out: [string, any[]][] = [];
  for (const state of CAP_ORDER) {
    const rows = (caps || []).filter((c) => c.state === state);
    if (rows.length) out.push([CAP_HEAD[state], rows]);
  }
  return out;
}

/** A file that was found, in one line under its name: what it is, when, and
    where it came from. */
export function hitLine(h: any): string {
  const parts = [h.type || 'no type', fmtBytes(h.size)];
  if (h.modified) parts.push('last changed ' + new Date(h.modified * 1000).toISOString().slice(0, 10));
  parts.push(h.path);
  parts.push('on ' + h.label + (h.machine ? ' (' + h.machine + ')' : ''));
  if (h.state === 'damaged') parts.push('DAMAGED');
  if (h.words === 'salvaged') parts.push('words salvaged, not converted');
  if (h.converted) parts.push('converted to PDF');
  if (h.words === 'read') parts.push('words read off the picture');
  if (h.media) parts.push('converted to ' + (String(h.media).split('.').pop() || '').toUpperCase());
  return parts.join(' · ');
}

/** The measuring of Douglas's own model, in a few words: whether it is going on, and how far. */
export function evalTitle(ev: any): string {
  if (!ev || !ev.installed) return 'Not set up on Douglas';
  if (ev.running) return 'Being measured now' + (ev.of > 0 ? ' · ' + ev.done + ' of ' + ev.of : '');
  if (ev.waiting) return 'Asked for: about to start';
  return ev.when ? 'Measured ' + ev.when : 'Not measured yet';
}

/** And what it came to, in a line: how often the router and the model by itself were right. */
export function evalLine(ev: any): string {
  if (!ev || !ev.installed) return 'sudo ./douglas/retro-setup.sh on Douglas sets it up';
  if (ev.running) return ev.part || 'starting';
  const p = ev.parts || {};
  const out: string[] = [];
  if (p.router && p.router.of) out.push('the router right ' + p.router.right + ' of ' + p.router.of);
  if (p.tools && p.tools.of) out.push('by himself ' + p.tools.right + ' of ' + p.tools.of);
  if (p.live && p.live.of) out.push(p.live.answered + ' of ' + p.live.of + ' lookups answered');
  if (ev.stopped) out.push('stopped before it was through');
  return out.join(' · ') || 'how his own model does with Retro Lab, and whether to switch its router on';
}

/** A machine reading a drive elsewhere, in a line: what it has connected, or how far it has got. */
export function stationLine(s: any, idle: boolean): string {
  if (idle) return (s.drives || '') + ' · read there with tools/retro-acquire.py, and sent here';
  let out = s.what || 'a drive';
  if (s.total > 0 && s.phase !== 'done') out += ' · ' + fmtBytes(s.done) + ' of ' + fmtBytes(s.total);
  if (s.bad > 0) out += ' · ' + fmtBytes(s.bad) + ' could not be read';
  return out;
}

/** What a running machine has used, and what it has been lent, in a few words. */
export function machineUse(m: any): string {
  const u = (m && m.used) || {};
  let out = '';
  if (u.cpu_s !== undefined && u.mb !== undefined) out += ' · ' + u.cpu_s + ' s of the processor, ' + u.mb + ' MB held';
  if (m && m.lent) out += ' · lent the files of image ' + m.lent;
  return out;
}

/** A FileVault recovery key is six groups of four letters and digits; anything else is a password. */
export function looksLikeRecoveryKey(text: unknown): boolean {
  return /^[A-Z0-9]{4}(-[A-Z0-9]{4}){5}$/.test(String(text || '').trim());
}

/** A controller for fingers: each button as the service names it, what it
    says, and where it sits in a grid of seven columns and four rows. A
    console has the four more that a Super Nintendo's pad has. */
export function padButtons(kind: unknown): { key: string; label: string; col: number; row: number; wide?: number; round?: boolean }[] {
  const base = [
    { key: 'up', label: '▲', col: 1, row: 0 }, { key: 'left', label: '◀', col: 0, row: 1 },
    { key: 'right', label: '▶', col: 2, row: 1 }, { key: 'down', label: '▼', col: 1, row: 2 },
    { key: 'select', label: 'SELECT', col: 0, row: 3, wide: 2 }, { key: 'start', label: 'START', col: 2, row: 3, wide: 2 },
    { key: 'b', label: 'B', col: 4, row: 2, round: true }, { key: 'a', label: 'A', col: 5, row: 1, round: true },
  ];
  return kind === 'console' ? base.concat([
    { key: 'y', label: 'Y', col: 4, row: 1, round: true }, { key: 'x', label: 'X', col: 5, row: 0, round: true },
    { key: 'l', label: 'L', col: 4, row: 3 }, { key: 'r', label: 'R', col: 5, row: 3, wide: 2 },
  ]) : base;
}

/** Where a running machine's newest picture is asked for: a new address each
    time, so that no picture that was kept is shown for it. */
export function frameUrl(base: string, id: string, n: number): string {
  return base + RETRO_ROUTE + '/screen?one=1&id=' + encodeURIComponent(id) + '&n=' + n;
}

/** How far a working part has been proven. Never more than was shown. */
export function proofWord(p: unknown): string { return (typeof p === 'string' && PROOF[p]) || ''; }

/** One filesystem of the compatibility table, in a line. */
export function matrixLine(r: any): string {
  return 'identified ' + CELL[r.identify] + ' · files ' + CELL[r.extract] + ' · metadata ' + CELL[r.metadata] +
    ' · encrypted ' + CELL[r.encrypted] + (r.encrypted === 'not_built' ? ' (' + r.encrypted_how + ')' : '');
}

/** A game, in one line under its title. */
export function gameLine(g: any, now: number): string {
  const parts = [g.platform];
  if (g.region) parts.push(g.region);
  if (g.revision) parts.push('revision ' + g.revision);
  parts.push(fmtBytes(g.size));
  parts.push(g.known ? 'a known good copy' : 'not in any catalogue brought in');
  if (g.saves) parts.push(g.saves + (g.saves === 1 ? ' save' : ' saves'));
  if (g.last_played) parts.push('played ' + fmtAgo(g.last_played, now) + ' ago');
  return parts.join(' · ');
}

/** The games, a console at a time, consoles by name. */
export function byConsole(games: any[] | null | undefined): [string, any[]][] {
  const by: Record<string, any[]> = {};
  for (const g of games || []) (by[g.platform] = by[g.platform] || []).push(g);
  return Object.keys(by).sort().map((k) => [k, by[k]]);
}

/** Where on a machine's screen a touch on its picture lands: the picture's
    own pixels, whatever size it is shown at. Null for a touch off it. */
export function screenPoint(x: number, y: number, shownW: number, shownH: number, w: number, h: number): { x: number; y: number } | null {
  if (!(shownW > 0) || !(shownH > 0) || !(w > 0) || !(h > 0)) return null;
  const px = Math.floor((x * w) / shownW), py = Math.floor((y * h) / shownH);
  return px < 0 || py < 0 || px >= w || py >= h ? null : { x: px, y: py };
}

/** For the card's pill: what wants looking at, or how much is kept. "—" for
    "could not be read", which is not "empty". */
export function summary(storage: any, jobs: any): { text: string; cls: Tone } {
  if (!storage || !storage.ok) return { text: storage && storage.absent ? 'NOT INSTALLED' : '—', cls: '' };
  const s = storage.storage || {}, js: any[] = (jobs && jobs.jobs) || [];
  const live = js.filter((j) => j.state === 'running' || j.state === 'queued').length;
  const waits = js.filter((j) => j.state === 'partial').length;
  if (s.unsound) return { text: s.unsound + ' DAMAGED', cls: 'bad' };
  if (waits) return { text: waits + ' WAITING FOR YOU', cls: 'busy' };
  if (live) return { text: live + ' RUNNING', cls: 'busy' };
  if (s.low) return { text: 'NEARLY FULL', cls: 'busy' };
  return { text: (s.images || 0) + (s.images === 1 ? ' IMAGE' : ' IMAGES'), cls: 'ok' };
}
