/* walle.js — WALL-E, the household's Shark robot vacuum, in Mission Control.

   The gateway on node1 (`walle`) keeps the rules; this view only shows what
   it reads and asks for changes, through deck-api's /api/walle routes
   (docs/agent/walle.md, section 2). What is on it:

   - how he is: battery and whether he is charging, what he is doing, the
     error in words, and how old the reading is. A reading is never live:
     SharkNinja is asked every few minutes while he is docked;
   - whether anything can be sent to him, said three ways because they fail
     separately: WALL-E off the network, the bridge down, the sign-in ended;
   - the owner's own control: rooms picked from his list (none is the whole
     floor), one pass or two, and CLEAN, PAUSE, DOCK. A command started here
     is the owner's own and needs no second yes, but CLEAN and DOCK make him
     move, so they are held to start. PAUSE stops him, and is a touch;
   - a clean Douglas asked for that waits for the owner's yes: what, his
     words as said, why it waits and for how long, APPROVE (a hold) and DENY;
   - the switches, off until switched on: a touch switches one off, a hold
     switches it on, as for the cameras;
   - the journal: when, who, what, which rooms, what came of it.

   Room names, error text, the owner's words and the journal are an
   account's or a person's words: they go on the page as text, never as
   markup, an attribute or an address.

   The top half is pure (no DOM, the clock passed in), so it is tested in node
   by tests/test_deck_ui.mjs. */

import { wireHold, getJSON } from './ui.js';
import { fmtAgo } from './format.js';

/** How often the reading is asked for: at rest, and while he is moving or a
    request of Douglas's waits for a yes. */
export var EVERY_MS = 15000;
export var BUSY_MS = 3000;
/** A reading older than this is said to be old: the bridge asks every five
    minutes while he is docked, so three missed rounds is worth saying. */
export var OLD_S = 900;

var DOING = { docked: 'docked', cleaning: 'cleaning', paused: 'paused', returning: 'returning to the dock',
              idle: 'idle off the dock', error: 'stopped with an error', unknown: 'not known' };
var WHO = { owner: 'you', douglas: 'Douglas', walle: 'WALL-E' };
var SCREEN = { panel: 'on the panel', phone: 'on the phone', app: 'in the app' };
/* The switches, in the order they are shown: name, label, what it does. */
export var SWITCHES = [
  ['on', 'WALL-E', 'off: nothing is sent to him from anywhere, and Douglas reads nothing'],
  ['clean', 'Clean', 'starting a clean'],
  ['pause', 'Pause', 'pausing him where he is'],
  ['dock', 'Dock', 'sending him back to the dock'],
  ['douglas', 'Douglas may ask', 'he reads how WALL-E is and asks for what is switched on above'],
  ['word', 'A clean goes on my word', 'told on your own line which rooms, Douglas starts it without a yes here'],
];

/** Is this a reading? Not one where deck-api passes on that his gateway
    could not be asked: that comes as {"error": "refused", "why"} with
    "installed": true, where a reading's own error is null or an object. */
export function wlIsReading(r) {
  return !!(r && r.installed && typeof r.error !== 'string');
}

/** How old a reading is, in words. Never "live". */
export function wlAge(s) {
  if (typeof s !== 'number' || !(s >= 0)) return 'how old is not known';
  return 'read ' + fmtAgo(1, 1 + s) + ' ago' + (s > OLD_S ? ' · OLD' : '');
}

/** What he is doing, in words. */
export function wlDoing(r) {
  return DOING[r && r.state] || DOING.unknown;
}

/** Battery, and whether he is charging. */
/* Suction, as WALL-E reports it: the bridge's word for the number, and the
   number itself beside it, because on this model which number the app
   calls Eco and which Normal is the thing being checked. Nothing here sets
   it: only the SharkClean app does. */
const WL_SUCTION = { eco: 0, normal: 1, max: 2 };
export function wlSuction(r) {
  const s = r && typeof r.suction === 'string' ? r.suction : '';
  if (!s) return 'not known';
  return Object.prototype.hasOwnProperty.call(WL_SUCTION, s) ? s + ' · number ' + WL_SUCTION[s] : s;
}

export function wlBattery(r) {
  if (!r || typeof r.battery !== 'number') return 'not known';
  return Math.round(r.battery) + '%' + (r.charging ? ' · charging' : '');
}

/** The error he reports, in words; '' when there is none. */
export function wlError(r) {
  var e = r && r.error;
  if (!e) return '';
  return (e.text || 'he gives no words for it') + (e.code != null ? ' (code ' + e.code + ')' : '');
}

