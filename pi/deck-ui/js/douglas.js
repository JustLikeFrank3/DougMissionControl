/* douglas.js — Douglas, the AI, on the panel.

   Four things live here:
     - the DOUGLAS status line under the DECK boot tiles, painted from the SSE
       frame's fleet probe (s.douglas), which runs whether or not anyone is
       looking;
     - the mark in the top bar while a change of his waits for a yes, from
       the same frame: amber and steady while it waits, pulsing while a page
       of his about it has not been seen, steady again once it has, and gone
       when the change is answered or runs out. It is in the bar because the
       bar is on every surface, and above his face when that has the screen;
     - the DOUGLAS surface, painted from /api/douglas (douglas-agent's /status
       passed through), polled only while that surface shows;
     - push-to-talk. The panel has no microphone, so a press asks Douglas to
       have DougVoice listen and a release ends the utterance — the same as
       DougVoice's own button. The button's colour is the voice pipeline's
       OBSERVED state from the next poll, never the press: a press Douglas
       did not hear must not look heard.

   Absent is not zero: with the agent unreachable every meter reads "—", not
   0 %, because an idle Douglas and a missing one are different facts. */

import { ownerConversation } from './conversation.js';
import { $, rows, post, getJSON } from './ui.js';
import { openKeyboard, closeKeyboard, keyboardOpen } from './keyboard.js';
import { fmtAgo } from './format.js';
import { memoryView, didView } from './memory.js';
import { servicesLine, diskPct, cardView } from './fleet.js';
import { noticesView, navNotices } from './notices.js';
import { retroView } from './retro.js';
import { galleryView } from './gallery.js';
import { approvalView, switchesView, jobView, chatsView, chatsCount, cueView, cueShort, cardPanel } from './owner.js';
import { camerasView } from './cameras.js';
import { walleView } from './walle.js';
import { beaconView } from './dougbeacon-control.js';
import { convoLog, whoLabel } from './convo.js';
import { meetingsView, recMark, micView } from './secretary.js';
import { acqView, labView } from './crew.js';

var POLL_MS = 2000, POLL_FAST_MS = 500;   // fast while talking: state moves
var timer = null, timerMs = 0, last = null, pressed = false, convo = null, surfaceOn = false;
var talkHold = 0;              // until when the strip's TALK keeps a word of its own over the poll's

/* The strip's TALK is seen from every surface, where the note under the
   talk button is not: what became of a press is said on it too. */
function talkSay(msg, ms) {
  var s = $('nav-talk-s');
  if (!s) return;
  s.textContent = String(msg || '').toLowerCase();
  talkHold = Date.now() + (ms || 6000);
}

var MEM_MS = 20000;                       // his memory moves by the minute, not the second
var tab = 'convo', memory = null, did = null, notices = null, retro = null, gallery = null, memTimer = null;
var approval = null, switches = null, job = null, cameras = null, chats = null, cue = null, gcard = null;
var beacon = null;
var meetings = null, rec = { cur: null, at: 0, timer: null }, walle = null;
// Whose readings fill the right-hand column: his own ('douglas'), Old Man
// Doug's ('acq') or the workstation's card's ('lab'). The live frame is
// kept for the last two, which do not come from his agent.
var who = 'douglas', frame = null;

/* ── DECK status line + nav subtitle (SSE frame) ──────────────────────── */

