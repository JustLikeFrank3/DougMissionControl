/* gallery.js — PhotoLab, for the owner's screens.

   One view for the phone page and the panel, like retro.js and memory.js.
   PhotoLab is the gallery douglas-gallery keeps on Douglas: every picture he
   has made, kept for good, with what is known about how it was made.

     the featured artwork, hung at the top
     a grid of what is kept, to search, sort and narrow to favorites or a
       collection, and the deleted ones on their own
     one artwork, whole: its title and caption to put right, the collections
       it is in, how it was made, and what may be done with it

   Nothing here remembers anything: every line is what the gallery said. A
   field of the record that was never written down reads "not recorded",
   never a blank, a zero or a guess.

   The gallery is the owner's. A picture is asked for as bytes through the
   owner's own channel (opts.image) and shown from an object URL, because an
   <img> cannot carry his credential. Those URLs live in this page until
   their tile leaves the grid or the view is closed.

   A vector artwork (one he wrote as SVG) also has its source and a PNG drawn
   from it 3840 wide, both only ever handed to the browser as files to save.
   The source is never shown in this page in any form: an SVG can carry
   script, and the picture drawn from it is what is shown.

   Deleting takes a tap: it is kept, and can be restored. Purging cannot be
   taken back, so it takes a hold, like everything else on this deck that
   cannot. Every string the gallery sends goes in as text, never as markup. */

import { wireHold } from './ui.js';
import { fmtAgo } from './format.js';
import { fmtBytes } from './retro.js';

var ID = /^g-[0-9a-f]{16}$/;
var PID = /^p-[0-9a-f]{12}$/;
var SORTS = [['newest', 'NEWEST'], ['oldest', 'OLDEST'], ['largest', 'LARGEST'], ['title', 'TITLE']];
var MISSING = 'not recorded';
var NO_ANSWER = 'Douglas did not answer.';
var PAGE = 60, MOST = 200, Q_MAX = 200, TITLE_MAX = 120, CAPTION_MAX = 500, NAME_MAX = 60;
var BACKENDS = { card: 'RTX eGPU (workstation)', local: 'Douglas’s own engine' };
var RETRY_MS = 15000;                    // a picture that did not load is asked for again after this
var TYPING_MS = 350;                     // a search waits for the typing to stop

/* ── the pure part: no page, no clock of its own ───────────────────────── */

function has(v) {
  if (typeof v === 'number') return isFinite(v);
  return typeof v === 'string' && !!v.trim();
}

/** A value of the record as it is shown: itself, or the words for a missing one. */
function word(v) { return has(v) ? String(v).trim() : MISSING; }

function secs(v) {
  if (typeof v !== 'number' || !isFinite(v) || v < 0) return MISSING;
  return (v >= 100 ? v.toFixed(0) : v.toFixed(1)) + ' s';
}

function dims(v) {
  if (Array.isArray(v) && v.length === 2 && has(v[0]) && has(v[1])) return v[0] + ' × ' + v[1];
  return word(v);
}

/** A time as seconds since 1970, from a number or a written date; null for anything else. */
function stamp(v) {
  if (typeof v === 'number') return isFinite(v) && v > 0 ? v : null;
  if (typeof v === 'string' && v.trim()) {
    var t = Date.parse(v);
    return isFinite(t) && t > 0 ? t / 1000 : null;
  }
  return null;
}

function two(n) { return String(n).padStart(2, '0'); }

/** A day and a minute, in this screen's own time. */
export function fmtStamp(ts) {
  var d = new Date(ts * 1000);
  return d.getFullYear() + '-' + two(d.getMonth() + 1) + '-' + two(d.getDate()) + ' ' +
         two(d.getHours()) + ':' + two(d.getMinutes());
}

/** Which engine made it, in words. One that was not written down is said so. */
export function backendName(b) {
  if (!has(b)) return MISSING;
  return BACKENDS[b] || String(b).trim();
}

/** What an artwork is called: its title, else how its caption begins, else "Untitled". */
export function artTitle(item) {
  var t = item && typeof item.title === 'string' ? item.title.trim() : '';
  if (t) return t;
  var c = item && typeof item.caption === 'string' ? item.caption.trim() : '';
  if (!c) return 'Untitled';
  var words = c.split(/\s+/);
  return words.length > 6 ? words.slice(0, 6).join(' ') + '…' : c;
}

/** When it was made, in the few characters a tile has. */
export function artWhen(item, now) {
  var at = item ? stamp(item.at) : null;
  if (at == null) return 'date not recorded';
  var t = now === undefined ? Date.now() / 1000 : now;
  return t - at < 172800 ? fmtAgo(at, t) + ' ago' : fmtStamp(at).slice(0, 10);
}

