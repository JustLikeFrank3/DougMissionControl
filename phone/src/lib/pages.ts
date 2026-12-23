/* pages.ts — the deck's pages, and what the menu says beside each.

   The phone page is one long column. The app has the room to give each
   part of the deck a page of its own, reached from a menu in the top bar:
   less to scroll past, and only the page in front asks node1 for anything
   beyond the live frame and Douglas's state. */

import { douglasHead } from './ask';
import { galleryPill, galleryTone } from './gallery';
import { pageState } from './owner';
import { meetingsPill } from './secretary';
import { frameBadge, frameWaiting } from './walle';
import { wsView } from './workstation';

export type PageId = 'workstation' | 'douglas' | 'approval' | 'voice' | 'meetings' | 'notices' | 'memory' | 'chats' | 'papers' | 'photolab' | 'tools' | 'cameras' | 'walle' | 'retro' | 'fleet' | 'phone';
export type Tone = '' | 'ok' | 'busy' | 'bad' | 'acc';
export type Page = { id: PageId; title: string; says: string };

export const PAGES: Page[] = [
  { id: 'workstation', title: 'WORKSTATION', says: 'start it, stop it, what is playing' },
  { id: 'douglas', title: 'DOUGLAS', says: 'write to him, see what he said' },
  { id: 'approval', title: 'WAITING FOR YOUR YES', says: 'a change of his to read, and to answer' },
  { id: 'voice', title: 'TALK TO DOUGLAS', says: 'hold to talk, and his face' },
  { id: 'meetings', title: 'MEETINGS', says: 'record one, and read what was said and decided' },
  { id: 'notices', title: 'NOTICES', says: 'what the watch on Douglas has raised' },
  { id: 'memory', title: 'MEMORY', says: 'what he remembers, and what he did' },
  { id: 'chats', title: 'CONVERSATIONS', says: 'the ones kept' },
  { id: 'papers', title: 'DOUGLAS PAPERS', says: 'what he and ChatGPT or Claude said, and his journal' },
  { id: 'photolab', title: 'PHOTOLAB', says: 'the pictures he made, kept, and how each was made' },
  { id: 'tools', title: 'WHAT HE MAY USE', says: 'a switch for each of his tools' },
  { id: 'cameras', title: 'CAMERAS', says: 'the Ring cameras, and who looked' },
  { id: 'walle', title: 'WALL-E', says: 'the vacuum: clean, pause, dock, and his switches' },
  { id: 'retro', title: 'RETRO LAB', says: 'old drives read into the archive, and the jobs' },
  { id: 'fleet', title: 'FLEET', says: 'every machine, and the events' },
  { id: 'phone', title: 'THIS PHONE', says: 'notifications, and its link to node1' },
];

export const HOME: PageId = 'douglas';

/** A page id from somewhere it could be anything (a kept preference). */
export function pageOf(id: unknown): PageId {
  return PAGES.some((p) => p.id === id) ? (id as PageId) : HOME;
}

export function titleOf(id: PageId): string {
  return (PAGES.filter((p) => p.id === id)[0] || PAGES[0]).title;
}

/** Where a notification that was tapped leads. */
export function pageForPush(kind: unknown): PageId {
  return kind === 'approval' || kind === 'page' ? 'approval' : kind === 'probe' ? 'fleet' : kind === 'walle' ? 'walle'
    : 'notices';
}

/* ── a page from Douglas, and the way to the change it is about ─────────── */

/** Where to go, which change it is about ('' when it does not say), and
    whether going there says his page was seen. */
export type Target = { page: PageId; approval: string; ack: boolean };

// The number of a change, as the pipeline makes them. What does not read as
// one is not passed on as one.
const APPROVAL_ID = /^[0-9a-f]{8,32}$/;

/** Where a tapped notification leads, from what it carries beside its
    words (never from the words). A page, and the plainer notice that a yes
    is waiting, lead to the screen the change is answered on, with its
    number where they carry one. A page that was tapped has been seen, and
    the app says so for the owner; that is not an answer, and nothing here
    can be one. A notification that only sets the badge leads nowhere. */
export function pushTarget(data: unknown): Target | null {
  const d = (data && typeof data === 'object' ? data : {}) as Record<string, unknown>;
  if (d.kind === 'badge') return null;
  if (d.kind === 'page' || d.kind === 'approval') {
    const id = typeof d.approval === 'string' && APPROVAL_ID.test(d.approval) ? d.approval : '';
    return { page: 'approval', approval: id, ack: d.kind === 'page' && !!id };
  }
  return { page: pageForPush(d.kind), approval: '', ack: false };
}

/** Where a link into the app leads: dougdeck://approval, with the number of
    a change after it or without. Anything else is not this one's to open
    (the share sheet has links of its own on the same scheme) and leads
    nowhere. A link never says a page was seen: it may have been followed
    by anything. */
