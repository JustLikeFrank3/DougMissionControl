/* PhotoLab on the panel and the phone page (pi/deck-ui/js/gallery.js): what
   it makes of the gallery's answers before anything is drawn, and then the
   view itself, in a stand-in for the page. Run with
   `node tests/test_gallery_ui.mjs` (tests/test_deck_ui.sh runs it).

   The server is not here: every answer is a stand-in written to the contract
   in docs/agent/photolab-gallery.md. The page's document is a stand-in too,
   as in test_owner_conversation_ui.mjs: it keeps what was put where, and
   nothing of how a browser lays it out. */

import assert from 'node:assert/strict';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';

const here = path.dirname(fileURLToPath(import.meta.url));

class El {
  constructor(tag) {
    this.tag = tag; this.children = []; this.dataset = {}; this.listeners = {}; this.attrs = {};
    this.className = ''; this.hidden = false; this.parent = null; this.clicked = 0;
    this._text = '';
    const el = this;
    const names = () => new Set(el.className.split(' ').filter(Boolean));
    const put = set => { el.className = [...set].join(' '); };
    this.classList = {
      contains: n => names().has(n),
      add(n) { const s = names(); s.add(n); put(s); },
      remove(n) { const s = names(); s.delete(n); put(s); },
      toggle(n, on) { const s = names(); (on === undefined ? !s.has(n) : on) ? s.add(n) : s.delete(n); put(s); },
    };
  }
  set innerHTML(v) { throw new Error('innerHTML was set: every string goes in as text'); }
  get textContent() { return this._text + this.children.map(c => c.textContent).join(''); }
  set textContent(v) { this.children = []; this._text = String(v); }
  get parentNode() { return this.parent; }
  appendChild(k) { if (k.parent) k.parent.removeChild(k); k.parent = this; this.children.push(k); return k; }
  append(...kids) { kids.forEach(k => this.appendChild(k)); }
  removeChild(k) { this.children = this.children.filter(c => c !== k); k.parent = null; return k; }
  replaceChildren(...kids) { this.children.forEach(c => { c.parent = null; }); this.children = []; this._text = ''; this.append(...kids); }
  setAttribute(k, v) { this.attrs[k] = v; }
  addEventListener(name, fn) { (this.listeners[name] ||= []).push(fn); }
  fire(name, ev = {}) { (this.listeners[name] || []).forEach(fn => fn({preventDefault() {}, ...ev})); }
  click() { this.clicked++; this.fire('click'); }
  find(test, out = []) {
    for (const k of this.children) { if (test(k)) out.push(k); k.find(test, out); }
    return out;
  }
  querySelector(sel) { return this.find(e => e.classList.contains(sel.slice(1)))[0] || null; }
  get style() { return this._style ||= {}; }
}
// The document keeps its listeners and a body, for what is laid over the whole page.
const doc = globalThis.document = { hidden: false, createElement: tag => new El(tag), body: new El('body'), listeners: {},
  addEventListener(name, fn) { (this.listeners[name] ||= []).push(fn); },
  removeEventListener(name, fn) { this.listeners[name] = (this.listeners[name] || []).filter(f => f !== fn); },
  fire(name, ev = {}) { (this.listeners[name] || []).slice().forEach(fn => fn(ev)); } };
const made = [], revoked = [];
URL.createObjectURL = blob => { made.push(blob); return 'blob:art-' + made.length; };
URL.revokeObjectURL = url => revoked.push(url);
// A hold, without waiting for it: the test moves the clock and runs the frame.
let clock = 0, frames = [];
globalThis.performance = { now: () => clock };
globalThis.requestAnimationFrame = fn => { frames.push(fn); return frames.length; };
globalThis.cancelAnimationFrame = () => { frames = []; };

const UI = path.join(here, '..', 'pi', 'deck-ui', 'js');
const gl = await import(pathToFileURL(path.join(UI, 'gallery.js')));
const { HOLD_MS } = await import(pathToFileURL(path.join(UI, 'ui.js')));

let passed = 0;
const failures = [];
async function test(name, fn) {
  try { await fn(); passed++; } catch (e) { failures.push(name + '\n     ' + e.message); }
}
const settle = async () => { for (let i = 0; i < 6; i++) await new Promise(r => setTimeout(r, 0)); };

const A = 'g-0123456789abcdef', B = 'g-fedcba9876543210', C = 'g-00000000000000aa';
const NOW = 1_797_000_000;
const item = (id, more = {}) => ({
  id, at: NOW - 3600, registered: NOW - 3500, kind: 'image/jpeg', bytes: 345678, width: 1024, height: 768,
  title: '', caption: '', favorite: false, featured: false, deleted: false, audience: 'owner', origin: 'draw',
  thumb: true, collections: [], pids: ['p-0123456789ab'], ...more });

/* ── the pure part ──────────────────────────────────────────────────────── */

const FIELDS = ['prompt_original', 'prompt_effective', 'model', 'seed', 'size', 'steps', 'guidance', 'backend', 'device',
                'decision', 'fallback', 'queue_s', 'load_s', 'infer_s', 'total_s', 'conversation', 'line', 'parent', 'source'];
const FULL = { prompt_original: 'a lighthouse at dusk', prompt_effective: 'A lighthouse at dusk, oil on canvas', model: 'flux-schnell',
               seed: 0, size: '1024x768', steps: 4, guidance: 3.5, backend: 'card', device: 'cuda:0', decision: 'card',
               fallback: 'the card was busy', queue_s: 0, load_s: 12.34, infer_s: 3.21, total_s: 123.4,
               conversation: 'c-1', line: 'phone', parent: B, source: 'recorded' };

await test('metaRows has a row for every field, in words a person reads', () => {
  const rows = Object.fromEntries(gl.metaRows(FULL, item(A)));
  assert.equal(rows['original prompt'], 'a lighthouse at dusk');
  assert.equal(rows['effective prompt'], 'A lighthouse at dusk, oil on canvas');
  assert.equal(rows['made at'], gl.fmtStamp(NOW - 3600));
  assert.equal(rows['model'], 'flux-schnell');
  assert.equal(rows['seed'], '0', 'a seed of nought is a seed, and is shown');
  assert.equal(rows['size'], '1024x768');
  assert.equal(rows['steps'], '4');
  assert.equal(rows['guidance'], '3.5');
  assert.equal(rows['backend'], 'RTX eGPU (workstation)');
  assert.equal(rows['device'], 'cuda:0');
  assert.equal(rows['decision'], 'card');
  assert.equal(rows['fallback reason'], 'the card was busy');
  assert.equal(rows['queue time'], '0.0 s', 'no wait at all was measured, and is not "not recorded"');
  assert.equal(rows['model load time'], '12.3 s');
  assert.equal(rows['inference time'], '3.2 s');
  assert.equal(rows['total time'], '123 s');
  assert.equal(rows['conversation'], 'c-1');
  assert.equal(rows['line'], 'phone');
  assert.equal(rows['made from'], B);
  assert.equal(rows['source'], 'recorded');
  assert.equal(gl.metaRows(FULL, item(A)).length, 20);
});

