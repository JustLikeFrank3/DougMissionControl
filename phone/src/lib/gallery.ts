/* gallery.ts — the PhotoLab gallery on the phone: the pictures Douglas made,
   kept, and what is known about how each was made. The pure part; the page
   is PhotoLabPage in cards/Gallery.tsx.

   Everything goes through node1's /api/douglas/gallery on the owner's
   credential, the same operations as the panel's PHOTOLAB tab, and a
   picture's bytes come from /api/douglas/gallery/image.

   Nothing that arrives is taken on trust: an artwork without an id that
   could be sent back is left out, and every other field is made what it
   should be or left empty. What was not recorded about a picture is said to
   be "not recorded", in those words: never a blank, a zero, or a guess. */

export type Art = {
  id: string; at: number | null; registered: number | null; kind: string; bytes: number | null;
  width: number | null; height: number | null; title: string; caption: string; favorite: boolean;
  featured: boolean; deleted: boolean; audience: string; origin: string; thumb: boolean;
  collections: CollectionId[]; pids: string[];
};

/** A collection's id, kept as the gallery gave it (a word or a number), so
    that it goes back exactly as it came. */
export type CollectionId = string | number;

/** How a picture was made. Each field is null when it was not recorded. */
export type ArtMeta = {
  prompt_original: string | null; prompt_effective: string | null; model: string | null; seed: string | null;
  size: string | null; steps: number | null; guidance: number | null; backend: string | null;
  device: string | null; decision: string | null; fallback: string | null; queue_s: number | null;
  load_s: number | null; infer_s: number | null; total_s: number | null; conversation: string | null;
  line: string | null; parent: string | null; source: string | null;
};

export type Collection = { id: CollectionId; name: string; count: number; system: boolean };
export type GalleryStats = {
  count: number | null; favorites: number | null; deleted: number | null; bytes: number | null; newest: number | null;
};
export type GalleryList = {
  total: number; items: Art[]; collections: Collection[]; featured: Art | null; stats: GalleryStats;
};

export const NOT_RECORDED = 'not recorded';
export const NO_ANSWER = 'Douglas did not answer.';

export type Sort = 'newest' | 'oldest' | 'largest' | 'title';
export const SORTS: [Sort, string][] = [['newest', 'NEWEST'], ['oldest', 'OLDEST'], ['largest', 'LARGEST'], ['title', 'TITLE']];

/* ── what arrives, made what it should be ───────────────────────────────── */

// An artwork's id, as the gallery makes them: "g-" and the first sixteen hex
// digits of the picture's sha256. Only one of these is ever sent back, or
// put in an address.
const ART_ID = /^g-[0-9a-f]{16}$/;
export const isArtId = (s: unknown): s is string => typeof s === 'string' && ART_ID.test(s);

// A collection's id: a short word or a number, as the gallery gives it.
const COLLECTION_ID = /^[A-Za-z0-9_-]{1,64}$/;
const collectionId = (v: unknown): CollectionId =>
  typeof v === 'number' && isFinite(v) && v >= 0 && Math.floor(v) === v ? v
    : typeof v === 'string' && COLLECTION_ID.test(v) ? v : '';

/** Is this artwork in that collection? */
export function inCollection(a: Art, id: CollectionId): boolean {
  return a.collections.some((c) => String(c) === String(id));
}

const text = (v: unknown, cap: number): string => (typeof v === 'string' ? v.slice(0, cap) : '');

/** A number, or null where there is none: a missing reading is never a zero. */
function numberOf(v: unknown): number | null {
  if (typeof v === 'number') return isFinite(v) ? v : null;
  if (typeof v === 'string' && v.trim() !== '' && isFinite(Number(v))) return Number(v);
  return null;
}

const countOf = (v: unknown): number | null => {
  const n = numberOf(v);
  return n === null || n < 0 ? null : Math.floor(n);
};

/** A time as seconds since 1970, from a number or a written date; null for
    none. */
function whenOf(v: unknown): number | null {
  const n = numberOf(v);
  if (n !== null) return n > 0 ? (n > 1e12 ? n / 1000 : n) : null;
  if (typeof v !== 'string' || !v) return null;
  const ms = Date.parse(v);
  return isFinite(ms) && ms > 0 ? ms / 1000 : null;
}

