/* papers.ts — the Douglas Papers on the phone: what Douglas and ChatGPT
   said to each other, his journal about it, and the transcript to export.
   The pure part; the card is PapersCard in cards/Owner.tsx. Everything goes
   through node1's /api/douglas/conversation on the owner's credential,
   the same three operations as the panel's "Douglas Papers". */

export type Entry = { id: string; at: number; text: string; conversation: string };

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
                                 conversation: typeof e.conversation === 'string' ? e.conversation : '' }));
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
