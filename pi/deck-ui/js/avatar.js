/* avatar.js — Douglas's face on a screen.

   This optional display never makes a sound and
   never asks Douglas for anything: it is handed speech a screen already
   holds (the WAV the phone is about to play) or told that the house is
   hearing some, and shows his portrait saying it. The pictures come from
   avatar/douglas-avatar.py on the workstation, through deck-api.

   The rule everything here follows: the voice owns the clock. The picture
   shown is the one whose time the audio has reached; a face that is late,
   missing or cut off costs the voice nothing, and what is left on screen is
   him not speaking, or the still portrait.

   Layers, bottom to top: the still (always there), a short loop of him
   idle / listening / thinking (an MP4, muted, played round), the live
   layer, and a canvas of speaking frames that is only opaque while he
   speaks. For the robot, where this screen has WebGL, the live layer
   takes the loops' place: demeanor.js decides how he looks about him and
   robotface.js draws it from the still, here, with no workstation and no
   model. It is drawn only while it is seen, and only when something in it
   has moved; his speaking frames always cover it.

   The first half of this file is pure and is what tests/test_deck_ui.mjs
   covers; the second half is the DOM around it. */

import { createDemeanor, poseDistance } from './demeanor.js';
import { createRobotFace } from './robotface.js';

export var PREROLL_FRAMES = 3;     // frames in hand before the voice is started
export var PREROLL_MAX_MS = 700;   // and the longest the voice is kept waiting for them
export var DECODE_AHEAD = 6;       // frames decoded past the one showing
export var LIVE_FPS = 30;          // the live layer's most frames a second
export var LIVE_STILL = 0.5;       // a pose that moved less than this is not drawn again
var HOUSE_CLOCK = 0xFFFFFFFF;      // a record that carries a time, not a picture

/* ── pure ──────────────────────────────────────────────────────────── */

/* The frame stream, as deck-api passes it on: a line of JSON, then records
   of three big-endian uint32 (index, pts in ms, length) and that many bytes
   of JPEG; a record of length 0 ends it. Bytes arrive in pieces of any
   size, so this keeps what is left over between pushes. */
export function frameParser(on) {
  var buf = new Uint8Array(0), meta = null, done = false;
  function take(n) {
    var out = buf.subarray(0, n);
    buf = buf.subarray(n);
    return out;
  }
  return {
    push: function (chunk) {
      if (done || !chunk || !chunk.length) return;
      var joined = new Uint8Array(buf.length + chunk.length);
      joined.set(buf, 0);
      joined.set(chunk, buf.length);
      buf = joined;
      if (!meta) {
        var nl = buf.indexOf(10);
        if (nl < 0) {
          if (buf.length > 4096) { done = true; on.error && on.error('no header'); }
          return;
        }
        try {
          meta = JSON.parse(new TextDecoder().decode(take(nl)));
        } catch (e) {
          done = true;
          on.error && on.error('bad header');
          return;
        }
        take(1);
        if (!meta || meta.v !== 1) { done = true; on.error && on.error('unknown version'); return; }
        on.meta && on.meta(meta);
      }
      while (!done && buf.length >= 12) {
        var v = new DataView(buf.buffer, buf.byteOffset, 12);
        var index = v.getUint32(0), pts = v.getUint32(4), len = v.getUint32(8);
        if (index === HOUSE_CLOCK && len === 0) {     // the house began hearing it `pts` ms ago
          take(12);
          on.clock && on.clock(pts);
          continue;
        }
        if (len === 0) {
          take(12);
          done = true;
          on.end && on.end(index);
          return;
        }
        if (len > 4000000) { done = true; on.error && on.error('frame too large'); return; }
        if (buf.length < 12 + len) return;            // the rest of this picture has not come
        take(12);
        on.frame && on.frame(index, pts, take(len).slice());
      }
    },
    get ended() { return done; },
  };
}

/* Which picture goes with this moment of the sound. -1 before any has
   come. Never one from the future; and when the drawing has fallen behind
   the voice, the newest there is, which is a face a little late and not a
   frozen one. */
export function pickFrame(count, fps, ms) {
  if (!count || !(ms >= 0)) return count ? 0 : -1;
  return Math.min(count - 1, Math.floor(ms * fps / 1000));
}

/* What the face should be doing. Who says so, most trusted first: this
   screen has stopped or lost the link; this screen is recording; this
   screen is playing his voice (the server calls itself idle by then, and is
   not the judge of that); the server says thinking / listening / speaking;
   nothing. A typed turn that is answered in writing never reaches
   'speaking' here, because nothing is playing. A turn the server calls
   quiet came in on a line this screen is no part of (a chat page, a code
   editor): he is busy and the face is not in it, so it stays as it was.
   What he says aloud in the house is still mouthed. */