/** One artwork, or null for anything that is not one. */
function artOf(a: any): Art | null {
  if (!a || typeof a !== 'object' || !isArtId(a.id)) return null;
  const list = <T,>(v: unknown, each: (x: unknown) => T): T[] =>
    (Array.isArray(v) ? v.map(each).filter((x) => x !== '') : []);
  return {
    id: a.id, at: whenOf(a.at), registered: whenOf(a.registered), kind: text(a.kind, 40), bytes: countOf(a.bytes),
    width: countOf(a.width) || null, height: countOf(a.height) || null, title: text(a.title, 120),
    caption: text(a.caption, 500), favorite: a.favorite === true || a.favorite === 1,
    featured: a.featured === true || a.featured === 1, deleted: a.deleted === true || a.deleted === 1,
    audience: text(a.audience, 20), origin: text(a.origin, 20), thumb: a.thumb === true || a.thumb === 1,
    collections: list(a.collections, collectionId),
    pids: list(a.pids, (p) => (typeof p === 'string' && /^p-[0-9a-f]{6,32}$/.test(p) ? p : '')),
  };
}

/** The artworks of a `list` answer, in the order Douglas sent them; anything
    that is not one is left out. */
export function galleryItems(r: any): Art[] {
  const list = r && r.ok && Array.isArray(r.items) ? r.items : [];
  const seen = new Set<string>();
  return list.map(artOf).filter((a: Art | null): a is Art => {
    if (!a || seen.has(a.id)) return false;
    seen.add(a.id);
    return true;
  });
}

/** The one artwork of a `get`, `update`, `collect`, `delete` or `restore`
    answer, or null where Douglas did not send one. */
export function galleryItem(r: any): Art | null {
  return r && r.ok ? artOf(r.item) : null;
}

function collectionOf(c: any): Collection | null {
  const id = c && typeof c === 'object' ? collectionId(c.id) : '';
  const name = id !== '' ? text(c.name, 60).trim() : '';
  return id !== '' && name ? { id, name, count: countOf(c.count) || 0, system: c.system === true || c.system === 1 } : null;
}

/** The collection a `collection_new` answer made, or null. */
export function galleryCollection(r: any): Collection | null {
  return r && r.ok ? collectionOf(r.collection) : null;
}

function statsOf(s: any): GalleryStats {
  const o = s && typeof s === 'object' ? s : {};
  return { count: countOf(o.count), favorites: countOf(o.favorites), deleted: countOf(o.deleted), bytes: countOf(o.bytes),
           newest: whenOf(o.newest) };
}

/** A whole `list` answer, or null where Douglas refused or did not answer.
    The featured artwork is the one he sent, or the one among the items that
    he named. */
export function galleryList(r: any): GalleryList | null {
  if (!r || !r.ok) return null;
  const items = galleryItems(r);
  const collections: Collection[] = (Array.isArray(r.collections) ? r.collections : []).map(collectionOf)
    .filter((c: Collection | null): c is Collection => !!c);
  const featured = artOf(r.featured) || (isArtId(r.featured) ? items.filter((a) => a.id === r.featured)[0] || null : null);
  const total = countOf(r.total);
  return { total: total === null ? items.length : Math.max(total, items.length), items, collections, featured,
           stats: statsOf(r.stats) };
}

/** Why there is nothing: Douglas's own words, or that he did not answer. */
export function refusal(r: any, otherwise: string = NO_ANSWER): string {
  return (r && typeof r.text === 'string' && r.text) || otherwise;
}

/* ── how it was made ────────────────────────────────────────────────────── */

const word = (v: unknown): string | null => {
  if (typeof v === 'number' && isFinite(v)) return String(v);
  return typeof v === 'string' && v.trim() ? v.slice(0, 4000) : null;
};

/** The generation record of a `get` answer's item: each field what it should
    be, or null. */