/** Whether anything can be sent to him, and if not, which of the three
    things that fail separately has failed. kind: null (reachable),
    'signin', 'bridge' or 'network'. why: the gateway's own words. */
export function wlReach(r) {
  if (!wlIsReading(r)) return null;
  var why = r.trouble ? String(r.trouble) : '';
  if (r.needs_signin || r.bridge === 'auth_error') {
    return { kind: 'signin', text: 'the sign-in has ended: needs the owner to sign in again', why: why };
  }
  if (r.bridge === 'offline' || r.bridge === 'no broker') {
    return { kind: 'bridge', text: 'the bridge is down' + (r.bridge === 'no broker' ? ' (no broker)' : ''), why: why };
  }
  if (r.trouble || r.reachable === false) return { kind: 'network', text: 'WALL-E is off the network', why: why };
  return { kind: null, text: 'reachable', why: '' };
}

/** Is he moving, or is something waiting on the owner? Then the reading is
    asked for more often. */
export function wlBusy(r) {
  return !!(wlIsReading(r) && (r.pending || r.state === 'cleaning' || r.state === 'returning'));
}

/** How he stands, in the few words beside his name: { text, cls } with cls
    '', 'ok', 'busy' or 'bad'. */
export function wlSummary(r) {
  if (!r) return { text: '—', cls: '' };
  if (r.installed === false) return { text: 'NOT INSTALLED', cls: '' };
  if (!wlIsReading(r)) return { text: 'NO READING', cls: 'bad' };
  if (r.pending) return { text: 'WAITING FOR YOUR YES', cls: 'busy' };
  var reach = wlReach(r);
  if (reach.kind === 'signin') return { text: 'SIGN IN AGAIN', cls: 'bad' };
  if (reach.kind === 'bridge') return { text: 'BRIDGE DOWN', cls: 'bad' };
  if (reach.kind === 'network') return { text: 'OFF THE NETWORK', cls: 'bad' };
  if (r.state === 'error' || r.error) return { text: 'ERROR', cls: 'bad' };
  if (!DOING[r.state] || r.state === 'unknown') return { text: 'NOT KNOWN', cls: '' };
  return { text: r.state.toUpperCase() + (typeof r.battery === 'number' ? ' · ' + Math.round(r.battery) + '%' : ''),
           cls: 'ok' };
}

/** The rooms of a clean, in words. */
export function wlRooms(rooms) {
  return rooms && rooms.length ? rooms.join(', ') : 'the whole floor';
}

/** The body of the owner's clean: the rooms picked, in WALL-E's own order,
    and one pass or two. { body } or, where it cannot be asked, { why }. */
export function wlCleanBody(rooms, picked, passes) {
  var list = (rooms || []).filter(function (n) { return picked.indexOf(n) >= 0; });
  passes = passes === 2 ? 2 : 1;
  if (passes === 2 && !list.length) return { why: 'Two passes needs a room or more: pick them above.' };
  return { body: { rooms: list, passes: passes } };
}

/** What deck-api said to a command: '' when it was done, otherwise why not,
    in its own words. A refusal is {"error": "refused", "why"}. */
export function wlRefusal(a) {
  if (!a) return 'node1 did not answer';
  if (a.error) return String(a.why || a.text || a.message || a.error);
  if (a.ok === false) return String(a.why || a.text || a.message || a.reason || 'refused');
  return '';
}

/** A journal entry as a line: { text, bad }. now in seconds. */
export function wlJournalLine(j, now) {
  j = j || {};
  var parts = [(j.at ? fmtAgo(j.at / 1000, now) + ' ago' : 'when not known'),
               WHO[j.role] || String(j.role || 'someone'), String(j.what || '')];
  if (j.switch) {
    var sw = SWITCHES.filter(function (s) { return s[0] === j.switch; })[0];
    parts.push((sw ? sw[1] : String(j.switch)) + (j.after === true ? ' on' : j.after === false ? ' off' : ''));
  }
  if (Array.isArray(j.rooms)) parts.push(wlRooms(j.rooms.map(String)));
  if (j.passes === 2) parts.push('two passes');
  if (SCREEN[j.screen]) parts.push(SCREEN[j.screen]);
  if (j.result) parts.push(String(j.result));
  return { text: parts.join(' · '), bad: /^refused/.test(String(j.result || '')) };
}

/* ── the card ───────────────────────────────────────────────────────────── */