export function paintDouglasTile(dgl) {
  dgl = dgl || {};
  var m = dgl.model || {};
  var state, text;
  if (!dgl.up) { state = 'down'; text = 'UNREACHABLE'; }
  else if (m.state === 'running') {
    state = 'running';
    text = (m.name ? m.name.toUpperCase() + ' · ' : '') + 'ONLINE';
  } else if (m.state === 'loading') { state = 'loading'; text = 'LOADING MODEL'; }
  else { state = 'down'; text = 'MODEL SERVER DOWN'; }
  // What the watch raised and nobody has seen yet, wherever the panel is:
  // under his name in the top bar, and on his line here.
  var ntc = navNotices(dgl.notices);
  var bar = $('dgl-tile');
  if (bar) {
    bar.dataset.state = state;
    $('dgl-tile-sub').textContent = text + (ntc ? ' · ' + ntc.text.toUpperCase() : '');
  }
  // A change of his that waits for a yes is said under his name too; only
  // a critical notice is said before it.
  // The mark for it is in the top bar: a touch on it opens DOUGLAS, where
  // the change is read and answered. The touch itself answers nothing.
  if (!cue && $('dgl-cue')) cue = cueView($('dgl-cue'));
  var waiting = cue ? cue.paint(dgl.up ? dgl.waiting : null) : null;
  // A meeting being recorded is said beside it, on every surface, for as
  // long as it goes on: counted from his clock, between frames as well.
  rec.cur = dgl.up ? dgl.recording || null : null;
  rec.at = Date.now();
  paintRec();
  if (rec.cur && !rec.timer) rec.timer = setInterval(paintRec, 1000);
  if (!rec.cur && rec.timer) { clearInterval(rec.timer); rec.timer = null; }
  var nav = $('nav-douglas');
  if (nav) {
    nav.textContent = !dgl.up ? 'offline' : state === 'loading' ? 'loading'
      : state !== 'running' ? 'no model' : ntc && ntc.critical ? ntc.text
      : waiting ? cueShort(waiting) : ntc ? ntc.text : 'online';
    nav.parentNode.classList.toggle('alert', state !== 'running' || !!ntc || !!waiting);
    nav.parentNode.classList.toggle('grave', !!ntc && ntc.critical);
  }
}

/* The two machines that work for him, from each live frame: what each is
   doing is said on its button whichever of the three is being read, and
   the one being read is drawn again without waiting for his agent. */
export function paintDouglasCrew(s) {
  frame = s || null;
  if (surfaceOn) paintSys(last && last.agent ? last : null);
}

function paintRec() {
  var el = $('rec-cue');
  if (!el) return;
  var mark = recMark(rec.cur, rec.at, Date.now());
  el.hidden = !mark;
  el.dataset.state = mark ? mark.state : 'none';
  el.textContent = mark ? mark.text + (mark.scope === 'house' ? ' · THE HOUSE' : mark.scope === 'phone' ? ' · A PHONE' : '') : '';
}

/* ── surface poll ─────────────────────────────────────────────────────── */

let ownerChat, ownerButton;
function syncConversation() {
  if (!ownerChat) return;
  const unlocked = memory.owner.active(), active = tab === 'convo';
  ownerButton.hidden = !active;
  ownerButton.textContent = unlocked ? 'Lock owner conversation' : 'Unlock owner conversation';
  ownerChat.root.hidden = !active || !unlocked;
  $('dgl-log').hidden = !active || unlocked;
  ownerChat.observe(active && unlocked && memory.owner.paired());
}
export function douglasPoll(on) {
  if (!on && surfaceOn && keyboardOpen()) closeKeyboard();     // leaving the surface
  surfaceOn = on;
  if (walle) walle.watch(on && tab === 'wl');
  repoll();
}

/* Polled while his surface shows, and also, from anywhere, for as long as
   a turn begun with the strip's TALK button goes on. */
function repoll() {
  memoryPoll(surfaceOn);
  var busy = pressed || isBusy(last);
  var want = !(surfaceOn || busy) ? 0 : busy ? POLL_FAST_MS : POLL_MS;
  if (want === timerMs) return;
  if (timer) { clearInterval(timer); timer = null; }
  timerMs = want;
  if (want) { tick(); timer = setInterval(tick, want); }
}

/* What he remembers and what he did are read only while their tab shows;
   the count beside MEMORY is kept while the surface does. */
function tickMemory() {
  if (!memory) return;
  if (tab === 'mem') memory.refresh();
  else memory.glance();
  if (tab === 'did') did.refresh();
  if (tab === 'cam' && cameras) cameras.refresh();
  if (walle && tab !== 'wl') walle.refresh();      // the word beside the tab; on it, the card reads itself
  if (beacon && tab !== 'bcn') beacon.refresh();       // off its tab: only the word beside it
  if (tab === 'mt' && meetings) meetings.refresh();
  if (notices) notices.refresh();           // its count shows whichever tab is up
  if (retro) { if (tab === 'rl') retro.refresh(); else { retro.close(); retro.glance(); } }
  // PhotoLab is the owner's: off its tab no picture of his is kept in this page, only the count.
  if (gallery) { if (tab === 'pl') gallery.refresh(); else { gallery.close(); gallery.glance(); } }
}

