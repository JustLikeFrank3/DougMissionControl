/* dougbeacon-control.js — DougBeacon in Mission Control: the lamp that
   shows what Douglas is doing.

   The name is not free to choose. The panel's browser has a content
   blocker, its lists block by name, and this file was first `beacon.js`,
   which EasyPrivacy blocks: one blocked module stops every script of the
   page, and the panel showed its frame and nothing else (2026-12-20).
   pi/deck-api/test_ui_names.py holds every file and route of the page to
   that.

   dougbeacon, on this Pi, follows Douglas by itself and keeps every rule
   about the lamp; this view only shows what it says and asks for changes.
   What is on it:

   - what the lamp shows now and why, and whether it follows Douglas, was
     set by hand, is being tested, or is left to its own page;
   - whether the lamp answers, and when it last did;
   - SET BY HAND: one of the states, or off, for a time that always ends;
     FOLLOW DOUGLAS goes back at once. A recording is shown over all of it;
   - TEST: every state in turn, or one for a few seconds;
   - the brightness of everything, and quiet hours with their own ceiling;
   - the map: each state's colour, way of moving and brightness.

   The wording and the arithmetic are pure and exported, so they run in
   node (tests/test_deck_ui.mjs). opts: get(path) -> JSON, post(path, body)
   -> JSON, type(title, text, save) to ask for a value, count: an element
   for the word beside the tab. */

import { wireHold } from './ui.js';
import { fmtAgo, fmtClock } from './format.js';

var LADDER = [5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100];
export var SPANS = [15, 30, 60, 240, 720];

/** [r, g, b] as #rrggbb. '' for anything that is not three bytes. */
export function hex(c) {
  if (!Array.isArray(c) || c.length !== 3) return '';
  var out = '#';
  for (var i = 0; i < 3; i++) {
    if (typeof c[i] !== 'number' || !(c[i] >= 0 && c[i] <= 255)) return '';
    out += Math.round(c[i]).toString(16).padStart(2, '0');
  }
  return out;
}

/** What was typed for a colour, as [r, g, b]: "#00c8ff", "0cf" or
    "0, 200, 255". null when it is none of them, so nothing is sent. */
export function parseColor(text) {
  var t = String(text == null ? '' : text).trim().toLowerCase();
  var m = /^#?([0-9a-f]{6})$/.exec(t);
  if (m) return [0, 2, 4].map(function (i) { return parseInt(m[1].slice(i, i + 2), 16); });
  m = /^#?([0-9a-f]{3})$/.exec(t);
  if (m) return m[1].split('').map(function (h) { return parseInt(h + h, 16); });
  m = /^(\d{1,3})[\s,]+(\d{1,3})[\s,]+(\d{1,3})$/.exec(t);
  if (m) {
    var c = [+m[1], +m[2], +m[3]];
    return c.every(function (x) { return x <= 255; }) ? c : null;
  }
  return null;
}

/** What was typed for a time of day, as "HH:MM": "7", "7:30", "0730",
    "22.00". null when it is not a time. */
export function parseClock(text) {
  var t = String(text == null ? '' : text).trim();
  var m = /^(\d{1,2})(?:[:.h ]?(\d{2}))?$/.exec(t);
  if (!m) return null;
  var h = +m[1], min = m[2] == null ? 0 : +m[2];
  if (h > 23 || min > 59) return null;
  return String(h).padStart(2, '0') + ':' + String(min).padStart(2, '0');
}

/** The next brightness up or down the ladder, never under `min`. */
export function stepPct(now, dir, min) {
  var floor = min == null ? 5 : min;
  var steps = LADDER.filter(function (x) { return x >= floor; });
  if (steps[0] !== floor) steps.unshift(floor);
  var v = typeof now === 'number' && isFinite(now) ? now : steps[steps.length - 1];
  if (dir > 0) {
    for (var i = 0; i < steps.length; i++) if (steps[i] > v) return steps[i];
    return steps[steps.length - 1];
  }
  for (var j = steps.length - 1; j >= 0; j--) if (steps[j] < v) return steps[j];
  return steps[0];
}