await test('every field that is null or absent reads "not recorded", one at a time and all at once', () => {
  for (const f of FIELDS) {
    for (const gone of [null, undefined, '', '   ', NaN]) {
      const rows = gl.metaRows({ ...FULL, [f]: gone }, item(A));
      const missing = rows.filter(r => r[1] === 'not recorded');
      assert.equal(missing.length, 1, f + ' as ' + String(gone) + ': exactly its own row says so');
    }
    const absent = { ...FULL }; delete absent[f];
    assert.equal(gl.metaRows(absent, item(A)).filter(r => r[1] === 'not recorded').length, 1, f + ' absent');
  }
  for (const none of [null, undefined, {}, 'junk', 7]) {
    const rows = gl.metaRows(none, null);
    assert.equal(rows.length, 20);
    assert.ok(rows.every(r => r[1] === 'not recorded'), 'no record at all: every row says so');
  }
  assert.equal(Object.fromEntries(gl.metaRows(FULL, item(A, { at: null })))['made at'], 'not recorded');
  for (const r of gl.metaRows({}, null)) assert.ok(!/^(|0|—|-|null|undefined|NaN)$/.test(r[1]), r[0]);
});

await test('a value of the wrong kind is not shown as if it were recorded', () => {
  const rows = Object.fromEntries(gl.metaRows({ model: { a: 1 }, steps: true, queue_s: '4', total_s: -1, seed: [] }, null));
  for (const k of ['model', 'steps', 'queue time', 'total time', 'seed']) assert.equal(rows[k], 'not recorded', k);
  assert.equal(Object.fromEntries(gl.metaRows({ size: [1024, 768] }, null)).size, '1024 × 768');
});

await test('backendName says which engine, and never invents one', () => {
  assert.equal(gl.backendName('card'), 'RTX eGPU (workstation)');
  assert.equal(gl.backendName('local'), 'Douglas’s own engine');
  assert.equal(gl.backendName(null), 'not recorded');
  assert.equal(gl.backendName(undefined), 'not recorded');
  assert.equal(gl.backendName(''), 'not recorded');
  assert.equal(gl.backendName('elsewhere'), 'elsewhere', 'one this screen does not know is shown as it was recorded');
});

await test('artTitle is the title, else how the caption begins, else Untitled', () => {
  assert.equal(gl.artTitle({ title: ' The Barn ', caption: 'x' }), 'The Barn');
  assert.equal(gl.artTitle({ title: '', caption: 'A red barn in snow' }), 'A red barn in snow');
  assert.equal(gl.artTitle({ caption: 'Old Man Doug at his procurement desk, again and again' }), 'Old Man Doug at his procurement…');
  assert.equal(gl.artTitle({ title: '  ', caption: '' }), 'Untitled');
  assert.equal(gl.artTitle({}), 'Untitled');
  assert.equal(gl.artTitle(null), 'Untitled');
  assert.equal(gl.artTitle({ title: 7, caption: {} }), 'Untitled');
});

await test('artWhen is how long ago for two days, then the day, and says when it is not known', () => {
  assert.equal(gl.artWhen({ at: NOW - 30 }, NOW), '30 s ago');
  assert.equal(gl.artWhen({ at: NOW - 7200 }, NOW), '2 h 0 m ago');
  assert.equal(gl.artWhen({ at: NOW - 86400 * 5 }, NOW), gl.fmtStamp(NOW - 86400 * 5).slice(0, 10));
  assert.match(gl.artWhen({ at: NOW - 86400 * 5 }, NOW), /^\d{4}-\d\d-\d\d$/);
  assert.equal(gl.artWhen({ at: null }, NOW), 'date not recorded');
  assert.equal(gl.artWhen({}, NOW), 'date not recorded');
  assert.equal(gl.artWhen({ at: 0 }, NOW), 'date not recorded', 'nought is not a date');
  assert.equal(gl.artWhen(null, NOW), 'date not recorded');
});

await test('listBody asks only for what the contract allows', () => {
  assert.deepEqual(gl.listBody({}), { op: 'list', sort: 'newest', limit: 60, offset: 0 });
  assert.deepEqual(gl.listBody(null), { op: 'list', sort: 'newest', limit: 60, offset: 0 });
  assert.equal(gl.listBody({ q: '  barn  ' }).q, 'barn');
  assert.ok(!('q' in gl.listBody({ q: '   ' })));
  assert.equal(gl.listBody({ q: 'x'.repeat(500) }).q.length, 200);
  for (const s of ['newest', 'oldest', 'largest', 'title']) assert.equal(gl.listBody({ sort: s }).sort, s);
  for (const s of ['random', '', null, 'title; drop', 7]) assert.equal(gl.listBody({ sort: s }).sort, 'newest');
  assert.equal(gl.listBody({ limit: 0 }).limit, 1);
  assert.equal(gl.listBody({ limit: -5 }).limit, 1);
  assert.equal(gl.listBody({ limit: 9999 }).limit, 200);
  assert.equal(gl.listBody({ limit: 80.7 }).limit, 80);
  assert.equal(gl.listBody({ limit: 'many' }).limit, 60);
  assert.equal(gl.listBody({ offset: -3 }).offset, 0);
  assert.equal(gl.listBody({ offset: 120 }).offset, 120);
  assert.equal(gl.listBody({ offset: 'x' }).offset, 0);
  assert.deepEqual(gl.listBody({ favorites: true, collection: 3 }), { op: 'list', sort: 'newest', limit: 60, offset: 0, favorites: true, collection: 3 });
  assert.ok(!('favorites' in gl.listBody({ favorites: 'yes' })), 'only a true is a yes');
  assert.ok(!('collection' in gl.listBody({ collection: null })));
  assert.ok(!('collection' in gl.listBody({ collection: {} })));
  assert.deepEqual(gl.listBody({ deleted: true, favorites: true, collection: 'c1' }), { op: 'list', sort: 'newest', limit: 60, offset: 0, deleted: true },
    'the deleted are looked at on their own');
});