function memoryPoll(on) {
  if (beacon) beacon.watch(on && tab === 'bcn');       // the lamp's card is live only while it is looked at
  if (!on === !memTimer) return;
  if (memTimer) { clearInterval(memTimer); memTimer = null; }
  if (on) { tickMemory(); memTimer = setInterval(tickMemory, MEM_MS); }
}

/** Put one of the tabs up, from another surface: IDLE's WALL-E line. */
export function douglasTab(name) { if ($('dgl-tabs')) showTab(name); }

function showTab(name) {
  tab = name;
  [].forEach.call($('dgl-tabs').children, function (b) {
    b.classList.toggle('on', b.dataset.tab === name);
  });
  $('dgl-log').hidden = $('dgl-askbar').hidden = name !== 'convo';
  $('dgl-mem').hidden = name !== 'mem';
  $('dgl-mt').hidden = name !== 'mt';
  $('dgl-ntc').hidden = name !== 'ntc';
  $('dgl-rl').hidden = name !== 'rl';
  if ($('dgl-pl')) $('dgl-pl').hidden = name !== 'pl';
  $('dgl-sw').hidden = name !== 'sw';
  $('dgl-ch').hidden = name !== 'ch';
  $('dgl-cam').hidden = name !== 'cam';
  if (cameras) { if (name === 'cam') cameras.refresh(); else cameras.close(); }
  if ($('dgl-wl')) $('dgl-wl').hidden = name !== 'wl';
  if (walle) walle.watch(surfaceOn && name === 'wl');
  if ($('dgl-bcn')) $('dgl-bcn').hidden = name !== 'bcn';
  if (beacon) beacon.watch(surfaceOn && name === 'bcn');
  $('dgl-did').hidden = name !== 'did';
  syncConversation();
  if (name === 'convo' && convo) convo.toBottom();
  ownerChat?.refresh();
  tickMemory();
}

function isBusy(d) {
  var st = d && d.voice && d.voice.state;
  return st === 'listening' || st === 'thinking' || st === 'speaking';
}

function tick() {
  syncConversation();
  ownerChat?.refresh();
  getJSON('/api/douglas').then(function (d) {
    paint(d);
    // Re-pace: speed up while a conversation is moving, settle after.
    if (timerMs) repoll();
  });
}

var VOICE_SUB = {
  idle: 'READY',
  listening: 'LISTENING…',
  thinking: 'THINKING…',
  speaking: 'SPEAKING…',
};