/** A length of time for a button: 15 MIN, 1 H, 12 H. */
export function spanSaid(minutes) {
  return minutes < 60 ? minutes + ' MIN' : (minutes / 60) + ' H';
}

function word(s) { return String(s || '').toUpperCase(); }

function left(until, now) {
  var s = Math.max(0, Math.round(until - now));
  if (s < 90) return s + ' s';
  var m = Math.round(s / 60);
  return m < 90 ? m + ' min' : Math.floor(m / 60) + ' h ' + (m % 60) + ' min';
}

/**
 * The top of the card: { title, sub, cls, count, color }.
 * `title` is what the lamp shows, `sub` why and who decides, `count` the
 * word beside the tab, `color` the lamp's colour now or ''. A lamp or a
 * service that is away is said here and nowhere dressed up as a state.
 */
export function beaconHead(v, now) {
  if (!v) return { title: 'NO ANSWER', sub: 'node1 did not answer', cls: 'bad', count: '—', color: '' };
  if (!v.installed) return { title: 'NOT INSTALLED', sub: v.message || '', cls: '', count: '—', color: '' };
  if (!v.up) return { title: 'NOT ANSWERING', sub: v.message || 'DougBeacon did not answer', cls: 'bad', count: 'DOWN', color: '' };
  var lamp = v.lamp || {}, shown = v.showing, want = v.wanted || {}, o = v.override, rt = v.runtime || {};
  var why = (v.reasons || {});
  var follows = rt.state ? word(rt.state) + (why[rt.why] && rt.why !== 'word' ? ' (' + why[rt.why] + ')' : '') : '';
  var color = shown && shown.look && shown.look.on !== false ? hex(shown.look.color) : '';
  var behind = !lamp.online || !shown || shown.state !== want.state || shown.mode !== v.mode;
  var out;
  if (v.mode === 'starting') {
    out = { title: 'STARTING', sub: 'Douglas has not been read yet: the lamp is left as it is', cls: 'busy', count: '…' };
  } else if (v.mode === 'lamp') {
    out = { title: 'LEFT TO ITS OWN PAGE', cls: 'busy', count: 'OWN PAGE',
            sub: 'nothing is sent to it' + (o ? ' for another ' + left(o.until, now) : '') +
                 (follows ? ' · Douglas: ' + follows : '') };
    color = '';
  } else if (v.mode === 'test') {
    out = { title: 'TEST: ' + word(want.state), cls: 'busy', count: 'TEST',
            sub: 'back by itself when the test is over' + (follows ? ' · Douglas: ' + follows : '') };
  } else if (v.mode === 'manual') {
    out = { title: 'SET BY HAND: ' + (want.state === 'color' ? 'A COLOUR' : word(want.state)), cls: 'busy',
            count: want.state === 'off' ? 'OFF' : 'BY HAND',
            sub: (o ? 'follows Douglas again in ' + left(o.until, now) + ' (' + fmtClock(o.until) + ')' : '') +
                 (follows ? ' · Douglas: ' + follows : '') };
  } else {
    out = { title: word(want.state), cls: want.state === 'error' ? 'bad' : 'ok', count: word(want.state),
            sub: (why[want.why] || want.why || '') + ' · following Douglas' };
  }
  if (!lamp.online) {
    out.cls = 'bad';
    out.count = 'NO LAMP';
    out.sub = 'the lamp is not answering, so it does not show this' + (out.sub ? ' · ' + out.sub : '');
    color = '';
  } else if (behind && v.mode !== 'lamp' && v.mode !== 'starting') {
    out.sub = 'not on the lamp yet · ' + out.sub;
  }
  out.color = color;
  return out;
}

