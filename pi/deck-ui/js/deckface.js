/* deckface.js — Douglas's face on the Flight Deck.

   A layer over the surfaces, under the strip at the top: the strip, the
   numpad and the keyboard stay where they are and on top. It is a mirror
   and nothing more: it has no microphone and no speaker, plays no sound
   and moves no sound; what the house hears still comes out of whatever
   speaker it came out of before.

   Three ways to use it, kept in this panel's storage:
     classic  owner-selected mode that hides the portrait.
     auto     default on a new display. Shown during a turn,
              and the surface that was up comes back when it is over.
     always   kept up, relaxed when nothing is happening.
   A turn is one the house is part of: spoken to him, or asked at this
   panel or on the phone. One typed on a chat page or in a code editor is
   somebody working at a keyboard somewhere else, and the panel is left as
   it was while he thinks about it (deck-api says which, DECK_FACE_LINES).
   A question of his waiting for a yes, and a critical notice, have the
   screen first in every mode. A touch on the face always puts it away:
   for the rest of the turn, or, where it was being kept up with nothing
   happening, until the next turn begins. The layer covers the surface
   under it, the talk button included, so it must never be the only thing
   on the panel that cannot be dismissed. Its own corner says which way it
   is being used and changes it.

   While it is on it asks deck-api one small thing, what he is doing, in
   one word: twice a second during a turn, every two seconds otherwise.
   The workstation being off, gaming, or not set up is not an error: the
   layer is simply not there and nothing waits for it. */

import { $, post, getJSON } from './ui.js';
import { createAvatar, presentation, deckMode, deckShows, stillAway } from './avatar.js';

var KEY = 'deck-avatar', STILL_KEY = 'deck-avatar-still';
var IDLE_MS = 2000, BUSY_MS = 500, STATUS_MS = 15000;
var LABEL = { classic: 'FACE · OFF', auto: 'FACE · AUTO', always: 'FACE · ALWAYS' };
var SAYS = { listening: 'LISTENING', thinking: 'THINKING', speaking: 'SPEAKING', approval: 'AWAITING APPROVAL', error: 'ERROR', sleeping: 'SLEEPING', completed: 'TASK COMPLETE', offline: 'OFFLINE', idle: '' };

var mode = 'classic', face = null, status = null, voice = null, grave = false;
var timer = null, timerMs = 0, statusTimer = null, last = 'off', reading = false;
var dismissed = false, dismissedIdle = false;      // put away by a touch, and whether nothing was happening then

function stored(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }

function state() {
  return presentation({
    on: mode !== 'classic' && !!(status && status.up),
    completed: !!(voice && voice.completed),
    dropped: !voice,
    server: voice ? voice.state : '',
    pending: !!(voice && voice.pending),
    error: !!(voice && voice.error),
    quiet: !!(voice && voice.quiet),        // a turn typed somewhere else: not this screen's to show
    mirror: true,                           // the house's speech is this screen's to show, silently
  });
}

function paint() {
  var layer = $('deckface');
  var st = state();
  if (dismissed && !stillAway(dismissedIdle, st)) dismissed = false;
  var blocked = dismissed || grave;
  layer.classList.toggle('docked', !!(voice && (voice.pending || voice.meeting)));
  var signal = voice && (voice.recorder || voice.muted);
  var shows = deckShows(mode, st, blocked) || (!!signal && mode !== 'classic' && !blocked && st !== 'off');
  layer.hidden = !shows;
  if (!face) return;
  face.setState(shows ? st : 'off');
  face.setSignals(voice);
  if (shows && st === 'speaking') face.mirror();             // once per speech; it knows if it already is
  else if (last === 'speaking' && st !== 'speaking') face.stop(true);   // it ended, or was cut short
  last = shows ? st : 'off';
  $('deckface-s').textContent = SAYS[st] || '';
}

function pace() {
  var want = mode === 'classic' || !(status && status.up) ? 0
    : voice && voice.state !== 'idle' && voice.state !== 'absent' ? BUSY_MS : IDLE_MS;
  if (want === timerMs) return;
  if (timer) { clearInterval(timer); timer = null; }
  timerMs = want;
  if (want) { tick(); timer = setInterval(tick, want); }
}

function tick() {
  if (reading) return;
  reading = true;
  getJSON('/api/avatar/state').then(function (v) {
    reading = false;
    voice = v && typeof v.state === 'string' ? v : null;
    paint();
    pace();
  });
}

function check() {
  getJSON('/api/avatar').then(function (st) {
    status = st || status;
    var btn = $('dgl-face-mode');
    btn.hidden = !(st && st.configured);                     // no workstation set up: nothing to offer
    btn.textContent = LABEL[mode] + (mode !== 'classic' && st && !st.up ? ' (WORKSTATION OFF)' : '');
    $('deckface-mode').textContent = LABEL[mode];
    if (face) face.setStatus(st);
    if (!(st && st.up)) voice = null;
    paint();
    pace();
  });
}

function start() {
  if (mode !== 'classic' && !face) {
    face = createAvatar({ root: $('deckface-av'), api: function (p) { return p; }, post: post,
                          still: stored(STILL_KEY) === '1' });
  }
  check();
  if (!statusTimer) statusTimer = setInterval(check, STATUS_MS);
}

/* A critical notice has the screen first: deck.js hands the frame's count
   of them here, as it hands it to the top bar. */
export function deckFaceNotices(critical) {
  if (grave === !!critical) return;
  grave = !!critical;
  paint();
}

export function wireDeckFace() {
  mode = deckMode(stored(KEY) || 'auto');
  function cycle(e) {
    if (e) e.stopPropagation();                               // the corner button is not a touch on the face
    mode = mode === 'classic' ? 'auto' : mode === 'auto' ? 'always' : 'classic';
    try { localStorage.setItem(KEY, mode); } catch (err) { /* tmpfs kiosk: this boot only */ }
    if (mode === 'classic' && face) face.stop(true);
    dismissed = false;
    start();
  }
  $('dgl-face-mode').addEventListener('click', cycle);
  $('deckface-mode').addEventListener('click', cycle);
  $('deckface').addEventListener('click', function () {      // put away: see stillAway
    var st = state();
    dismissed = true;
    dismissedIdle = st === 'idle' || st === 'off';
    paint();
  });
  start();
}
