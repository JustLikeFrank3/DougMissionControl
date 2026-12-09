/* demeanor.js — how Douglas carries himself between words.

   His face is a photograph of a robot, moved in the photograph's own space
   (avatar/douglas-avatar.py's Robot draws him speaking; robotface.js draws
   him the rest of the time, from the same picture, with the same moves).
   This file decides what those moves are: where he looks, when he blinks,
   how he sits, what his antennas and eyes do. It draws nothing and asks
   nobody anything: no model, no network, no clock but the one it is handed.

   It is a stack of layers, each with its own timing, added together and
   eased:
     mood        what he is up to, from what the screen is told (listening,
                 thinking, a job running, nothing for a while) — a set of
                 baseline values and of how lively the layers below are;
     expression  a short gesture on top: amused, exasperated, curious,
                 satisfied, excited. From an event (a job done, a failure),
                 from a bounded cue his reply may carry, or now and then from
                 nothing at all;
     gaze        fixations and saccades between places on the deck, with the
                 head following a little behind;
     lids        blinks: single, double, slow, at uneven intervals;
     fidgets     the mechanical odds and ends: an antenna flick, a posture
                 shift, a servo tick, a flicker in one eye, a look away. Each
                 has a cooldown, and the one just done is less likely next.
                 Sometimes he does none of it and sits still.
     antennas    springs, pushed by his head moving and by the fidgets.

   These are expressions, not feelings: names for how a face is set.

   Every channel it returns is a number the renderer knows how to draw:
     gx, gy        gaze, -1..1 (gx > 0 to the screen's right, gy > 0 up)
     vg            how far the eyes part from one gaze (small)
     lidL, lidR    0 open .. 1 shut (screen left / right eye)
     browL, browR  lift, -0.5..1
     smile         0..1, the mouth's corners
     jaw           0..1, the mouth open
     tilt          head roll in degrees (> 0 counter-clockwise, as OpenCV's)
     dx, dy        head shift, fractions of the picture (dy > 0 down)
     lean          toward the viewer, a scale above 1 (0..0.03)
     antL, antR    antenna tip sway (> 0 to the screen's right)
     glow          the eyes' light, -0.35..0.3
     plate         the forehead plate's light
     dim           0..1 the whole picture darker (resting, away)
*/

export var CHANNELS = ['gx', 'gy', 'vg', 'lidL', 'lidR', 'browL', 'browR', 'smile', 'jaw',
  'tilt', 'dx', 'dy', 'lean', 'antL', 'antR', 'glow', 'plate', 'dim'];

/* When an idle face moves from one mood to the next, in seconds since
   anything last happened. Boredom grows; it does not arrive. */
export var PACE = { attentive: 25, bored: 210, resting: 840 };

export var MOODS = ['neutral', 'attentive', 'thinking', 'working', 'bored', 'resting', 'listening', 'speaking', 'secretary'];
export var EXPRESSIONS = ['amused', 'exasperated', 'curious', 'satisfied', 'excited'];

