/* owner.ts — the things only the owner's screens do to Douglas: the pure
   part of pi/deck-ui/js/owner.js. An answer to a change that is waiting for
   a yes; a page of his about it, which the owner can say they have seen
   and which is never an answer; a switch for each thing he could use; the
   job in his workshop; his conversations. And one thing that is not the
   owner's to do here at all: calls of his that his code editor has and has
   not come back with, which are shown, can be said seen, and are answered
   in the editor. */

import { fmtAgo, fmtClock } from './format';

const WHERE: Record<string, string> = { webui: 'the chat page', editor: 'the code editor', phone: 'the phone',
                                        deck: 'the panel', voice: 'by voice', chat: 'a chat window' };
const WHAT: Record<string, string> = { push: 'A PUSH', job: 'A JOB', forget: 'FORGETTING',
                                       records: 'A CHANGE TO YOUR RECORDS' };
/* The same, as it reads in a sentence. */
const WHAT_LOWER: Record<string, string> = { push: 'this push', job: 'this job', forget: 'this forgetting',
                                             records: 'this change to your records' };
/* Where an answer or a "seen" was given, as it reads after the verb. */
const GIVEN: Record<string, string> = { phone: 'ON THE PHONE', deck: 'ON THE PANEL', voice: 'BY VOICE',
                                        chat: 'IN A CHAT WINDOW', webui: 'ON THE CHAT PAGE',
                                        editor: 'IN THE CODE EDITOR' };
/* What became of a change that waited. */
const HOW: Record<string, string> = { approved: 'APPROVED', refused: 'REFUSED',
                                      expired: 'NOT ANSWERED IN TIME · NOTHING WAS CHANGED',
                                      dropped: 'SET ASIDE · NOTHING WAS CHANGED' };
/* What became of what his code editor had. */
const HOW_EDITOR: Record<string, string> = { returned: 'THE EDITOR CAME BACK', left: 'THE EDITOR WENT ON TO SOMETHING ELSE',
                                             expired: 'THE EDITOR DID NOT COME BACK · NO LONGER WAITED ON' };
/* Under what the editor has: where the answer is, and that this is a guess. */
export const HANDED_SAYS = 'If the editor is asking you whether to run them, the answer is given there: nothing on this ' +
  'screen can give it. A tool that is still running looks the same from here.';
/* A page that no phone has been told of after this long is said to be late. */
const PAGE_LATE_S = 20;

/* What each tool is, in a few words, and whether it can change anything. */
export const TOOLS: [string, string, string][] = [
  ['memory', 'his memory', 'notes and recalls'],
  ['fleet', 'the machines at home', 'reads'],
  ['camera', 'the Ring cameras', 'looks through the ones switched on under CAMERAS'],
  ['retro', 'Retro Lab', 'reads old drives into the archive; cannot remove from it'],
  ['self', 'his own machine', 'reads'],
  ['weather', 'the weather', 'reads'],
  ['news', 'the news', 'reads'],
  ['wikipedia', 'the Wikipedia lookup', 'reads; with web pages on he can still read its pages'],
  ['read_page', 'web pages', 'reads'],
  ['search', 'web search', 'reads; what is searched for leaves the house'],
  ['reddit', 'Reddit search', 'reads; what is searched for leaves the house'],
  ['look', 'looking at pictures', 'reads'],
  ['draw', 'drawing', 'makes pictures'],
  ['edit', 'editing pictures', 'makes pictures'],
  ['jobcontext', 'your records', 'changes them on a yes'],
  ['repo', 'the workshop', 'clones, runs jobs, pushes on a yes'],
  ['page_frank', 'paging you', 'rings your phone about a change that is waiting; cannot answer it'],
  ['walle', 'WALL-E', 'reads; a clean, a pause or a dock, as his own card allows'],
];

/** How long a change still waits, in the few words there is room for. */
export function left(until: unknown, now: number): string {
  const s = Math.floor((+(until as number) || 0) - now);
  if (!(s > 0)) return 'no longer waiting';
  return (s >= 60 ? Math.floor(s / 60) + ' m ' : '') + (s % 60) + ' s left';
}

/** The line over a change that is waiting: what it is and where it was asked for. */
export function waitingHead(p: any): string {
  return (WHAT[p && p.kind] || 'A CHANGE') + ' · asked on ' + (WHERE[p && p.via] || 'another line');
}

/** The line over what his code editor has of his: how many calls, and
    that it has not come back with them. Never which calls. */
export function handedHead(h: any): string {
  const n = h && h.calls > 0 ? h.calls : 0;
  return 'YOUR CODE EDITOR HAS ' + (n ? n + (n === 1 ? ' CALL' : ' CALLS') : 'CALLS') + ' OF HIS · IT HAS NOT COME BACK';
}