await test('safeItems keeps artworks and drops everything else', () => {
  const junk = [null, 7, 'g-0123456789abcdef', [], {}, { id: 'p-0123456789ab' }, { id: 'g-0123456789ABCDEF' }, { id: 'g-0123456789abcde' },
                { id: 'g-0123456789abcdef0' }, { id: 'g-0123456789abcdef<img>' }, { id: ['g-0123456789abcdef'] }, { id: '../g-0123456789abcdef' }];
  assert.deepEqual(gl.safeItems({ items: junk }), []);
  for (const none of [null, undefined, {}, { items: 'x' }, { items: { 0: item(A) } }, 'x']) assert.deepEqual(gl.safeItems(none), []);
  const got = gl.safeItems({ items: [item(A), ...junk, item(B), item(A, { title: 'again' })] });
  assert.deepEqual(got.map(i => i.id), [A, B], 'in order, each once');
});

await test('safeItem makes every field what it should be', () => {
  const it = gl.safeItem({ id: A, at: 'soon', registered: -1, kind: 9, bytes: '12', width: 0, height: -4, title: { toString() { return '<b>'; } },
                           caption: ['x'], favorite: 'true', featured: 1, deleted: 'no', thumb: {}, audience: null, origin: 5,
                           collections: [1, 'c2', null, {}, ''], pids: ['p-0123456789ab', 'p-xyz', 7, '<script>'], meta: 'junk' });
  assert.deepEqual(it, { id: A, at: null, registered: null, kind: '', bytes: null, width: null, height: null, title: '', caption: '',
                         favorite: false, featured: false, deleted: false, thumb: false, vector: false, audience: '', origin: '',
                         collections: [1, 'c2'], pids: ['p-0123456789ab'], meta: null });
  const long = gl.safeItem(item(A, { title: 't'.repeat(999), caption: 'c'.repeat(999), meta: { model: 'm' } }));
  assert.equal(long.title.length, 120);
  assert.equal(long.caption.length, 500);
  assert.deepEqual(long.meta, { model: 'm' });
  assert.equal(gl.safeItem(item(A, { at: '2026-12-18T05:17:00Z' })).at, Date.parse('2026-12-18T05:17:00Z') / 1000, 'a written date is read');
  assert.equal(gl.safeItem(item(A, { meta: [1] })).meta, null);
  assert.equal(gl.safeItem(null), null);
});

await test('safeItem says vector only for a true', () => {
  assert.equal(gl.safeItem(item(A, { vector: true })).vector, true);
  for (const no of [false, 'true', 1, {}, [true], null, undefined]) assert.equal(gl.safeItem(item(A, { vector: no })).vector, false, String(no));
});

await test('a vector artwork has rows for its canvas and its source, and no other artwork has them', () => {
  const rows = gl.metaRows({ ...FULL, canvas: '3840x2160', vector_bytes: 48213 }, item(A));
  assert.equal(rows.length, 22);
  assert.deepEqual(rows.slice(5, 8), [['size', '1024x768'], ['canvas', '3840x2160'], ['SVG source', '47.1 KB']]);
  assert.equal(Object.fromEntries(gl.metaRows({ canvas: [3840, 2160] }, null)).canvas, '3840 × 2160');
  for (const none of [null, '', '  ', {}, -3, NaN, [3840]]) {
    const r = gl.metaRows({ ...FULL, canvas: none, vector_bytes: none }, item(A));
    assert.equal(r.length, 20, String(none) + ': no row, not "not recorded"');
  }
});

await test('safeCollections keeps what is a collection', () => {
  assert.deepEqual(gl.safeCollections({ collections: [
    { id: 1, name: 'Fleet Portraits', count: 3, system: true }, { id: 'c2', name: ' Boats ', count: '2' },
    { id: null, name: 'x' }, { id: 3, name: '' }, { id: 4 }, null, 'x', { id: 5, name: 'n'.repeat(99), count: -1, system: 'yes' }] }),
    [{ id: 1, name: 'Fleet Portraits', count: 3, system: true }, { id: 'c2', name: 'Boats', count: null, system: false },
     { id: 5, name: 'n'.repeat(60), count: null, system: false }]);
  assert.deepEqual(gl.safeCollections(null), []);
  assert.deepEqual(gl.safeCollections({ collections: {} }), []);
});

await test('downloadName is photolab-<id> with the picture\'s own ending', () => {
  assert.equal(gl.downloadName({ id: A, kind: 'image/jpeg' }), 'photolab-' + A + '.jpg');
  assert.equal(gl.downloadName({ id: A, kind: 'jpg' }), 'photolab-' + A + '.jpg');
  assert.equal(gl.downloadName({ id: A, kind: 'image/png' }), 'photolab-' + A + '.png');
  assert.equal(gl.downloadName({ id: A, kind: 'PNG' }), 'photolab-' + A + '.png');
  assert.equal(gl.downloadName({ id: A }), 'photolab-' + A + '.jpg');
  assert.equal(gl.downloadName({ id: '../../etc/passwd', kind: 'png' }), 'photolab-artwork.png', 'an id that is not one names no file');
  assert.equal(gl.downloadName(null), 'photolab-artwork.jpg');
  assert.equal(gl.downloadName({ id: A, kind: 'image/png' }, 'full'), 'photolab-' + A + '.png');
  assert.equal(gl.downloadName({ id: A, kind: 'image/png' }, 'svg'), 'photolab-' + A + '.svg');
  assert.equal(gl.downloadName({ id: A, kind: 'image/jpeg' }, '4k'), 'photolab-' + A + '-4k.png');
  assert.equal(gl.downloadName({ id: '<svg onload=x>' }, 'svg'), 'photolab-artwork.svg');
});

await test('statsLine says what the gallery said, and leaves out what it did not', () => {
  assert.equal(gl.statsLine({ count: 8, bytes: 3 * 1024 * 1024, made_24h: 2, card: 5, card_s: 31.2, local: 1, local_s: null, unrecorded: 2 }),
    '8 kept, ' + '3.0 MB' + ' · 2 made in the last day · RTX eGPU 5 (about 31 s each) · Douglas’s own engine 1 · 2 with no engine recorded');
  assert.equal(gl.statsLine({ count: 0 }), '0 kept');
  for (const none of [null, undefined, {}, 'x', { count: 'many', card: -1, made_24h: NaN }]) assert.equal(gl.statsLine(none), '');
});

