/* papers.ts — the Douglas Papers on the phone: what Douglas and ChatGPT
   said to each other, his journal about it, and the transcript to export.
   The pure part; the card is PapersCard in cards/Owner.tsx. Everything goes
   through node1's /api/douglas/conversation on the owner's credential,
   the same three operations as the panel's "Douglas Papers". */

export type Entry = { id: string; at: number; text: string; conversation: string; participant: string };

/** The line over the journal: how much there is. */
export function papersSummary(r: any): string {
  if (!r || !r.ok) return (r && (r.text || r.message)) || 'Douglas did not answer.';
  const n = papersEntries(r).length;
  const ex = +r.exchanges || 0, cv = +r.conversations || 0;
  return ex + (ex === 1 ? ' exchange' : ' exchanges') + ' in ' + cv + (cv === 1 ? ' conversation' : ' conversations') +
    ' · ' + (n ? n + (n === 1 ? ' journal entry' : ' journal entries') : 'no journal entries yet');
}

/** The journal entries, as they can be shown: anything that is not one is left out. */
export function papersEntries(r: any): Entry[] {
  const list = r && r.ok && Array.isArray(r.entries) ? r.entries : [];
  return list.filter((e: any) => e && typeof e.id === 'string' && /^[A-Za-z0-9_-]{6,64}$/.test(e.id) &&
                                 typeof e.text === 'string')
             .map((e: any) => ({ id: e.id, at: +e.at || 0, text: e.text,
                                 conversation: typeof e.conversation === 'string' ? e.conversation : '',
                                 participant: participantOf(e.participant) }));
}

/** Who was on the other side: as Douglas's connector named them, and never
    anything else. What is not one of the two named is an external AI. */
export function participantOf(p: unknown): string {
  return p === 'chatgpt' || p === 'claude' ? p : p === undefined || p === null ? 'chatgpt' : 'external';
}

export function participantName(p: unknown): string {
  const k = participantOf(p);
  return k === 'chatgpt' ? 'ChatGPT' : k === 'claude' ? 'Claude' : 'An external AI';
}

/* ── the conversations, to choose from and to read ──────────────────────── */

// The id of a conversation as Douglas gives them: what the connector made, or
// "none" for exchanges kept with no conversation. Only one of these is ever
// sent back to ask for it.
const CONVERSATION_ID = /^(?:none|[A-Za-z0-9_-]{6,64})$/;
export const isConversationId = (id: unknown): id is string => typeof id === 'string' && CONVERSATION_ID.test(id);

export type Conv = {
  id: string; participant: string; started: number; ended: number; exchanges: number; answered: number;
  opening: string; journal: number;
};

/** The list of conversations, newest first as Douglas sends it; anything that
    is not one is left out. */
export function papersConversations(r: any): Conv[] {
  const list = r && r.ok && Array.isArray(r.conversations) ? r.conversations : [];
  return list.filter((c: any) => c && isConversationId(c.id))
             .map((c: any) => ({
               id: c.id, participant: participantOf(c.participant), started: +c.started || 0, ended: +c.ended || 0,
               exchanges: Math.max(0, Math.floor(+c.exchanges || 0)), answered: Math.max(0, Math.floor(+c.answered || 0)),
               opening: typeof c.opening === 'string' ? c.opening : '', journal: Math.max(0, Math.floor(+c.journal || 0)),
             }));
}

/** One line over a conversation in the list: when it was, who with, how long. */
export function convLine(c: Conv): string {
  const n = c.exchanges;
  return entryWhen(c.started) + ' · ' + participantName(c.participant) + ' · ' + n + (n === 1 ? ' exchange' : ' exchanges') +
    (c.journal ? ' · ' + c.journal + (c.journal === 1 ? ' note' : ' notes') : '');
}

export type Exchange = { at: number; participant: string; asked: string; answered: string; ok: boolean; model: string };
export type Reading = {
  id: string; participant: string; exchanges: Exchange[]; journal: Entry[]; earlier: number; cut: boolean;
};

/** One conversation to read, or null where Douglas did not send one: what
    each side said is text, whatever else arrives is dropped. */
export function papersConversation(r: any): Reading | null {
  if (!r || !r.ok || !isConversationId(r.id) || !Array.isArray(r.exchanges)) return null;
  const exchanges: Exchange[] = r.exchanges
    .filter((x: any) => x && typeof x.asked === 'string' && typeof x.answered === 'string')
    .map((x: any) => ({ at: +x.at || 0, participant: participantOf(x.participant), asked: x.asked,
                        answered: x.answered, ok: !!x.ok, model: typeof x.model === 'string' ? x.model : '' }));
  const journal = papersEntries({ ok: true, entries: Array.isArray(r.journal) ? r.journal.map(
    (e: any) => ({ ...e, conversation: r.id })) : [] });
  return { id: r.id, participant: participantOf(r.participant), exchanges, journal,
           earlier: Math.max(0, Math.floor(+r.earlier || 0)), cut: !!r.cut };
}

/** What is said over a conversation that has earlier exchanges not shown, or
    a side that was cut: so that nobody takes a part of it for all of it. */
export function readingNote(r: Reading): string {
  const parts: string[] = [];
  if (r.earlier) parts.push(r.earlier + (r.earlier === 1 ? ' earlier exchange is' : ' earlier exchanges are') + ' not shown');
  if (r.cut) parts.push('a long message is cut short');
  return parts.length ? parts.join('; ') + '. The exported transcript has all of it.' : '';
}

/** When an entry was written, as a date and a time. */
export function entryWhen(at: number): string {
  const d = new Date(at * 1000);
  const p = (n: number) => String(n).padStart(2, '0');
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
}

/** A file name for the exported transcript that is safe to write: the one
    Douglas gave, or one made from today's date. */
export function exportName(name: unknown, now: Date = new Date()): string {
  if (typeof name === 'string' && /^[A-Za-z0-9._-]{1,80}\.md$/.test(name) && !name.startsWith('.')) return name;
  const p = (n: number) => String(n).padStart(2, '0');
  return 'douglas-papers-' + now.getFullYear() + '-' + p(now.getMonth() + 1) + '-' + p(now.getDate()) + '.md';
}