function paint(d) {
  last = d;
  d = d || {};
  var agent = !!d.agent;
  var voice = d.voice || {};
  // A change of his that waits for a yes shows whichever tab is up; what he
  // may use has a tab of its own.
  if (approval) approval.paint(agent ? voice.pending : null, agent ? voice.settled : null, agent ? voice.handed : null);
  if (job) job.paint(agent ? voice.job : null);
  if (chats) {
    chats.paint(agent ? voice.chats || null : null);
    $('dgl-ch-count').textContent = chatsCount(agent ? voice.chats : null);
  }
  // The lines are those of the conversation in front of him.
  if (convo) convo.chat(agent && voice.chats ? voice.chats.id : '');
  if (switches) {
    var tools = agent ? voice.tools : null;
    switches.paint(tools);
    var off = tools ? Object.keys(tools).filter(function (k) { return tools[k] === 'off'; }).length : 0;
    $('dgl-sw-count').textContent = off ? off + ' OFF' : '';
  }
  // The workstation's card, whole: with his switches, where its own two are.
  if (gcard) gcard.paint(agent ? d.compute : null);
  // Meetings: whether one is being recorded, and how many things wait for a yes.
  if (meetings && agent) {
    meetings.frame(d.secretary || null);
    $('dgl-mt-count').textContent = d.secretary && d.secretary.ok
      ? (d.secretary.current ? 'REC' : d.secretary.waiting ? String(d.secretary.waiting) : '') : '';
  }
  var vstate = agent && VOICE_SUB[voice.state] ? voice.state : 'absent';
  // Who has the house's microphone: a press that would be refused says why
  // on the button, rather than being a press that goes nowhere.
  var mic = agent ? micView(voice.audio) : null;
  if (meetings) meetings.mic(agent ? voice.audio : null);

  var ptt = $('dgl-ptt');
  ptt.dataset.state = vstate;
  // Usable only when there is a pipeline to hear it; otherwise the button
  // is honestly off rather than a press that goes nowhere.
  ptt.disabled = (vstate === 'absent' || !!(mic && mic.press && vstate === 'idle')) && !pressed;
  $('dgl-ptt-s').textContent = !agent ? 'NO AGENT'
    : vstate === 'absent' ? 'NO VOICE PIPELINE' : mic && mic.press && vstate === 'idle' ? mic.press : VOICE_SUB[vstate];
  var talk = $('nav-talk');
  if (talk) {
    talk.disabled = ptt.disabled;
    talk.dataset.state = vstate;
    if (Date.now() > talkHold) $('nav-talk-s').textContent = $('dgl-ptt-s').textContent.toLowerCase();
  }

  rows($('dgl-voice-rows'), [
    ['dougvoice', !agent ? '—' : voice.satellite ? 'connected' : 'not connected'],
    ['microphone', mic ? mic.short : '—'],
    ['last heard', agent && voice.last_turn ? fmtAgo(voice.last_turn) : '—'],
  ]);
  // Asking needs the agent and a pipeline that is not mid-turn.
  var ownerLine = memory?.owner?.active();
  var canAsk = agent && (ownerLine || (vstate !== 'absent' && vstate !== 'thinking' && vstate !== 'listening'));
  $('dgl-askbar').disabled = !canAsk;
  $('dgl-askbar-s').textContent = !agent ? 'Douglas is unreachable'
    : ownerLine ? 'tap to type' : vstate === 'absent' ? 'no voice pipeline on Douglas'
    : vstate === 'thinking' ? 'Douglas is thinking…' : 'tap to type';
  if (!agent) $('dgl-note').textContent = d.why || 'douglas-agent did not answer';
  else if ($('dgl-note').dataset.sticky !== '1') $('dgl-note').textContent = '';

  paintLog(agent ? (d.transcript || []) : null);
  paintSys(agent ? d : null);
}

function paintLog(turns) {
  if (convo) convo.paint(turns);
}

function turnEl(t) {
  var me = t.who === 'user';
  var div = document.createElement('div');
  div.className = 'dgl-turn ' + (me ? 'user' : 'douglas');
  div.innerHTML = '<span class="who"><b></b> <span class="via"></span></span>' +
                  '<span class="txt"></span>';
  div.querySelector('b').textContent = whoLabel(t);
  div.querySelector('.via').textContent =
    '· ' + (t.via || 'voice') + ' · ' + clock(t.ts);
  div.querySelector('.txt').textContent = t.text || '';
  if (!me && t.image) div.appendChild(picture(t.image));
  return div;
}

// A picture he drew comes as an id on his line. The element is kept from one
// repaint to the next, so a new turn does not fetch every picture in the log
// again. A touch fills the panel with it; another puts it back.
var pics = {};
function picture(id) {
  if (pics[id]) return pics[id];
  var img = pics[id] = new Image();
  img.className = 'dgl-pic';
  img.alt = 'a picture Douglas drew';
  img.onload = function () { if (convo) convo.follow(); };
  img.onerror = function () { delete pics[id]; img.alt = 'his picture did not load'; };
  img.onclick = function () { img.classList.toggle('big'); };
  img.src = '/api/douglas/picture?id=' + encodeURIComponent(id);
  return img;
}