await test('galleryCount is the number kept, and nothing where that is not known', () => {
  assert.equal(gl.galleryCount({ count: 8 }), '8');
  assert.equal(gl.galleryCount({ count: 0 }), '0', 'an empty gallery is known to be empty');
  for (const none of [null, undefined, {}, { count: null }, { count: '8' }, { count: -1 }, { count: NaN }, 'x']) assert.equal(gl.galleryCount(none), '');
});

await test('artLine says when, how large and what kind, and leaves out what is not known', () => {
  assert.equal(gl.artLine(gl.safeItem(item(A)), NOW), '60 m ago · 1024 × 768 · 338 KB · draw');
  assert.equal(gl.artLine(gl.safeItem({ id: A }), NOW), 'date not recorded');
});

/* ── the view, in a stand-in page ───────────────────────────────────────── */

const JPEG = () => new Blob([new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 1, 2, 3])], { type: 'image/jpeg' });

function page(setup = {}) {
  made.length = 0; revoked.length = 0;
  const asked = [], fetched = [];
  const world = {
    items: setup.items || [item(A, { title: 'Douglas painting in his studio', featured: true, collections: [1] }),
                           item(B, { caption: 'A red barn in snow', favorite: true }), item(C, { kind: 'image/png' })],
    collections: [{ id: 1, name: 'Fleet Portraits', count: 1, system: true }, { id: 2, name: 'Boats', count: 0, system: false }],
    meta: setup.meta || { ...Object.fromEntries(FIELDS.map(f => [f, null])), prompt_original: 'paint yourself painting', backend: 'card', source: 'recovered' },
    answer: setup.answer,                       // what every question is answered with, when the test says
    image: setup.image,
  };
  const request = async body => {
    asked.push(body);
    if (world.answer !== undefined) return typeof world.answer === 'function' ? world.answer(body) : world.answer;
    const live = world.items.filter(i => !i.deleted), find = id => world.items.find(i => i.id === id);
    const stats = { count: live.length, favorites: live.filter(i => i.favorite).length, deleted: world.items.length - live.length, bytes: 1, newest: NOW };
    if (body.op === 'stats') return { ok: true, stats, health: { ok: true } };
    if (body.op === 'list') {
      let items = world.items.filter(i => !!i.deleted === !!body.deleted);
      if (body.favorites) items = items.filter(i => i.favorite);
      if (body.collection != null) items = items.filter(i => i.collections.includes(body.collection));
      if (body.q) items = items.filter(i => (i.title + i.caption).toLowerCase().includes(body.q.toLowerCase()));
      return { ok: true, total: items.length, items: items.slice(body.offset, body.offset + body.limit), collections: world.collections,
               featured: live.find(i => i.featured) || null, stats };
    }
    const it = find(body.id);
    if (body.op === 'collection_new') { world.collections.push({ id: 9, name: body.name, count: 0, system: false }); return { ok: true, collection: world.collections.at(-1) }; }
    if (!it) return { ok: false, text: 'That artwork is not in the gallery.' };
    if (body.op === 'get') return { ok: true, item: { ...it, meta: world.meta } };
    if (body.op === 'update') { for (const k of ['title', 'caption', 'favorite', 'featured']) if (k in body) it[k] = body[k]; return { ok: true, item: { ...it } }; }
    if (body.op === 'collect') { it.collections = it.collections.filter(c => c !== body.collection).concat(body.on ? [body.collection] : []); return { ok: true, item: { ...it } }; }
    if (body.op === 'delete') { it.deleted = true; return { ok: true, item: { ...it } }; }
    if (body.op === 'restore') { it.deleted = false; return { ok: true, item: { ...it } }; }
    if (body.op === 'purge') { if (body.confirm !== true) return { ok: false, text: 'Not confirmed.' }; world.items = world.items.filter(i => i !== it); return { ok: true }; }
    return { ok: false, text: 'No such op.' };
  };
  const image = async (id, size) => { fetched.push(id + '|' + size); return world.image ? world.image(id, size) : JPEG(); };
  const host = new El('div'), pill = new El('span'), typed = [];
  const opts = { request, image, count: pill, compact: !!setup.compact };
  if (setup.type !== false) opts.type = (title, text, save) => { typed.push([title, text]); if (setup.type) save(setup.type(title, text)); };
  const view = gl.galleryView(host, opts);
  const by = cls => host.find(e => e.classList.contains(cls));
  // With an artwork open, the buttons meant are its own: the grid's are behind it.
  const button = words => (host.classList.contains('viewing') ? by('gl-view')[0] : host)
    .find(e => e.tag === 'button' && e.textContent.startsWith(words))[0];
  return { view, host, pill, asked, fetched, typed, world, by, button,
           ops: () => asked.map(b => b.op), last: () => asked.at(-1),
           tiles: () => by('gl-tile'),
           open: async n => { by('gl-tile')[n].click(); await settle(); },
           tap: async words => { const b = button(words); assert.ok(b, 'there is a ' + words + ' button'); b.click(); await settle(); },
           note: () => by('mem-note')[0].textContent,
           rows: () => Object.fromEntries(by('gl-mrow').map(r => [r.children[0].textContent, r.children[1].textContent])) };
}

await test('the gallery shows the featured artwork hung at the top, and a tile for each', async () => {
  const p = page();
  await p.view.refresh(); await settle();
  assert.deepEqual(p.asked[0], { op: 'list', sort: 'newest', limit: 60, offset: 0 });
  const feat = p.by('gl-feat');
  assert.equal(feat.length, 1);
  assert.equal(feat[0].find(e => e.classList.contains('gl-tag'))[0].textContent, 'FEATURED');
  assert.equal(feat[0].find(e => e.classList.contains('gl-wl-t'))[0].textContent, 'Douglas painting in his studio');
  assert.equal(p.tiles().length, 3);
  assert.deepEqual(p.tiles().map(t => t.find(e => e.classList.contains('gl-cap-t'))[0].textContent),
    ['Douglas painting in his studio', 'A red barn in snow', 'Untitled']);
  assert.match(p.tiles()[1].textContent, /FAVORITE/);
  assert.equal(p.pill.textContent, '3');
  assert.ok(p.host.classList.contains('glv'));
});