export function linkTarget(url: unknown): Target | null {
  const m = /^dougdeck:\/\/approval(?:[/?#](.*))?$/i.exec(typeof url === 'string' ? url.trim() : '');
  if (!m) return null;
  const id = /^(?:id=)?([0-9a-f]{8,32})$/.exec(m[1] || '');
  return { page: 'approval', approval: id ? id[1] : '', ack: false };
}

/** How a notification that arrives with the app in front is shown. A page
    is a doorbell: it sounds. One that only sets the badge shows nothing.
    The rest are shown without a sound, as they always were. */
export function presentation(kind: unknown):
  { shouldShowBanner: boolean; shouldShowList: boolean; shouldPlaySound: boolean; shouldSetBadge: boolean } {
  const quiet = kind === 'badge';
  return { shouldShowBanner: !quiet, shouldShowList: !quiet, shouldPlaySound: kind === 'page',
           shouldSetBadge: quiet || kind === 'page' || kind === 'approval' };
}

/** The change that is waiting, as far as this app has heard: from his own
    state where that has been read, and otherwise from the short of it that
    every frame carries (its number and its times, none of its words). Null
    for none. One whose time has run out is none: it can no longer be
    answered. */
export function waitingOf(state: any, d: any, now: number): any {
  const w = d && d.agent && d.voice ? d.voice.pending
    : state && state.douglas && state.douglas.up ? state.douglas.waiting : null;
  // What his code editor has is not a change: nothing here answers it.
  return w && w.id && w.what !== 'editor' && !(w.until <= now) ? w : null;
}

/** What his code editor has of his and has not come back with, as far as
    this app has heard, marked as what it is (`what: 'editor'`); null for
    none, and null while a change waits, which comes first because it can
    be answered here. It is shown and can be said seen. It is not counted
    on the app's icon, and nothing here answers it. */
export function handedOf(state: any, d: any, now: number): any {
  if (waitingOf(state, d, now)) return null;
  const read = !!(d && d.agent && d.voice);
  const h = read ? d.voice.handed : state && state.douglas && state.douglas.up ? state.douglas.waiting : null;
  if (!h || !h.id || h.until <= now || (!read && h.what !== 'editor')) return null;
  return { ...h, what: 'editor' };
}

/** What the mark under the top bar is about: the change that is waiting,
    or, with none, what his code editor has. */
export function markOf(state: any, d: any, now: number): any {
  return waitingOf(state, d, now) || handedOf(state, d, now);
}

/** The number on the app's icon: the changes waiting for a yes. He holds
    one at a time, so it is one or none. What his code editor has is not
    one: the app cannot answer it, and it puts no number there. */
export function badgeCount(state: any, d: any, now: number): number {
  return waitingOf(state, d, now) ? 1 : 0;
}

/** What the menu says beside a page, from the live frame and Douglas's
    state: only where there is something to say, and never a guess. */
export function badge(id: PageId, state: any, d: any, now: number = Date.now() / 1000): { text: string; tone: Tone } | null {
  const s = state || {};
  const waiting = state ? waitingOf(state, d, now) : null;
  if (id === 'approval') {
    const st = pageState(waiting);
    if (st !== 'none') return { text: st === 'paged' ? 'PAGING YOU' : st === 'seen' ? 'WAITING · SEEN' : 'WAITING', tone: 'busy' };
    const at = state ? pageState(handedOf(state, d, now)) : 'none';
    if (at !== 'none') return { text: at === 'paged' ? 'PAGING · EDITOR' : at === 'seen' ? 'EDITOR · SEEN' : 'AT THE EDITOR', tone: 'busy' };
    // A clean of WALL-E's waiting for a yes is answered on this page too.
    return frameWaiting(state) ? { text: 'WALL-E WAITING', tone: 'busy' } : null;
  }
  if (id === 'walle') {
    const b = frameBadge(state);
    return b ? { text: b.text, tone: b.tone === 'warn' ? 'busy' : b.tone === 'mut' ? '' : b.tone } : null;
  }
  if (id === 'workstation' && state) {
    const v = wsView(s);
    return { text: v.pill, tone: v.cls };
  }
  if (id === 'douglas' && state) {
    if (waiting) return { text: 'WAITING FOR A YES', tone: 'busy' };
    const h = douglasHead(s.douglas);
    return { text: h.pill, tone: h.cls };
  }
  if (id === 'notices') {
    const n = s.douglas && s.douglas.notices;
    if (!n) return null;
    if (n.new > 0) return { text: n.new + ' NEW', tone: n.worst === 'critical' ? 'bad' : 'busy' };
    return n.open > 0 ? { text: n.open + ' OPEN', tone: '' } : { text: 'NONE', tone: 'ok' };
  }
  if (id === 'tools') {
    const tools = d && d.agent && d.voice ? d.voice.tools : null;
    if (!tools) return null;
    const off = Object.keys(tools).filter((k) => tools[k] === 'off').length;
    return off ? { text: off + ' OFF', tone: 'busy' } : null;
  }
  if (id === 'meetings') {
    // Not installed on Douglas: nothing to say of it.
    const sec = d && d.agent ? d.secretary : null;
    if (!sec) return null;
    const p = meetingsPill(sec);
    return { text: p.text, tone: p.tone };
  }
  if (id === 'chats') {
    const chats = d && d.agent && d.voice ? d.voice.chats : null;
    return chats ? { text: (chats.kept || 0) + ' KEPT', tone: '' } : null;
  }
  if (id === 'photolab') {
    // Not installed on Douglas, or not read yet: nothing to say of it.
    const lab = d && d.agent ? d.photolab : null;
    const text = lab ? galleryPill(lab) : '';
    return text ? { text, tone: galleryTone(lab) } : null;
  }
  return null;
}

/** Does anything in the menu want looking at? The colour of the mark on the
    menu button, or '' for none. */
export function menuMark(state: any, d: any, now: number = Date.now() / 1000): Tone {
  const n = state && state.douglas && state.douglas.notices;
  if (n && n.new > 0 && n.worst === 'critical') return 'bad';
  if (markOf(state, d, now) || frameWaiting(state)) return 'busy';
  return n && n.new > 0 ? 'busy' : '';
}