/** How it was made, a row a field: [label, value]. Every field of the record
    has its row, and a field that is null or absent reads "not recorded". The
    canvas and the size of the source are a vector artwork's alone: their
    rows are there only when the gallery gave them, not "not recorded" on
    every picture that never had either. */
export function metaRows(meta, item) {
  var m = meta && typeof meta === 'object' ? meta : {};
  var at = stamp(item && item.at != null ? item.at : m.at);
  var rows = [
    ['original prompt', word(m.prompt_original)],
    ['effective prompt', word(m.prompt_effective)],
    ['made at', at == null ? MISSING : fmtStamp(at)],
    ['model', word(m.model)],
    ['seed', word(m.seed)],
    ['size', dims(m.size)],
    ['steps', word(m.steps)],
    ['guidance', word(m.guidance)],
    ['backend', backendName(m.backend)],
    ['device', word(m.device)],
    ['decision', word(m.decision)],
    ['fallback reason', word(m.fallback)],
    ['queue time', secs(m.queue_s)],
    ['model load time', secs(m.load_s)],
    ['inference time', secs(m.infer_s)],
    ['total time', secs(m.total_s)],
    ['conversation', word(m.conversation)],
    ['line', word(m.line)],
    ['made from', word(m.parent)],
    ['source', word(m.source)],
  ];
  var vector = [], canvas = typeof m.canvas === 'number' ? MISSING : dims(m.canvas);   // a canvas is "3840x2160", never one number
  if (canvas !== MISSING) vector.push(['canvas', canvas]);
  if (count(m.vector_bytes) != null) vector.push(['SVG source', fmtBytes(m.vector_bytes)]);
  rows.splice.apply(rows, [6, 0].concat(vector));     // after the size, where a reader looks for it
  return rows;
}

/** The `list` question, from what the screen is set to. */
export function listBody(state) {
  var s = state || {}, body = { op: 'list' };
  var q = typeof s.q === 'string' ? s.q.trim().slice(0, Q_MAX) : '';
  if (q) body.q = q;
  body.sort = SORTS.some(function (o) { return o[0] === s.sort; }) ? s.sort : 'newest';
  var limit = Math.floor(Number(s.limit));
  body.limit = isFinite(limit) ? Math.max(1, Math.min(MOST, limit)) : PAGE;
  var offset = Math.floor(Number(s.offset));
  body.offset = isFinite(offset) && offset > 0 ? offset : 0;
  if (s.deleted === true) body.deleted = true;
  else {
    if (s.favorites === true) body.favorites = true;
    if (collectionId(s.collection) != null) body.collection = s.collection;
  }
  return body;
}

function collectionId(v) {
  if (typeof v === 'number') return isFinite(v) ? v : null;
  return typeof v === 'string' && v && v.length <= 64 ? v : null;
}

function text(v, most) { return typeof v === 'string' ? v.slice(0, most) : ''; }
function count(v) { return typeof v === 'number' && isFinite(v) && v >= 0 ? Math.floor(v) : null; }

/** One artwork as the gallery gave it, made safe to draw; null for anything
    that is not one. Nothing in it is trusted to be what it should be. */
export function safeItem(raw) {
  if (!raw || typeof raw !== 'object' || typeof raw.id !== 'string' || !ID.test(raw.id)) return null;
  return {
    id: raw.id,
    at: stamp(raw.at),
    registered: stamp(raw.registered),
    kind: text(raw.kind, 40),
    bytes: count(raw.bytes),
    width: count(raw.width) || null,
    height: count(raw.height) || null,
    title: text(raw.title, TITLE_MAX),
    caption: text(raw.caption, CAPTION_MAX),
    favorite: raw.favorite === true,
    featured: raw.featured === true,
    deleted: raw.deleted === true,
    thumb: raw.thumb === true,
    vector: raw.vector === true,
    audience: text(raw.audience, 20),
    origin: text(raw.origin, 20),
    collections: (Array.isArray(raw.collections) ? raw.collections : []).filter(function (c) { return collectionId(c) != null; }),
    pids: (Array.isArray(raw.pids) ? raw.pids : []).filter(function (p) { return typeof p === 'string' && PID.test(p); }),
    meta: raw.meta && typeof raw.meta === 'object' && !Array.isArray(raw.meta) ? raw.meta : null,
  };
}

/** The artworks of a `list` answer, each made safe; what is not one is left out. */
export function safeItems(answer) {
  var list = answer && Array.isArray(answer.items) ? answer.items : [], seen = {}, out = [];
  list.forEach(function (raw) {
    var it = safeItem(raw);
    if (it && !seen[it.id]) { seen[it.id] = true; out.push(it); }
  });
  return out;
}

/** The collections of a `list` answer: id, name, count, system. */
export function safeCollections(answer) {
  var list = answer && Array.isArray(answer.collections) ? answer.collections : [], out = [];
  list.forEach(function (c) {
    if (!c || typeof c !== 'object' || collectionId(c.id) == null) return;
    var name = text(c.name, NAME_MAX).trim();
    if (name) out.push({ id: c.id, name: name, count: count(c.count), system: c.system === true });
  });
  return out;
}