await test('pictures are fetched as bytes through the owner\'s channel and shown from object URLs, each once', async () => {
  const p = page();
  await p.view.refresh(); await settle();
  assert.deepEqual([...p.fetched].sort(), [A + '|full', A + '|thumb', B + '|thumb', C + '|thumb'].sort(),
    'the panel hangs the featured one whole, and a thumbnail a tile');
  const imgs = p.host.find(e => e.tag === 'img');
  assert.equal(imgs.length, 4);
  for (const i of imgs) assert.match(i.src, /^blob:art-\d+$/, 'never an address the credential cannot go with');
  assert.equal(made.length, 4);
  await p.view.refresh(); await settle();
  p.world.items[1].title = 'The Barn';                       // something changed: the grid is drawn again
  await p.view.refresh(); await settle();
  assert.equal(p.fetched.length, 4, 'drawn again from what is kept, not fetched again');
  assert.equal(p.tiles()[1].find(e => e.tag === 'img')[0].src.slice(0, 9), 'blob:art-');
  assert.equal(revoked.length, 0);
});

await test('a tile that leaves the grid lets go of its picture, and closing lets go of them all', async () => {
  const p = page();
  await p.view.refresh(); await settle();
  p.world.items = p.world.items.filter(i => i.id !== C);
  await p.view.refresh(); await settle();
  assert.equal(revoked.length, 1, 'the one that left');
  p.view.close();
  assert.equal(revoked.length, 4, 'and the rest when the view is closed');
  assert.equal(new Set(revoked).size, 4);
  assert.equal(p.tiles().length, 0);
  await p.view.refresh(); await settle();
  assert.equal(p.tiles().length, 2, 'opened again, it is read and fetched again');
  assert.equal(p.fetched.length, 7);
});

await test('a picture that arrives after the view was closed is never made into a URL', async () => {
  let release;
  const held = new Promise(r => { release = r; });
  const p = page({ image: async () => { await held; return JPEG(); } });
  await p.view.refresh(); await settle();
  p.view.close();
  release(); await settle();
  assert.equal(made.length, 0);
});

await test('what is not a picture is not shown as one', async () => {
  const p = page({ image: async id => id === B ? null : id === C ? new Blob(['<html>'], { type: 'text/html' }) : JPEG() });
  await p.view.refresh(); await settle();
  const imgs = p.tiles().map(t => t.find(e => e.tag === 'img')[0]);
  assert.match(imgs[0].src, /^blob:/);
  for (const i of [imgs[1], imgs[2]]) { assert.equal(i.src, undefined); assert.equal(i.alt, 'The picture did not load.'); }
});

await test('failures are said in plain words', async () => {
  let p = page({ answer: null });
  await p.view.refresh(); await settle();
  assert.equal(p.by('mem-empty')[0].textContent, 'Douglas did not answer.');
  assert.equal(p.tiles().length, 0);
  p = page({ answer: { ok: false, text: 'Owner sign-in required.' } });
  await p.view.refresh(); await settle();
  assert.equal(p.by('mem-empty')[0].textContent, 'Owner sign-in required.');
  p = page({ answer: () => { throw new Error('the link'); } });
  await p.view.refresh(); await settle();
  assert.equal(p.by('mem-empty')[0].textContent, 'Douglas did not answer.');
  p = page({ items: [] });
  await p.view.refresh(); await settle();
  assert.equal(p.by('mem-empty')[0].textContent, 'No artwork yet. A picture Douglas makes is kept here.');
  assert.equal(p.by('gl-feat').length, 0);
  assert.equal(p.pill.textContent, '0');
});

await test('what was read stays up when a later look fails, and the failure is said', async () => {
  const p = page();
  await p.view.refresh(); await settle();
  p.world.answer = null;
  await p.view.refresh(); await settle();
  assert.equal(p.tiles().length, 3);
  assert.equal(p.note(), 'Douglas did not answer.');
});

await test('a string from the gallery is text, never markup', async () => {
  const evil = '<img src=x onerror=alert(1)>';
  const p = page({ items: [item(A, { title: evil, caption: evil, featured: true })], meta: { prompt_original: evil, source: evil } });
  await p.view.refresh(); await settle();            // the stand-in throws if innerHTML is ever set
  await p.open(0);
  assert.equal(p.by('gl-wl-t').at(-1).textContent, evil);
  assert.equal(p.rows()['original prompt'], evil);
  assert.equal(p.host.find(e => e.tag === 'img').length, 3, 'the banner, the tile and the artwork itself: no element came from a string');
});

await test('search, sort, favorites, a collection and the deleted each ask for their own list', async () => {
  const p = page({ type: () => '  barn ' });
  await p.view.refresh(); await settle();
  p.by('gl-q')[0].click(); await settle();
  assert.deepEqual(p.typed[0], ['SEARCH PHOTOLAB', '']);
  assert.equal(p.last().q, 'barn');
  assert.equal(p.tiles().length, 1);
  const sort = p.by('gl-sort')[0];
  assert.deepEqual(sort.children.map(o => o.value), ['newest', 'oldest', 'largest', 'title']);
  sort.value = 'largest'; sort.fire('change'); await settle();
  assert.equal(p.last().sort, 'largest');
  await p.tap('FAVORITES');
  assert.equal(p.last().favorites, true);
  await p.tap('ALL');
  assert.ok(!('favorites' in p.last()));
  assert.equal(p.button('FLEET PORTRAITS').textContent, 'FLEET PORTRAITS 1');
  await p.tap('FLEET PORTRAITS');
  assert.equal(p.last().collection, 1);
  assert.ok(!p.button('RENAME'), 'a system collection is not the owner\'s to rename or remove');
  await p.tap('BOATS');
  assert.equal(p.last().collection, 2);
  assert.ok(p.button('RENAME') && p.button('HOLD TO REMOVE THE COLLECTION'));
  await p.tap('DELETED');
  assert.deepEqual(p.last(), { op: 'list', q: 'barn', sort: 'largest', limit: 60, offset: 0, deleted: true });
  assert.equal(p.by('mem-empty')[0].textContent, 'Nothing is deleted.');
  assert.equal(p.by('gl-feat').length, 0, 'the featured artwork is not hung over the deleted');
});