var LAMP_WHY = { timeout: 'no answer in time', refused: 'nothing answers at its address', http: 'it answered with an error',
                 nonsense: 'its answer was not understood', unverified: 'it did not take what was sent',
                 effects: 'it has no steady effect to use', waiting: 'waiting before the next try' };

/** The lamp itself in a line: { text, bad }. */
export function lampLine(v, now) {
  var l = v && v.up && v.lamp;
  if (!l) return { text: '', bad: false };
  if (l.online) {
    var bits = ['answering', 'last ' + fmtAgo(l.last_ok, now) + ' ago'];
    if (l.firmware) bits.push('WLED ' + l.firmware);
    if (l.leds) bits.push(l.leds + ' LEDs');
    if (l.signal_pct != null) bits.push('Wi-Fi ' + l.signal_pct + ' %');
    return { text: bits.join(' · '), bad: false };
  }
  return { text: 'NOT ANSWERING' + (l.last_error ? ': ' + (LAMP_WHY[l.last_error] || l.last_error) : '') +
    ' · last answered ' + (l.last_ok ? fmtAgo(l.last_ok, now) + ' ago' : 'never') +
    (l.retry_in_s ? ' · next try in ' + Math.ceil(l.retry_in_s) + ' s' : ''), bad: true };
}

/** How Douglas is read, in a line: { text, bad }. */
export function douglasLine(v, now) {
  var d = v && v.up && v.douglas;
  if (!d) return { text: '', bad: false };
  if (d.reach === 'starting') return { text: 'not read yet', bad: false };
  if (d.reach !== 'ok') {
    return { text: 'NOT ANSWERING · last read ' + (d.last_ok ? fmtAgo(d.last_ok, now) + ' ago' : 'never'), bad: true };
  }
  var bits = [d.word || '—'];
  if (d.recording) bits.push(d.recording === 'paused' ? 'recording paused' : 'recording');
  if (d.pending) bits.push('waiting for a yes');
  if (d.job) bits.push('job ' + d.job);
  if (d.editor) bits.push('work at his editor');
  return { text: bits.join(' · '), bad: false };
}

/** Quiet hours in a phrase. */
export function quietSaid(q, now) {
  if (!q) return '';
  return (q.on ? q.from + ' to ' + q.to + ', at most ' + q.max + ' %' : 'off (' + q.from + ' to ' + q.to + ')') +
    (q.on && now ? ' · in force now' : '');
}

/** What decides whether the card has to be drawn again: everything but the
    readings that only count time. A hold under way is left alone. */
export function beaconKey(v) {
  if (!v || !v.up) return JSON.stringify([v && v.installed, v && v.up, v && v.message]);
  var o = v.override;
  return JSON.stringify([v.mode, v.wanted, v.testing, o && [o.kind, o.state, o.until], v.settings,
    v.lamp && v.lamp.online, v.states, v.motions]);
}

/* ── the view ─────────────────────────────────────────────────────────── */