/* ── a page about what is waiting ───────────────────────────────────────── */
// The same words and the same four states as the panel and the phone page
// (pi/deck-ui/js/owner.js), so that all three say the same of one change.

/** For how long something has been so, as a count that can tick: 0:07,
    2:41, 1:02:03. '' where it is not known since when. */
export function waited(since: unknown, now: number): string {
  const from = +(since as number);
  if (!from) return '';
  const s = Math.max(0, Math.floor(now - from));
  const two = (n: number) => (n < 10 ? '0' : '') + n;
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return (h ? h + ':' + two(m) : m) + ':' + two(s % 60);
}

export type PageState = 'none' | 'waiting' | 'paged' | 'seen';

/** How a change that is waiting stands with the owner. 'none': nothing
    waits. 'waiting': it waits, and he has not rung. 'paged': he has rung,
    and nobody has said they saw it. 'seen': the owner has. There is no
    state here for an answer: a page is not one, and an answered change is
    not waiting. Takes the change as his status has it, or the short of it
    that every frame carries. */
export function pageState(p: any): PageState {
  if (!p || !p.id) return 'none';
  const g = p.page;
  if (!g || !g.at) return 'waiting';
  return g.acked ? 'seen' : 'paged';
}

/** The page about a change, in a line: when he rang, whether it reached a
    phone, and whether the owner has said they saw it. '' with no page. */
export function pageLine(p: any, now: number): string {
  const st = pageState(p);
  if (st !== 'paged' && st !== 'seen') return '';
  const g = p.page, sent = g.sent, line = 'HE PAGED YOU ' + waited(g.at, now) + ' AGO';
  if (st === 'seen') {
    return line + ' · SEEN' + (GIVEN[g.acked_via] ? ' ' + GIVEN[g.acked_via] : '') + ' ' + waited(g.acked, now) + ' AGO';
  }
  if (!sent) return line + (now - g.at > PAGE_LATE_S ? ' · NOT DELIVERED TO A PHONE YET' : ' · ON ITS WAY TO YOUR PHONE');
  if (!sent.to) return line + ' · IT REACHED NO PHONE' + (sent.of ? '' : ': NONE IS REGISTERED');
  return line + ' · IT REACHED ' + (sent.of > 1 ? sent.to + ' OF ' + sent.of + ' PHONES' : 'YOUR PHONE');
}

/** The mark at the top while a change of his waits, whichever page is up:
    that he is waiting, whether he has rung and whether that was seen, and
    for how long the change has waited. '' when nothing does. */
export function cueText(w: any, now: number): string {
  const st = pageState(w);
  if (st === 'none') return '';
  const t = waited(w.asked, now);
  // What waits at his code editor is said to be there: it is not answered here.
  return (st === 'paged' ? 'DOUGLAS PAGING' : 'DOUGLAS WAITING') + (w.what === 'editor' ? ' · EDITOR' : '') +
    (st === 'seen' ? ' · SEEN' : '') + (t ? ' · ' + t : '');
}

export type Settled = { id: string; kind?: string; how: string; at?: number | null; via?: string;
                        asked?: number | null; paged?: number | null };

/** What became of the change with this number, from the last few his
    status keeps: the row, or null. */
export function settledFor(settled: unknown, id: string): Settled | null {
  const rows = (Array.isArray(settled) ? settled : []).filter((r) => r && id && r.id === id);
  return rows.length ? rows[rows.length - 1] : null;
}

/** What became of a change, in a line: approved or refused and where, or
    that nobody answered in time, or that it was set aside. */
export function settledLine(row: Settled | null | undefined): string {
  if (row && row.kind === 'editor') return HOW_EDITOR[row.how] || '';
  if (!row || !HOW[row.how]) return '';
  const answered = row.how === 'approved' || row.how === 'refused';
  return HOW[row.how] + (answered && row.via && GIVEN[row.via] ? ' ' + GIVEN[row.via] : '');
}

/** The change that is waiting, as the rows of the screen it is answered
    on: who asks and where it was asked for, what is asked, when, and, where
    he paged, his reason. Whose words each is, is in the heading: the
    change itself (what would be done, read back by the program) is shown
    under these, word for word. */
export function approvalRows(p: any, now: number): [string, string][] {
  if (!p || !p.id) return [];
  const rows: [string, string][] = [
    ['FROM', 'DOUGLAS · asked on ' + (WHERE[p.via] || 'another line')],
    ['WHAT HE ASKS', WHAT[p.kind] || 'A CHANGE'],
    ['WHEN', (p.asked ? 'asked at ' + fmtClock(p.asked) + ' · ' + waited(p.asked, now) + ' ago · ' : '') + left(p.until, now)],
  ];
  const line = pageLine(p, now);
  if (line) rows.push(['HIS PAGE', line]);
  if (p.page && p.page.why) rows.push(['HIS REASON FOR PAGING · his own words', String(p.page.why)]);
  return rows;
}