export function artMeta(m: any): ArtMeta {
  const o = m && typeof m === 'object' ? m : {};
  return {
    prompt_original: word(o.prompt_original), prompt_effective: word(o.prompt_effective), model: word(o.model),
    seed: word(o.seed), size: word(o.size), steps: numberOf(o.steps), guidance: numberOf(o.guidance),
    backend: word(o.backend), device: word(o.device), decision: word(o.decision), fallback: word(o.fallback),
    queue_s: numberOf(o.queue_s), load_s: numberOf(o.load_s), infer_s: numberOf(o.infer_s), total_s: numberOf(o.total_s),
    conversation: word(o.conversation), line: word(o.line), parent: word(o.parent), source: word(o.source),
  };
}

/** Which engine made it, in words. One that is neither is named as it came. */
export function backendName(b: string | null): string {
  return b === 'card' ? 'RTX eGPU (workstation)' : b === 'local' ? "Douglas's own engine" : b || NOT_RECORDED;
}

const said = (v: string | null): string => v || NOT_RECORDED;
const counted = (v: number | null): string => (v === null ? NOT_RECORDED : String(v));
const seconds = (v: number | null): string => (v === null || v < 0 ? NOT_RECORDED : v.toFixed(1) + ' s');

/** Everything known about how a picture was made, a row a field, in one
    order. A field that was not recorded says so. */
export function metaRows(meta: unknown): { k: string; v: string }[] {
  const m = artMeta(meta);
  return [
    { k: 'ORIGINAL PROMPT', v: said(m.prompt_original) },
    { k: 'EFFECTIVE PROMPT', v: said(m.prompt_effective) },
    { k: 'MODEL', v: said(m.model) },
    { k: 'SEED', v: said(m.seed) },
    { k: 'SIZE', v: said(m.size) },
    { k: 'STEPS', v: counted(m.steps) },
    { k: 'GUIDANCE', v: counted(m.guidance) },
    { k: 'BACKEND', v: backendName(m.backend) },
    { k: 'DEVICE', v: said(m.device) },
    { k: 'DECISION', v: said(m.decision) },
    { k: 'FALLBACK REASON', v: said(m.fallback) },
    { k: 'QUEUE', v: seconds(m.queue_s) },
    { k: 'MODEL LOAD', v: seconds(m.load_s) },
    { k: 'INFERENCE', v: seconds(m.infer_s) },
    { k: 'TOTAL', v: seconds(m.total_s) },
    { k: 'CONVERSATION', v: said(m.conversation) },
    { k: 'LINE', v: said(m.line) },
  ];
}

/** What is said over a record that was put together afterwards, so that
    nobody takes it for one written at the time. '' for one that was. */
export function recoveredNote(meta: unknown): string {
  return artMeta(meta).source === 'recovered'
    ? 'This record was recovered afterwards from what was still on Douglas. What was never written down is shown as not recorded.'
    : '';
}

/* ── the words beside a picture ─────────────────────────────────────────── */

/** Its title; without one, the first words of its caption; without either,
    "Untitled". */
export function artTitle(a: { title?: unknown; caption?: unknown } | null | undefined): string {
  const title = a && typeof a.title === 'string' ? a.title.trim() : '';
  if (title) return title;
  const words = (a && typeof a.caption === 'string' ? a.caption.trim() : '').split(/\s+/).filter((w) => w);
  if (!words.length) return 'Untitled';
  const first = words.slice(0, 6).join(' ');
  const cut = first.length > 48 ? first.slice(0, 48).trimEnd() : first;
  return cut + (words.length > 6 || cut !== first ? '…' : '');
}

/** When it was made, as a date and a time, or that this was not recorded. */
export function artWhen(a: { at?: unknown } | null | undefined): string {
  const at = a ? whenOf(a.at) : null;
  if (at === null) return 'date ' + NOT_RECORDED;
  const d = new Date(at * 1000);
  const p = (n: number) => String(n).padStart(2, '0');
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
}

/** Its dimensions and the size of its file, as far as they are known. */
export function artSize(a: Art): string {
  const dims = a.width && a.height ? a.width + ' × ' + a.height : 'dimensions ' + NOT_RECORDED;
  const b = a.bytes;
  const size = b === null ? 'size ' + NOT_RECORDED
    : b >= 1048576 ? (b / 1048576).toFixed(1) + ' MB' : b >= 1024 ? Math.round(b / 1024) + ' KB' : b + ' B';
  return dims + ' · ' + size;
}