export function presentation(s) {
  if (!s || !s.on) return 'off';
  if (s.dropped || s.server === 'absent') return 'offline';
  if (s.recording) return 'listening';
  if (s.playing) return 'speaking';
  if (s.error && (!s.server || s.server === 'idle')) return 'error';
  if (s.awaiting) return 'thinking';
  var server = s.server;
  if (s.quiet && (server === 'thinking' || server === 'listening')) return 'idle';
  if (['thinking', 'listening', 'sleeping', 'error'].indexOf(server) >= 0) return server;
  if (server === 'speaking') return s.mirror ? 'speaking' : 'idle';   // heard elsewhere: not this screen's to mouth
  if (s.completed) return 'completed';
  return s.pending ? 'approval' : 'idle';
}

/* Whether the voice may start: enough pictures are in hand, or it has
   waited as long as it is ever made to, or there will be none. */
export function prerollDone(frames, waitedMs, failed) {
  return !!failed || frames >= PREROLL_FRAMES || waitedMs >= PREROLL_MAX_MS;
}

/* Bytes as base64, in pieces: a whole reply at once is too many arguments
   for String.fromCharCode on a phone. */
export function toBase64(bytes) {
  var s = '';
  for (var i = 0; i < bytes.length; i += 0x8000) {
    s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  }
  return btoa(s);
}

/* How the Flight Deck uses the face: 'auto' shows it while there is a turn
   and gives the surface back after; 'always' keeps it; 'classic' never
   shows it. Anything else is 'auto'. */
export function deckMode(v) {
  return v === 'always' || v === 'classic' ? v : 'auto';
}

/* Whether the Flight Deck's face is showing. A notice or a question
   waiting for a yes always has the screen first. */
export function deckShows(mode, state, blocked) {
  if (mode === 'classic' || state === 'off' || blocked) return false;
  // Douglas not being there is not a turn: auto never covers the surface with it.
  return mode === 'always' || (state !== 'idle' && state !== 'offline' && state !== 'absent');
}

/* The still and the loops are kept by a browser for an hour. Asked for by
   which portrait they are of, a changed portrait is a different address
   and is fetched at once. */
export function byLook(path, look) {
  if (!look || !/^[0-9a-f]{1,32}$/.test(look)) return path;
  return path + (path.indexOf('?') < 0 ? '?' : '&') + 'v=' + look;
}

/* A touch puts the Flight Deck's face away; this says whether it is still
   away. Put away during a turn, it stays away until that turn is over. Put
   away while nothing was happening (it was being kept up), it stays away
   until the next turn begins. Either way the touch always works: the face
   covers the surface under it, and a face that cannot be put away leaves
   the panel with nothing to press. */
export function stillAway(whileIdle, state) {
  var idle = state === 'idle' || state === 'off';
  return whileIdle ? idle : !idle;
}

/* ── the DOM around it ─────────────────────────────────────────────── */

/* opts: root (an element to fill), api(path) -> an address deck-api will
   accept, post(path, body) -> a promise (cancel is sent with it), and
   optionally still (true: never anything but the portrait). */
