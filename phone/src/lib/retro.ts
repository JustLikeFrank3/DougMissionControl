/* retro.ts — Retro Lab: the pure part of pi/deck-ui/js/retro.js. Every line
   is what douglas-retro said, and what could not be read is said so, never
   shown as empty. */

import { fmtAgo } from './format';
import type { Tone } from './workstation';

export const RETRO_ROUTE = '/api/douglas/retro';
export const RETRO_TABS: [string, string][] = [['overview', 'OVERVIEW'], ['hardware', 'HARDWARE'],
                                               ['archive', 'ARCHIVE'], ['jobs', 'JOBS']];
export const VERB: Record<string, string> = { import: 'bringing in', acquire: 'imaging', verify: 'checking' };
export const STATE: Record<string, string> = { queued: 'WAITING', running: 'RUNNING', done: 'DONE', partial: 'NOT WHOLE',
                                               failed: 'FAILED', cancelled: 'STOPPED' };
export const STATE_TONE: Record<string, Tone | 'warn'> = { partial: 'warn', failed: 'bad' };
const CAP_HEAD: Record<string, string> = { ready: 'WORKING', no_software: 'A PROGRAM IS MISSING',
                                           no_hardware: 'NOTHING CONNECTED', no_permission: 'NOT ALLOWED',
                                           not_built: 'NOT BUILT YET' };
const CAP_ORDER = ['ready', 'no_software', 'no_hardware', 'no_permission', 'not_built'];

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