await test('typing in the search box waits for the typing to stop', async () => {
  const p = page({ type: false, compact: true });
  await p.view.refresh(); await settle();
  assert.ok(p.host.classList.contains('compact'));
  assert.deepEqual([...p.fetched].sort(), [A + '|thumb', B + '|thumb', C + '|thumb'].sort(), 'the phone hangs the featured one from its thumbnail');
  const box = p.by('gl-q')[0], before = p.asked.length;
  box.value = 'b'; box.fire('input'); box.value = 'barn'; box.fire('input');
  await settle();
  assert.equal(p.asked.length, before, 'not a question a letter');
  await new Promise(r => setTimeout(r, 420)); await settle();
  assert.equal(p.asked.length, before + 1);
  assert.equal(p.last().q, 'barn');
});

await test('a new collection is named and made', async () => {
  const p = page({ type: () => ' Lighthouses ' });
  await p.view.refresh(); await settle();
  await p.tap('+ COLLECTION');
  assert.deepEqual(p.asked.find(b => b.op === 'collection_new'), { op: 'collection_new', name: 'Lighthouses' });
  assert.ok(p.button('LIGHTHOUSES'), 'and is there to pick');
});

await test('an artwork opens whole: the picture in full, its label, and how it was made', async () => {
  const p = page();
  await p.view.refresh(); await settle();
  await p.open(0);
  assert.deepEqual(p.asked.at(-1), { op: 'get', id: A });
  assert.ok(p.host.classList.contains('viewing'));
  const full = p.by('gl-full')[0];
  assert.match(full.src, /^blob:/);
  assert.ok(p.fetched.includes(A + '|full'));
  const rows = p.rows();
  assert.equal(Object.keys(rows).length, 20);
  assert.equal(rows['original prompt'], 'paint yourself painting');
  assert.equal(rows['backend'], 'RTX eGPU (workstation)');
  assert.equal(rows['source'], 'recovered');
  for (const k of ['effective prompt', 'model', 'seed', 'size', 'steps', 'guidance', 'device', 'decision', 'fallback reason',
                   'queue time', 'model load time', 'inference time', 'total time', 'conversation', 'line']) {
    assert.equal(rows[k], 'not recorded', k);
  }
  assert.equal(p.by('gl-recovered')[0].textContent,
    'This artwork was recovered by the import. Only what could still be established is shown.');
  await p.tap('BACK TO THE GALLERY');
  assert.ok(!p.host.classList.contains('viewing'));
  assert.equal(p.by('gl-mrow').length, 0);
});

await test('an artwork recorded at the time has no line about the import', async () => {
  const p = page({ meta: FULL });
  await p.view.refresh(); await settle();
  await p.open(0);
  assert.equal(p.by('gl-recovered').length, 0);
  assert.equal(p.rows()['backend'], 'RTX eGPU (workstation)');
});

await test('when its record cannot be read, that is said, and nothing is made up', async () => {
  const p = page();
  await p.view.refresh(); await settle();
  p.world.answer = b => b.op === 'get' ? null : { ok: false, text: 'x' };
  await p.open(0);
  assert.equal(p.by('gl-mrow').length, 0);
  assert.ok(p.by('mem-empty').some(e => e.textContent === 'Douglas did not answer.'));
});

await test('title, caption, favorite and featured are saved with update, and collections with collect', async () => {
  const words = { TITLE: '  The Studio  ', CAPTION: 'x'.repeat(600) };
  const p = page({ type: title => words[title] });
  await p.view.refresh(); await settle();
  await p.open(1);
  await p.tap('EDIT TITLE');
  assert.deepEqual(p.asked.find(b => b.op === 'update'), { op: 'update', id: B, title: 'The Studio' });
  assert.equal(p.by('gl-wl-t').at(-1).textContent, 'The Studio');
  await p.tap('EDIT CAPTION');
  assert.equal(p.asked.filter(b => b.op === 'update')[1].caption.length, 500);
  assert.ok(p.button('FAVORITE · YES'));
  await p.tap('FAVORITE');
  assert.deepEqual(p.asked.filter(b => b.op === 'update')[2], { op: 'update', id: B, favorite: false });
  assert.equal(p.button('FAVORITE').textContent, 'FAVORITE');
  await p.tap('FEATURE THIS');
  assert.deepEqual(p.asked.filter(b => b.op === 'update')[3], { op: 'update', id: B, featured: true });
  assert.ok(p.button('FEATURED · TAKE DOWN'));
  await p.tap('BOATS');
  assert.deepEqual(p.asked.find(b => b.op === 'collect'), { op: 'collect', id: B, collection: 2, on: true });
  assert.ok(p.button('BOATS').classList.contains('on'));
  await p.tap('BOATS');
  assert.deepEqual(p.asked.filter(b => b.op === 'collect')[1], { op: 'collect', id: B, collection: 2, on: false });
  assert.equal(Object.keys(p.rows()).length, 20, 'how it was made is still there after a change that did not send it again');
});

await test('a refusal is shown in the gallery\'s own words', async () => {
  const p = page();
  await p.view.refresh(); await settle();
  await p.open(0);
  p.world.answer = { ok: false, text: 'The gallery is read-only just now.' };
  await p.tap('FAVORITE');
  assert.equal(p.note(), 'The gallery is read-only just now.');
  assert.ok(p.by('mem-note')[0].classList.contains('bad'));
  p.world.answer = null;
  await p.tap('FAVORITE');
  assert.equal(p.note(), 'Douglas did not answer.');
});

await test('download fetches the full picture and hands it over under its own name', async () => {
  const p = page();
  await p.view.refresh(); await settle();
  await p.open(2);
  const seen = [];
  const append = p.host.appendChild.bind(p.host);
  p.host.appendChild = k => { if (k.tag === 'a') seen.push(k); return append(k); };
  await p.tap('DOWNLOAD');
  assert.equal(seen.length, 1);
  assert.equal(seen[0].download, 'photolab-' + C + '.png');
  assert.match(seen[0].href, /^blob:/);
  assert.equal(seen[0].clicked, 1);
  assert.equal(seen[0].parent, null, 'and the link is taken out again');
  assert.equal(p.fetched.filter(f => f === C + '|full').length, 1, 'the bytes already here are the bytes handed over');
  assert.match(p.note(), /photolab-g-00000000000000aa\.png/);
});

await test('a download that did not come says so', async () => {
  const p = page({ image: async (id, size) => size === 'full' ? null : JPEG(), compact: true });
  await p.view.refresh(); await settle();
  await p.open(2);
  await p.tap('DOWNLOAD');
  assert.equal(p.note(), 'The picture did not come: nothing was downloaded.');
});

