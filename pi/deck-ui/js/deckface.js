/* deckface.js — Douglas's face on the Flight Deck.

   Drawn inside the HOLD TO TALK button on the DOUGLAS surface, behind
   its words and never in the way of a press; on every other surface he is
   not drawn here at all (DougVoice's own screen shows him). It is a mirror
   and nothing more: it has no microphone and no speaker, plays no sound
   and moves no sound; what the house hears still comes out of whatever
   speaker it came out of before. The full-screen layer in index.html is
   no longer shown; it is kept only as the face's first home.

   Three ways to use it, kept in this panel's storage:
     classic  owner-selected mode that hides the portrait.
     auto     default on a new display. Shown during a turn,
              and the surface that was up comes back when it is over.
     always   kept up, relaxed when nothing is happening.
   A turn is one the house is part of: spoken to him, or asked at this
   panel or on the phone. One typed on a chat page or in a code editor is
   somebody working at a keyboard somewhere else, and the panel is left as
   it was while he thinks about it (deck-api says which, DECK_FACE_LINES).
   A critical notice has the button to itself in every mode. The FACE
   button under it says which way it is being used and changes it.

   While it is on it asks deck-api one small thing, what he is doing, in
   one word: twice a second during a turn, every 0.7 s while his face is
   showing, every two seconds otherwise. Between those answers he moves by
   himself (demeanor.js), and a press of the talk button has him look up
   at once, before any answer.
   The workstation being off, gaming, or not set up is not an error: the
   layer is simply not there and nothing waits for it. */

import { $, post, getJSON } from './ui.js';
import { createAvatar, presentation, deckMode, deckShows, stillAway } from './avatar.js';

var KEY = 'deck-avatar', STILL_KEY = 'deck-avatar-still';
var IDLE_MS = 2000, BUSY_MS = 500, STATUS_MS = 15000;
var SEEN_MS = 700;      // idle, with his face on screen: the wake word should not wait two seconds to show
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

function ownSurface() {
  var s = document.querySelector('.surface[data-name="douglas"]');
  return !!(s && s.classList.contains('on'));
}

function paint() {
  var layer = $('deckface');
  var st = state();
  if (dismissed && !stillAway(dismissedIdle, st)) dismissed = false;
  var blocked = dismissed || grave;
  var signal = voice && (voice.recorder || voice.muted);
  // Never over the whole panel: the face is the talk button's, on his own
  // surface only. Anywhere else he is on DougVoice's screen, not this one.
  var shows = ownSurface() &&
    (deckShows(mode, st, blocked) || (!!signal && mode !== 'classic' && !blocked && st !== 'off'));
  var ptt = $('dgl-ptt');
  if (face) {
    var root = $('deckface-av');
    if (root.parentNode !== ptt) ptt.insertBefore(root, ptt.firstChild);
  }
  ptt.classList.toggle('has-face', shows);
  layer.hidden = true;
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
    : voice && voice.state !== 'idle' && voice.state !== 'absent' ? BUSY_MS
    : last !== 'off' ? SEEN_MS : IDLE_MS;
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

/* What the deck shows changed (a machine came or went, a notice came in):
   deck.js hands a short summary of it here every frame. A change, after the
   first, is something his face may look over at. */
var sawLast = null;
export function deckFaceSaw(summary) {
  if (summary === sawLast) return;
  var first = sawLast === null;
  sawLast = summary;
  if (!first && face) face.event('notice');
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
  // Pressed to talk: he looks up at once, before deck-api has heard of it.
  $('dgl-ptt').addEventListener('pointerdown', function () { if (face) face.event('addressed'); });
  $('deckface').addEventListener('click', function () {      // put away: see stillAway
    var st = state();
    dismissed = true;
    dismissedIdle = st === 'idle' || st === 'off';
    paint();
  });
  // Changing surface moves the face at once, between the button and the corner.
  var own = document.querySelector('.surface[data-name="douglas"]');
  if (own) new MutationObserver(paint).observe(own, { attributes: true, attributeFilter: ['class'] });
  start();
}