/** What kind of file it is, for the share sheet: PNG where it says so, and
    JPEG otherwise, which is what Douglas's engines write. */
export function artMime(a: { kind?: unknown } | null | undefined): 'image/png' | 'image/jpeg' {
  return a && typeof a.kind === 'string' && /png/i.test(a.kind) ? 'image/png' : 'image/jpeg';
}

/** The width of a picture over its height, for the space it is hung in; a
    square where its dimensions were not recorded. */
export function artAspect(a: Art): number {
  const r = a.width && a.height ? a.width / a.height : 1;
  return Math.min(3, Math.max(1 / 3, r));
}

/* ── what is asked ──────────────────────────────────────────────────────── */

export type ListState = {
  q?: unknown; sort?: unknown; limit?: unknown; offset?: unknown; collection?: unknown; favorites?: unknown;
  deleted?: unknown;
};

export const PAGE = 60;

/** The body of a `list`: the search trimmed and capped, a sort only from the
    four there are, a page of 1 to 200, and only the switches that are on. */
export function listBody(st: ListState | null | undefined): Record<string, unknown> {
  const s = st || {};
  const q = typeof s.q === 'string' ? s.q.trim().slice(0, 200) : '';
  const limit = numberOf(s.limit), offset = numberOf(s.offset);
  const collection = collectionId(s.collection);
  const body: Record<string, unknown> = {
    op: 'list',
    sort: SORTS.some(([k]) => k === s.sort) ? s.sort : 'newest',
    limit: limit === null ? PAGE : Math.min(200, Math.max(1, Math.floor(limit))),
    offset: offset === null ? 0 : Math.max(0, Math.floor(offset)),
  };
  if (q) body.q = q;
  if (collection !== '') body.collection = collection;
  if (s.favorites === true) body.favorites = true;
  if (s.deleted === true) body.deleted = true;
  return body;
}

/** A name for a new collection as it can be sent: trimmed, on one line, sixty
    characters at most. '' for none. */
export function collectionName(name: unknown): string {
  return typeof name === 'string' ? name.replace(/\s+/g, ' ').trim().slice(0, 60).trim() : '';
}

/** The name the picture is saved under: photolab-<id>.jpg or .png, and
    nothing in it that a file name cannot hold. */
export function downloadName(a: { id?: unknown; kind?: unknown } | null | undefined): string {
  const ext = artMime(a) === 'image/png' ? 'png' : 'jpg';
  return 'photolab-' + (a && isArtId(a.id) ? a.id : 'artwork') + '.' + ext;
}

/** Where a picture's bytes are, on node1: the smaller copy or the original.
    '' for an id that is not one, so that nothing else is ever put in an
    address. */
export function imagePath(id: unknown, size: 'thumb' | 'full'): string {
  if (!isArtId(id)) return '';
  return '/api/douglas/gallery/image?id=' + id + '&size=' + (size === 'thumb' ? 'thumb' : 'full');
}

/** The picture shown in the grid: the smaller copy where there is one. */
export function tilePath(a: Art): string {
  return imagePath(a.id, a.thumb ? 'thumb' : 'full');
}

/* ── the menu ───────────────────────────────────────────────────────────── */

/** What the menu, and the head of the page, say of the gallery: how many
    pictures are kept, and how many are waiting to be handed in. '' where
    there is nothing to say. */
export function galleryPill(stats: unknown): string {
  const o = (stats && typeof stats === 'object' ? stats : {}) as Record<string, unknown>;
  if (o.ok === false) return 'NOT ANSWERING';
  const count = countOf(o.count), pending = countOf(o.pending);
  const parts: string[] = [];
  if (count !== null) parts.push(count + ' KEPT');
  if (pending) parts.push(pending + ' WAITING');
  return parts.join(' · ');
}

/** The colour of that: red for a gallery that is not answering, amber while
    pictures wait to be handed in. */
export function galleryTone(stats: unknown): '' | 'busy' | 'bad' {
  const o = (stats && typeof stats === 'object' ? stats : {}) as Record<string, unknown>;
  return o.ok === false ? 'bad' : countOf(o.pending) ? 'busy' : '';
}