function el(tag, cls, text) {
  var e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

function tapButton(text, cls, act, aria) {
  var b = el('button', 'sw-b ' + cls, text);
  b.type = 'button';
  if (aria) b.setAttribute('aria-label', aria);
  b.addEventListener('click', act);
  return b;
}

function holdButton(label, act, text) {
  var b = el('button', 'sw-b off hold-btn');
  b.type = 'button';
  b.setAttribute('aria-label', 'hold to ' + label);
  b.appendChild(el('i', 'hold'));
  b.appendChild(el('span', '', text + ' · HOLD'));
  wireHold(b, act);
  return b;
}

function swatch(color) {
  var s = el('i', 'bcn-dot');
  var h = hex(color);
  if (h) s.style.background = h; else s.classList.add('none');
  return s;
}

function row(title, small) {
  var line = el('div', 'sw'), w = el('div', 'sw-w');
  var b = el('b', '', title), s = el('small', '', small || '');
  w.appendChild(b);
  w.appendChild(s);
  line.appendChild(w);
  return { line: line, title: b, small: s };
}

export function beaconView(host, opts) {
  var last = null, view = null, span = 1;                  // 30 minutes until another is chosen
  host.classList.add('swv', 'bcnv');
  host.innerHTML = '';
  var head = el('div', 'bcn-head'), body = el('div', 'bcn-body'), note = el('div', 'mem-note');
  [head, note, body].forEach(function (x) { host.appendChild(x); });
  var live = {};

  function said(a, ok) {
    note.classList.toggle('bad', !(a && a.ok));
    note.textContent = a && a.ok ? ok : (a && (a.message || a.error)) || 'node1 did not answer';
    if (a && a.ok) { a.installed = true; a.up = true; paint(a); } else refresh();
  }
  function change(payload, ok) {
    note.textContent = '';
    opts.post('/api/beacon', payload).then(function (a) { said(a, ok); });
  }
  function settings(what, ok) { change(Object.assign({ op: 'settings' }, what), ok); }
  function byHand(what, ok) { change(Object.assign({ op: 'override', minutes: SPANS[span] }, what), ok); }

  function ask(title, text, parse, bad, save) {
    if (!opts.type) return;
    opts.type(title, text, function (typed) {
      var got = parse(typed);
      if (got == null) { note.classList.add('bad'); note.textContent = bad; return; }
      save(got);
    });
  }

  function frame(v) {
    head.innerHTML = '';
    body.innerHTML = '';
    live = {};
    if (!v || !v.installed || !v.up) {
      var h = beaconHead(v, 0);
      body.appendChild(el('div', 'mem-empty', h.title === 'NOT INSTALLED' ? h.sub
        : h.title === 'NO ANSWER' ? 'node1 did not answer.' : 'DougBeacon is not answering on node1: ' + h.sub));
      return;
    }
    var s = v.settings || {}, q = s.quiet || {}, map = s.map || {}, states = v.states || [];

    // what it shows, and who decides
    var top = row('', '');
    top.line.classList.add('bcn-top');
    live.dot = swatch(null);
    top.line.insertBefore(live.dot, top.line.firstChild);
    live.title = top.title;
    live.sub = top.small;
    if (v.mode !== 'runtime' && v.mode !== 'starting') {
      top.line.appendChild(tapButton('FOLLOW DOUGLAS', 'on bcn-wide', function () {
        change({ op: 'release' }, 'Following Douglas again.');
      }, 'give the lamp back to Douglas'));
    }
    head.appendChild(top.line);
    var lamp = row('The lamp', ''), dgl = row('Douglas, as it is read', '');
    live.lamp = lamp.small;
    live.dgl = dgl.small;
    var two = el('div', 'bcn-two');
    two.appendChild(lamp.line);
    two.appendChild(dgl.line);
    head.appendChild(two);

    // by hand
    body.appendChild(el('h3', 'cam-jh', 'SET BY HAND · ends by itself, and a recording is shown over it'));
    var hand = el('div', 'bcn-chips');
    hand.appendChild(tapButton('FOR ' + spanSaid(SPANS[span]), 'none bcn-span', function () {
      span = (span + 1) % SPANS.length;
      last = null;
      paint(view);
    }, 'how long: tap for another'));
    states.forEach(function (name) {
      var b = tapButton('', 'on bcn-chip', function () {
        byHand({ kind: 'state', state: name }, 'Set to ' + name + ' for ' + spanSaid(SPANS[span]).toLowerCase() + '.');
      }, 'show ' + name + ' for ' + spanSaid(SPANS[span]));
      b.appendChild(swatch((map[name] || {}).color));
      b.appendChild(el('span', '', word(name)));
      hand.appendChild(b);
    });
    hand.appendChild(tapButton('LAMP OFF', 'off bcn-chip', function () {
      byHand({ kind: 'off' }, 'The lamp is off for ' + spanSaid(SPANS[span]).toLowerCase() + '.');
    }, 'switch the lamp off for ' + spanSaid(SPANS[span])));
    hand.appendChild(tapButton('ITS OWN PAGE', 'off bcn-chip', function () {
      byHand({ kind: 'lamp' }, 'Left to its own page for ' + spanSaid(SPANS[span]).toLowerCase() + '.');
    }, 'send nothing to the lamp for ' + spanSaid(SPANS[span])));
    hand.appendChild(tapButton(v.testing ? 'TESTING…' : 'TEST ALL', 'on bcn-chip', function () {
      change({ op: 'test' }, 'Showing every state in turn.');
    }, 'show every state in turn'));
    body.appendChild(hand);

    // how bright
    body.appendChild(el('h3', 'cam-jh', 'BRIGHTNESS'));
    var br = row('Everything at ' + s.brightness + ' %', 'each state has its own level below; this scales them all');
    br.line.appendChild(tapButton('−', 'on bcn-step', function () {
      settings({ brightness: stepPct(s.brightness, -1) }, 'Dimmer.');
    }, 'dimmer'));
    br.line.appendChild(tapButton('+', 'on bcn-step', function () {
      settings({ brightness: stepPct(s.brightness, 1) }, 'Brighter.');
    }, 'brighter'));
    body.appendChild(br.line);
    var qr = row('Quiet hours', quietSaid(q, s.quiet_now));
    function quiet(part, ok) { settings({ quiet: Object.assign({}, q, part) }, ok); }
    qr.line.appendChild(tapButton(q.from || '—', 'none bcn-time', function () {
      ask('QUIET HOURS FROM (like 22:00)', q.from, parseClock, 'Not a time of day: nothing was changed.',
        function (t) { quiet({ from: t }, 'Quiet hours from ' + t + '.'); });
    }, 'when quiet hours begin'));
    qr.line.appendChild(tapButton(q.to || '—', 'none bcn-time', function () {
      ask('QUIET HOURS TO (like 07:00)', q.to, parseClock, 'Not a time of day: nothing was changed.',
        function (t) { quiet({ to: t }, 'Quiet hours to ' + t + '.'); });
    }, 'when quiet hours end'));
    qr.line.appendChild(tapButton('−', 'on bcn-step', function () {
      quiet({ max: stepPct(q.max, -1, 1) }, 'Quiet hours dimmer.');
    }, 'quiet hours dimmer'));
    qr.line.appendChild(tapButton('+', 'on bcn-step', function () {
      quiet({ max: stepPct(q.max, 1, 1) }, 'Quiet hours brighter.');
    }, 'quiet hours brighter'));
    qr.line.appendChild(tapButton(q.on ? 'ON' : 'OFF', q.on ? 'on bcn-time' : 'off bcn-time', function () {
      quiet({ on: !q.on }, q.on ? 'Quiet hours are off.' : 'Quiet hours are on.');
    }, q.on ? 'switch quiet hours off' : 'switch quiet hours on'));
    body.appendChild(qr.line);

    // the map
    body.appendChild(el('h3', 'cam-jh', 'WHAT EACH STATE LOOKS LIKE'));
    var motions = v.motions || [], changed = false;
    states.forEach(function (name) {
      var e = map[name] || {};
      changed = changed || !!e.changed;
      var r = row(word(name) + (e.changed ? ' ·' : ''), hex(e.color) + ' · ' + e.motion + ' · ' + e.brightness + ' %' +
        (e.seconds ? ' · for ' + e.seconds + ' s' : '') + (e.changed ? ' · changed' : ''));
      r.line.insertBefore(swatch(e.color), r.line.firstChild);
      function entry(part, ok) {
        var m = {};
        m[name] = part;
        settings({ map: m }, ok);
      }
      r.line.appendChild(tapButton('COLOUR', 'on bcn-mid', function () {
        ask('COLOUR FOR ' + word(name) + ' (like #00c8ff)', hex(e.color), parseColor,
          'Not a colour: nothing was changed.', function (c) { entry({ color: c }, word(name) + ' is ' + hex(c) + '.'); });
      }, 'the colour of ' + name));
      r.line.appendChild(tapButton(word(e.motion), 'on bcn-mid', function () {
        var next = motions[(motions.indexOf(e.motion) + 1) % motions.length];
        entry({ motion: next }, word(name) + ' is ' + next + '.');
      }, 'how ' + name + ' moves: tap for another'));
      r.line.appendChild(tapButton('−', 'on bcn-step', function () {
        entry({ brightness: stepPct(e.brightness, -1) }, word(name) + ' dimmer.');
      }, name + ' dimmer'));
      r.line.appendChild(tapButton('+', 'on bcn-step', function () {
        entry({ brightness: stepPct(e.brightness, 1) }, word(name) + ' brighter.');
      }, name + ' brighter'));
      r.line.appendChild(tapButton('SHOW', 'none bcn-mid', function () {
        change({ op: 'test', state: name }, 'Showing ' + name + ' for a few seconds.');
      }, 'show ' + name + ' on the lamp for a few seconds'));
      body.appendChild(r.line);
    });
    if (changed) {
      var d = row('The colours it came with', 'puts every state back; brightness and quiet hours stay');
      d.line.appendChild(holdButton('put the map back', function () {
        settings({ reset: true }, 'The map is as it came.');
      }, 'DEFAULTS'));
      body.appendChild(d.line);
    }

    live.journal = el('div', 'cam-journal');
    body.appendChild(live.journal);
  }

  function paint(v) {
    view = v;
    var now = (v && v.now) || Date.now() / 1000;
    var key = beaconKey(v) + span;
    if (key !== last) { last = key; frame(v); }
    var h = beaconHead(v, now);
    if (opts.count) {
      opts.count.textContent = h.count;
      opts.count.className = 'ntc-n ' + h.cls;
    }
    if (!live.title) return;
    live.title.textContent = h.title;
    live.title.className = 'bcn-state ' + h.cls;
    live.sub.textContent = h.sub;
    live.dot.style.background = h.color || '';
    live.dot.classList.toggle('none', !h.color);
    var l = lampLine(v, now), d = douglasLine(v, now);
    live.lamp.textContent = l.text;
    live.lamp.className = l.bad ? 'bad' : '';
    live.dgl.textContent = d.text;
    live.dgl.className = d.bad ? 'bad' : '';
    live.journal.innerHTML = '';
    live.journal.appendChild(el('h3', 'cam-jh', 'WHAT IT SHOWED'));
    (v.journal || []).slice(0, 12).forEach(function (j) {
      live.journal.appendChild(el('div', 'cam-j' + (j.state === 'error' ? ' bad' : ''),
        fmtClock(j.at) + ' · ' + (j.mode === 'lamp' ? 'left to its own page' : word(j.state)) +
        (j.mode === 'manual' ? ' · by hand' : j.mode === 'test' ? ' · test'
          : (v.reasons || {})[j.why] && j.why !== 'word' ? ' · ' + v.reasons[j.why] : '')));
    });
    if (!(v.journal || []).length) live.journal.appendChild(el('div', 'cam-j', 'Nothing yet.'));
  }

  function refresh() { return opts.get('/api/beacon').then(paint); }

  // While the card is looked at it is read every two seconds, since what
  // the lamp shows changes by the second; otherwise whoever holds this
  // reads it now and then for the word beside the tab.
  var timer = null;
  function watch(on) {
    if (!on === !timer) return;
    if (timer) { clearInterval(timer); timer = null; }
    if (on) { refresh(); timer = setInterval(refresh, 2000); }
  }

  return { refresh: refresh, paint: paint, watch: watch };
}