/* A small seeded random source, so a test can replay an evening. */
export function seeded(seed) {
  var a = (seed >>> 0) || 1;
  return function () {
    a = (a + 0x6D2B79F5) >>> 0;
    var t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function clamp(x, lo, hi) { return x < lo ? lo : x > hi ? hi : x; }
function ease(u) { u = clamp(u, 0, 1); return u * u * (3 - 2 * u); }
/* In over `a`, held, out over `b`: 0..1..0 across [0, len]. */
function envelope(t, len, a, b) {
  if (t <= 0 || t >= len) return 0;
  return Math.min(ease(t / a), ease((len - t) / b), 1);
}

/* Moods: where the layers rest, and how lively they are. */
var MOOD = {
  neutral:   { home: [0, 0], spread: 0.55, operator: 0.5, fix: [0.9, 3.6], blink: [2.4, 6.5], slow: 0.08,
               lid: 0.07, brow: [0, 0], tilt: 0, dy: 0, lean: 0, glow: 0, plate: 0, dim: 0,
               fidget: [5, 15], still: 0.15, energy: 0.7, micro: 0.6 },
  attentive: { home: [0, 0], spread: 0.25, operator: 0.88, fix: [1.2, 4.5], blink: [2.6, 6], slow: 0.03,
               lid: 0, brow: [0.35, 0.35], tilt: 0, dy: -0.004, lean: 0.022, glow: 0.12, plate: 0, dim: 0,
               fidget: [22, 45], still: 0.35, energy: 0.35, micro: 0.35 },
  listening: { home: [0, 0], spread: 0.12, operator: 0.97, fix: [1.5, 5], blink: [2.8, 6], slow: 0,
               lid: 0, brow: [0.45, 0.45], tilt: 0, dy: -0.005, lean: 0.03, glow: 0.22, plate: 0, dim: 0,
               fidget: [40, 80], still: 0.6, energy: 0.25, micro: 0.25 },
  thinking:  { home: [0.55, 0.5], spread: 0.35, operator: 0.06, fix: [0.6, 2.2], blink: [1.8, 4.5], slow: 0.05,
               lid: 0.12, brow: [0.05, 1.1], tilt: 3.5, dy: 0, lean: 0, glow: 0.05, plate: 0.1, dim: 0,
               fidget: [6, 16], still: 0.1, energy: 0.7, micro: 0.6, pulse: 2.2 },
  working:   { home: [-0.15, -0.5], spread: 0.3, operator: 0.04, fix: [0.25, 0.8], blink: [2.5, 6], slow: 0,
               lid: 0.16, brow: [0.15, 0.15], tilt: -0.8, dy: 0.002, lean: 0.004, glow: 0.04, plate: 0.08, dim: 0,
               fidget: [12, 30], still: 0.15, energy: 0.5, micro: 0.2, pulse: 1.3, read: true },
  bored:     { home: [0, -0.1], spread: 0.95, operator: 0.14, fix: [1.6, 6.5], blink: [3, 8], slow: 0.45,
               lid: 0.3, brow: [-0.3, -0.3], tilt: 0, dy: 0.01, lean: 0, glow: -0.05, plate: 0, dim: 0,
               fidget: [5, 14], still: 0.3, energy: 0.85, micro: 0.3 },
  resting:   { home: [0, -0.35], spread: 0.2, operator: 0.05, fix: [5, 14], blink: [6, 14], slow: 1,
               lid: 0.8, brow: [-0.3, -0.3], tilt: -2.5, dy: 0.016, lean: 0, glow: -0.28, plate: -0.1, dim: 0.28,
               fidget: [45, 120], still: 0.65, energy: 0.2, micro: 0 },
  speaking:  { home: [0, 0], spread: 0.05, operator: 1, fix: [2, 5], blink: [3, 6], slow: 0,
               lid: 0, brow: [0, 0], tilt: 0, dy: 0, lean: 0, glow: 0, plate: 0, dim: 0,
               fidget: [60, 120], still: 1, energy: 0, micro: 0 },
  secretary: { home: [0, -0.15], spread: 0.35, operator: 0.4, fix: [2, 6], blink: [3, 7], slow: 0.05,
               lid: 0.12, brow: [0, 0], tilt: 0, dy: 0.002, lean: 0, glow: -0.04, plate: 0, dim: 0,
               fidget: [40, 90], still: 0.6, energy: 0.3, micro: 0.2 },
  away:      { home: [0, -0.4], spread: 0.1, operator: 0, fix: [8, 20], blink: [8, 16], slow: 1,
               lid: 0.9, brow: [-0.2, -0.2], tilt: -1.2, dy: 0.014, lean: 0, glow: -0.33, plate: -0.15, dim: 1,
               fidget: [120, 240], still: 0.9, energy: 0.05, micro: 0 },
};

/* Places on the deck worth a look, in gaze units. The operator is the
   middle; the rest are the panel around him. */
var PLACES = [[-0.85, -0.15], [0.85, -0.15], [-0.55, -0.6], [0.5, -0.62], [0, -0.75], [-0.7, 0.45], [0.7, 0.5]];

/* Mechanical odds and ends: weight in a mood with energy 1, cooldown (s). */
var FIDGETS = {
  antenna:  { w: 1.0, cool: 14 },
  antennas: { w: 0.5, cool: 30 },
  posture:  { w: 0.8, cool: 25 },
  tick:     { w: 0.6, cool: 20 },
  flicker:  { w: 0.25, cool: 75 },
  glance:   { w: 1.0, cool: 10 },
  double:   { w: 0.4, cool: 30 },
  sigh:     { w: 0.0, cool: 90 },          // only when bored: see weightOf
};

/* Each channel eases to its target at its own stiffness: eyes fast, head
   slower, the antennas loose. */
var STIFF = { gx: 520, gy: 520, vg: 60, lidL: 900, lidR: 900, browL: 40, browR: 40, smile: 30, jaw: 120,
  tilt: 14, dx: 14, dy: 16, lean: 10, antL: 0, antR: 0, glow: 8, plate: 6, dim: 3 };

export function createDemeanor(opts) {
  opts = opts || {};
  var rnd = opts.random || Math.random;
  var pace = Object.assign({}, PACE, opts.pace || {});
  var now = opts.now || 0;                       // seconds
  function between(r) { return r[0] + (r[1] - r[0]) * rnd(); }

  var ctx = { state: 'idle', pending: false, recorder: '', job: '', quiet: false, muted: false };
  var active = now;                              // when something last happened
  var lastState = 'idle', lastJob = '';
  var cur = {}, vel = {}, tgt = {};
  CHANNELS.forEach(function (k) { cur[k] = 0; vel[k] = 0; tgt[k] = 0; });
  var ant = { L: { x: 0, v: 0, rest: 0 }, R: { x: 0, v: 0, rest: 0 } };
  var lastTilt = 0, lastTiltV = 0;

  // layer state
  var gaze = { x: 0, y: 0, until: now + 1, micro: now + 0.5, mx: 0, my: 0, side: 1 };
  var blink = { next: now + between([1.5, 4]), at: -1, len: 0.14, hold: 0, second: false };
  var fid = { next: now + between([6, 14]), last: '', used: {}, still: 0 };
  var posture = { tilt: 0, dy: 0, dx: 0 };
  var tick = { at: -1, amp: 0 };
  var flick = { at: -1, eye: 0 };
  var glance = { until: -1, x: 0, y: 0 };
  var sigh = { at: -1 };
  var expr = null;                               // { name, at, len, side }
  var held = null;                               // a cue that waits for speech to end
  var cueSeen = '';
  var noticed = -1e9;                            // when he last looked over at the deck
  var snapUntil = -1;                            // addressed: everything quick
  var spont = { next: now + between([90, 240]) };
  var pulseAt = now;

  function moodName() {
    var s = ctx.state;
    if (s === 'offline' || s === 'off') return 'away';
    if (s === 'sleeping') return 'resting';
    if (s === 'listening') return 'listening';
    if (s === 'speaking') return 'speaking';
    if (s === 'thinking') return ctx.job === 'running' ? 'working' : 'thinking';
    if (s === 'approval' || ctx.pending) return 'attentive';
    if (ctx.recorder === 'recording' || ctx.recorder === 'paused') return 'secretary';
    if (ctx.job === 'running') return 'working';
    var idle = now - active;
    if (idle < pace.attentive) return 'attentive';
    if (idle < pace.bored) return 'neutral';
    if (idle < pace.resting) return 'bored';
    return 'resting';
  }

  /* How bored, 0..1, for blending inside the bored stretch. */
  function boredom() {
    var idle = now - active;
    return clamp((idle - pace.bored) / Math.max(1, pace.resting - pace.bored), 0, 1);
  }

  function express(name, len) {
    if (EXPRESSIONS.indexOf(name) < 0) return false;
    if (ctx.state === 'listening') return false;          // being spoken to comes first
    if (ctx.state === 'speaking') { held = { name: name, at: now }; return true; }
    expr = { name: name, at: now, len: len || { amused: 2.6, exasperated: 2.4, curious: 3.2,
      satisfied: 1.9, excited: 2.6 }[name], side: rnd() < 0.5 ? -1 : 1 };
    if (name === 'excited') { ant.L.v += 30; ant.R.v -= 30; }
    if (name === 'curious') { gazeTo(expr.side * 0.35, 0.1, 1.2); }
    return true;
  }

  function addressed() {
    active = now;
    expr = null; held = null;
    fid.still = 0; glance.until = -1; sigh.at = -1;
    snapUntil = now + 0.6;
    gazeTo(0, 0, between([1.5, 3]));
    if (blink.at >= 0 && now - blink.at > blink.len * 0.5) blink.at = -1;   // opening: done at once
  }

  function gazeTo(x, y, hold) {
    var jump = Math.hypot(x - gaze.x, y - gaze.y);
    gaze.x = x; gaze.y = y; gaze.until = now + hold;
    gaze.mx = gaze.my = 0;
    // A big move of the eyes often brings a blink with it.
    if (jump > 0.6 && rnd() < 0.35 && blink.at < 0 && now - blink.next < -0.4) blink.next = now + 0.02;
  }

  function pickGaze(m) {
    if (glance.until > now) return;
    if (rnd() < m.operator) {
      gazeTo(m.home[0] * 0.15 + (rnd() - 0.5) * 0.12, (rnd() - 0.5) * 0.1, between(m.fix));
      return;
    }
    if (m.read) {                                  // reading: along a line, then back to its start
      var x = gaze.x + 0.12 + rnd() * 0.1;
      if (x > 0.4) x = -0.45 + rnd() * 0.1;
      gazeTo(x, m.home[1] + (rnd() - 0.5) * 0.12, between(m.fix));
      return;
    }
    var base = m.home, p;
    if (rnd() < 0.4 && m.spread > 0.5) p = PLACES[Math.floor(rnd() * PLACES.length)];
    else p = [base[0] * gaze.side + (rnd() - 0.5) * 2 * m.spread, base[1] + (rnd() - 0.5) * m.spread];
    gazeTo(clamp(p[0], -1, 1), clamp(p[1], -0.9, 0.9), between(m.fix));
  }

  function weightOf(name, m) {
    var f = FIDGETS[name];
    var used = fid.used[name];
    if (used !== undefined && now - used < f.cool * (0.7 + 0.6 * rnd())) return 0;
    var w = name === 'sigh' ? (moodName() === 'bored' ? 0.7 : 0) : f.w;
    if (name === 'glance' && m.operator > 0.9) w *= 0.3;
    if (fid.last === name) w *= 0.25;
    return w * (0.4 + m.energy);
  }

  function fidget(m) {
    // Sometimes nothing: he sits still for a while, eyes and all.
    if (rnd() < m.still) {
      fid.still = now + between([4, 12]);
      fid.next = fid.still + between(m.fidget) * 0.5;
      fid.last = 'still';
      return;
    }
    var names = Object.keys(FIDGETS), total = 0, ws = names.map(function (n) {
      var w = weightOf(n, m); total += w; return w;
    });
    fid.next = now + between(m.fidget);
    if (!total) return;
    var r = rnd() * total, i = 0;
    while (r > ws[i]) { r -= ws[i]; i++; }
    var name = names[i];
    fid.used[name] = now; fid.last = name;
    var side = rnd() < 0.5 ? 'L' : 'R';
    if (name === 'antenna') ant[side].v += (rnd() < 0.5 ? -1 : 1) * between([16, 30]);
    else if (name === 'antennas') { ant.L.v += between([14, 24]); ant.R.v -= between([14, 24]); }
    else if (name === 'posture') {
      posture = { tilt: (rnd() - 0.5) * 6.5, dy: (rnd() - 0.3) * 0.01, dx: (rnd() - 0.5) * 0.014 };
    } else if (name === 'tick') { tick = { at: now, amp: (rnd() < 0.5 ? -1 : 1) * between([1.6, 3]) }; }
    else if (name === 'flicker') flick = { at: now, eye: rnd() < 0.5 ? 0 : 1 };
    else if (name === 'glance') {
      var p = PLACES[Math.floor(rnd() * PLACES.length)];
      glance = { until: now + between([0.7, 2.2]), x: p[0], y: p[1] };
      gazeTo(p[0], p[1], glance.until - now);
    } else if (name === 'double') { blink.next = now; blink.second = true; }
    else if (name === 'sigh') sigh.at = now;
  }

  function scheduleBlink(m) {
    var slow = rnd() < m.slow;
    blink.len = slow ? between([0.35, 0.6]) : between([0.11, 0.17]);
    blink.hold = slow ? between([0.05, 0.25]) : 0;
    blink.next = now + between(m.blink) * (rnd() < 0.15 ? 0.35 : 1);
  }

  /* What the screen is told: the state in one word, and the signals with it. */
  function setContext(c) {
    c = c || {};
    var state = c.state || ctx.state;
    ctx = { state: state, pending: !!c.pending, recorder: c.recorder || '', job: c.job || '',
            quiet: !!c.quiet, muted: !!c.muted };
    if (state !== lastState) {
      var was = lastState;
      lastState = state;
      if (state === 'listening') addressed();
      else if (state !== 'idle' && state !== 'off' && state !== 'offline' && state !== 'sleeping') active = now;
      if (state === 'idle' && (was === 'speaking' || was === 'thinking')) active = now;
      if (state === 'completed') express('satisfied');
      if (state === 'error') express('exasperated');
      if (state === 'approval') gazeTo(0, 0, 4);
      if (was === 'speaking' && held) { var h = held; held = null; if (now - h.at < 30) express(h.name); }
    }
    if ((c.job || '') !== lastJob) {               // a job ending is said once, when it ends
      lastJob = c.job || '';
      if (lastJob === 'done') express('satisfied');
      if (lastJob === 'failed') express('exasperated');
    }
    if (c.cue && c.cue !== cueSeen) { cueSeen = c.cue; express(String(c.cue).split(':')[0]); }
    if (!c.cue) cueSeen = '';
  }

  /* Something happened that the screen saw itself. */
  function event(name, detail) {
    if (name === 'addressed') { addressed(); return true; }
    if (name === 'notice') {                       // something new on the deck: a look, perhaps a curious one
      active = now;
      if (ctx.state !== 'idle' || now - noticed < 20) return false;   // a machine flapping is not news every time
      noticed = now;
      var p = detail && detail.place || PLACES[Math.floor(rnd() * 2)];
      glance = { until: now + between([1.2, 2.4]), x: p[0], y: p[1] };
      gazeTo(p[0], p[1], glance.until - now);
      if (rnd() < 0.5) express('curious');
      return true;
    }
    if (name === 'touch') { active = now; return true; }
    return express(name);
  }

  function step(t) {
    var dt = clamp(t - now, 0, 0.1);
    now = t;
    var mood = moodName();
    var m = MOOD[mood];
    if (mood === 'bored') {                         // boredom deepens across its stretch
      var b = boredom();
      m = Object.assign({}, m, { lid: m.lid + 0.25 * b, dy: m.dy + 0.004 * b, glow: m.glow - 0.08 * b,
                                 fidget: [m.fidget[0] * (1 + b), m.fidget[1] * (1 + b)] });
    }
    var snap = now < snapUntil;

    // Spontaneous expression: rare, and only when nothing is going on.
    if (now > spont.next) {
      spont.next = now + between([55, 170]);
      if (!expr && (mood === 'neutral' || mood === 'bored') && fid.still < now) {
        var r0 = rnd();
        express(mood === 'bored' ? (r0 < 0.45 ? 'exasperated' : r0 < 0.7 ? 'amused' : 'curious')
                                 : (r0 < 0.6 ? 'curious' : 'amused'));
      }
    }
    if (expr && now - expr.at > expr.len) expr = null;

    // Gaze.
    var stillNow = fid.still > now;
    if (now > gaze.until && !stillNow) pickGaze(m);
    if (now > gaze.micro) {
      gaze.micro = now + between([0.35, 1.1]);
      if (!stillNow && rnd() < m.micro) { gaze.mx = (rnd() - 0.5) * 0.07; gaze.my = (rnd() - 0.5) * 0.05; }
    }
    if (mood === 'thinking' && now > gaze.until - 0.05 && rnd() < 0.01) gaze.side = -gaze.side;
    var gx = clamp(gaze.x + gaze.mx, -1, 1), gy = clamp(gaze.y + gaze.my, -1, 1);

    // Fidgets.
    if (now > fid.next && !snap && mood !== 'listening' && mood !== 'speaking') fidget(m);

    // Targets: mood, then expression on top.
    var T = { gx: gx, gy: gy, vg: 0, lidL: m.lid, lidR: m.lid, browL: m.brow[0], browR: m.brow[1],
              smile: 0, jaw: 0, tilt: m.tilt + posture.tilt, dx: posture.dx, dy: m.dy + posture.dy,
              lean: m.lean, glow: m.glow, plate: m.plate, dim: m.dim };
    if (mood === 'thinking' && gaze.side < 0) { T.browL = m.brow[1]; T.browR = m.brow[0]; T.tilt = -T.tilt; }
    if (m.pulse) T.plate += 0.06 * (1 + Math.sin((now - pulseAt) * m.pulse));
    if (mood === 'resting' || mood === 'away') T.dy += 0.002 * Math.sin(now * 0.9);   // slow, like breath
    if (ctx.pending && mood === 'attentive') T.glow += 0.04 * (1 + Math.sin(now * 2));
    if (mood !== 'speaking') {
      // The head goes a little the way the eyes went, and a little later.
      T.tilt += -gx * 3.2; T.dx += gx * 0.012; T.dy += -gy * 0.007;
    }
    var antRest = 0;

    if (expr) {
      var u = now - expr.at, e = envelope(u, expr.len, 0.3, 0.6), s = expr.side;
      if (expr.name === 'amused') {
        T.tilt += -6 * s * e; T.browL += (s > 0 ? 1 : 0.3) * e; T.browR += (s < 0 ? 1 : 0.3) * e;
        T.lidL += 0.3 * e; T.lidR += 0.3 * e; T.smile += 1 * e;
        var ch = u > 0.35 && u < 1.25 ? Math.sin((u - 0.35) * 2 * Math.PI * 3.3) : 0;   // three small bobs
        T.dy += 0.006 * Math.max(0, ch) * e; T.jaw += 0.4 * Math.max(0, ch) * e;
        if (u < 0.5) { T.gx = gx * (1 - e); T.gy = gy * (1 - e); }                      // a look at the operator first
        else { T.gx = 0.35 * s; T.gy = -0.15; }
      } else if (expr.name === 'exasperated') {
        // A slow blink, eyes going up behind the lids; then a look up and aside, a little sigh.
        var close = envelope(u, 1.0, 0.45, 0.35);
        T.lidL = Math.max(T.lidL, 0.95 * close); T.lidR = Math.max(T.lidR, 0.95 * close);
        T.gy = 0.85 * e; T.gx = 0.35 * s * e;
        T.tilt += 4.5 * s * e; T.dy += 0.012 * envelope(u, 1.6, 0.5, 0.8);
        T.browL -= 0.5 * e; T.browR -= 0.5 * e; T.glow -= 0.12 * e; T.smile -= 0.35 * e;
        T.jaw += 0.18 * envelope(u, 1.8, 0.5, 0.7);
      } else if (expr.name === 'curious') {
        T.tilt += 7.5 * s * e; T.lidL = T.lidR = 0;
        if (s > 0) { T.browL += 1.2 * e; T.browR -= 0.2 * e; } else { T.browR += 1.2 * e; T.browL -= 0.2 * e; }
        antRest = 3.0 * s * e;
        T.glow += 0.25 * e; T.lean += 0.03 * e;
      } else if (expr.name === 'satisfied') {
        T.dy += 0.016 * envelope(u, 0.75, 0.22, 0.45);   // one nod
        T.smile += 0.8 * e; T.lidL += 0.25 * e; T.lidR += 0.25 * e; T.glow += 0.14 * e;
        T.browL += 0.3 * e; T.browR += 0.3 * e;
        T.gx = gx * (1 - e); T.gy = gy * (1 - e);
      } else if (expr.name === 'excited') {
        T.lidL = T.lidR = 0; T.glow += 0.3 * e; T.plate += 0.2 * e; T.lean += 0.025 * e;
        T.browL += 0.8 * e; T.browR += 0.8 * e; T.dy += -0.008 * e; T.smile += 0.5 * e;
        T.dy += 0.0035 * Math.sin(u * 2 * Math.PI * 2.2) * e;
      }
    }

    if (sigh.at >= 0) {
      var su = now - sigh.at;
      if (su > 2.4) sigh.at = -1;
      else { T.dy += 0.016 * envelope(su, 2.4, 0.8, 1.2); T.browL -= 0.3 * envelope(su, 2.4, 0.6, 1); T.browR = T.browL; T.lidL += 0.2 * envelope(su, 2.4, 0.6, 1); T.lidR = T.lidL; }
    }
    if (tick.at >= 0) {
      var tu = now - tick.at;
      if (tu > 0.9) tick.at = -1;
      else T.tilt += tick.amp * Math.exp(-tu * 5) * Math.cos(tu * 20);
    }
    if (flick.at >= 0) {
      var fu = now - flick.at;
      if (fu > 0.35) flick.at = -1;
    }
    // Independent eyes: rarely and slightly, the eyes do not quite agree.
    T.vg = mood === 'bored' || mood === 'thinking' ? 0.05 * Math.sin(now * 0.37) : 0;

    // Blinks, a layer of their own over whatever the lids are doing.
    if (blink.at < 0 && now >= blink.next && !(mood === 'away')) { blink.at = now; scheduleBlink(m); }
    var shut = 0;
    if (blink.at >= 0) {
      var bu = now - blink.at, half = blink.len / 2;
      if (bu < half) shut = ease(bu / half);
      else if (bu < half + blink.hold) shut = 1;
      else if (bu < blink.len + blink.hold) shut = 1 - ease((bu - half - blink.hold) / half);
      else {
        blink.at = -1;
        if (blink.second) { blink.second = false; blink.next = now + 0.12; blink.len = 0.13; blink.hold = 0; }
      }
    }

    // Ease every channel toward its target.
    var mult = snap ? 3 : 1;
    CHANNELS.forEach(function (k) {
      if (k === 'antL' || k === 'antR') return;
      tgt[k] = T[k];
      var kk = STIFF[k] * mult;
      if (k === 'lidL' || k === 'lidR') kk *= 0.4;
      if (k === 'dim' && T.dim < cur.dim) kk = 40 * mult;      // he dims slowly, and lights up at once
      // A critically damped spring, solved exactly for the step: no
      // overshoot, and steady at any frame rate however stiff.
      var w = Math.sqrt(kk), x0 = cur[k] - T[k], v0 = vel[k], e = Math.exp(-w * dt), c = v0 + w * x0;
      cur[k] = T[k] + (x0 + c * dt) * e;
      vel[k] = (v0 - w * c * dt) * e;
    });

    // Antennas: loose springs that the head's movement shakes.
    var tiltV = dt > 0 ? (cur.tilt - lastTilt) / dt : 0;
    var tiltA = dt > 0 ? (tiltV - lastTiltV) / dt : 0;
    lastTilt = cur.tilt; lastTiltV = tiltV;
    ['L', 'R'].forEach(function (side) {
      var a = ant[side], k = 55, d = 2 * 0.18 * Math.sqrt(k);
      var rest = (side === 'L' ? 1 : 0.35) * antRest;
      a.v += (k * (rest - a.x) - d * a.v + clamp(tiltA, -400, 400) * 0.06) * dt;
      a.x += a.v * dt;
      a.x = clamp(a.x, -4, 4);
    });

    var out = {};
    CHANNELS.forEach(function (k) { out[k] = cur[k]; });
    out.antL = ant.L.x; out.antR = ant.R.x;
    out.lidL = clamp(Math.max(cur.lidL, shut), 0, 1);
    out.lidR = clamp(Math.max(cur.lidR, shut), 0, 1);
    if (flick.at >= 0) {
      var dip = -0.35 * envelope(now - flick.at, 0.35, 0.05, 0.25);
      out.flickL = flick.eye === 0 ? dip : 0; out.flickR = flick.eye === 1 ? dip : 0;
    } else { out.flickL = out.flickR = 0; }
    out.dim = clamp(out.dim, 0, 1);
    return out;
  }

  return {
    step: step, setContext: setContext, event: event,
    get mood() { return moodName(); },
    get expression() { return expr ? expr.name : ''; },
    get stillUntil() { return fid.still; },
    get lastFidget() { return fid.last; },
    get blinking() { return blink.at >= 0; },
  };
}

/* How far apart two poses are, in a rough "would you notice" measure. The
   renderer skips a frame when nothing has moved by more than this. */
export function poseDistance(a, b) {
  if (!a || !b) return Infinity;
  var d = 0;
  d = Math.max(d, Math.abs(a.gx - b.gx) * 40, Math.abs(a.gy - b.gy) * 40, Math.abs(a.vg - b.vg) * 40);
  d = Math.max(d, Math.abs(a.lidL - b.lidL) * 30, Math.abs(a.lidR - b.lidR) * 30);
  d = Math.max(d, Math.abs(a.browL - b.browL) * 8, Math.abs(a.browR - b.browR) * 8);
  d = Math.max(d, Math.abs(a.smile - b.smile) * 10, Math.abs(a.jaw - b.jaw) * 25);
  d = Math.max(d, Math.abs(a.tilt - b.tilt) * 4, Math.abs(a.dx - b.dx) * 700, Math.abs(a.dy - b.dy) * 700);
  d = Math.max(d, Math.abs(a.lean - b.lean) * 700, Math.abs(a.antL - b.antL) * 3, Math.abs(a.antR - b.antR) * 3);
  d = Math.max(d, Math.abs(a.glow - b.glow) * 60, Math.abs(a.plate - b.plate) * 60, Math.abs(a.dim - b.dim) * 60);
  d = Math.max(d, Math.abs((a.flickL || 0) - (b.flickL || 0)) * 60, Math.abs((a.flickR || 0) - (b.flickR || 0)) * 60);
  return d;
}