const SVG = () => new Blob(['<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'], { type: 'image/svg+xml' });
const PNG = () => new Blob([new Uint8Array([0x89, 0x50, 0x4e, 0x47, 13, 10, 26, 10])], { type: 'image/png' });
const vectorPage = (more = {}) => page({ items: [item(A, { vector: true, kind: 'image/png' }), item(B)],
  image: async (id, size) => size === 'svg' ? SVG() : size === '4k' ? PNG() : JPEG(), ...more });
function links(p) {
  const seen = [], append = p.host.appendChild.bind(p.host);
  p.host.appendChild = k => { if (k.tag === 'a') seen.push(k); return append(k); };
  return seen;
}

await test('only a vector artwork offers its SVG and a 4K PNG, and is tagged VECTOR', async () => {
  const p = vectorPage();
  await p.view.refresh(); await settle();
  await p.open(1);
  assert.ok(p.button('DOWNLOAD') && !p.button('DOWNLOAD SVG') && !p.button('DOWNLOAD 4K PNG'), 'a picture that was drawn has neither');
  assert.ok(!p.by('gl-view')[0].find(e => e.classList.contains('gl-tag')).some(t => /VECTOR/.test(t.textContent)));
  await p.tap('BACK TO THE GALLERY');
  await p.open(0);
  assert.ok(p.button('DOWNLOAD SVG') && p.button('DOWNLOAD 4K PNG'));
  assert.equal(p.by('gl-view')[0].find(e => e.classList.contains('gl-tag'))[0].textContent, 'VECTOR');
});

await test('DOWNLOAD SVG asks for the source and hands it over as a file, never as a picture', async () => {
  const p = vectorPage();
  await p.view.refresh(); await settle();
  await p.open(0);
  const imgs = p.host.find(e => e.tag === 'img').length + doc.body.find(e => e.tag === 'img').length, before = made.length;
  const seen = links(p);
  await p.tap('DOWNLOAD SVG');
  assert.equal(p.fetched.filter(f => f === A + '|svg').length, 1, 'asked for with opts.image(id, "svg")');
  assert.equal(seen.length, 1);
  assert.equal(seen[0].download, 'photolab-' + A + '.svg');
  assert.equal(seen[0].clicked, 1);
  assert.equal(seen[0].parent, null);
  assert.equal(made.length, before + 1);
  assert.equal(made.at(-1).type, 'image/svg+xml');
  assert.equal(p.host.find(e => e.tag === 'img').length + doc.body.find(e => e.tag === 'img').length, imgs, 'no <img> was made for it');
  for (const e of [...p.host.find(() => true), ...doc.body.find(() => true)]) {
    assert.notEqual(e.src, seen[0].href, 'its URL is in no element but the link');
    assert.ok(!['object', 'iframe', 'embed'].includes(e.tag));
  }
  assert.equal(p.note(), 'Given to this browser as photolab-' + A + '.svg.');
  await p.tap('FULLSCREEN');
  assert.notEqual(doc.body.find(e => e.tag === 'img')[0].src, seen[0].href, 'full screen is the picture, not the source');
  doc.fire('keydown', { key: 'Escape' });
  await p.tap('BACK TO THE GALLERY');
  assert.ok(revoked.includes(seen[0].href), 'and its URL is let go of with the view');
});

await test('DOWNLOAD 4K PNG says it is drawing, and hands over the PNG under its own name', async () => {
  let release;
  const slow = new Promise(r => { release = r; });
  const p = vectorPage({ image: async (id, size) => { if (size === '4k') { await slow; return PNG(); } return JPEG(); } });
  await p.view.refresh(); await settle();
  await p.open(0);
  const seen = links(p);
  await p.tap('DOWNLOAD 4K PNG');
  assert.equal(p.note(), 'Drawing it at 3840 wide…');
  assert.equal(seen.length, 0);
  release(); await settle();
  assert.ok(p.fetched.includes(A + '|4k'));
  assert.equal(seen.length, 1);
  assert.equal(seen[0].download, 'photolab-' + A + '-4k.png');
  assert.equal(p.note(), 'Given to this browser as photolab-' + A + '-4k.png.');
});

await test('a vector file that did not come, or came as something else, downloads nothing and says so', async () => {
  for (const [size, words, got] of [['SVG', 'The SVG source', null], ['SVG', 'The SVG source', JPEG()], ['4K PNG', 'The 4K picture', SVG()],
                                     ['4K PNG', 'The 4K picture', null]]) {
    const p = vectorPage({ image: async (id, s) => s === 'full' || s === 'thumb' ? JPEG() : got });
    await p.view.refresh(); await settle();
    await p.open(0);
    const seen = links(p);
    await p.tap('DOWNLOAD ' + size);
    assert.equal(seen.length, 0, size);
    assert.equal(p.note(), words + ' did not come: nothing was downloaded.');
    assert.ok(p.by('mem-note')[0].classList.contains('bad'));
  }
});

await test('fullscreen shows the full picture alone, and a tap, Escape or CLOSE puts it away', async () => {
  const p = page();
  await p.view.refresh(); await settle();
  await p.open(0);
  const full = p.by('gl-full')[0];
  const over = () => doc.body.find(e => e.classList.contains('gl-fs'));
  await p.tap('FULLSCREEN');
  assert.equal(over().length, 1);
  const img = over()[0].find(e => e.tag === 'img')[0];
  assert.equal(img.src, full.src, 'the full picture this view already has, not fetched again');
  assert.equal(p.fetched.filter(f => f === A + '|full').length, 1);
  assert.equal(over()[0].find(e => e.tag === 'button' && e.textContent === 'CLOSE').length, 1, 'a CLOSE to see');
  over()[0].click();
  assert.equal(over().length, 0, 'a tap closes it');
  full.click(); await settle();
  assert.equal(over().length, 1, 'tapping the picture opens it too');
  doc.fire('keydown', { key: 'Enter' });
  assert.equal(over().length, 1);
  doc.fire('keydown', { key: 'Escape' });
  assert.equal(over().length, 0, 'Escape closes it');
  assert.equal((doc.listeners.keydown || []).length, 0, 'and stops listening');
  await p.tap('FULLSCREEN');
  over()[0].find(e => e.tag === 'button')[0].click();
  assert.equal(over().length, 0, 'CLOSE closes it');
  await p.tap('FULLSCREEN');
  await p.tap('BACK TO THE GALLERY');
  assert.equal(over().length, 0, 'and it goes with the view');
});

