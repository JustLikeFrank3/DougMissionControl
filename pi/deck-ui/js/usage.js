/* usage.js — the AI USAGE line on DECK and the card it opens.

   How much of the Claude and ChatGPT plans is used, and when each allowance
   comes back. Observed numbers only: deck-api hands over each provider's
   newest true reading (/api/usage) and this draws it, with its age. A reset
   time is a clock time, so the countdown runs here between readings; a
   percentage is only as fresh as its reading, and a reading taken before a
   window's reset says nothing about the new window - it shows as unknown,
   never as zero.

   The top half is pure (no DOM, the clock passed in), so it is tested in node
   by tests/test_deck_ui.mjs. */

import { $, rows, getJSON } from './ui.js';
import { fmtAgo, fmtClock } from './format.js';

var NAMES = { claude: 'CLAUDE', chatgpt: 'CHATGPT' };
var DAYS = ['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];
/** A reading older than this is said to be old, on the card and on the line. */
export var STALE_S = 900;

function pad(n) { return String(n).padStart(2, '0'); }

/** Time left until a reset, in the two coarsest units that still read. */
export function useLeft(resetsAt, now) {
  if (!resetsAt) return '';
  var s = Math.round(resetsAt - now);
  if (s <= 0) return 'now';
  var m = Math.floor(s / 60);
  if (m < 1) return '< 1 m';
  if (m < 60) return m + ' m';
  var h = Math.floor(m / 60);
  if (h < 24) return h + ' h ' + (m % 60) + ' m';
  return Math.floor(h / 24) + ' d ' + (h % 24) + ' h';
}

/** The clock time of a reset: today's as HH:MM, another day's with its day. */
export function useWhen(resetsAt, now) {
  if (!resetsAt) return '';
  var d = new Date(resetsAt * 1000), n = new Date(now * 1000);
  var hm = pad(d.getHours()) + ':' + pad(d.getMinutes());
  var today = d.getFullYear() === n.getFullYear() && d.getMonth() === n.getMonth()
    && d.getDate() === n.getDate();
  return today ? hm : DAYS[d.getDay()] + ' ' + hm;
}

/** One window as the card draws it. `pace` is how far through the window the
    clock is (0..1): 68% used with 97% of the week gone is well inside the
    allowance, and the same 68% on day two is not. */
export function useWindow(w, now) {
  var over = !!w.resets_at && w.resets_at <= now;
  var pct = over || typeof w.used_pct !== 'number' ? null : w.used_pct;
  var pace = null;
  if (!over && w.resets_at && w.window_min) {
    pace = Math.max(0, Math.min(1, 1 - (w.resets_at - now) / (w.window_min * 60)));
  }
  return {
    label: w.label || 'LIMIT',
    pct: pct,
    pctText: pct === null ? '—' : Math.round(pct) + '%',
    level: pct === null ? 'none' : pct >= 95 ? 'bad' : pct >= 80 ? 'warn' : 'ok',
    fill: pct === null ? 0 : Math.max(0, Math.min(100, pct)),
    pace: pace,
    left: over ? '' : useLeft(w.resets_at, now),
    when: over ? '' : useWhen(w.resets_at, now),
    over: over,
  };
}

/** One provider as the card draws it. `live` is a reading that answered and is
    recent; `stale` has numbers that are old or whose last asking failed;
    `none` has never been read. */
export function useProvider(p, now) {
  p = p || {};
  var wins = (p.windows || []).map(function (w) { return useWindow(w, now); });
  var old = !p.at || now - p.at > STALE_S;
  return {
    id: p.id,
    name: NAMES[p.id] || String(p.id || '').toUpperCase(),
    plan: String(p.plan || '').toUpperCase(),
    state: !wins.length ? 'none' : (!p.ok || old) ? 'stale' : 'live',
    windows: wins,
    extras: (p.extras || []).map(function (e) { return [e.k, e.v]; }),
    note: p.note || '',
    at: p.at || 0,
  };
}

/** The line on DECK: each provider's fullest window, and the worst of them
    as the line's state. A provider with nothing known reads as a dash. */
export function useSummary(data, now) {
  var out = { text: '—', level: 'none' };
  if (!data || !Array.isArray(data.providers)) return out;
  var rank = { none: 0, ok: 1, warn: 2, bad: 3 };
  out.text = data.providers.map(function (p) {
    var v = useProvider(p, now), top = null;
    v.windows.forEach(function (w) {
      if (w.pct !== null && (top === null || w.pct > top.pct)) top = w;
    });
    if (top && rank[top.level] > rank[out.level]) out.level = top.level;
    return v.name + ' ' + (top ? top.pctText : '—');
  }).join(' · ');
  return out;
}

/* ── the line and the card ──────────────────────────────────────────────── */

var data = null, fetchedAt = 0, asking = false;
var pollT = null, openT = null;
var LINE_EVERY_MS = 300000;   // the line, while DECK is up
var CARD_EVERY_MS = 60000;    // the card, while it is open
var TICK_MS = 15000;          // countdowns, between readings

function el(tag, cls, text) {
  var e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function paintLine() {
  var bar = $('use-tile');
  if (!bar) return;
  var s = useSummary(data, Date.now() / 1000);
  bar.dataset.state = s.level;
  $('use-tile-sub').textContent = s.text;
}

function card(v, now) {
  var c = el('div', 'use-card');
  c.dataset.state = v.state;
  var top = el('div', 'use-top');
  top.appendChild(el('span', 'use-name', v.name));
  top.appendChild(el('span', 'use-plan', v.state === 'none' ? 'NOT LINKED' : v.plan));
  c.appendChild(top);

  v.windows.forEach(function (w) {
    var win = el('div', 'use-win');
    win.dataset.level = w.level;
    var head = el('div', 'use-wl');
    head.appendChild(el('span', 'use-label', w.label));
    head.appendChild(el('span', 'use-pct', w.pctText));
    win.appendChild(head);
    var bar = el('div', 'use-bar');
    var fill = el('div', 'use-fill');
    fill.style.width = w.fill + '%';
    bar.appendChild(fill);
    if (w.pace !== null) {
      var pace = el('div', 'use-pace');
      pace.style.left = (w.pace * 100) + '%';
      bar.appendChild(pace);
    }
    win.appendChild(bar);
    var sub = el('div', 'use-sub');
    sub.appendChild(el('span', '', w.over
      ? 'RESET SINCE THIS READING · WAITING FOR A NEW ONE'
      : w.left ? 'RESETS IN ' + w.left + ' · ' + w.when : 'NO RESET TIME GIVEN'));
    if (w.pace !== null) {
      sub.appendChild(el('span', '', Math.round(w.pace * 100) + '% OF THE WINDOW GONE'));
    }
    win.appendChild(sub);
    c.appendChild(win);
  });

  if (v.extras.length) {
    var ex = el('div', 'h-rows use-rows');
    rows(ex, v.extras);
    c.appendChild(ex);
  }
  var foot = el('div', 'use-note');
  if (v.state === 'none') foot.textContent = v.note || 'nothing has been read yet';
  else {
    foot.textContent = 'READ ' + fmtClock(v.at) + ' · ' + fmtAgo(v.at, now) + ' AGO'
      + (v.state === 'stale' && v.note ? ' · ' + v.note : '');
  }
  if (v.state === 'stale') foot.classList.add('old');
  c.appendChild(foot);
  return c;
}

function paintCard() {
  var modal = $('use-modal');
  if (!modal || modal.hidden) return;
  var now = Date.now() / 1000;
  var box = $('use-cards');
  box.innerHTML = '';
  if (!data || !Array.isArray(data.providers)) {
    box.appendChild(el('div', 'use-wait', asking ? 'ASKING THE WORKSTATION…' : 'deck-api did not answer'));
    $('use-foot').textContent = '';
    return;
  }
  data.providers.forEach(function (p) { box.appendChild(card(useProvider(p, now), now)); });
  $('use-foot').textContent = data.reason
    ? 'NO NEW READING: ' + data.reason
    : asking ? 'ASKING THE WORKSTATION…' : 'READ ON THE WORKSTATION · NUMBERS ONLY';
}

function ask() {
  if (asking) return;
  asking = true;
  paintCard();
  getJSON('/api/usage').then(function (d) {
    asking = false;
    fetchedAt = Date.now();
    // A dead link keeps the last reading on screen: its age is on the card.
    if (d && Array.isArray(d.providers)) data = d;
    paintLine();
    paintCard();
  });
}

function shut() {
  var modal = $('use-modal');
  if (modal) modal.hidden = true;
  if (openT) { clearInterval(openT); openT = null; }
}

function open() {
  $('use-modal').hidden = false;
  ask();
  if (openT) clearInterval(openT);
  var ticks = 0;
  openT = setInterval(function () {
    ticks += TICK_MS;
    if (ticks >= CARD_EVERY_MS) { ticks = 0; ask(); }
    else paintCard();
  }, TICK_MS);
}

/** The line reads while DECK is the surface showing; leaving DECK puts the
    card away, since it belongs to that surface and to nothing else. */
export function usePoll(on) {
  if (on && !pollT) {
    if (Date.now() - fetchedAt > LINE_EVERY_MS) ask();
    pollT = setInterval(ask, LINE_EVERY_MS);
  } else if (!on && pollT) {
    clearInterval(pollT);
    pollT = null;
    shut();
  }
}

export function wireUsage() {
  // A page caught mid-deploy with the old markup: no line to wire, and the
  // rest of the panel's wiring must still run.
  if (!$('use-tile') || !$('use-modal')) return;
  $('use-tile').addEventListener('click', open);
  $('use-close').addEventListener('click', shut);
  // A touch on the dimmed panel around the card puts it away too.
  $('use-modal').addEventListener('click', function (e) {
    if (e.target === $('use-modal')) shut();
  });
}