/** What his code editor has of his, as the rows of the page a tapped
    notification leads to: where it is, what it is, since when, and the
    page about it. There is no row for what the calls are: that is in the
    editor, and is not sent here. */
export function handedRows(h: any, now: number): [string, string][] {
  if (!h || !h.id) return [];
  const rows: [string, string][] = [
    ['WHERE', 'IN YOUR CODE EDITOR · not on this screen'],
    ['WHAT IT IS', handedHead(h)],
    ['WHEN', h.asked ? 'handed over at ' + fmtClock(h.asked) + ' · ' + waited(h.asked, now) + ' ago' : 'a while ago'],
  ];
  const line = pageLine(h, now);
  if (line) rows.push(['HIS PAGE', line]);
  return rows;
}

/** What to say of a change the owner came for, from a notification or a
    link, that is not the one waiting: what became of it, where that is
    still known, and in any case that it can no longer be answered. '' when
    it is the one waiting, or none was come for. Never a guess: a change
    nothing is known of is said to be no longer waiting, and no more. */
export function goneWords(want: string, pending: any, settled: unknown, now: number): string {
  if (!want || (pending && pending.id === want)) return '';
  const row = settledFor(settled, want);
  const ago = row && row.at ? ', ' + fmtAgo(row.at, now) + ' ago' : '';
  const more = !pending || !pending.id ? '' : pending.what === 'editor'
    ? ' His code editor has other calls of his now, below.' : ' Another change is waiting now, below.';
  if (row && row.kind === 'editor') {
    // What was come for was at his code editor, and is over: said as what
    // it was, since there never was anything to answer here.
    return (row.how === 'returned' ? 'What you came for is over: your code editor came back to him' + ago + '.'
      : row.how === 'left' ? 'What you came for is over: your code editor went on to something else' + ago + '.'
      : 'What you came for is no longer waited on: your code editor did not come back' + ago + '.') +
      ' There was nothing to answer here.' + more;
  }
  const where = row && row.via && GIVEN[row.via] ? ' ' + GIVEN[row.via].toLowerCase() : '';
  const what = !row ? 'The change you came for is no longer waiting. It cannot be answered from here.'
    : row.how === 'approved' ? 'The change you came for was approved' + where + ago + '. There is nothing left to answer.'
    : row.how === 'refused' ? 'The change you came for was refused' + where + ago + '. Nothing was changed.'
    : row.how === 'expired' ? 'The change you came for was not answered in time' + ago +
      '. Nothing was changed. Ask him again if it is still wanted.'
    : 'The change you came for was set aside' + ago + '. Nothing was changed.';
  return what + more;
}

/** The question put before an approval is sent: said in full, so that the
    yes is given to this change and no other. */
export function confirmWords(p: any): { title: string; body: string; yes: string; no: string } {
  return { title: 'Approve ' + (WHAT_LOWER[p && p.kind] || 'this change') + '?',
           body: 'Douglas will do exactly what was read back to you, and nothing else. ' +
                 'This is your yes, and it cannot be taken back once he has acted on it.',
           yes: 'Approve', no: 'Not yet' };
}

/** How the requirements a job was handed stand; '' for a job handed none. */
export function needsLine(report: any): string {
  const needs: any[] = (report && report.needs) || [];
  if (!needs.length) return '';
  const count = (s: string) => needs.filter((n) => n.state === s).length;
  const done = count('done'), blocked = count('blocked'), pending = count('pending');
  const out = needs.length - done - blocked - pending;
  if (pending === needs.length) return needs.length + ' REQUIREMENT' + (needs.length === 1 ? '' : 'S');
  return done + ' OF ' + needs.length + ' DONE' + (out ? ' · ' + out + ' OUTSTANDING' : '') +
    (blocked ? ' · ' + blocked + ' BLOCKED' : '');
}

/** The job in his workshop, in a line. */
export function jobLine(job: any, now: number): string {
  if (!job) return '';
  const needs = needsLine(job.report);
  return (job.running ? 'IN THE WORKSHOP · under way' + (job.began ? ' for ' + fmtAgo(job.began, now) : '')
    : 'IN THE WORKSHOP · ended ' + (job.ended ? fmtAgo(job.ended, now) + ' ago' : 'a while ago')) +
    (needs ? ' · ' + needs : '');
}

/** Does a job that has ended fall short of what it was handed? */
export function jobShort(job: any): boolean {
  const needs: any[] = (job && job.report && job.report.needs) || [];
  return !!job && !job.running && needs.some((n) => n.state !== 'done');
}