/** photolab-<id>.jpg or .png, by what kind of picture it is; for a vector
    artwork's source photolab-<id>.svg, and for the PNG drawn from it 3840
    wide photolab-<id>-4k.png. */
export function downloadName(item, size) {
  var id = item && typeof item.id === 'string' && ID.test(item.id) ? item.id : 'artwork';
  if (size === 'svg') return 'photolab-' + id + '.svg';
  if (size === '4k') return 'photolab-' + id + '-4k.png';
  return 'photolab-' + id + (/png/i.test((item && item.kind) || '') ? '.png' : '.jpg');
}

/** The pill: how many are kept. Nothing where that is not known. */
export function galleryCount(stats) {
  var n = stats && typeof stats === 'object' ? count(stats.count) : null;
  return n == null ? '' : String(n);
}

/** PhotoLab in a line, under the grid: how many are kept and how large, how
    many were made today, and on which engine with how long each takes. Only
    what the gallery said: a number it did not give is left out, not zero. */
export function statsLine(stats) {
  var s = stats && typeof stats === 'object' ? stats : {}, parts = [];
  function n(v) { return typeof v === 'number' && isFinite(v) && v >= 0 ? v : null; }
  function engine(name, made, avg) {
    if (!n(made)) return;
    parts.push(name + ' ' + made + (n(avg) != null ? ' (about ' + Math.round(avg) + ' s each)' : ''));
  }
  if (n(s.count) != null) parts.push(s.count + ' kept' + (n(s.bytes) ? ', ' + fmtBytes(s.bytes) : ''));
  if (n(s.made_24h)) parts.push(s.made_24h + ' made in the last day');
  engine('RTX eGPU', s.card, s.card_s);
  engine('Douglas’s own engine', s.local, s.local_s);
  if (n(s.unrecorded)) parts.push(s.unrecorded + ' with no engine recorded');
  return parts.join(' · ');
}

/** One line under an artwork's name: when, how large, what kind. */
export function artLine(item, now) {
  var parts = [artWhen(item, now)];
  if (item.width && item.height) parts.push(item.width + ' × ' + item.height);
  if (item.bytes != null) parts.push(fmtBytes(item.bytes));
  if (item.origin) parts.push(item.origin);
  return parts.join(' · ');
}

/* ── the view ──────────────────────────────────────────────────────────── */

function el(tag, cls, words) {
  var e = document.createElement(tag);
  if (cls) e.className = cls;
  if (words != null) e.textContent = words;
  return e;
}

/** A picture alone on black, the whole screen, until a tap, Escape or CLOSE.
    Where the browser has the Fullscreen API for an element the overlay asks
    for it too, and leaving it (the browser's own Escape, a swipe) closes the
    overlay. iPhone Safari has no such API for an ordinary element: there the
    fixed overlay is the whole screen by itself. Returns what closes it. */
export function fullscreen(src, alt) {
  var box = el('div', 'gl-fs'), img = el('img', 'gl-fs-img'), shut = el('button', 'gl-fs-x', 'CLOSE');
  var d = document, done = false;
  img.src = src;
  img.alt = alt || '';
  img.draggable = false;
  shut.type = 'button';
  box.setAttribute('role', 'dialog');
  box.setAttribute('aria-label', 'the picture, full screen: tap to close');
  box.appendChild(img);
  box.appendChild(shut);
  function key(e) { if (e.key === 'Escape') close(); }
  function left() { if (!(d.fullscreenElement || d.webkitFullscreenElement)) close(); }
  function close() {
    if (done) return;
    done = true;
    d.removeEventListener('keydown', key);
    d.removeEventListener('fullscreenchange', left);
    d.removeEventListener('webkitfullscreenchange', left);
    if ((d.fullscreenElement || d.webkitFullscreenElement) === box) {
      var leave = d.exitFullscreen || d.webkitExitFullscreen;
      try { var r = leave.call(d); if (r && r.catch) r.catch(function () {}); } catch (e) { /* it has left already */ }
    }
    if (box.parentNode) box.parentNode.removeChild(box);
  }
  box.addEventListener('click', close);
  shut.addEventListener('click', close);           // inside the box, so its tap lands there too: once is enough
  d.addEventListener('keydown', key);
  d.body.appendChild(box);
  var ask = box.requestFullscreen || box.webkitRequestFullscreen;
  if (ask) {
    d.addEventListener('fullscreenchange', left);
    d.addEventListener('webkitfullscreenchange', left);
    try {
      var r = ask.call(box);
      if (r && r.catch) r.catch(function () {});   // refused: the overlay is the screen anyway
    } catch (e) { /* the same */ }
  }
  return close;
}