export function createAvatar(opts) {
  var root = opts.root, api = opts.api;
  var motionPreference = typeof matchMedia === 'function' ? matchMedia('(prefers-reduced-motion: reduce)') : null;
  var reduced = !!opts.still || !!(motionPreference && motionPreference.matches);
  root.classList.toggle('av-reduced', reduced);
  root.classList.add('av');
  root.innerHTML = '<img class="av-still" alt="Douglas">' +
    '<video class="av-loop" muted loop playsinline preload="auto"></video>' +
    '<canvas class="av-live"></canvas>' +
    '<canvas class="av-speak"></canvas><span class="av-lights" aria-hidden="true"></span>' +
    '<span class="av-status" role="status"></span>' ;
  var still = root.querySelector('.av-still');
  var loop = root.querySelector('.av-loop');
  var canvas = root.querySelector('.av-speak');
  var liveCanvas = root.querySelector('.av-live');
  var ctx;
  try { ctx = canvas.getContext('2d'); } catch (e) { /* the still and video are independent */ }
  loop.muted = true;                       // never a sound from here, whatever the file holds
  loop.defaultMuted = true;

  var state = 'off', loops = [], up = false, look = '', identity = '';
  var mood = createDemeanor({ now: performance.now() / 1000 });
  var live = null, liveBroken = !!opts.noLive, liveRaf = 0, lastPose = null, lastStep = 0, signals = {};
  var drawn = 0;                           // frames the live layer has drawn, for the bench
  var epoch = 0;                           // every stop and every new speech advances it
  var cur = null;                          // the speech showing now
  var raf = 0;

  function show(el, on) { el.style.opacity = on ? '1' : '0'; }

  /* -- the live layer ------------------------------------------------ */

  function liveCan() { return !reduced && !liveBroken && identity === 'robot'; }
  function liveSeen() {
    return liveCan() && state !== 'off' && !root.hidden && !(typeof document !== 'undefined' && document.hidden);
  }
  function context() {
    var s = signals || {};
    mood.setContext({ state: state, pending: !!s.pending, recorder: s.recorder || '', job: s.job || '',
                      quiet: !!s.quiet, muted: !!s.muted, cue: s.cue || '' });
  }
  function liveStart() {
    if (!liveRaf && liveSeen()) liveRaf = requestAnimationFrame(liveTick);
    if (!liveSeen()) show(liveCanvas, false);
  }
  function liveTick(ts) {
    liveRaf = 0;
    if (!liveSeen()) { show(liveCanvas, false); return; }
    liveRaf = requestAnimationFrame(liveTick);
    if (ts - lastStep < 1000 / LIVE_FPS - 3) return;
    lastStep = ts;
    var p = mood.step(ts / 1000);
    if (cur && cur.shown >= 0) return;                       // his speaking frames are over it
    if (!still.complete || !still.naturalWidth) return;      // nothing to draw from yet
    if (!live) { warm(); if (!live) return; }
    if (liveCanvas.style.opacity === '1' && poseDistance(p, lastPose) < LIVE_STILL) return;
    if (live.draw(p)) { lastPose = p; drawn++; show(liveCanvas, true); }
  }
  if (typeof document !== 'undefined' && document.addEventListener) {
    document.addEventListener('visibilitychange', liveStart);
  }
  /* This screen cannot draw him (no WebGL, or it was lost): the loops, as
     before. */
  function fallBack() {
    liveBroken = true;
    live = null;
    show(liveCanvas, false);
    if (state !== 'off') setLoop(state === 'speaking' ? 'idle' : state);
  }
  /* The shader is built and the picture handed to the graphics card as soon
     as the still has come, so that the first look of a turn is not the one
     that waits for it (measured: a quarter of a second on the workstation). */
  function warm() {
    if (live || !liveCan() || !still.naturalWidth) return;
    live = createRobotFace(liveCanvas, still, { onLost: fallBack });
    if (!live) { fallBack(); return; }
    live.draw(mood.step(performance.now() / 1000));
  }
  if (still.addEventListener) still.addEventListener('load', warm);

  function setLoop(name) {
    if (liveCan()) {                       // drawn here instead: no loop fetched or played
      show(loop, false);
      try { loop.pause(); } catch (e) { /* not playing */ }
      liveStart();
      return;
    }
    if (reduced || loops.indexOf(name) < 0) {
      show(loop, false);
      try { loop.pause(); } catch (e) { /* not playing */ }
      return;
    }
    if (loop.dataset.name !== name) {
      loop.dataset.name = name;
      show(loop, false);
      loop.loop = name !== 'completed';
      loop.src = api(byLook('/api/avatar/loop?state=' + name, look));
    }
    if (name === 'completed' && loop.ended) return;
    var p = loop.play();
    if (p && p.then) p.then(function () {
      if (loop.dataset.name === name && !loop.paused) show(loop, true);
    }, function () { if (loop.dataset.name === name) show(loop, false); });
    else show(loop, true);
  }

  function setSignals(s) {
    s = s || {};
    signals = s;
    context();
    root.classList.toggle('av-pending', !!s.pending);
    var words = [s.recorder === 'recording' ? '● REC' : s.recorder === 'paused' ? 'REC PAUSED' : '',
      s.muted ? 'MIC MUTED' : '', s.pending ? 'APPROVAL' : '', state === 'offline' ? 'OFFLINE' : ''].filter(Boolean);
    var mark = root.querySelector('.av-status'), label = words.join(' · ');
    if (mark.textContent !== label) mark.textContent = label;
    mark.dataset.recording = String(s.recorder === 'recording');
    root.setAttribute('aria-label', ['Douglas', state].concat(words).join(', '));
  }

  function setState(next) {
    if (next === state) return;
    if (next === 'idle' && loop.dataset.name === 'idle') loop.currentTime = 0;
    state = next;
    root.dataset.state = next;
    root.hidden = next === 'off';
    context();
    if (next === 'off') { stop(); loop.pause(); return; }
    if (next === 'offline') stop(true);
    if (!still.getAttribute('src')) still.src = api(byLook('/api/avatar/portrait', look));
    // While he speaks the loop underneath is the idle one: it is what shows
    // through if the frames are late, and what he returns to.
    setLoop(next === 'speaking' ? 'idle' : next);
  }

  function setStatus(st) {
    if (!st) { up = false; loops = []; stop(true); show(loop, false); loop.pause(); return; }
    up = !!(st && st.up && st.animated !== false);
    loops = (st && st.loops) || [];
    identity = (st && st.identity) || '';
    var now = (st && st.look) || '';
    if (now !== look) {                    // a different portrait: what is on screen is the old one
      look = now;
      loop.dataset.name = '';
      if (live) live.reload();
      lastPose = null;
      if (state !== 'off') still.src = api(byLook('/api/avatar/portrait', look));
      else still.removeAttribute('src');
    }
    if (!up && cur) stop();
    if (state !== 'off') setLoop(state === 'speaking' ? 'idle' : state);
  }

  /* -- speaking ----------------------------------------------------- */

  function free(s) {
    s.bitmaps.forEach(function (b) { if (b && b.close) b.close(); });
    s.bitmaps = [];
    s.blobs = [];
  }

  function stop(quiet) {
    epoch++;
    var was = cur;
    cur = null;
    if (raf) { cancelAnimationFrame(raf); raf = 0; }
    show(canvas, false);
    if (!was) return;
    if (was.ctl) { try { was.ctl.abort(); } catch (e) { /* already over */ } }
    if (!quiet && !was.ended && opts.post && was.turn) {
      opts.post('/api/avatar/cancel', { turn: was.turn });     // best effort: it also stops when the link drops
    }
    free(was);
  }

  function decode(s, i) {
    if (s.bitmaps[i] || s.decoding[i] || !s.blobs[i]) return;
    s.decoding[i] = true;
    var blob = new Blob([s.blobs[i]], { type: 'image/jpeg' });
    var mine = epoch;
    function got(bm) {
      s.decoding[i] = false;
      if (mine !== epoch || i < s.shown - 1) { if (bm.close) bm.close(); return; }   // late, or for a speech that is over
      s.bitmaps[i] = bm;
    }
    if (typeof createImageBitmap === 'function') {
      createImageBitmap(blob).then(got, function () { s.decoding[i] = false; });
    } else {
      var img = new Image();
      img.onload = function () { URL.revokeObjectURL(img.src); got(img); };
      img.onerror = function () { URL.revokeObjectURL(img.src); s.decoding[i] = false; };
      img.src = URL.createObjectURL(blob);
    }
  }

  function tick() {
    var s = cur;
    if (!s) { raf = 0; return; }
    raf = requestAnimationFrame(tick);
    var ms = s.clock();
    if (!(ms >= 0)) return;                              // the voice has not started
    var want = pickFrame(s.count, s.fps, ms);
    if (want < 0) return;
    for (var i = want; i <= Math.min(s.count - 1, want + DECODE_AHEAD); i++) decode(s, i);
    var have = want;
    while (have > s.shown && !s.bitmaps[have]) have--;   // the newest that is ready, never an older one than is showing
    var bm = s.bitmaps[have];
    if (bm && have !== s.shown) {
      if (canvas.width !== bm.width) { canvas.width = bm.width; canvas.height = bm.height; }
      ctx.drawImage(bm, 0, 0);
      for (var j = Math.max(0, s.shown - 1); j < have; j++) {      // what is behind is let go of
        if (s.bitmaps[j] && s.bitmaps[j].close) s.bitmaps[j].close();
        s.bitmaps[j] = null;
        s.blobs[j] = null;
      }
      s.shown = have;
      show(canvas, true);
    }
    // Past the last picture: over. A mirror of the house is not ended here: whoever
    // watches his state ends it, or it would be fetched again from the start.
    if (!s.house && s.ended && s.total !== null && ms > (s.total + 2) * 1000 / s.fps) stop(true);
  }

  function begin(turn, clock, ctl) {
    stop();
    var s = cur = { turn: turn, clock: clock, ctl: ctl, fps: 25, count: 0, total: null, shown: -1,
                    blobs: [], bitmaps: [], decoding: [], ended: false, failed: false, t0: performance.now() };
    return s;
  }

  function parserFor(s, mine, extra) {
    return frameParser({
      meta: function (m) { if (m.fps > 0) s.fps = m.fps; s.playbackEnd = m.playback_end === true; },
      frame: function (index, pts, data) {
        if (mine !== epoch) return;
        s.blobs[index] = data;
        s.count = Math.max(s.count, index + 1);
        if (!raf) raf = requestAnimationFrame(tick);
      },
      clock: extra && extra.clock,
      end: function (n) {
        s.ended = true; s.total = n;
        if (s.house && s.playbackEnd && mine === epoch) stop(true);
      },
      error: function () { s.failed = true; },
    });
  }

  function pump(resp, s, mine, parser) {
    if (!resp.ok || !resp.body || (resp.headers.get('Content-Type') || '').indexOf('douglas-frames') < 0) {
      s.failed = true;
      return Promise.resolve();
    }
    var reader = resp.body.getReader();
    function more() {
      return reader.read().then(function (r) {
        if (mine !== epoch) { try { reader.cancel(); } catch (e) { /* gone */ } return; }
        if (r.done) { if (s.house && s.playbackEnd) { stop(true); return; } s.ended = true; if (s.total === null) s.total = s.count; return; }
        parser.push(r.value);
        if (!parser.ended) return more();
      });
    }
    return more();
  }

  /* Show him saying this WAV. clock() is the voice's own position in ms
     (negative or NaN until it has started). Starts optional frame fetching and returns immediately. Playback never waits. */
  function speak(wav, turn, clock) {
    if (state === 'off' || !up || !ctx || reduced || typeof fetch !== 'function' || !window.ReadableStream) {
      return Promise.resolve(false);
    }
    var ctl = window.AbortController ? new AbortController() : null;
    var s = begin(turn, clock, ctl);
    var mine = epoch;
    var parser = parserFor(s, mine);
    fetch(api('/api/avatar/render'), {
      method: 'POST', cache: 'no-store', signal: ctl ? ctl.signal : undefined,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ audio: toBase64(new Uint8Array(wav)), turn: turn || '' }),
    }).then(function (resp) { return pump(resp, s, mine, parser); })
      .catch(function () { s.failed = true; });
    return Promise.resolve(true);
  }

  /* The house is hearing him somewhere else: show it, silently. The stream
     says how long ago playback began; from then on this screen's own clock
     is the measure. Best effort: the room's speaker is not this screen's. */
  function mirror() {
    if (state === 'off' || !up || !ctx || reduced || (cur && cur.house)) return;
    var ctl = window.AbortController ? new AbortController() : null;
    var started = NaN;
    var s = begin('', function () { return performance.now() - started; }, ctl);
    s.house = true;
    var mine = epoch;
    var parser = parserFor(s, mine, { clock: function (age) { started = performance.now() - age; } });
    fetch(api('/api/avatar/house'), { cache: 'no-store', signal: ctl ? ctl.signal : undefined })
      .then(function (resp) {
        if (resp.status !== 200) { if (mine === epoch) stop(true); return; }
        return pump(resp, s, mine, parser).then(function () {
          if (mine === epoch && !s.count) stop(true);
        });
      })
      .catch(function () { if (mine === epoch) stop(true); });
  }

  if (motionPreference && motionPreference.addEventListener) {
    motionPreference.addEventListener('change', function () {
      reduced = !!opts.still || motionPreference.matches;
      root.classList.toggle('av-reduced', reduced);
      if (reduced) { stop(true); show(liveCanvas, false); }
      setLoop(state === 'speaking' ? 'idle' : state);
    });
  }

  /* Something this screen saw for itself: 'addressed' (the talk button
     pressed), 'notice' (something new on the deck), 'touch'. */
  function event(name, detail) {
    var did = mood.event(name, detail);
    liveStart();
    return did;
  }

  return {
    setState: setState, setSignals: setSignals, setStatus: setStatus, speak: speak, mirror: mirror, stop: stop,
    event: event,
    get state() { return state; },
    get live() { return { on: liveCan() && !!live, seen: liveSeen(), drawn: drawn, mood: mood.mood, pose: lastPose,
                          expression: mood.expression }; },
    get speaking() { return !!cur; },
    get mirroring() { return !!(cur && cur.house); },
    /* For the fixture page: how the speech showing now is getting on. */
    get stats() {
      return cur ? { count: cur.count, shown: cur.shown, total: cur.total, fps: cur.fps, failed: cur.failed } : null;
    },
  };
}