export type JobRow = ['k' | 'v' | 'n', string, string?];

/** What a job was handed and what became of it, as rows to show under its
    line. 'k' is a heading, 'v' text under it, 'n' a requirement with its
    state. Whose words each is, is in the heading. */
export function jobRows(report: any): JobRow[] {
  const r = report || {};
  const rows: JobRow[] = [];
  const add = (k: string, v: unknown) => {
    if (v) { rows.push(['k', k]); rows.push(['v', String(v)]); }
  };
  add('ASKED', r.asked);
  add('WHERE', r.repo ? r.repo + (r.base_branch ? ' · from ' + r.base_branch : '') +
    (r.base ? ' @ ' + r.base : '') + (r.branch ? ' · on ' + r.branch : '') : '');
  (r.before || []).forEach((b: string, i: number) => add(i ? '' : 'SAID JUST BEFORE', b));
  (r.context || []).forEach((c: any) => add('HANDED OVER WITH IT · ' + (c.from || 'the conversation'), c.text));
  if ((r.needs || []).length) rows.push(['k', 'REQUIREMENTS · ' + needsLine(r) + ' · his own word on each']);
  (r.needs || []).forEach((n: any) => {
    rows.push(['n', n.n + '. ' + n.text + (n.accept ? '\nDone when: ' + n.accept : '') + (n.note ? '\n' + n.note : ''),
               n.state || 'outstanding']);
  });
  add('CHANGED', (r.stat || '') + ((r.files || []).length ? (r.stat ? '\n' : '') + r.files.join('\n') : ''));
  const ran: string[] = (r.checks || []).map((c: any) =>
    (c.ok ? 'passed' : 'FAILED') + ' · ' + c.what + (c.ok || !c.said ? '' : ' (' + c.said + ')'))
    .concat((r.ran || []).map((c: any) =>
      (c.code === null || c.code === undefined ? 'did not finish' : 'exit ' + c.code) + ' · ' + c.cmd));
  if (r.looked === 'ok') ran.push('a second look at the change found nothing to put right');
  if (r.looked === 'found') ran.push('a second look found things to put right, and he went back to them');
  if (r.state && r.state !== 'running' && r.state !== 'queued' && r.kind !== 'look') {
    add('CHECKS AND WHAT WAS RUN', ran.join('\n') || 'nothing was run on the result');
  }
  add('WHAT WENT WRONG', r.error);
  add('HIS OWN ACCOUNT · not checked', r.summary);
  add('PULL REQUEST', r.pr);
  return rows;
}

export type SwitchRow = { name: string; label: string; does: string; state: string };

/** The switches as rows: every tool there is a word for, then any the
    pipeline has that this app has not heard of, so that none is hidden. */
export function switchRows(tools: Record<string, string> | null | undefined): SwitchRow[] {
  if (!tools) return [];
  const named = TOOLS.filter((t) => t[0] in tools).map((t) => ({ name: t[0], label: t[1], does: t[2], state: tools[t[0]] }));
  const known = TOOLS.map((t) => t[0]);
  Object.keys(tools).sort().forEach((k) => {
    if (known.indexOf(k) < 0) named.push({ name: k, label: k, does: '', state: tools[k] });
  });
  return named;
}

/** How many are switched off, for the card's pill; null when not readable. */
export function switchesPill(tools: Record<string, string> | null | undefined): { text: string; cls: '' | 'ok' | 'busy' } {
  if (!tools) return { text: '—', cls: '' };
  const off = Object.keys(tools).filter((k) => tools[k] === 'off').length;
  return off ? { text: off + ' OFF', cls: 'busy' } : { text: 'ALL ON', cls: 'ok' };
}

const CHAT_WHERE: Record<string, string> = { webui: 'chat page', phone: 'phone', deck: 'panel', voice: 'voice',
                                             chat: 'chat window' };

export type ChatRow = { id: string; title: string; here: boolean; sub: string };

/** His conversations as rows, the one last spoken in first. */
export function chatRows(chats: any, now: number): ChatRow[] {
  if (!chats || !Array.isArray(chats.list)) return [];
  return chats.list.map((c: any) => {
    const n = c.turns || 0;
    return { id: c.id, title: c.title || '(no name yet)', here: c.id === chats.id,
             sub: n + (n === 1 ? ' exchange' : ' exchanges') +
               (c.updated ? ' · ' + fmtAgo(c.updated, now) + ' ago' : '') +
               (CHAT_WHERE[c.via] ? ' · ' + CHAT_WHERE[c.via] : '') };
  });
}

export function chatsCount(chats: any): string {
  return chats ? (chats.kept || 0) + ' KEPT' : '';
}