export function galleryView(host, opts) {
  var st = { q: '', sort: 'newest', favorites: false, collection: null, deleted: false,
             items: [], total: 0, collections: [], featured: null, stats: null,
             loaded: false, fail: '', view: null, seq: 0, drawn: '' };
  var feat = el('div', 'gl-feat-slot'), bar = el('div', 'gl-bar'), chips = el('div', 'gl-chips');
  var note = el('div', 'mem-note'), grid = el('div', 'gl-grid'), view = el('div', 'gl-view');
  var more = el('button', 'mem-more', 'MORE');
  var pics = new Map();                  // "id|size" → { url, blob, failed, wait }
  var given = [];                        // object URLs of files handed over, let go of with the view
  var epoch = 0, typing = 0, watch = null, shut = null;

  host.classList.add('glv');
  if (opts.compact) host.classList.add('compact');
  note.setAttribute('role', 'status');
  more.type = 'button';
  more.hidden = true;
  view.hidden = true;
  more.addEventListener('click', loadMore);

  /* The search and the sort are made once: what is being typed is never drawn over. */
  var box = el('input', 'gl-q'), sort = el('select', 'gl-sort');
  box.type = 'search';
  box.placeholder = 'Search what was asked for, a title, a caption…';
  box.autocomplete = 'off';
  box.maxLength = Q_MAX;
  box.setAttribute('aria-label', 'search PhotoLab');
  if (opts.type) {                       // no keyboard of its own: this screen's way of typing
    box.readOnly = true;
    box.addEventListener('click', function () {
      opts.type('SEARCH PHOTOLAB', st.q, function (words) { box.value = st.q = String(words || '').trim().slice(0, Q_MAX); refresh(); return null; });
    });
  } else {
    box.addEventListener('input', function () {
      clearTimeout(typing);
      typing = setTimeout(function () { st.q = box.value; refresh(); }, TYPING_MS);
    });
  }
  SORTS.forEach(function (o) {
    var opt = el('option', '', o[1]);
    opt.value = o[0];
    sort.appendChild(opt);
  });
  sort.value = st.sort;
  sort.setAttribute('aria-label', 'sort');
  sort.addEventListener('change', function () { st.sort = sort.value; refresh(); });
  bar.appendChild(box);
  bar.appendChild(sort);
  var foot = el('div', 'plv-stats');
  layout();

  function layout() { host.replaceChildren(feat, bar, chips, note, grid, more, foot, view); }

  function say(words, bad) {
    note.textContent = words || '';
    note.classList.toggle('bad', !!bad);
  }

  function chip(words, on, fire) {
    var b = el('button', 'mem-chip' + (on ? ' on' : ''), words);
    b.type = 'button';
    b.addEventListener('click', fire);
    return b;
  }

  function button(words, cls, how, fire) {
    var b = el('button', cls || '');
    b.type = 'button';
    b.appendChild(el('span', '', words));
    if (how === 'hold') {
      b.appendChild(el('i', 'hold'));
      wireHold(b, fire);
    } else {
      b.addEventListener('click', fire);
    }
    return b;
  }

  /** Words from the owner: this screen's keyboard where it has one, the browser's own question where it has not. */
  function type(title, words, save) {
    if (opts.type) { opts.type(title, words, function (v) { save(String(v == null ? '' : v)); return null; }); return; }
    var v = window.prompt(title, words);
    if (v != null) save(String(v));
  }

  function ask(body) {
    return Promise.resolve().then(function () { return opts.request(body); }).catch(function () { return null; });
  }

  /** Ask for a change, say what came of it, and look again. */
  function change(body, then) {
    say('…');
    return ask(body).then(function (r) {
      if (!r) { say(NO_ANSWER, true); return null; }
      if (!r.ok) { say(typeof r.text === 'string' && r.text ? r.text : 'Douglas refused.', true); return null; }
      say('');
      if (then) then(r);
      return refresh(true);
    });
  }

  /* ── pictures ── */

  /** The bytes of a picture, asked for once and kept while it is on screen. */
  function fetchPic(id, size) {
    var key = id + '|' + size, p = pics.get(key);
    if (p && (!p.failed || Date.now() - p.failed < RETRY_MS)) return p;
    if (p && p.url) URL.revokeObjectURL(p.url);
    var asked = epoch;
    p = { url: '', blob: null, failed: 0, wait: null };
    pics.set(key, p);
    p.wait = Promise.resolve().then(function () { return opts.image(id, size); }).then(function (blob) {
      if (asked !== epoch || pics.get(key) !== p) return null;        // put away while it was on its way
      if (!blob || !/^image\/(jpeg|png)$/.test(blob.type || '')) { p.failed = Date.now(); return null; }
      p.blob = blob;
      p.url = URL.createObjectURL(blob);
      return p;
    }, function () { p.failed = Date.now(); return null; });
    return p;
  }

  function show(img, id, size) {
    var p = fetchPic(id, size);
    if (p.url) { img.src = p.url; img.classList.remove('wait'); return; }
    p.wait.then(function (got) {
      if (got && got.url) img.src = got.url;
      else if (pics.get(id + '|' + size) === p) { img.alt = 'The picture did not load.'; img.classList.add('gone'); }
      img.classList.remove('wait');
    });
  }

  /** A picture's element. In a browser that can tell, a tile far down the
      grid is not fetched until it is nearly in view. */
  function picture(item, size, lazy) {
    var img = el('img', 'gl-img wait');          // nothing is drawn of it until its bytes are here
    img.alt = artTitle(item);
    img.draggable = false;
    if (lazy && watch && !(pics.get(item.id + '|' + size) || {}).url) {
      img.dataset.id = item.id;
      img.dataset.size = size;
      watch.observe(img);
    } else {
      show(img, item.id, size);
    }
    return img;
  }

  /** Let go of every picture that is not named in `keep`. */
  function forget(keep) {
    pics.forEach(function (p, key) {
      if (keep && keep.has(key)) return;
      if (p.url) URL.revokeObjectURL(p.url);
      pics.delete(key);
    });
  }

  function held() {
    var keep = new Set();
    st.items.forEach(function (it) { keep.add(it.id + '|thumb'); });
    if (st.featured && !st.deleted) keep.add(st.featured.id + '|' + featSize());
    if (st.view) keep.add(st.view.item.id + '|full');
    return keep;
  }

  function featSize() { return opts.compact ? 'thumb' : 'full'; }

  /* ── the grid ── */

  function wallLabel(item, tag) {
    var l = el('div', 'gl-label');
    if (tag) l.appendChild(el('small', 'gl-tag', tag));
    l.appendChild(el('div', 'gl-wl-t', artTitle(item)));
    if (item.caption && item.title) l.appendChild(el('div', 'gl-wl-c', item.caption));
    l.appendChild(el('div', 'gl-wl-m', artLine(item)));
    return l;
  }

  function paintFeatured() {
    feat.replaceChildren();
    var f = st.featured;
    if (!f || st.deleted) return;
    var b = el('button', 'gl-feat');
    b.type = 'button';
    var frame = el('span', 'gl-frame');
    frame.appendChild(picture(f, featSize(), false));
    b.appendChild(frame);
    b.appendChild(wallLabel(f, 'FEATURED'));
    b.addEventListener('click', function () { openView(f); });
    feat.appendChild(b);
  }

  function paintChips() {
    chips.replaceChildren();
    var s = st.stats || {}, row = el('div', 'gl-row');
    var plain = !st.favorites && st.collection == null && !st.deleted;
    row.appendChild(chip('ALL' + (s.count != null ? ' ' + s.count : ''), plain, function () {
      st.favorites = st.deleted = false; st.collection = null; refresh();
    }));
    row.appendChild(chip('FAVORITES' + (s.favorites != null ? ' ' + s.favorites : ''), st.favorites, function () {
      st.favorites = !st.favorites; st.deleted = false; refresh();
    }));
    st.collections.forEach(function (c) {
      row.appendChild(chip(c.name.toUpperCase() + (c.count != null ? ' ' + c.count : ''), st.collection === c.id, function () {
        st.collection = st.collection === c.id ? null : c.id; st.deleted = false; refresh();
      }));
    });
    row.appendChild(chip('+ COLLECTION', false, function () {
      type('NAME THE NEW COLLECTION', '', function (name) {
        name = name.trim().slice(0, NAME_MAX);
        if (name) change({ op: 'collection_new', name: name });
      });
    }));
    row.appendChild(chip('DELETED' + (s.deleted != null ? ' ' + s.deleted : ''), st.deleted, function () {
      st.deleted = !st.deleted; st.favorites = false; st.collection = null; refresh();
    }));
    chips.appendChild(row);
    // A collection of the owner's own can be renamed, or taken away: the artwork in it stays.
    var cur = st.collections.filter(function (c) { return c.id === st.collection; })[0];
    if (cur && !cur.system) {
      var acts = el('div', 'mem-acts');
      acts.appendChild(button('RENAME', '', 'tap', function () {
        type('RENAME THE COLLECTION', cur.name, function (name) {
          name = name.trim().slice(0, NAME_MAX);
          if (name && name !== cur.name) change({ op: 'collection_rename', collection: cur.id, name: name });
        });
      }));
      acts.appendChild(button('HOLD TO REMOVE THE COLLECTION', 'bad', 'hold', function () {
        st.collection = null;
        change({ op: 'collection_delete', collection: cur.id });
      }));
      chips.appendChild(acts);
    }
  }

  function nothing() {
    if (st.deleted) return 'Nothing is deleted.';
    if (st.q.trim()) return 'Nothing matches “' + st.q.trim() + '”.';
    if (st.favorites) return 'No favorites here yet. Open an artwork and tap FAVORITE.';
    if (st.collection != null) return 'Nothing is in this collection yet. Open an artwork to put it in.';
    return 'No artwork yet. A picture Douglas makes is kept here.';
  }

  function paintGrid() {
    grid.replaceChildren();
    if (watch) watch.disconnect();
    grid.classList.toggle('none', !st.items.length);
    if (!st.items.length) {
      grid.appendChild(el('div', 'mem-empty', !st.loaded ? (st.fail || 'Reading the gallery…') : st.fail || nothing()));
    }
    st.items.forEach(function (it) {
      var b = el('button', 'gl-tile' + (it.deleted ? ' gone' : ''));
      b.type = 'button';
      var frame = el('span', 'gl-frame');
      frame.appendChild(picture(it, 'thumb', true));
      b.appendChild(frame);
      var cap = el('span', 'gl-cap');
      cap.appendChild(el('span', 'gl-cap-t', artTitle(it)));
      cap.appendChild(el('span', 'gl-cap-m', artWhen(it) + (it.favorite ? ' · FAVORITE' : '')));
      b.appendChild(cap);
      b.addEventListener('click', function () { openView(it); });
      grid.appendChild(b);
    });
    more.hidden = !(st.items.length && st.total > st.items.length);
    if (!more.hidden) more.textContent = 'MORE · ' + st.items.length + ' OF ' + st.total;
  }

  function paint() {
    if (opts.count) opts.count.textContent = galleryCount(st.stats) || (opts.compact ? '—' : '');
    // Drawn again only when something is different: a look every few seconds does not make the grid blink.
    var now = JSON.stringify([st.q, st.sort, st.favorites, st.collection, st.deleted, st.items, st.total,
                              st.collections, st.featured, st.stats, st.loaded, st.fail]);
    if (now === st.drawn) return;
    st.drawn = now;
    paintFeatured();
    paintChips();
    paintGrid();
    foot.textContent = statsLine(st.stats);
    forget(held());
  }

  /* ── one artwork ── */

  function openView(item) {
    var v = st.view = { item: item, got: false, fail: '', img: null };
    v.img = picture(item, 'full', false);
    v.img.classList.add('gl-full');
    v.img.addEventListener('click', function () { whole(v); });
    say('');
    paintView();
    ask({ op: 'get', id: item.id }).then(function (r) {
      if (st.view !== v) return;
      var got = r && r.ok ? safeItem(r.item) : null;
      if (got && got.id === item.id) { v.item = got; v.got = true; }
      else v.fail = !r ? NO_ANSWER : typeof r.text === 'string' && r.text ? r.text : 'The gallery did not say how it was made.';
      paintView();
    });
  }

  function closeView() {
    if (shut) shut();
    shut = null;
    given.splice(0).forEach(function (url) { URL.revokeObjectURL(url); });
    st.view = null;
    view.hidden = true;
    view.replaceChildren();
    host.classList.remove('viewing');
    layout();                            // the note goes back above the grid
    forget(held());
  }

  /** What a change answered with, kept: the record of how it was made stays if the answer left it out. */
  function took(r) {
    var v = st.view, got = safeItem(r && r.item);
    if (!v || !got || got.id !== v.item.id) return;
    if (!got.meta) got.meta = v.item.meta;
    v.item = got;
    paintView();
  }

  function update(fields, then) {
    var v = st.view;
    if (!v) return null;
    var body = { op: 'update', id: v.item.id };
    Object.keys(fields).forEach(function (k) { body[k] = fields[k]; });
    return change(body, function (r) { took(r); if (then) then(r); });
  }

  function download(item) {
    say('Fetching the picture…');
    fetchPic(item.id, 'full').wait.then(function (p) {
      if (!p || !p.url) { say('The picture did not come: nothing was downloaded.', true); return; }
      var a = el('a');
      a.href = p.url;
      a.download = downloadName(item);
      a.hidden = true;
      host.appendChild(a);
      a.click();
      host.removeChild(a);
      say('Given to this browser as ' + a.download + '.');
    });
  }

  /** One of a vector artwork's files, asked for at its size and handed over.
      Never kept with the pictures this page shows, and never shown: the
      source goes from the answer to the browser's download and nowhere else. */
  function downloadAs(item, size) {
    var asked = epoch, want = size === 'svg' ? 'image/svg+xml' : 'image/png';
    say(size === '4k' ? 'Drawing it at 3840 wide…' : 'Fetching the SVG source…');
    Promise.resolve().then(function () { return opts.image(item.id, size); }).then(null, function () { return null; })
      .then(function (blob) {
        if (asked !== epoch) return;                    // put away while it was on its way
        if (!blob || String(blob.type || '').split(';')[0].trim() !== want) {
          say((size === '4k' ? 'The 4K picture' : 'The SVG source') + ' did not come: nothing was downloaded.', true);
          return;
        }
        var a = el('a');
        a.href = URL.createObjectURL(blob);
        given.push(a.href);
        a.download = downloadName(item, size);
        a.hidden = true;
        host.appendChild(a);
        a.click();
        host.removeChild(a);
        say('Given to this browser as ' + a.download + '.');
      });
  }

  /** The picture alone, the whole screen: the full one this view already has. */
  function whole(v) {
    var p = fetchPic(v.item.id, 'full');
    function open(got) {
      if (st.view !== v) return;
      if (!got || !got.url) { say('The picture did not come.', true); return; }
      if (shut) shut();
      shut = fullscreen(got.url, artTitle(v.item));
    }
    if (p.url) open(p);                                 // at once, while the tap still counts as one
    else p.wait.then(open);
  }

  function vectorFiles(acts, it) {
    if (!it.vector) return;
    acts.appendChild(button('DOWNLOAD SVG', '', 'tap', function () { downloadAs(it, 'svg'); }));
    acts.appendChild(button('DOWNLOAD 4K PNG', '', 'tap', function () { downloadAs(it, '4k'); }));
  }

  function paintView() {
    var v = st.view;
    if (!v) return;
    var it = v.item;
    view.replaceChildren();
    view.hidden = false;
    host.classList.add('viewing');

    var art = el('div', 'gl-art'), frame = el('div', 'gl-frame');
    frame.appendChild(v.img);
    art.appendChild(frame);

    var side = el('div', 'gl-side');
    var back = el('button', 'mem-chip gl-back', 'BACK TO THE GALLERY');
    back.type = 'button';
    back.addEventListener('click', closeView);

    var label = el('div', 'gl-label');
    var tags = [it.deleted ? 'DELETED' : it.featured ? 'FEATURED' : '', it.vector ? 'VECTOR' : ''].filter(Boolean);
    if (tags.length) label.appendChild(el('small', 'gl-tag', tags.join(' · ')));
    label.appendChild(el('div', 'gl-wl-t', it.title || artTitle(it)));
    label.appendChild(el('div', 'gl-wl-c' + (it.caption ? '' : ' none'), it.caption || 'No caption.'));
    label.appendChild(el('div', 'gl-wl-m', artLine(it)));
    side.appendChild(label);
    side.appendChild(note);

    var acts = el('div', 'mem-acts');
    acts.appendChild(button('FULLSCREEN', '', 'tap', function () { whole(v); }));
    if (it.deleted) {
      acts.appendChild(button('RESTORE', '', 'tap', function () {
        change({ op: 'restore', id: it.id }, function () { closeView(); say('Restored.'); });
      }));
      acts.appendChild(button('DOWNLOAD', '', 'tap', function () { download(it); }));
      vectorFiles(acts, it);
      // The one thing here that cannot be taken back.
      acts.appendChild(button('HOLD TO PURGE', 'bad', 'hold', function () {
        change({ op: 'purge', id: it.id, confirm: true }, function () {
          closeView(); say('Purged. It cannot be brought back.');
        });
      }));
    } else {
      acts.appendChild(button(it.favorite ? 'FAVORITE · YES' : 'FAVORITE', it.favorite ? 'on' : '', 'tap', function () {
        update({ favorite: !it.favorite });
      }));
      acts.appendChild(button(it.featured ? 'FEATURED · TAKE DOWN' : 'FEATURE THIS', it.featured ? 'on' : '', 'tap', function () {
        update({ featured: !it.featured });
      }));
      acts.appendChild(button('EDIT TITLE', '', 'tap', function () {
        type('TITLE', it.title, function (words) { update({ title: words.trim().slice(0, TITLE_MAX) }); });
      }));
      acts.appendChild(button('EDIT CAPTION', '', 'tap', function () {
        type('CAPTION', it.caption, function (words) { update({ caption: words.trim().slice(0, CAPTION_MAX) }); });
      }));
      acts.appendChild(button('DOWNLOAD', '', 'tap', function () { download(it); }));
      vectorFiles(acts, it);
      acts.appendChild(button('DELETE', 'warn', 'tap', function () {
        change({ op: 'delete', id: it.id }, function () {
          closeView(); say('Deleted. It is kept, and can be restored under DELETED.');
        });
      }));
    }
    side.appendChild(acts);

    if (!it.deleted && st.collections.length) {
      side.appendChild(el('div', 'gl-h', 'COLLECTIONS'));
      var row = el('div', 'gl-row');
      st.collections.forEach(function (c) {
        var on = it.collections.indexOf(c.id) >= 0;
        row.appendChild(chip(c.name.toUpperCase(), on, function () {
          change({ op: 'collect', id: it.id, collection: c.id, on: !on }, took);
        }));
      });
      side.appendChild(row);
    }

    side.appendChild(el('div', 'gl-h', 'HOW IT WAS MADE'));
    if (!v.got) {
      side.appendChild(el('div', 'mem-empty' + (v.fail ? ' bad' : ''), v.fail || 'Reading its record…'));
    } else {
      if (it.meta && it.meta.source === 'recovered') {
        side.appendChild(el('div', 'gl-recovered',
          'This artwork was recovered by the import. Only what could still be established is shown.'));
      }
      var table = el('div', 'gl-meta');
      metaRows(it.meta, it).forEach(function (r) {
        var line = el('div', 'gl-mrow' + (r[1] === MISSING ? ' none' : ''));
        line.appendChild(el('span', 'k', r[0]));
        line.appendChild(el('span', 'v', r[1]));
        table.appendChild(line);
      });
      side.appendChild(table);
    }
    view.appendChild(back);
    view.appendChild(art);
    view.appendChild(side);
  }

  /* ── asking ── */

  function take(r) {
    if (!r || !r.ok) {
      st.fail = !r ? NO_ANSWER : typeof r.text === 'string' && r.text ? r.text : 'Douglas refused.';
      return false;
    }
    st.fail = '';
    st.loaded = true;
    st.collections = safeCollections(r);
    st.featured = safeItem(r.featured);
    st.stats = r.stats && typeof r.stats === 'object' ? {
      count: count(r.stats.count), favorites: count(r.stats.favorites), deleted: count(r.stats.deleted),
      bytes: count(r.stats.bytes), made_24h: count(r.stats.made_24h), card: count(r.stats.card),
      local: count(r.stats.local), unrecorded: count(r.stats.unrecorded),
      card_s: typeof r.stats.card_s === 'number' ? r.stats.card_s : null,
      local_s: typeof r.stats.local_s === 'number' ? r.stats.local_s : null } : null;
    return true;
  }

  /** How many are kept, for a card that is closed or a tab that is not up: one question. */
  function glance() {
    return ask({ op: 'stats' }).then(function (r) {
      if (!opts.count) return;
      opts.count.textContent = galleryCount(r && r.ok ? r.stats : null) || (opts.compact ? '—' : '');
    });
  }

  function refresh(quiet) {
    var seq = ++st.seq;
    var body = listBody({ q: st.q, sort: st.sort, favorites: st.favorites, collection: st.collection,
                          deleted: st.deleted, offset: 0, limit: Math.max(PAGE, st.items.length) });
    return ask(body).then(function (r) {
      if (seq !== st.seq) return null;                    // an older answer, after a newer question
      if (take(r)) {
        st.items = safeItems(r);
        st.total = Math.max(count(r.total) || 0, st.items.length);
        // The collection being looked at was taken away: back to all of it.
        if (st.collection != null && !st.collections.some(function (c) { return c.id === st.collection; })) {
          st.collection = null;
          return refresh(quiet);
        }
      } else if (st.loaded && !quiet) {
        say(st.fail, true);                               // what was read stays up; that this look failed is said
      }
      paint();
      return null;
    });
  }

  function loadMore() {
    var seq = ++st.seq;
    more.disabled = true;
    var body = listBody({ q: st.q, sort: st.sort, favorites: st.favorites, collection: st.collection,
                          deleted: st.deleted, offset: st.items.length, limit: PAGE });
    return ask(body).then(function (r) {
      more.disabled = false;
      if (seq !== st.seq) return;
      if (!r || !r.ok) { say(!r ? NO_ANSWER : (typeof r.text === 'string' && r.text) || 'Douglas refused.', true); return; }
      var have = {};
      st.items.forEach(function (it) { have[it.id] = true; });
      st.items = st.items.concat(safeItems(r).filter(function (it) { return !have[it.id]; }));
      st.total = Math.max(count(r.total) || 0, st.items.length);
      paint();
    });
  }

  /** The card is closed, or the screen has gone to another tab: the artwork
      is put away, and no picture of the owner's is left in this page. */
  function close() {
    clearTimeout(typing);
    if (st.view) closeView();
    if (watch) watch.disconnect();
    epoch++;
    forget(null);
    st.drawn = '';
    feat.replaceChildren();
    grid.replaceChildren();
  }

  if (typeof IntersectionObserver === 'function') {
    watch = new IntersectionObserver(function (seen) {
      seen.forEach(function (e) {
        if (!e.isIntersecting) return;
        watch.unobserve(e.target);
        show(e.target, e.target.dataset.id, e.target.dataset.size);
      });
    }, { rootMargin: '300px' });
  }

  paint();
  return { refresh: refresh, glance: glance, close: close };
}