function el(tag, cls, text) {
  var e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

function holdBtn(cls, text, aria, act) {
  var b = el('button', cls + ' hold-btn');
  b.type = 'button';
  b.setAttribute('aria-label', aria);
  b.appendChild(el('i', 'hold'));
  b.appendChild(el('span', '', text));
  wireHold(b, act);
  return b;
}

function tapBtn(cls, text, aria, act) {
  var b = el('button', cls, text);
  b.type = 'button';
  if (aria) b.setAttribute('aria-label', aria);
  b.addEventListener('click', act);
  return b;
}

/**
 * The card, in `host`.
 *   opts.get(path) -> JSON, opts.post(path, body) -> JSON (null when no answer)
 *   opts.count: an element that says how he stands; opts.countClass its class
 * Returns { paint(reading), refresh(), watch(on), close() }. watch(true)
 * reads now and then on the usual rhythm, quicker while he moves or a
 * request waits; close() stops every timer.
 */
export function walleView(host, opts) {
  var cur = null, picked = [], passes = 1, timer = null, watching = false, journalOpen = false;
  var lastRooms = '', lastSw = '', shownId = null, leftAt = 0, leftS = 0, tickT = null, busy = false;
  host.classList.add('swv', 'wlv');
  host.innerHTML = '';

  var empty = el('div', 'mem-empty');
  var head = el('div', 'wl-head'), name = el('b', '', 'WALL-E'), doing = el('span', '');
  head.appendChild(name);
  head.appendChild(doing);
  var rowsEl = el('div', 'card-rows wl-rows');

  // A clean Douglas asked for, waiting for the owner's yes. Built once; only
  // its words change, so a hold on APPROVE is never thrown away by a repaint.
  var ask = el('div', 'apv wl-ask'), askH = el('div', 'apv-h'), askU = el('span', 'apv-u');
  var askT = el('div', 'apv-t'), askWl = el('div', 'apv-w'), askWords = el('div', 'wl-words'), askWhy = el('div', 'apv-w');
  var askActs = el('div', 'mem-acts'), askNote = el('div', 'mem-note');
  var yes = holdBtn('go', 'HOLD TO APPROVE', 'hold to approve the clean Douglas asked for', function () { answer(true); });
  var no = tapBtn('', 'DENY', 'deny the clean Douglas asked for', function () { answer(false); });
  askActs.appendChild(yes);
  askActs.appendChild(no);
  [askH, askU, askT, askWl, askWords, askWhy, askActs, askNote].forEach(function (e) { ask.appendChild(e); });
  ask.hidden = true;

  // The owner's own control.
  var ctl = el('div', 'wl-ctl');
  var chipsH = el('h3', 'cam-jh', 'ROOMS · none picked is the whole floor');
  var chips = el('div', 'wl-chips');
  var passRow = el('div', 'wl-chips wl-passes');
  var one = tapBtn('wl-chip wl-pass', 'ONE PASS', 'one pass', function () { passes = 1; paintPlan(); });
  var two = tapBtn('wl-chip wl-pass', 'TWO PASSES', 'two passes: needs a room or more', function () {
    if (!picked.length) { say('Two passes needs a room or more: pick them above.', true); return; }
    passes = 2; paintPlan();
  });
  passRow.appendChild(one);
  passRow.appendChild(two);
  var plan = el('div', 'wl-plan'), off = el('div', 'wl-off');
  var acts = el('div', 'mem-acts wl-acts');
  var clean = holdBtn('go', 'HOLD TO CLEAN', 'hold to start a clean', function () {
    if (!cur) return;
    var b = wlCleanBody(cur.rooms, picked, passes);
    if (b.why) { say(b.why, true); return; }
    send('/api/walle/clean', b.body, 'Sent: clean ' + wlRooms(b.body.rooms) + (b.body.passes === 2 ? ', two passes' : '') +
      '. The card changes when he reports it.');
  });
  var pause = tapBtn('warn', 'PAUSE', 'pause WALL-E', function () {
    send('/api/walle/pause', {}, 'Sent: pause. The card changes when he reports it.');
  });
  var dock = holdBtn('', 'HOLD TO DOCK', 'hold to send WALL-E to the dock', function () {
    send('/api/walle/dock', {}, 'Sent: back to the dock. The card changes when he reports it.');
  });
  acts.appendChild(clean);
  acts.appendChild(pause);
  acts.appendChild(dock);
  var note = el('div', 'mem-note');
  [chipsH, chips, passRow, plan, off, acts, note].forEach(function (e) { ctl.appendChild(e); });

  var swH = el('h3', 'cam-jh', 'SWITCHES · each is off until switched on');
  var sw = el('div', 'sw-list wl-sw'), swNote = el('div', 'mem-note');
  var jBtn = tapBtn('mem-more wl-jb', 'THE JOURNAL', 'show the journal', function () {
    journalOpen = !journalOpen;
    jBtn.textContent = journalOpen ? 'HIDE THE JOURNAL' : 'THE JOURNAL';
    jr.hidden = !journalOpen;
    if (journalOpen) readJournal();
  });
  var jr = el('div', 'wl-journal');
  jr.hidden = true;
  var parts = [head, rowsEl, ask, ctl, swH, sw, swNote, jBtn, jr];
  host.appendChild(empty);
  parts.forEach(function (e) { host.appendChild(e); });

  function say(text, bad) {
    note.textContent = text;
    note.classList.toggle('bad', !!bad);
  }

  function send(path, body, ok) {
    if (busy) return;
    busy = true;
    say('', false);
    opts.post(path, body).then(function (a) {
      busy = false;
      var why = wlRefusal(a);
      say(why ? 'Not sent: ' + why : ok, !!why);
      refresh();
    });
  }

  function answer(ok) {
    if (!shownId || busy) return;
    busy = true;
    askNote.textContent = '';
    askNote.classList.remove('bad');
    // The id is the one on the screen when it was pressed.
    opts.post(ok ? '/api/walle/yes' : '/api/walle/no', { id: shownId }).then(function (a) {
      busy = false;
      var why = wlRefusal(a);
      askNote.textContent = why ? 'Not done: ' + why : ok ? 'Approved: it is sent.' : 'Denied: nothing was sent.';
      askNote.classList.toggle('bad', !!why);
      if (!why) say(askNote.textContent, false);
      refresh();
    });
  }

  function setSwitch(n, on) {
    swNote.textContent = '';
    opts.post('/api/walle/switch', { name: n, on: on }).then(function (a) {
      var why = wlRefusal(a);
      swNote.classList.toggle('bad', !!why);
      swNote.textContent = why ? 'Not switched: ' + why : '';
      refresh();
    });
  }

  function paintPlan() {
    if (passes === 2 && !picked.length) passes = 1;
    one.classList.toggle('on', passes === 1);
    two.classList.toggle('on', passes === 2);
    two.disabled = !picked.length;
    plan.textContent = 'Will clean ' + wlRooms((cur && cur.rooms || []).filter(function (n) {
      return picked.indexOf(n) >= 0;
    })) + ' · ' + (passes === 2 ? 'two passes' : 'one pass');
  }

  function paintChips(rooms) {
    var key = JSON.stringify(rooms);
    if (key === lastRooms) return;
    lastRooms = key;
    picked = picked.filter(function (n) { return rooms.indexOf(n) >= 0; });
    chips.innerHTML = '';
    if (!rooms.length) chips.appendChild(el('div', 'mem-empty', 'He has given no list of rooms: a clean is the whole floor.'));
    rooms.forEach(function (n) {
      var c = el('button', 'wl-chip' + (picked.indexOf(n) >= 0 ? ' on' : ''), n);
      c.type = 'button';
      c.setAttribute('aria-pressed', picked.indexOf(n) >= 0 ? 'true' : 'false');
      c.addEventListener('click', function () {
        var i = picked.indexOf(n);
        if (i >= 0) picked.splice(i, 1); else picked.push(n);
        c.classList.toggle('on', i < 0);
        c.setAttribute('aria-pressed', i < 0 ? 'true' : 'false');
        paintPlan();
      });
      chips.appendChild(c);
    });
  }

  function swRow(s, state) {
    var line = el('div', 'sw ' + (state ? 'on' : 'off'));
    var words = el('div', 'sw-w');
    words.appendChild(el('b', '', s[1]));
    words.appendChild(el('small', '', s[2]));
    line.appendChild(words);
    if (state) {
      line.appendChild(tapBtn('sw-b on', 'ON', 'switch ' + s[1] + ' off', function () { setSwitch(s[0], false); }));
    } else {
      // Giving something back takes a hold; taking it away, a touch.
      var b = el('button', 'sw-b off hold-btn');
      b.type = 'button';
      b.setAttribute('aria-label', 'hold to switch ' + s[1] + ' on');
      b.appendChild(el('i', 'hold'));
      b.appendChild(el('span', '', 'OFF · HOLD'));
      wireHold(b, function () { setSwitch(s[0], true); });
      line.appendChild(b);
    }
    return line;
  }

  function paintSwitches(s) {
    var key = JSON.stringify(s || null);
    if (key === lastSw) return;                 // unchanged: a hold under way is left alone
    lastSw = key;
    sw.innerHTML = '';
    if (!s) { sw.appendChild(el('div', 'mem-empty', 'The switches could not be read.')); return; }
    var known = SWITCHES.map(function (x) { return x[0]; });
    SWITCHES.forEach(function (x) { sw.appendChild(swRow(x, !!s[x[0]])); });
    // One this page has no words for is not hidden.
    Object.keys(s).sort().forEach(function (k) {
      if (known.indexOf(k) < 0) sw.appendChild(swRow([k, k, ''], !!s[k]));
    });
  }

  function paintOff(s) {
    if (!s) { off.textContent = ''; clean.disabled = pause.disabled = dock.disabled = false; return; }
    var master = !!s.on;
    clean.disabled = !master || !s.clean;
    pause.disabled = !master || !s.pause;
    dock.disabled = !master || !s.dock;
    var shut = [['clean', 'Clean'], ['pause', 'Pause'], ['dock', 'Dock']].filter(function (x) { return !s[x[0]]; });
    off.textContent = !master ? 'WALL-E is switched off below: nothing can be sent to him.'
      : shut.length ? 'Switched off below: ' + shut.map(function (x) { return x[1]; }).join(', ') + '.' : '';
  }

  function tick() {
    var s = Math.max(0, Math.round(leftS - (Date.now() - leftAt) / 1000));
    askU.textContent = s > 0 ? s + ' s left' : 'no longer waiting';
    yes.disabled = no.disabled = !(s > 0);
  }

  function paintAsk(p) {
    p = p && p.id ? p : null;
    if (!p) {
      shownId = null;
      ask.hidden = true;
      if (tickT) { clearInterval(tickT); tickT = null; }
      return;
    }
    if (p.id !== shownId) {
      askNote.textContent = '';
      askNote.classList.remove('bad');
    }
    shownId = p.id;
    ask.hidden = false;
    askH.textContent = 'DOUGLAS ASKED FOR A CLEAN · WAITING FOR YOUR YES';
    askT.textContent = 'Clean ' + wlRooms(p.rooms) + ' · ' + (p.passes === 2 ? 'two passes' : 'one pass');
    askWl.textContent = 'YOUR WORDS' + (p.line ? ' · on the ' + String(p.line) + ' line' : '');
    askWords.textContent = p.words ? '“' + String(p.words) + '”' : '(no words were sent with it)';
    askWhy.textContent = p.why ? 'WHY IT WAITS · ' + String(p.why) : '';
    askWhy.hidden = !p.why;
    leftS = typeof p.left_s === 'number' ? p.left_s : 0;
    leftAt = Date.now();
    tick();
    if (!tickT) tickT = setInterval(tick, 1000);
  }

  function paintCount(r) {
    if (!opts.count) return;
    var s = wlSummary(r);
    opts.count.textContent = s.text;
    opts.count.className = (opts.countClass || 'pill') + (s.cls ? ' ' + s.cls : '');
  }

  function paint(r) {
    cur = wlIsReading(r) ? r : null;
    paintCount(r);
    var on = !!cur;
    parts.forEach(function (e) { e.hidden = !on; });
    empty.hidden = on;
    if (!on) {
      empty.textContent = !r ? 'node1 did not answer.' : r.installed === false ? 'WALL-E is not installed on node1.'
        : 'WALL-E could not be read: ' + (wlRefusal(r) || 'no reading came back');
      paintAsk(null);
      jr.hidden = true;
      return;
    }
    jr.hidden = !journalOpen;
    var reach = wlReach(r), err = wlError(r), sum = wlSummary(r);
    doing.textContent = wlDoing(r).toUpperCase();
    head.className = 'wl-head' + (sum.cls === 'bad' ? ' bad' : sum.cls === 'busy' ? ' warn' : '');
    rowsEl.innerHTML = '';
    [['battery', wlBattery(r), false],
     ['doing', wlDoing(r), r.state === 'error'],
     ['reachable', reach.text + (reach.why ? ' · ' + reach.why : ''), !!reach.kind],
     ['error', err || 'none', !!err],
     ['suction', wlSuction(r), false],
     ['reading', wlAge(r.age_s), !(r.age_s <= OLD_S)]].forEach(function (x) {
      var d = el('div', 'card-row');
      d.appendChild(el('span', 'k', x[0]));
      d.appendChild(el('span', 'v' + (x[2] ? ' bad' : ''), x[1]));
      rowsEl.appendChild(d);
    });
    paintAsk(r.pending);
    paintChips(Array.isArray(r.rooms) ? r.rooms.map(String) : []);
    paintPlan();
    paintOff(r.switches);
    paintSwitches(r.switches);
    if (journalOpen) readJournal();
  }

  function readJournal() {
    if (!opts.get) return;
    opts.get('/api/walle/journal').then(function (d) {
      jr.innerHTML = '';
      var list = d && Array.isArray(d.journal) ? d.journal : null;
      if (!list) { jr.appendChild(el('div', 'mem-empty', 'The journal could not be read.')); return; }
      if (!list.length) { jr.appendChild(el('div', 'mem-empty', 'Nothing has been asked of him yet.')); return; }
      var now = Date.now() / 1000;
      list.slice(0, 30).forEach(function (j) {
        var l = wlJournalLine(j, now);
        jr.appendChild(el('div', 'cam-j' + (l.bad ? ' bad' : ''), l.text));
      });
    });
  }

  function schedule() {
    if (timer) { clearTimeout(timer); timer = null; }
    if (watching) timer = setTimeout(refresh, wlBusy(cur) ? BUSY_MS : EVERY_MS);
  }

  function refresh() {
    return opts.get('/api/walle').then(function (r) { paint(r); schedule(); });
  }

  return {
    paint: paint,
    refresh: refresh,
    watch: function (on) {
      if (!!on === watching) return;
      watching = !!on;
      if (watching) refresh(); else schedule();
    },
    close: function () {
      watching = false;
      schedule();
      if (tickT) { clearInterval(tickT); tickT = null; }
    },
  };
}

/* ── the line on IDLE ───────────────────────────────────────────────────── */

/** The line under the fleet on IDLE: { text, cls } with cls '' (muted),
    'up', 'warn' or 'bad'. */
export function wlIdleLine(r) {
  if (!r) return { text: 'no answer from node1', cls: '' };
  if (r.installed === false) return { text: 'not installed', cls: '' };
  if (!wlIsReading(r)) return { text: 'could not be read: ' + (wlRefusal(r) || 'no reading came back'), cls: 'bad' };
  var reach = wlReach(r), err = wlError(r);
  var text = wlDoing(r) + ' · ' + wlBattery(r) + ' · ' + wlAge(r.age_s);
  if (r.pending) return { text: 'Douglas asked for a clean · waiting for your yes · ' + text, cls: 'warn' };
  if (reach.kind) return { text: reach.text + ' · ' + text, cls: 'bad' };
  if (err) return { text: 'error: ' + err + ' · ' + text, cls: 'bad' };
  return { text: text, cls: 'up' };
}

var idleEl = null, idleOpen = null, idleLast = null, idleT = null, idleOn = false;

function paintIdleTile() {
  if (!idleEl) return;
  var l = wlIdleLine(idleLast);
  idleEl.className = 'idle-host wl-idle' + (l.cls ? ' ' + l.cls : '');
  idleEl.querySelector('span').textContent = l.text;
}

/** The element IDLE puts under its fleet: the same one every frame. */
export function walleIdleTile() {
  if (idleEl || typeof document === 'undefined') return idleEl;
  idleEl = document.createElement('button');
  idleEl.type = 'button';
  idleEl.setAttribute('aria-label', 'open WALL-E');
  idleEl.innerHTML = '<i></i><b>wall-e</b><span></span>';
  idleEl.addEventListener('click', function () { if (idleOpen) idleOpen(); });
  paintIdleTile();
  return idleEl;
}

/** What a touch on the line does: open his card. */
export function wireWalleIdle(open) { idleOpen = open; }

function idleRead() {
  getJSON('/api/walle').then(function (r) {
    idleLast = r;
    paintIdleTile();
    if (idleT) { clearTimeout(idleT); idleT = null; }
    if (idleOn) idleT = setTimeout(idleRead, wlBusy(r) ? BUSY_MS : EVERY_MS);
  });
}

/** Read while IDLE is the surface showing, and not otherwise. */
export function walleIdlePoll(on) {
  if (!!on === idleOn) return;
  idleOn = !!on;
  if (idleT) { clearTimeout(idleT); idleT = null; }
  if (idleOn) idleRead();
}