await test('fullscreen asks the browser for the whole screen where it can, and leaving it closes the overlay', async () => {
  const p = page();
  await p.view.refresh(); await settle();
  await p.open(0);
  let asked = 0, left = 0;
  El.prototype.webkitRequestFullscreen = function () { asked++; doc.webkitFullscreenElement = this; doc.fire('webkitfullscreenchange'); };
  doc.webkitExitFullscreen = () => { left++; doc.webkitFullscreenElement = null; };
  try {
    const over = () => doc.body.find(e => e.classList.contains('gl-fs'));
    await p.tap('FULLSCREEN');
    assert.equal(asked, 1, 'the webkit-prefixed one, where that is the one there is');
    assert.equal(over().length, 1, 'entering it does not close it');
    doc.webkitFullscreenElement = null; doc.fire('webkitfullscreenchange');
    assert.equal(over().length, 0, 'the browser\'s own way out closes the overlay');
    assert.equal(left, 0);
    await p.tap('FULLSCREEN');
    over()[0].click();
    assert.equal(left, 1, 'closed here, the browser is asked to leave fullscreen');
    assert.equal(over().length, 0);
    El.prototype.requestFullscreen = function () { return Promise.reject(new Error('not allowed')); };
    await p.tap('FULLSCREEN'); await settle();
    assert.equal(over().length, 1, 'refused, the fixed overlay is the screen by itself');
    over()[0].click();
  } finally {
    delete El.prototype.webkitRequestFullscreen; delete El.prototype.requestFullscreen; delete doc.webkitExitFullscreen;
    delete doc.webkitFullscreenElement;
  }
});

await test('delete is a tap, restore is a tap, and purge is a hold that says confirm', async () => {
  const p = page();
  await p.view.refresh(); await settle();
  await p.open(1);
  assert.ok(!p.button('HOLD TO PURGE') && !p.button('RESTORE'), 'nothing kept can be purged');
  const del = p.button('DELETE');
  assert.ok(!del.querySelector('.hold'), 'delete can be undone: a tap');
  del.click(); await settle();
  assert.deepEqual(p.asked.find(b => b.op === 'delete'), { op: 'delete', id: B });
  assert.ok(!p.host.classList.contains('viewing'));
  assert.equal(p.note(), 'Deleted. It is kept, and can be restored under DELETED.');
  assert.equal(p.tiles().length, 2);

  await p.tap('DELETED');
  assert.equal(p.tiles().length, 1);
  await p.open(0);
  for (const gone of ['EDIT TITLE', 'FAVORITE', 'FEATURE THIS', 'DELETE']) assert.ok(!p.button(gone), gone + ' is not offered on a deleted artwork');
  const purge = p.button('HOLD TO PURGE');
  assert.ok(purge.querySelector('.hold'), 'the sweep a hold fills');
  purge.click(); await settle();
  assert.ok(!p.asked.some(b => b.op === 'purge'), 'a tap purges nothing');
  clock = 1000; purge.fire('pointerdown');
  clock += HOLD_MS / 2; frames.splice(0).forEach(f => f());
  purge.fire('pointerup'); await settle();
  assert.ok(!p.asked.some(b => b.op === 'purge'), 'nor does a hold let go of early');
  clock = 5000; purge.fire('pointerdown');
  clock += HOLD_MS + 1; frames.splice(0).forEach(f => f()); await settle();
  assert.deepEqual(p.asked.find(b => b.op === 'purge'), { op: 'purge', id: B, confirm: true });
  assert.equal(p.note(), 'Purged. It cannot be brought back.');
  assert.equal(p.world.items.length, 2);
});

await test('restore puts a deleted artwork back', async () => {
  const p = page({ items: [item(A), item(B, { deleted: true })] });
  await p.view.refresh(); await settle();
  await p.tap('DELETED');
  await p.open(0);
  await p.tap('RESTORE');
  assert.deepEqual(p.asked.find(b => b.op === 'restore'), { op: 'restore', id: B });
  assert.equal(p.note(), 'Restored.');
  assert.equal(p.by('mem-empty')[0].textContent, 'Nothing is deleted.');
});

await test('more is asked for from where the grid ends', async () => {
  const many = Array.from({ length: 130 }, (_, i) => item('g-' + i.toString(16).padStart(16, '0')));
  const p = page({ items: many });
  await p.view.refresh(); await settle();
  assert.equal(p.tiles().length, 60);
  const more = p.by('mem-more')[0];
  assert.equal(more.hidden, false);
  assert.equal(more.textContent, 'MORE · 60 OF 130');
  more.click(); await settle();
  assert.deepEqual(p.last(), { op: 'list', sort: 'newest', limit: 60, offset: 60 });
  assert.equal(p.tiles().length, 120);
  await p.view.refresh(); await settle();
  assert.equal(p.last().limit, 120, 'a later look keeps what was already brought up');
  more.click(); await settle();
  assert.equal(p.tiles().length, 130);
  assert.equal(more.hidden, true);
});

await test('an older answer does not overwrite a newer question', async () => {
  let release;
  const slow = new Promise(r => { release = r; });
  const p = page();
  const real = p.world;
  let first = true;
  real.answer = async body => {
    if (first) { first = false; await slow; return { ok: true, total: 0, items: [], collections: [], featured: null, stats: { count: 0 } }; }
    return { ok: true, total: 1, items: [item(A)], collections: [], featured: null, stats: { count: 1 } };
  };
  const a = p.view.refresh(), b = p.view.refresh();
  await b; await settle();
  release(); await a; await settle();
  assert.equal(p.tiles().length, 1);
  assert.equal(p.pill.textContent, '1');
});

await test('glance asks one question and sets the pill; unknown is not a number', async () => {
  let p = page();
  await p.view.glance(); await settle();
  assert.deepEqual(p.asked, [{ op: 'stats' }]);
  assert.equal(p.pill.textContent, '3');
  assert.equal(p.fetched.length, 0, 'no picture is fetched for a card that is closed');
  p = page({ answer: null });
  await p.view.glance(); await settle();
  assert.equal(p.pill.textContent, '', 'the panel\'s tab says nothing');
  p = page({ answer: null, compact: true });
  await p.view.glance(); await settle();
  assert.equal(p.pill.textContent, '—', 'the phone\'s pill is a dash, never a nought');
});

if (failures.length) {
  console.error(`FAIL: PhotoLab screen (${failures.length} of ${passed + failures.length})`);
  failures.forEach(f => console.error('  - ' + f));
  process.exit(1);
}
console.log(`PhotoLab screen tests passed (${passed} groups)`);