function clock(ts) {
  if (!ts) return '';
  var d = new Date(ts * 1000);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function gb(b) { return b == null ? null : b / 1073741824; }
function num(v, dp) { return v == null || !isFinite(v) ? null : Number(v).toFixed(dp); }

function paintSys(d) {
  var host = (d && d.host) || {}, gpu = (d && d.gpu) || {}, llm = (d && d.llm) || {};
  $('dgl-model').textContent = d && llm.model ? llm.model.toUpperCase()
    : d ? (llm.state === 'loading' ? 'LOADING' : 'NO MODEL') : '—';
  // His two helpers: what each is doing, on its button. One this deck does
  // not know of has no button, and the column goes back to his own readings.
  var now = Date.now() / 1000;
  var acq = acqView(frame && frame.dougacq, now), lab = frame ? labView(frame, d ? d.compute || null : null, now) : null;
  crewButton('acq', acq);
  crewButton('lab', lab);
  if (lab) $('dgl-lab-n').textContent = lab.name;
  if ((who === 'acq' && !acq) || (who === 'lab' && !lab)) who = 'douglas';
  [].forEach.call($('dgl-who').children, function (b) { b.classList.toggle('on', b.dataset.who === who); });
  var crew = who === 'acq' ? acq : who === 'lab' ? lab : null;
  $('dgl-who-t').hidden = !crew;
  $('dgl-trend').hidden = who !== 'lab';
  if (crew) {
    $('dgl-who-title').textContent = crew.title;
    $('dgl-who-pill').textContent = crew.pill.text;
    $('dgl-who-pill').className = 'h-pill ' + (crew.pill.cls || 'off');
    paintMeters(crew.meters);
    paintRows(crew.rows);
    return;
  }

  // Unified memory: on this APU the model lives in GTT as much as in the
  // carved-out VRAM, so the honest "how full is Douglas" is the sum.
  var gUsed = (gpu.vram_used_bytes || 0) + (gpu.gtt_used_bytes || 0);
  var gTot = (gpu.vram_total_bytes || 0) + (gpu.gtt_total_bytes || 0);
  paintMeters([
    ['GPU', num(gpu.busy_pct, 0), '%', gpu.busy_pct],
    ['MODEL MEMORY', gTot ? num(gb(gUsed), 1) : null,
     gTot ? '/ ' + Math.round(gb(gTot)) + ' GB' : 'GB',
     gTot ? 100 * gUsed / gTot : null],
    ['GENERATE', num(llm.gen_tps, 1), 'tok/s', null],
    ['PROMPT', num(llm.prompt_tps, 0), 'tok/s', null],
    ['CPU', num(host.cpu_pct, 0), '%', host.cpu_pct],
    ['RAM', host.mem_total_bytes ? num(gb(host.mem_used_bytes), 1) : null,
     host.mem_total_bytes ? '/ ' + Math.round(gb(host.mem_total_bytes)) + ' GB' : 'GB',
     host.mem_total_bytes ? 100 * host.mem_used_bytes / host.mem_total_bytes : null],
    ['APU TEMP', num(host.temp_c, 0), '°C', null],
    ['POWER', num(host.power_w, 0), 'W', null],
  ].map(function (m) { return { k: m[0], v: m[1], u: m[2], pct: m[3], hot: m[3] > 90 }; }));

  // His services and his disk, as his own machine reads them: the same
  // reading he is given when asked how he is. An agent from before it could
  // tell has no such field, and the row is a dash, not "none".
  var svc = d && 'units' in d ? servicesLine(d.units) : null;
  var disk = d && d.disks && d.disks[0], full = diskPct(disk);
  // The workstation's card, as douglas-compute keeps it, in a row or two:
  // which system the workstation is in and whether the card is to be had,
  // and what is being done with it. The whole of it, and its switches, are
  // under TOOLS. No such part where that is not installed, and no row.
  var cv = cardView(d ? d.compute : null);
  // Colour is state: a service that should be up and is not is a fault,
  // and so is a card that is not meant to be away.
  paintRows([
    { k: 'requests', v: d ? (llm.processing != null ? llm.processing + ' active' : '—') +
      (llm.deferred ? ' · ' + llm.deferred + ' queued' : '') +
      (llm.slots ? ' · ' + (llm.busy_slots != null ? llm.busy_slots + ' of ' : '') + llm.slots + ' slots' : '')
      : '—' },
    { k: 'context', v: d && llm.ctx ? llm.ctx.toLocaleString() + ' tokens' : '—' },
    { k: 'services', v: svc && svc.text ? svc.text : '—', bad: !!(svc && svc.bad) },
    { k: 'disk', v: full != null ? full + ' % of ' + Math.round(gb(disk.total_bytes)) + ' GB used' : '—' },
    { k: 'up', v: d && host.uptime_s ? fmtAgo(Date.now() / 1000 - host.uptime_s).replace(/ ago$/, '') : '—' },
  ].concat(cv ? cv.short : []));
}

/* A helper's button: its name and, under it, what it is doing, in the
   colour of its state. Hidden for one this deck has never heard of. */
function crewButton(id, v) {
  var b = $('dgl-who-' + id);
  b.hidden = !v;
  b.dataset.state = v ? v.pill.cls || 'off' : 'off';
  $('dgl-' + id + '-s').textContent = v ? v.says : '—';
}

/* Rows of { k, v, bad }: a row that is wrong is red. */
function paintRows(list) {
  rows($('dgl-sys-rows'), list.map(function (r) { return [r.k, r.v]; }));
  list.forEach(function (r, i) { $('dgl-sys-rows').children[i].classList.toggle('bad', !!r.bad); });
}

/* Tiles of { k, v, u, pct, hot }: v null is a dash, and a tile with no pct
   has no bar. */
function paintMeters(meters) {
  var box = $('dgl-meters');
  if (box.children.length !== meters.length) {
    box.innerHTML = '';
    meters.forEach(function () {
      var m = document.createElement('div');
      m.className = 'dgl-m';
      m.innerHTML = '<div class="k"></div><div class="v"></div>' +
                    '<div class="mb"><i></i></div>';
      box.appendChild(m);
    });
  }
  meters.forEach(function (row, i) {
    var m = box.children[i];
    m.querySelector('.k').textContent = row.k;
    var v = m.querySelector('.v');
    v.classList.toggle('stale', row.v == null);
    v.innerHTML = '';
    v.appendChild(document.createTextNode(row.v == null ? '—' : row.v));
    var u = document.createElement('span');
    u.className = 'u';
    u.textContent = row.u;
    v.appendChild(u);
    var bar = m.querySelector('.mb');
    bar.hidden = row.pct == null;
    if (row.pct != null) {
      var pct = Math.max(0, Math.min(100, row.pct));
      bar.firstChild.style.width = pct + '%';
      bar.firstChild.classList.toggle('hot', !!row.hot);
    }
  });
}

/* ── push-to-talk ─────────────────────────────────────────────────────── */

export function wireDouglas() {
  var ptt = $('dgl-ptt');
  if (!ptt) return;

  // The panel is the owner's own screen, on the Pi itself: what it asks of
  // his memory needs no token. Typing goes through the on-screen keyboard.
  memory = memoryView($('dgl-mem'), {
    get: getJSON, post: post, count: $('dgl-mem-count'), changed:syncConversation,
    type: function (title, text, save) { openKeyboard(title, save, text); },
  });
  ownerChat = ownerConversation(memory.owner.request, 'deck');
  ownerChat.root.className = 'dgl-log';
  $('dgl-log').after(ownerChat.root);
  ownerButton = document.createElement('button');
  ownerButton.type = 'button'; ownerButton.className = 'mem-chip';
  $('dgl-askbar').before(ownerButton);
  ownerButton.onclick = () => {
    if (memory.owner.active()) { ownerChat.clear(); memory.owner.lock(); }
    else { showTab('mem'); memory.owner.focus(() => showTab('convo')); }
  };
  syncConversation();
  did = didView($('dgl-did'), { get: getJSON, rows: 40 });
  approval = approvalView($('dgl-apv'), { post: post, via: 'deck', changed: tick });
  switches = switchesView($('dgl-sw'), { post: post });
  // The workstation's card, whole, and its two switches, under his own:
  // added after, since the view above takes the whole of its element.
  var gc = document.createElement('div');
  $('dgl-sw').appendChild(gc);
  gcard = cardPanel(gc, { post: post, changed: tick, title: true });
  // Meetings, to read and to answer for. Nothing is recorded from here.
  meetings = meetingsView($('dgl-mt'), {
    get: getJSON, post: post, by: 'panel', changed: tick,
    mute: function (on) { return post('/api/douglas/mute', { on: on }); },
    type: function (title, text, save) { openKeyboard(title, save, text); },
    why: 'The panel has no microphone: a meeting is recorded from the phone page, and shows here while it goes on.',
  });
  chats = chatsView($('dgl-ch'), {
    post: post, changed: tick,
    name: function (title, done) { openKeyboard('NAME THE CONVERSATION', done, title); },
  });
  // The lamp: read while its tab shows, and once now for the word beside it.
  if ($('dgl-bcn')) {
    beacon = beaconView($('dgl-bcn'), {
      get: getJSON, post: post, count: $('dgl-bcn-count'),
      type: function (title, text, save) { openKeyboard(title, save, text); },
    });
  }
  // The panel is loopback: the picture route needs no token here.
  cameras = camerasView($('dgl-cam'), {
    get: getJSON, post: post, count: $('dgl-cam-count'),
    type: function (title, text, save) { openKeyboard(title, save, text); },
    picture: function (body) {
      return fetch('/api/cameras/image', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                           body: JSON.stringify(body) }).then(function (r) {
        if (!r.ok || !/^image\//.test(r.headers.get('Content-Type') || '')) {
          return r.json().then(function (j) { return { error: j.error || j.code || 'HTTP ' + r.status }; },
            function () { return { error: 'HTTP ' + r.status }; });
        }
        var obs = null;
        try { obs = JSON.parse(r.headers.get('X-Observation') || 'null'); } catch (e) { obs = null; }
        return r.blob().then(function (b) { return { blob: b, obs: obs }; });
      }, function () { return { error: 'node1 did not answer' }; });
    },
  });
  // WALL-E: the panel is loopback, the owner's own screen.
  if ($('dgl-wl')) walle = walleView($('dgl-wl'), { get: getJSON, post: post, count: $('dgl-wl-count'), countClass: 'ntc-n' });
  job = jobView($('dgl-job'));
  // No file to choose on a panel with no files: images come to it from
  // the drives, the incoming directory and the phone.
  retro = retroView($('dgl-rl'), { get: getJSON, post: post, count: $('dgl-rl-count'),
                                   countClass: 'ntc-n', upload: false,
                                   stream: function (path) { return path; },     // a running machine, live: this panel needs no token
                                   type: function (title, text, save) { openKeyboard(title, save, text); } });
  // PhotoLab: every picture he has made, kept on Douglas. It is the owner's,
  // so it is asked for the way his conversation is: with the token that was
  // typed, or as the panel that was paired. A picture comes as bytes by the
  // same way. Guarded: a gallery that will not start is a tab with nothing
  // in it, not a surface that does not wire.
  try {
    gallery = galleryView($('dgl-pl'), {
      request: function (body) { return memory.owner.request('/api/douglas/gallery', body); },
      image: function (id, size) {
        return memory.owner.blob('/api/douglas/gallery/image?id=' + encodeURIComponent(id) +
                                 '&size=' + encodeURIComponent(size));
      },
      count: $('dgl-pl-count'),
      type: function (title, text, save) { openKeyboard(title, save, text); },
    });
  } catch (err) {
    gallery = null;
    try { console.error('PhotoLab did not start:', err); } catch (ignored) { }
  }
  notices = noticesView($('dgl-ntc'), { get: getJSON, post: post, count: $('dgl-ntc-count'),
                                        countClass: 'ntc-n', over: 8 });
  convo = convoLog($('dgl-log'), {
    get: getJSON, line: turnEl, rowClass: 'dgl-earlier', emptyClass: 'dgl-empty',
    empty: function (none) {
      return none ? 'No transcript: douglas-agent is not answering.'
        : 'Nothing said yet. Hold to talk, or speak to DougVoice.';
    },
  });
  [].forEach.call($('dgl-tabs').children, function (b) {
    b.addEventListener('click', function () { showTab(b.dataset.tab); });
  });
  // Whose readings the right-hand column shows: his, or one of his helpers'.
  [].forEach.call($('dgl-who').children, function (b) {
    b.addEventListener('click', function () {
      who = b.dataset.who;
      paintSys(last && last.agent ? last : null);
    });
  });

  function note(msg, sticky) {
    var n = $('dgl-note');
    n.textContent = msg || '';
    n.dataset.sticky = sticky ? '1' : '';
    if (sticky) { setTimeout(function () { n.dataset.sticky = ''; }, 5000); talkSay(msg, 8000); }
  }

  let pressTicket, started;
  async function send(action) {
    if (action === 'start') {
      pressTicket = ownerChat.id();
      const ticket = pressTicket;
      started = memory.owner.ready.then(() => {
        if (!memory.owner.checked()) return {ok:false,text:'Could not verify this panel.'};
        if (!memory.owner.active()) { pressTicket = null; return householdPress('start'); }
        return memory.owner.request('/api/douglas/conversation',{op:'panel_capture',action,ticket});
      });
      const r = await started;
      if (!r?.ok) note(r?.text || r?.message || 'Microphone unavailable.',true);
      return;
    }
    const r = await started;
    if (!r?.ok) return;
    if (!pressTicket) return householdPress(action);
    const ticket=pressTicket; pressTicket=null;
    // An owner turn is the agent's, not the house pipeline's: the poll would say READY throughout.
    if (action === 'stop') talkSay('thinking…', 180000);
    const result=await memory.owner.request('/api/douglas/conversation',{op:'panel_capture',action,ticket});
    if (!result?.ok) note(result?.text || 'Could not finish this press.',true);
    else { talkSay(action === 'stop' ? 'answered' : 'ready', 6000); showTab('convo'); ownerChat.refresh(); }
  }
  function householdPress(action) {
    return post('/api/douglas/ptt', { action: action }).then(function (r) {
      var why = !r ? 'deck-api did not answer' : !r.ok ? (r.message || 'Douglas refused') : '';
      if (why) note(why, true);
      return r;
    });
  }

  // The panel has no keyboard: the ASK bar opens one. The reply lands in
  // the conversation like every reply; the keyboard only carries the words.
  $('dgl-askbar').addEventListener('click', function () {
    if ($('dgl-askbar').disabled) return;
    openKeyboard('ASK DOUGLAS', function (text) {
      return memory.owner.ready.then(async () => {
      if (!memory.owner.checked()) return 'Could not verify the panel. Reopen Flight Deck and try again.';
      if (memory.owner.active()) {
        return ownerChat.send({text}).then(r => r?.ok ? null : r?.text || 'Owner conversation unavailable.');
      }
      return post('/api/douglas/say', { text: text, via: 'deck' }).then(function (r) {
        if (r && r.ok) { tick(); return null; }
        return r ? (r.message || 'Douglas refused') : 'deck-api did not answer';
      });
      });
    });
  });

  // Pointer events with capture: this panel's Chromium delivers pointer
  // events, not Touch Events, and capture keeps a thumb that drifts off the
  // button from ending the utterance early. The strip's TALK button is the
  // same button, on every surface, for a quick question.
  function hold(btn) {
    btn.addEventListener('pointerdown', function (e) {
      if (btn.disabled || pressed) return;
      e.preventDefault();
      try { btn.setPointerCapture(e.pointerId); } catch (ignored) { }
      pressed = true;
      btn.classList.add('pressed');
      repoll();
      send('start');
    });
    function release(action) {
      return function () {
        if (!pressed || !btn.classList.contains('pressed')) return;
        pressed = false;
        btn.classList.remove('pressed');
        send(action);
      };
    }
    btn.addEventListener('pointerup', release('stop'));
    // A cancelled pointer (palm, system gesture) is not "I finished speaking".
    btn.addEventListener('pointercancel', release('cancel'));
    btn.addEventListener('contextmenu', function (e) { e.preventDefault(); });
  }
  hold(ptt);
  if ($('nav-talk')) hold($('nav-talk'));
}
