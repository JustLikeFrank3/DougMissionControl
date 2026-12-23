/* Unit tests for the panel's pure logic — the parts that decide what a number
   means before anything is drawn. No DOM, no browser, no network: run with
   `node tests/test_deck_ui.mjs`, or via tests/test_deck_ui.sh which skips
   cleanly when node is not installed.

   These cover the behaviours that have actually gone wrong on this panel:
   a trail drawn across a relocate, a sparkline carrying a value through an
   outage, and an ETE invented from a ground speed too small to divide by. */

import assert from 'node:assert/strict';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';

const here = path.dirname(fileURLToPath(import.meta.url));
const UI = path.join(here, '..', 'pi', 'deck-ui', 'js');

const fmt = await import(pathToFileURL(path.join(UI, 'format.js')));
const geo = await import(pathToFileURL(path.join(UI, 'geo.js')));
const { createSeries } = await import(pathToFileURL(path.join(UI, 'series.js')));
const sim = await import(pathToFileURL(path.join(UI, 'simmath.js')));
const descent = await import(pathToFileURL(path.join(UI, 'descent.js')));
const spd = await import(pathToFileURL(path.join(UI, 'speedprofile.js')));
const nav = await import(pathToFileURL(path.join(UI, 'nav.js')));
const mem = await import(pathToFileURL(path.join(UI, 'memory.js')));
const fleet = await import(pathToFileURL(path.join(UI, 'fleet.js')));
const ntc = await import(pathToFileURL(path.join(UI, 'notices.js')));
const own = await import(pathToFileURL(path.join(UI, 'owner.js')));
const rl = await import(pathToFileURL(path.join(UI, 'retro.js')));
const convo = await import(pathToFileURL(path.join(UI, 'convo.js')));
const av = await import(pathToFileURL(path.join(UI, 'avatar.js')));
const sec = await import(pathToFileURL(path.join(UI, 'secretary.js')));
const dm = await import(pathToFileURL(path.join(UI, 'demeanor.js')));
const crew = await import(pathToFileURL(path.join(UI, 'crew.js')));
const { readFileSync } = await import('node:fs');
const CREW = JSON.parse(readFileSync(path.join(here, 'fixtures', 'crew_cases.json'), 'utf8'));
const use = await import(pathToFileURL(path.join(UI, 'usage.js')));
const wl = await import(pathToFileURL(path.join(UI, 'walle.js')));
const bcn = await import(pathToFileURL(path.join(UI, 'dougbeacon-control.js')));

let passed = 0;
const failures = [];
function test(name, fn) {
  try { fn(); passed++; } catch (e) { failures.push(name + '\n     ' + e.message); }
}
async function atest(name, fn) {
  try { await fn(); passed++; } catch (e) { failures.push(name + '\n     ' + e.message); }
}

/* ── format ─────────────────────────────────────────────────────────────── */

test('fmtDur reads as seconds below a minute and m:ss above', () => {
  assert.equal(fmt.fmtDur(0), '0 s');
  assert.equal(fmt.fmtDur(37), '37 s');
  assert.equal(fmt.fmtDur(60), '1:00');
  assert.equal(fmt.fmtDur(95), '1:35');
  assert.equal(fmt.fmtDur(-5), '0 s', 'negative durations clamp rather than print a minus');
});

test('fmtAgo coarsens as the gap grows', () => {
  const now = 1_000_000;
  assert.equal(fmt.fmtAgo(0, now), '—', 'no timestamp is unknown, not "now"');
  assert.equal(fmt.fmtAgo(now - 30, now), '30 s');
  assert.equal(fmt.fmtAgo(now - 600, now), '10 m');
  assert.equal(fmt.fmtAgo(now - 7200, now), '2 h 0 m');
  assert.equal(fmt.fmtAgo(now - 86400 * 3, now), '3 d');
});

test('fmtVal keeps a missing reading distinct from zero', () => {
  assert.equal(fmt.fmtVal(null, '°C'), '—');
  assert.equal(fmt.fmtVal(undefined, '°C'), '—');
  assert.equal(fmt.fmtVal(0, '°C'), '0 °C', 'zero is a reading and must render as one');
  assert.equal(fmt.fmtVal(47.44, '°C'), '47.4 °C');
  assert.equal(fmt.fmtVal(1234.6, 'rpm'), '1235 rpm', 'past 100 the decimal is noise');
});

test('fmtTime pads seconds', () => {
  assert.equal(fmt.fmtTime(0), '0:00');
  assert.equal(fmt.fmtTime(65), '1:05');
  assert.equal(fmt.fmtTime(null), '');
});

test('fmtEte refuses to divide by a ground speed too small to mean anything', () => {
  assert.equal(fmt.fmtEte(100, 0), 'ETE — · 0 kt');
  assert.equal(fmt.fmtEte(100, 3), 'ETE — · 3 kt');
  assert.equal(fmt.fmtEte(100, 120), 'ETE 50 min');
  assert.equal(fmt.fmtEte(600, 120), 'ETE 5.0 h', 'past 90 min it switches to hours');
});

/* ── geo ────────────────────────────────────────────────────────────────── */

test('distBrg gets the cardinal directions right', () => {
  const north = geo.distBrg(28.0, -81.0, 29.0, -81.0);
  assert.ok(Math.abs(north.dist - 60) < 0.5, 'a degree of latitude is 60 nm');
  assert.ok(Math.abs(north.brg - 0) < 0.5 || Math.abs(north.brg - 360) < 0.5);
  assert.ok(Math.abs(geo.distBrg(28, -81, 28, -80).brg - 90) < 0.5, 'east');
  assert.ok(Math.abs(geo.distBrg(28, -81, 27, -81).brg - 180) < 0.5, 'south');
  assert.ok(Math.abs(geo.distBrg(28, -81, 28, -82).brg - 270) < 0.5, 'west');
});

test('longitude compresses with latitude', () => {
  const equator = geo.distBrg(0, 0, 0, 1).dist;
  const florida = geo.distBrg(28, -81, 28, -80).dist;
  assert.ok(florida < equator, 'a degree of longitude is shorter away from the equator');
  assert.ok(Math.abs(florida - 60 * Math.cos(28 * Math.PI / 180)) < 0.5);
});

test('world projection is monotonic and inverts latitude', () => {
  const a = geo.world(28, -81, 12), b = geo.world(28, -80, 12);
  assert.ok(b.x > a.x, 'east is right');
  assert.ok(geo.world(29, -81, 12).y < a.y, 'north is up, so y decreases');
  assert.ok(geo.world(28, -81, 13).x > a.x, 'a deeper zoom is a bigger world');
});

test('clampZoom holds the manual range', () => {
  assert.equal(geo.clampZoom(3), geo.ZMIN);
  assert.equal(geo.clampZoom(99), geo.ZMAX);
  assert.equal(geo.clampZoom(12), 12);
});

test('a pinch of double the span is exactly one zoom level', () => {
  // The gesture measures against the span at touchdown: z = z0 + log2(now/then)
  const z0 = 11, step = (ratio) => geo.clampZoom(Math.round(z0 + Math.log(ratio) / Math.LN2));
  assert.equal(step(1), 11);
  assert.equal(step(2), 12);
  assert.equal(step(4), 13);
  assert.equal(step(0.5), 10);
  assert.equal(step(1000), geo.ZMAX, 'and it stops at the limit rather than running away');
});

test('ATC handoff distinguishes staging, swapping, and already-active', () => {
  assert.deepEqual(sim.atcHandoff(124.85, { act: 126.725, sby: 121.9 }),
    { frequency: 124.85, action: 'stage' });
  assert.deepEqual(sim.atcHandoff(124.85, { act: 126.725, sby: 124.85 }),
    { frequency: 124.85, action: 'swap' });
  assert.equal(sim.atcHandoff(126.725, { act: 126.725, sby: 124.85 }), null,
    'no prompt when COM1 is already tuned');
  assert.equal(sim.atcHandoff(null, { act: 126.725, sby: 124.85 }), null,
    'no prompt without a valid simulator handoff');
});

test('isTeleport separates a relocate from a slow poll, not a big number', () => {
  const orlando = { lat: 28.43, lon: -81.31 };
  const seattle = { lat: 47.45, lon: -122.31 };
  const northOfOrlando = { lat: 29.43, lon: -81.31 };   // 60 nm away

  assert.equal(geo.isTeleport(orlando, seattle, 2000), true,
    'a continental jump in two seconds is a relocate');
  assert.equal(geo.isTeleport(orlando, northOfOrlando, 1200_000), false,
    '60 nm in twenty minutes is a backgrounded tab, and its trail is real');
  assert.equal(geo.isTeleport(orlando, northOfOrlando, 2000), true,
    'the same 60 nm in two seconds is not');
  assert.equal(geo.isTeleport(null, orlando, 2000), false, 'no previous fix, nothing to compare');
});

test('isStaleGpsLeg rejects a departure fix left hundreds of miles behind', () => {
  const jfk = { lat: 40.64232, lon: -73.76972 };
  const collapsed = { prev: jfk, next: jfk };
  assert.equal(geo.isStaleGpsLeg(collapsed, { lat: 42.04728, lon: -88.39906 }), true,
    'the live CJ4 failure: both fixes at JFK while the aircraft is near Chicago');
  assert.equal(geo.isStaleGpsLeg(collapsed, { lat: 40.7, lon: -73.8 }), false,
    'a collapsed first leg is legitimate while still near departure');
  assert.equal(geo.isStaleGpsLeg({ prev: jfk, next: { lat: 41.0, lon: -75.0 } },
    { lat: 42.0, lon: -88.0 }), false, 'a real leg is not rejected merely for being distant');
});

test('isStaleGpsLeg rejects the live short KJFK departure leg left behind', () => {
  const gps = {
    index: 1,
    prev: { lat: 40.63993, lon: -73.77869 },
    next: { lat: 40.6258, lon: -73.78269 },
  };
  assert.equal(geo.isStaleGpsLeg(gps, { lat: 40.54714, lon: -74.80705 }), true,
    'a sub-mile departure leg 50 nm behind must not pull NAV back to JFK');
  assert.equal(geo.isStaleGpsLeg(gps, { lat: 40.64, lon: -73.8 }), false,
    'the same leg remains valid while the aircraft is still near departure');
});

test('a cruising aircraft never trips the teleport threshold', () => {
  // 500 kt for two seconds, sampled at the worst case of a whole poll late.
  const nm = 500 * (2 / 3600);
  const from = { lat: 28, lon: -81 };
  const to = { lat: 28 + nm / 60, lon: -81 };
  assert.equal(geo.isTeleport(from, to, 2000), false);
});

/* ── descent advisory ──────────────────────────────────────────────────── */

const todRoute = [{ name: 'DEST', lat: 0, lon: 2 }]; // 120 nm due east
const todAircraft = { altitudeFt: 30000, lat: 0, lon: 0,
  groundspeedKt: 380, verticalSpeedFpm: 0, selectedAltitudeFt: 3000 };

test('TOD uses geometric profile plus buffer against the existing route', () => {
  const d = descent.calculateDescent({ aircraft: todAircraft, route: todRoute,
    config: { targetFt: 3000, angleDeg: 3, bufferNm: 10 } });
  assert.equal(d.state, 'cruise');
  assert.ok(Math.abs(d.descentDistanceNm - 84.8) < 0.2);
  assert.ok(Math.abs(d.requiredDistanceNm - 94.8) < 0.2);
  assert.ok(Math.abs(d.distanceToTodNm - 25.2) < 0.3);
  assert.ok(Math.abs(d.timeToTodMin - 4.0) < 0.1);
  assert.ok(Math.abs(d.requiredVsFpm + 2016) < 2);
  assert.equal(d.targetSource, 'terminal_default');
});

test('TOD profile angle changes distance and required vertical speed', () => {
  const shallow = descent.calculateDescent({ aircraft: todAircraft, route: todRoute,
    config: { angleDeg: 2.5 } });
  const steep = descent.calculateDescent({ aircraft: todAircraft, route: todRoute,
    config: { angleDeg: 3.5 } });
  assert.ok(shallow.requiredDistanceNm > steep.requiredDistanceNm);
  assert.ok(Math.abs(shallow.requiredVsFpm) < Math.abs(steep.requiredVsFpm));
});

test('TOD selects the first real remaining altitude constraint', () => {
  const route = [
    { name: 'BASE', lat: 0, lon: 1.5, altitude_ft: 5000 },
    { name: 'FINAL', lat: 0, lon: 1.8, altitude_ft: 3000 },
    { name: '10L', lat: 0, lon: 2 },
  ];
  const d = descent.calculateDescent({ aircraft: todAircraft, route });
  assert.equal(d.targetName, 'BASE');
  assert.equal(d.targetAltitudeFt, 5000);
  assert.equal(d.targetSource, 'constraint');
  const afterBase = descent.calculateDescent({ aircraft: todAircraft, route, activeIndex: 1 });
  assert.equal(afterBase.targetName, 'FINAL');
});

test('TOD never invents a waypoint constraint', () => {
  const d = descent.calculateDescent({ aircraft: todAircraft,
    route: [{ name: 'BASE', lat: 0, lon: 1 }, { name: 'FINAL', lat: 0, lon: 2 }] });
  assert.equal(d.targetName, 'FINAL');
  assert.equal(d.targetAltitudeFt, 3000);
  assert.equal(d.targetSource, 'terminal_default');
});

test('manual TOD target overrides route constraints without changing the route', () => {
  const route = [{ name: 'BASE', lat: 0, lon: 1.5, altitude_ft: 5000 }];
  const d = descent.calculateDescent({ aircraft: todAircraft, route,
    config: { targetMode: 'manual', targetFt: 7000 } });
  assert.equal(d.targetAltitudeFt, 7000);
  assert.equal(d.targetSource, 'manual');
  assert.equal(route[0].altitude_ft, 5000);
});

test('TOD state thresholds cover cruise through missed', () => {
  function at(lon) {
    return descent.calculateDescent({ aircraft: { ...todAircraft, lon: lon }, route: todRoute });
  }
  assert.equal(at(-1).state, 'cruise');
  assert.equal(at(0.2).state, 'approaching');
  assert.equal(at(0.42).state, 'imminent');
  assert.equal(at(0.5).state, 'tod_now');
  assert.equal(at(0.7).state, 'missed');
});

test('TOD reports complete when no descent is required', () => {
  const d = descent.calculateDescent({
    aircraft: { ...todAircraft, altitudeFt: 3050 }, route: todRoute });
  assert.equal(d.state, 'complete');
  assert.equal(d.altitudeToLoseFt, 50);
});

test('TOD stays unavailable during takeoff and climb', () => {
  for (const flightPhase of ['TAKEOFF', 'CLIMB']) {
    const d = descent.calculateDescent({
      aircraft: { ...todAircraft, altitudeFt: 5000, verticalSpeedFpm: 1200 },
      route: todRoute,
      flightPhase,
    });
    assert.equal(d.state, 'unavailable');
    assert.equal(d.reason, `during ${flightPhase.toLowerCase()}`);
    assert.equal(d.pathStatus, undefined);
  }
});

test('mission phase distinguishes takeoff from en-route climb', () => {
  assert.equal(nav.missionPhase({ on_ground: false, agl_ft: 800, vs_fpm: 1200 }, 40),
    'TAKEOFF');
  assert.equal(nav.missionPhase({ on_ground: false, agl_ft: 1800, vs_fpm: 1200 }, 40),
    'CLIMB');
  assert.equal(nav.missionPhase({ on_ground: false, agl_ft: 800, vs_fpm: -500 }, 5),
    'APPROACH');
});

test('descending path deviation uses quiet 300 and 750 foot bands', () => {
  function deviation(feet) {
    const gradient = Math.tan(3 * Math.PI / 180) * 6076.12;
    const remainingNm = 50;
    const pathAltitude = 3000 + (remainingNm - 10) * gradient;
    return descent.calculateDescent({
      aircraft: { altitudeFt: pathAltitude + feet, lat: 0, lon: 0,
        groundspeedKt: 300, verticalSpeedFpm: -1500 },
      route: [{ name: 'DEST', lat: 0, lon: remainingNm / 60 }],
    });
  }
  assert.equal(deviation(200).pathStatus, 'on_path');
  assert.equal(deviation(500).pathStatus, 'slightly_high');
  assert.equal(deviation(-500).pathStatus, 'slightly_low');
  assert.equal(deviation(900).pathStatus, 'high');
  assert.equal(deviation(-900).pathStatus, 'low');
});

test('TOD degrades without route or usable aircraft state', () => {
  assert.equal(descent.calculateDescent({ aircraft: todAircraft, route: [] }).state,
    'unavailable');
  assert.equal(descent.calculateDescent({ aircraft: {}, route: todRoute }).state,
    'unavailable');
});

test('cockpit warning prioritizes stall and reports observed overspeed IAS', () => {
  assert.deepEqual(sim.cockpitWarning({
    warnings: { overspeed: true }, readouts: { ias_kt: 332 },
  }), { kind: 'overspeed', label: 'OVERSPEED', detail: '332 KT' });
  assert.deepEqual(sim.cockpitWarning({
    warnings: { overspeed: true, stall: true }, readouts: { ias_kt: 90 },
  }), { kind: 'stall', label: 'STALL' });
  assert.deepEqual(sim.cockpitWarning({
    warnings: { engine_fire: [2], stall: true },
  }), { kind: 'engine_fire', label: 'ENGINE FIRE', detail: 'ENG 2' });
  assert.deepEqual(sim.cockpitWarning({
    warnings: { gear_damage: true, gear_speed_exceeded: true },
  }), { kind: 'gear_damage', label: 'GEAR DAMAGE' });
  assert.deepEqual(sim.cockpitWarning({
    warnings: { gear_warning: 'gear_up', overspeed: true },
  }), { kind: 'gear_warning', label: 'GEAR UP' });
  assert.deepEqual(sim.cockpitWarning({
    warnings: { gear_speed_exceeded: true },
  }), { kind: 'gear_overspeed', label: 'GEAR OVERSPEED' });
  assert.equal(sim.cockpitWarning({ warnings: {} }), null);
  assert.equal(sim.cockpitWarning({}), null);
});

/* ── series ─────────────────────────────────────────────────────────────── */

test('an absent key records a gap, never a zero or the last value', () => {
  const s = createSeries();
  s.push({ telemetry: { ts: 100, ws: { gpu_temp_c: 47 } } }, ['ws.gpu_temp_c']);
  s.push({ telemetry: { ts: 101, ws: {} } }, ['ws.gpu_temp_c']);   // mid-reboot
  const pts = s.points('ws.gpu_temp_c');
  assert.equal(pts.length, 2);
  assert.equal(pts[1].v, null, 'the machine was off; that is a hole, not a reading');
  assert.equal(s.latest('ws.gpu_temp_c').v, 47, 'but the last real reading is still findable');
});

test('a repeated timestamp is not a new sample', () => {
  const s = createSeries();
  assert.equal(s.push({ telemetry: { ts: 100, ws: { v: 1 } } }, ['ws.v']), true);
  assert.equal(s.push({ telemetry: { ts: 100, ws: { v: 2 } } }, ['ws.v']), false,
    'deck-api re-sending the same frame must not double-plot it');
  assert.equal(s.points('ws.v').length, 1);
});

test('samples older than the window are evicted', () => {
  const s = createSeries({ windowS: 60 });
  for (let t = 0; t <= 120; t += 10) s.record('k', t, t);
  const pts = s.points('k');
  assert.ok(pts[0].t >= 60, 'nothing older than the window survives');
  assert.equal(pts[pts.length - 1].t, 120);
});

test('the hard cap holds regardless of sample rate', () => {
  const s = createSeries({ maxPts: 10 });
  for (let i = 0; i < 500; i++) s.record('k', i, i);
  assert.equal(s.points('k').length, 10, 'a fast agent cannot grow this without bound');
  assert.equal(s.points('k')[9].v, 499, 'and it keeps the newest, not the oldest');
});

test('non-numeric readings become gaps', () => {
  const s = createSeries();
  s.record('k', 1, 'warm');
  s.record('k', 2, NaN);
  s.record('k', 3, Infinity);
  assert.deepEqual(s.points('k').map(p => p.v), [null, null, null]);
  assert.equal(s.latest('k'), null, 'a trace of nothing has no latest value');
});

/* ── sim steppers ───────────────────────────────────────────────────────── */

test('a flap tap resolves to an absolute detent, clamped at both ends', () => {
  assert.equal(sim.nextDetent(0, 1, 4), 1);
  assert.equal(sim.nextDetent(2, -1, 4), 1);
  assert.equal(sim.nextDetent(3, 1, 4), 3,
    'a + tap at full flap must NOT come round to clean on short final');
  assert.equal(sim.nextDetent(0, -1, 4), 0);
  assert.equal(sim.nextDetent(0, 1, 1), 0, 'an airframe with one position has nowhere to go');
  assert.equal(sim.nextDetent(1.0, 1, 4), 2, 'the sim reports the index as a double');
});

test('the heading bug wraps and the rest clamp', () => {
  const hdg = { min: 0, max: 359, wrap: true };
  assert.equal(sim.stepBug(355, 10, hdg), 5, '359 + 1 is 000, not 360');
  assert.equal(sim.stepBug(5, -10, hdg), 355);
  assert.equal(sim.stepBug(212, 10, hdg), 222);

  const alt = { min: 0, max: 60000 };
  assert.equal(sim.stepBug(59500, 1000, alt), 60000, 'clamped, not wrapped');
  assert.equal(sim.stepBug(500, -1000, alt), 0);

  const vs = { min: -8000, max: 8000 };
  assert.equal(sim.stepBug(-500, -500, vs), -1000, 'a descent bug goes further negative');
  assert.equal(sim.stepBug(-7900, -500, vs), -8000);
});

/* ── speed profiles ─────────────────────────────────────────── */

test('profiles match by title and unknown airframes get no advice', () => {
  assert.equal(spd.speedProfile('747-8i').name, '747');
  assert.equal(spd.speedProfile('Salty Boeing 747-8').name, '747');
  assert.equal(spd.speedProfile('Cessna CJ4 Citation').name, 'CJ4');
  assert.equal(spd.speedProfile('Cessna 152'), null, 'no profile beats a wrong one');
  assert.equal(spd.speedProfile(null), null);
});

test('the 747 climb schedule: 250 below 10k, 290 to transition, then Mach', () => {
  const p = spd.speedProfile('747-8i');
  assert.deepEqual(spd.speedTarget(p, 'CLIMB', 4000), { mode: 'KIAS', kt: 250 });
  assert.deepEqual(spd.speedTarget(p, 'TAKEOFF', 1200), { mode: 'KIAS', kt: 250 });
  assert.deepEqual(spd.speedTarget(p, 'CLIMB', 15000), { mode: 'KIAS', kt: 290 });
  assert.deepEqual(spd.speedTarget(p, 'CLIMB', 31000), { mode: 'MACH', mach: 0.85 });
  assert.deepEqual(spd.speedTarget(p, 'CRUISE', 35000), { mode: 'MACH', mach: 0.85 });
});

test('the descent schedule mirrors: Mach, then 280, then 250', () => {
  const p = spd.speedProfile('747-8i');
  assert.deepEqual(spd.speedTarget(p, 'DESCENT', 35000), { mode: 'MACH', mach: 0.85 });
  assert.deepEqual(spd.speedTarget(p, 'DESCENT', 20000), { mode: 'KIAS', kt: 280 });
  assert.deepEqual(spd.speedTarget(p, 'DESCENT', 8000), { mode: 'KIAS', kt: 250 });
  assert.deepEqual(spd.speedTarget(p, 'APPROACH', 3000), { mode: 'KIAS', kt: 250 });
});

test('the schedule is silent on the ground and without an altitude', () => {
  const p = spd.speedProfile('747-8i');
  assert.equal(spd.speedTarget(p, 'TAXI', 600), null);
  assert.equal(spd.speedTarget(p, 'RAMP', 600), null);
  assert.equal(spd.speedTarget(p, null, 600), null);
  assert.equal(spd.speedTarget(p, 'CLIMB', undefined), null);
  assert.equal(spd.speedTarget(null, 'CLIMB', 5000), null);
});

test('deviation is signed, and never invented from a reading the mode lacks', () => {
  const kias = { mode: 'KIAS', kt: 290 };
  assert.deepEqual(spd.speedDeviation(kias, 171, undefined), { off: -119, unit: 'KT' });
  assert.deepEqual(spd.speedDeviation(kias, 305, undefined), { off: 15, unit: 'KT' });
  const mach = { mode: 'MACH', mach: 0.85 };
  assert.deepEqual(spd.speedDeviation(mach, 250, 0.81), { off: -0.04, unit: 'MACH' });
  assert.equal(spd.speedDeviation(mach, 250, undefined), null,
    'an old agent sends no mach — no deviation, not a lie from IAS');
});

/* ── what Douglas remembers ─────────────────────────────────────────────── */

test('a memory says where it came from, how old it is and how sure, in that order', () => {
  const day = 86400, now = 2000000000;
  assert.equal(mem.provenance({ source: 'said', via: 'phone', updated: now - 3 * day,
                                confidence: 0.8, uses: 4 }, now),
               'speaker unidentified · phone · 3 d ago · sure 80% · used 4×');
  assert.match(mem.provenance({ source: 'said', source_entity: 'casey', updated: now }, now), /^reported by casey/);
  assert.match(mem.provenance({ source: 'inferred', via: 'import', updated: now }, now), /^reviewed document/);
  assert.equal(mem.provenance({ source: 'owner', via: 'deck', updated: now - 30, confidence: 1 }, now),
               'you set this · deck · 30 s ago · sure 100%');
  assert.equal(mem.provenance({ source: 'inferred', updated: now - 7200, confidence: 0.55 }, now),
               'he worked it out · 2 h 0 m ago · sure 55%',
               'a guess of his is called one, and never rounded up to certain');
  assert.equal(mem.provenance({ source: 'observed', updated: now - 60, confidence: 0.9,
                                done: now - 60 }, now),
               'he saw it happen · 60 s ago · sure 90% · done 60 s ago');
  assert.equal(mem.provenance({ source: 'elsewhere', updated: now, confidence: null }, now),
               'elsewhere · 0 s ago · sure 0%',
               'a source this page does not know is shown as it came, not dressed up');
});

test('what happened to a memory earlier keeps the words it had then', () => {
  const now = 2000000000, m = { text: 'Sam takes his coffee with milk.' };
  assert.equal(mem.pastLine({ action: 'corrected', who: 'owner', at: now - 120,
                              before: 'Sam takes his coffee black.' }, m, now),
               'corrected by you · 2 m ago · was: Sam takes his coffee black.');
  assert.equal(mem.pastLine({ action: 'restored', who: 'owner', at: now - 60, before: m.text }, m, now),
               'brought back by you · 60 s ago', 'the same words are not repeated as what it was');
  assert.equal(mem.pastLine({ action: 'kept over a weaker note', who: 'douglas', at: now - 60,
                              after: 'Sam takes tea.' }, m, now),
               'kept over a weaker note by him · 60 s ago · the note: Sam takes tea.');
  assert.equal(mem.pastLine({ action: 'let go for room', who: 'memory', at: now - 60 }, m, now),
               'let go for room by the memory itself · 60 s ago');
});

/* ── what the machines report ───────────────────────────────────────────── */

test('services: how many should be up and are, what is down, and never a fault made of one switched off', () => {
  const u = (unit, state, more) => Object.assign({ unit, state, restarts: 0 }, more);
  assert.deepEqual(fleet.servicesLine([u('a', 'active'), u('b', 'active')]),
                   { text: '2 of 2 services up', bad: false, known: true });
  assert.deepEqual(fleet.servicesLine([u('a', 'active'), u('eyes', 'inactive', { enabled: 'disabled' })]),
                   { text: '1 of 1 services up · off: eyes', bad: false, known: true },
                   'switched off on purpose is not down');
  assert.deepEqual(fleet.servicesLine([u('a', 'active', { restarts: 14 }), u('b', 'failed'),
                                       u('c', 'inactive', { enabled: 'enabled' })]),
                   { text: '1 of 3 services up · DOWN: b, c · restarted: a 14×', bad: true, known: true },
                   'one that is set to run and is not running is down');
  assert.deepEqual(fleet.servicesLine(null), { text: 'services not readable', bad: false, known: false },
                   'not asked is not the same as none, and is not a fault either');
  assert.equal(fleet.servicesLine([]).text, '');
});

test('a machine line carries only what was read, and says when it is old', () => {
  const now = 2000000000;
  assert.deepEqual(fleet.machineLine({ id: 'node1', up: true, as_of: now, services: [
    { unit: 'k3s', state: 'active', restarts: 14 }],
    reports: { temp_c: 51.6, load: 0.41, disk: { total_bytes: 28e9, used_bytes: 21e9 } } }, now),
    { text: '52 °C · load 0.41 · disk 75 % · 1 of 1 services up · restarted: k3s 14×', bad: false });
  assert.deepEqual(fleet.machineLine({ id: 'douglas', up: true, as_of: now - 400, services: [
    { unit: 'voice', state: 'failed', restarts: 0 }],
    reports: { host: { temp_c: 40.2, power_w: 48.3 }, disks: [{ total_bytes: 2e12, used_bytes: 3e11 }] } }, now),
    { text: '40 °C · 48 W · disk 15 % · 0 of 1 services up · DOWN: voice · 6 m old', bad: true });
  assert.deepEqual(fleet.machineLine({ id: 'workstation', up: true, as_of: now,
    reports: { gpu_temp_c: 47, gpu_util_pct: 0 } }, now), { text: 'GPU 47 °C · GPU 0 %', bad: false },
    'a reading of zero is a reading');
  assert.deepEqual(fleet.machineLine({ id: 'dougvoice', up: true, doors: {} }, now), { text: '', bad: false },
    'a machine that reports nothing gets no line, not a row of dashes or zeros');
  assert.deepEqual(fleet.machineLine({ id: 'workstation', up: false, reports: { gpu_temp_c: 47 } }, now),
    { text: '', bad: false }, 'a machine that is off is not shown its last numbers');
  assert.equal(fleet.machineLine({ up: true, reports: { temp_c: null, load: undefined } }, now).text, '');
  assert.equal(fleet.diskPct({ total_bytes: 0, used_bytes: 5 }), null);
  assert.equal(fleet.diskPct(null), null);
});

/* ── the workstation's card ─────────────────────────────────────────────── */

// douglas-compute's own account in short, as /api/douglas carries it: the
// workstation in Windows, its card free, nothing to do.
const CARD = () => ({
  ok: true, card_on: true, measured: true,
  worker: { known: true, present: true, os: 'windows', away_s: 0, systems: ['linux', 'windows'] },
  card: { present: true, name: 'NVIDIA GeForce RTX 5060 Ti', util_pct: 3, mem_used_mib: 1400, mem_total_mib: 16311, temp_c: 41 },
  lane: { open: true, why: '', switch: 'open', yielding_to: [], foreign: false },
  face: { present: false, busy: false, watched: true },
  engines: { transcribe: { state: 'ready', loaded: true, off: false } },
  worker_job: null, here: { engine: { state: 'stopped', loaded: false, off: false }, talking: false },
  queue: { queued: 0, running: 0, audio_s: 0, waiting: [] }, active: [],
  fallback: { now: false, why: '', jobs_24h: 0, last: null }, day: {}, speed: { card: null, here: null },
  failed: 0, unproven: 0, events: [], text: '',
});
const row = (v, k) => (v.rows.find(r => r.k === k) || {}).v;

test('the card: nothing at all where douglas-compute is not installed, and said so where it does not answer', () => {
  assert.equal(fleet.cardView(null), null);
  assert.equal(fleet.cardView(undefined), null, 'an agent from before there was one has no such part');
  const v = fleet.cardView({ ok: false, text: 'douglas-compute on Douglas did not answer.' });
  assert.deepEqual([v.title, v.pill.text, v.bad, v.rows, v.switches],
    ['THE CARD', '—', true, [{ k: 'card', v: 'douglas-compute on Douglas did not answer.', bad: true }], []]);
});

test('the card free: which system, its load as read, its engines, and nothing waiting', () => {
  const v = fleet.cardView(CARD());
  assert.deepEqual([v.title, v.pill, v.bad], ['THE CARD · WINDOWS', { text: 'FREE', cls: 'ok' }, false]);
  assert.deepEqual(v.rows.map(r => [r.k, r.v]), [
    ['workstation', 'in Windows'], ['card', 'free for work'], ['load', '3 % · 1.4 of 16 GB · 41 °C'],
    ['engines', 'card: transcribe ready · Douglas: not started'], ['work', 'nothing waiting']]);
  const c = CARD();
  c.card = { present: true, util_pct: 0, mem_used_mib: null, mem_total_mib: 16311, temp_c: null };
  assert.equal(row(fleet.cardView(c), 'load'), '0 %', 'a reading of zero is a reading, and one that is not there is left out');
  c.card = { present: false, why: 'nvidia-smi is not installed' };
  assert.deepEqual(fleet.cardView(c).rows.find(r => r.k === 'load'),
    { k: 'load', v: 'no reading: nvidia-smi is not installed', bad: true });
  c.measured = false;
  assert.equal(row(fleet.cardView(c), 'limits'), 'not measured on this card yet');
});

test('the card in use by something else: why, in words, and the work done on Douglas instead', () => {
  const c = CARD();
  c.worker.os = 'windows';
  c.lane = { open: false, why: 'yield', switch: 'open', yielding_to: ['FlightSimulator2024.exe'] };
  c.card.util_pct = 97;
  c.here.engine = { state: 'busy', loaded: true };
  c.queue = { queued: 3, running: 1, audio_s: 900, waiting: ['the engine here is busy'] };
  c.active = [{ id: 'rec-1-004', kind: 'transcribe', lane: 'cpu', progress: 0.4, fallback: 'yield', held: '' }];
  c.fallback = { now: true, why: 'yield', jobs_24h: 2, last: { at: 1, why: 'yield' } };
  c.speed = { card: 41.5, here: 2.3 };
  const v = fleet.cardView(c);
  assert.deepEqual([v.pill, v.bad], [{ text: 'IN USE', cls: 'busy' }, false], 'a game on the workstation is not a fault');
  assert.deepEqual(v.rows.map(r => [r.k, r.v]), [
    ['workstation', 'in Windows'],
    ['card', 'not to be had: a game or the simulator is running (FlightSimulator2024.exe)'],
    ['load', '97 % · 1.4 of 16 GB · 41 °C'],
    ['engines', 'card: transcribe ready · Douglas: working'],
    ['work', '1 under way · 3 waiting (the engine here is busy) · 15 min of sound to go'],
    ['doing', 'transcribe 40 % on Douglas instead: a game or the simulator is running'],
    ['instead', 'now: a game or the simulator is running · 2 jobs done on Douglas instead in the last day'],
    ['speed', 'card 42× · Douglas 2.3× as fast as it was said']]);
  for (const [why, said] of [['foreign', 'something else is using it'], ['face', 'his face is being drawn'],
                             ['hold', 'someone is talking to him'], ['shut', 'switched off on the workstation, for the system it is in'],
                             ['a word nobody taught this', 'a word nobody taught this']]) {
    c.lane = { open: false, why, switch: why === 'shut' ? 'shut' : 'open' };
    assert.equal(row(fleet.cardView(c), 'card'), 'not to be had: ' + said);
  }
});

test('the card at work: what is under way, how far, on which, and what is held', () => {
  const c = CARD();
  c.worker.os = 'linux';
  c.worker_job = { id: 'rec-2-001', kind: 'transcribe', priority: 'background' };
  c.engines.transcribe.state = 'busy';
  c.queue = { queued: 0, running: 3, audio_s: 61, waiting: [] };
  c.active = [{ kind: 'transcribe', lane: 'gpu', progress: 0.25, held: 'face' },
              { kind: 'transcribe', lane: 'cpu', progress: null, fallback: 'private' },
              { kind: 'transcribe', lane: 'cpu', progress: 0, fallback: 'busy' }];
  const v = fleet.cardView(c);
  assert.deepEqual([v.title, v.pill], ['THE CARD · LINUX', { text: 'WORKING', cls: 'ok' }]);
  assert.deepEqual(v.rows.filter(r => ['card', 'work', 'doing', ''].includes(r.k)).map(r => r.v), [
    'working', '3 under way · 61 s of sound to go',
    'transcribe 25 % on the card · held: his face is being drawn',
    'transcribe on Douglas, private', 'and 1 more'],
    'how far is left out where it is not known, and a job kept on Douglas because it is private is not called instead');
});

test('the workstation changing systems is not a fault; ten minutes of silence is', () => {
  const c = CARD();
  c.worker = { known: true, present: false, os: 'linux', away_s: 95 };
  c.card = c.lane = c.engines = null;
  let v = fleet.cardView(c);
  assert.deepEqual([v.title, v.pill, v.bad], ['THE CARD', { text: 'AWAY', cls: 'busy' }, false]);
  assert.deepEqual(v.rows.slice(0, 2), [
    { k: 'workstation', v: 'not answering for 2 min · last in Linux', bad: false },
    { k: 'card', v: 'not to be had: the workstation is not answering', bad: false }]);
  assert.equal(v.rows.some(r => r.k === 'load' || r.v.includes('card: ')), false, 'nothing is shown of a card that was not read');
  c.worker.away_s = 5400;
  v = fleet.cardView(c);
  assert.deepEqual([v.pill, v.bad, v.rows[0].v], [{ text: 'AWAY', cls: 'bad' }, true, 'not answering for 1 h 30 min · last in Linux']);
  c.card_on = false;
  v = fleet.cardView(c);
  assert.deepEqual([v.pill, v.bad, row(v, 'card')], [{ text: 'OFF', cls: 'busy' }, false,
    'switched off: everything is done on Douglas'], 'switched off by the owner, its not answering is nothing to say');
  const n = CARD();
  n.worker = { known: false, present: false, why: 'no token is set here' };
  n.card = n.lane = n.engines = null;
  assert.deepEqual([fleet.cardView(n).pill.text, fleet.cardView(n).rows[0].v], ['NOT FOUND', 'not found: no token is set here']);
  n.worker.why = 'not found yet';
  assert.equal(fleet.cardView(n).rows[0].v, 'not found yet');
});

test('what is not meant to happen is red: an engine that does not start, a job given up on, a worker not believed', () => {
  const c = CARD();
  c.engines.transcribe = { state: 'failed', off: false, why: 'cublas64_12.dll could not be loaded' };
  let v = fleet.cardView(c);
  assert.deepEqual([v.bad, v.pill.cls, v.rows.find(r => r.k === 'engines')], [true, 'bad',
    { k: 'engines', v: 'card: transcribe FAILED (cublas64_12.dll could not be loaded) · Douglas: not started', bad: true }]);
  c.engines.transcribe = { state: 'failed', off: true };
  assert.equal(fleet.cardView(c).bad, false, 'one switched off on purpose is off, not failed');
  assert.equal(row(fleet.cardView(c), 'engines'), 'card: transcribe off · Douglas: not started');
  c.here = { engine: null };
  assert.equal(row(fleet.cardView(c), 'engines'), 'card: transcribe off · Douglas: none');
  c.failed = 1; c.unproven = 2;
  v = fleet.cardView(c);
  assert.deepEqual(v.rows.slice(-2), [{ k: 'failed', v: '1 job given up on', bad: true },
    { k: 'not believed', v: '2 machines answering as the worker without its token', bad: true }]);
});

test('in a row or two, for a screen with no room for more: which system and whether it is to be had, what is wrong by name', () => {
  const c = CARD();
  assert.deepEqual(fleet.cardView(c).short, [{ k: 'card', v: 'Windows · free for work', bad: false }],
    'nothing to do is not a row');
  c.lane = { open: false, why: 'yield', switch: 'open', yielding_to: ['FlightSimulator2024.exe'] };
  c.queue = { queued: 6, running: 1, audio_s: 780, waiting: ['behind another job'] };
  c.fallback = { now: true, why: 'yield', jobs_24h: 0, last: null };
  assert.deepEqual(fleet.cardView(c).short, [
    { k: 'card', v: 'Windows · not to be had: a game or the simulator is running', bad: false },
    { k: 'its work', v: '1 under way · 6 waiting (behind another job) · on Douglas instead' }],
    'which program it is, is left to the whole of it');
  c.engines.transcribe = { state: 'failed', off: false, why: 'x' };
  c.failed = 2;
  assert.deepEqual(fleet.cardView(c).short[0],
    { k: 'card', v: 'Windows · not to be had: a game or the simulator is running · wrong: engines, failed', bad: true });
  const a = CARD();
  a.worker = { known: true, present: false, os: 'linux', away_s: 5400 };
  a.card = a.lane = a.engines = null;
  assert.deepEqual(fleet.cardView(a).short, [{ k: 'card', v: 'not answering for 1 h 30 min · last in Linux', bad: true }]);
  a.card_on = false;
  assert.deepEqual(fleet.cardView(a).short, [{ k: 'card', v: 'switched off: everything is done on Douglas', bad: false }]);
});

test('the two switches: the one kept on Douglas, and the worker\'s own for the system it is in', () => {
  const c = CARD();
  let s = fleet.cardView(c).switches;
  assert.deepEqual(s.map(x => [x.name, x.label, x.state, x.on, x.off]), [
    ['card', 'USE THE CARD', 'on', { op: 'card', on: true }, { op: 'card', on: false }],
    ['lane', 'TAKE WORK UNDER WINDOWS', 'on', { op: 'lane', batch: 'open' }, { op: 'lane', batch: 'shut' }]]);
  c.card_on = false;
  c.lane.switch = 'shut';
  s = fleet.cardView(c).switches;
  assert.deepEqual(s.map(x => x.state), ['off', 'off']);
  c.worker.present = false;
  s = fleet.cardView(c).switches;
  assert.deepEqual([s[1].label, s[1].state, s[1].does], ['TAKE WORK THERE', 'absent', 'the workstation is not answering'],
    'the worker\'s switch cannot be thrown while the workstation is away; the one on Douglas can');
  assert.equal(s[0].state, 'off');
});

/* ── an answer, and the switches ─────────────────────────────────────────── */

test('how long a change still waits, and that one whose time is up is not said to wait', () => {
  assert.equal(own.left(1000 + 130, 1000), '2 m 10 s left');
  assert.equal(own.left(1000 + 59.9, 1000), '59 s left');
  assert.equal(own.left(1000, 1000), 'no longer waiting');
  assert.equal(own.left(900, 1000), 'no longer waiting');
  assert.equal(own.left(undefined, 1000), 'no longer waiting', 'no time known is not time left');
});

test('what is waiting says what it is and where it was asked for', () => {
  assert.equal(own.waitingHead({ kind: 'push', via: 'webui' }), 'A PUSH · asked on the chat page');
  assert.equal(own.waitingHead({ kind: 'forget', via: 'phone' }), 'FORGETTING · asked on the phone');
  assert.equal(own.waitingHead({ kind: 'something new', via: 'elsewhere' }), 'A CHANGE · asked on another line');
  assert.equal(own.waitingHead(null), 'A CHANGE · asked on another line');
});

/* ── a page about what is waiting: a doorbell, shown, and never an answer ── */

const WAITS = { id: 'a1b2c3d4', kind: 'forget', via: 'webui', text: 'This would forget 2 things.',
                asked: 1000, until: 1180, page: null };
const paged = (over) => ({ ...WAITS, page: { at: 1010, why: 'They are out.', sent: null, acked: null, acked_via: '', ...over } });

test('for how long a change has waited, as a count that can tick', () => {
  assert.equal(own.waited(1000, 1000), '0:00');
  assert.equal(own.waited(1000, 1007.9), '0:07');
  assert.equal(own.waited(1000, 1161), '2:41');
  assert.equal(own.waited(1000, 1000 + 3723), '1:02:03');
  assert.equal(own.waited(1000, 990), '0:00', 'a clock a little behind is not a wait of less than nothing');
  assert.equal(own.waited(null, 1000), '', 'not known since when is not no time at all');
});

test('how a change stands with the owner: waiting, paged, seen, and none of them when nothing waits', () => {
  assert.equal(own.pageState(null), 'none');
  assert.equal(own.pageState({}), 'none', 'a change with no number is not one');
  assert.equal(own.pageState(WAITS), 'waiting');
  assert.equal(own.pageState({ ...WAITS, page: {} }), 'waiting', 'a page with no time on it is not a page');
  assert.equal(own.pageState(paged()), 'paged');
  assert.equal(own.pageState(paged({ sent: { to: 1, of: 1 } })), 'paged', 'reaching a phone is not being seen');
  assert.equal(own.pageState(paged({ sent: { to: 1, of: 1 }, acked: 1030, acked_via: 'phone' })), 'seen');
  // The short of it that every frame carries (no words at all) reads the same.
  assert.equal(own.pageState({ id: 'a1b2c3d4', asked: 1000, until: 1180, page: { at: 1010, sent: null, acked: null } }), 'paged');
});

test('the page in a line: when he rang, whether it reached a phone, whether it was seen', () => {
  assert.equal(own.pageLine(WAITS, 1020), '', 'no page, no line');
  assert.equal(own.pageLine(null, 1020), '');
  assert.equal(own.pageLine(paged(), 1022), 'HE PAGED YOU 0:12 AGO · ON ITS WAY TO YOUR PHONE');
  assert.equal(own.pageLine(paged(), 1050), 'HE PAGED YOU 0:40 AGO · NOT DELIVERED TO A PHONE YET',
    'one that has gone nowhere for a while is not said to be on its way');
  assert.equal(own.pageLine(paged({ sent: { to: 1, of: 1 } }), 1022), 'HE PAGED YOU 0:12 AGO · IT REACHED YOUR PHONE');
  assert.equal(own.pageLine(paged({ sent: { to: 1, of: 2 } }), 1022), 'HE PAGED YOU 0:12 AGO · IT REACHED 1 OF 2 PHONES');
  assert.equal(own.pageLine(paged({ sent: { to: 0, of: 2 } }), 1022), 'HE PAGED YOU 0:12 AGO · IT REACHED NO PHONE');
  assert.equal(own.pageLine(paged({ sent: { to: 0, of: 0 } }), 1022),
    'HE PAGED YOU 0:12 AGO · IT REACHED NO PHONE: NONE IS REGISTERED');
  assert.equal(own.pageLine(paged({ sent: { to: 1, of: 1 }, acked: 1040, acked_via: 'phone' }), 1045),
    'HE PAGED YOU 0:35 AGO · SEEN ON THE PHONE 0:05 AGO');
  assert.equal(own.pageLine(paged({ acked: 1040, acked_via: 'deck' }), 1045), 'HE PAGED YOU 0:35 AGO · SEEN ON THE PANEL 0:05 AGO');
  assert.equal(own.pageLine(paged({ acked: 1040, acked_via: '' }), 1045), 'HE PAGED YOU 0:35 AGO · SEEN 0:05 AGO');
});

test('the mark in the top bar: waiting, paging, seen, with how long the change has waited', () => {
  assert.equal(own.cueText(null, 1042), '', 'nothing waiting, no mark');
  assert.equal(own.cueText(WAITS, 1042), 'DOUGLAS WAITING · 0:42');
  assert.equal(own.cueText(paged(), 1042), 'DOUGLAS PAGING · 0:42');
  assert.equal(own.cueText(paged({ acked: 1040, acked_via: 'phone' }), 1042), 'DOUGLAS WAITING · SEEN · 0:42');
  assert.equal(own.cueText({ ...WAITS, asked: null }, 1042), 'DOUGLAS WAITING', 'not known since when: no count, still a mark');
  assert.deepEqual([null, WAITS, paged(), paged({ acked: 1040 })].map(own.cueShort),
    ['', 'waiting for a yes', 'paging you', 'waiting · seen']);
  // It has the times and the state, and none of the words of the change or of his reason.
  assert.ok(!/forget|out/i.test(own.cueText(paged(), 1042) + own.cueShort(paged())));
});

test('what became of a change: approved or refused and where, not answered in time, or set aside', () => {
  const rows = [{ id: 'a1b2c3d4', how: 'refused', via: 'voice', at: 10 }, { id: 'ffff0000', how: 'expired', via: '', at: 20 },
                { id: 'a1b2c3d4', how: 'approved', via: 'phone', at: 30 }];
  assert.equal(own.settledFor(rows, 'a1b2c3d4').at, 30, 'the last word on it');
  assert.equal(own.settledFor(rows, 'deadbeef'), null);
  assert.equal(own.settledFor(null, 'a1b2c3d4'), null);
  assert.equal(own.settledFor(rows, ''), null);
  assert.equal(own.settledLine(rows[2]), 'APPROVED ON THE PHONE');
  assert.equal(own.settledLine(rows[0]), 'REFUSED BY VOICE');
  assert.equal(own.settledLine({ how: 'approved', via: 'deck' }), 'APPROVED ON THE PANEL');
  assert.equal(own.settledLine({ how: 'refused', via: 'somewhere new' }), 'REFUSED');
  assert.equal(own.settledLine(rows[1]), 'NOT ANSWERED IN TIME · NOTHING WAS CHANGED');
  assert.equal(own.settledLine({ how: 'dropped', via: 'webui' }), 'SET ASIDE · NOTHING WAS CHANGED');
  assert.equal(own.settledLine({ how: 'paged' }), '', 'a page is not something that becomes of a change');
  assert.equal(own.settledLine(null), '');
});

test('paging has a switch of its own, shown only where he is set up to page', () => {
  assert.deepEqual(own.switchRows({ page_frank: 'on' }),
    [{ name: 'page_frank', label: 'paging you', does: 'rings your phone about a change that is waiting; cannot answer it', state: 'on' }]);
  assert.ok(!own.switchRows({ memory: 'on' }).some(r => r.name === 'page_frank'));
});

/* The two views, on a stand-in for the few things of a page they touch. */
function standIn() {
  class El {
    constructor(tag) {
      this.tag = tag; this.children = []; this.hidden = false; this.dataset = {}; this.textContent = '';
      this.attrs = {}; this.on = {}; this.cls = new Set();
      const own = this;
      this.classList = {
        add: c => own.cls.add(c), remove: c => own.cls.delete(c), contains: c => own.cls.has(c),
        toggle: (c, want) => { (want ? own.cls.add(c) : own.cls.delete(c)); return !!want; },
      };
    }
    get className() { return [...this.cls].join(' '); }
    set className(v) { this.cls = new Set(String(v).split(/\s+/).filter(Boolean)); }
    set innerHTML(v) { this.children = []; }
    appendChild(e) { this.children.push(e); return e; }
    insertBefore(e) { this.children.unshift(e); e.parentNode = this; return e; }
    get firstChild() { return this.children[0] || null; }
    addEventListener(t, f) { (this.on[t] = this.on[t] || []).push(f); }
    setAttribute(k, v) { this.attrs[k] = v; }
    click() { (this.on.click || []).forEach(f => f({})); }
  }
  return { createElement: t => new El(t) };
}

test('the card: amber while it waits, marked while his page is unseen, and SEEN is never an answer', () => {
  const doc = globalThis.document = standIn();
  try {
    const host = doc.createElement('div'), posts = [];
    let reply = { ok: true }, read = 0;
    const view = own.approvalView(host, {
      via: 'deck', changed: () => { read++; },
      post: (path, body) => { posts.push([path, body]); return { then: f => f(reply) }; },
    });
    const part = c => host.children.find(e => e.cls.has(c));
    const [yes, no, seen] = part('mem-acts').children;
    assert.equal(host.hidden, true, 'nothing waiting, nothing shown');

    view.paint(WAITS, []);
    assert.deepEqual([host.hidden, host.cls.has('paged'), host.cls.has('seen'), seen.hidden, part('apv-p').hidden, part('apv-w').hidden],
      [false, false, false, true, true, true], 'waiting and not paged: the change, its two buttons, and no SEEN');
    assert.match(part('apv-u').textContent, /^asked \d+:\d\d:\d\d ago · /, 'how long ago it was asked is on the card');

    view.paint(paged(), []);
    assert.deepEqual([host.cls.has('paged'), seen.hidden, part('apv-p').hidden, part('apv-w').textContent],
      [true, false, false, 'HIS REASON FOR PAGING · They are out.']);
    assert.match(part('apv-p').textContent, /^HE PAGED YOU .* AGO · /);
    assert.equal(part('apv-t').textContent, 'This would forget 2 things.', 'a page changes no word of what was read back');

    seen.click();
    assert.deepEqual(posts, [['/api/douglas/approval', { id: 'a1b2c3d4', ack: true, via: 'deck' }]],
      'SEEN says which change and that it was seen');
    assert.ok(!('yes' in posts[0][1]), 'and carries no answer at all');
    assert.equal(read, 1, 'his state is read again at once');
    assert.equal(part('mem-note').textContent, 'He knows you have seen it. It still waits for your answer.');
    assert.equal(host.hidden, false, 'the change is still on the screen, waiting');

    view.paint(paged({ sent: { to: 1, of: 1 }, acked: 1040, acked_via: 'deck' }), []);
    assert.deepEqual([host.cls.has('paged'), host.cls.has('seen'), seen.hidden, yes.hidden, no.hidden],
      [false, true, true, false, false], 'seen: steady again, SEEN put away, and both answers still there to give');

    reply = { ok: false, message: 'That is no longer waiting.' };
    no.click();
    assert.deepEqual(posts[1], ['/api/douglas/approval', { id: 'a1b2c3d4', yes: false, via: 'deck' }]);
    assert.deepEqual([part('mem-note').textContent, part('mem-note').cls.has('bad')], ['That is no longer waiting.', true],
      'an answer that came too late is told so, in the words node1 gave');

    // Answered on another screen: this one says what became of it, briefly.
    const now = Date.now() / 1000;
    view.paint(null, []);
    assert.equal(host.hidden, true, 'gone, and what became of it not yet heard: nothing is said');
    view.paint(null, [{ id: 'a1b2c3d4', how: 'approved', via: 'phone', at: now - 2 }]);
    assert.deepEqual([host.hidden, host.cls.has('done'), host.cls.has('paged'), part('apv-o').textContent, part('apv-o').hidden,
                      part('apv-t').hidden, part('mem-acts').hidden],
      [false, true, false, 'APPROVED ON THE PHONE', false, true, true]);
    view.paint(null, [{ id: 'a1b2c3d4', how: 'approved', via: 'phone', at: now - 300 }]);
    assert.equal(host.hidden, true, 'and not for long');

    const other = doc.createElement('div'), fresh = own.approvalView(other, { via: 'phone', post: () => ({ then: () => {} }) });
    fresh.paint(null, [{ id: 'a1b2c3d4', how: 'approved', via: 'phone', at: now - 2 }]);
    assert.equal(other.hidden, true, 'a screen that never showed the change has nothing to say of it');
  } finally { delete globalThis.document; }
});

test('the mark: steady, pulsing while a page is unseen, steady with "seen", and down when the time is up', () => {
  const doc = standIn(), cue = doc.createElement('button'), view = own.cueView(cue), now = Date.now() / 1000;
  const w = { id: 'a1b2c3d4', asked: now - 42, until: now + 138, page: null };
  try {
    assert.deepEqual([view.paint(null), cue.hidden, cue.dataset.state], [null, true, 'none']);
    assert.equal(view.paint(w), w);
    assert.deepEqual([cue.hidden, cue.dataset.state], [false, 'waiting']);
    assert.match(cue.textContent, /^DOUGLAS WAITING · 0:4[23]$/);
    view.paint({ ...w, page: { at: now - 30, sent: null, acked: null, acked_via: '' } });
    assert.equal(cue.dataset.state, 'paged');
    assert.match(cue.textContent, /^DOUGLAS PAGING · 0:4[23]$/);
    view.paint({ ...w, page: { at: now - 30, sent: { to: 1, of: 1 }, acked: now - 5, acked_via: 'phone' } });
    assert.equal(cue.dataset.state, 'seen');
    assert.match(cue.textContent, /^DOUGLAS WAITING · SEEN · 0:4[23]$/);
    assert.deepEqual([view.paint({ ...w, until: now - 1 }), cue.hidden, cue.dataset.state, cue.textContent], [null, true, 'none', ''],
      'what can no longer be answered is not said to be waiting');
    view.paint(w);
    assert.deepEqual([view.paint(null), cue.hidden], [null, true], 'answered or gone: the bar is as it was');
  } finally { view.paint(null); }
});

test('what his code editor has: said on the card and the mark, seen, and never answered here', () => {
  const doc = globalThis.document = standIn();
  try {
    const host = doc.createElement('div'), posts = [];
    const view = own.approvalView(host, {
      via: 'deck', changed: () => {},
      post: (path, body) => { posts.push([path, body]); return { then: f => f({ ok: true }) }; },
    });
    const part = c => host.children.find(e => e.cls.has(c));
    const [yes, no, seen] = part('mem-acts').children;
    const now = Date.now() / 1000;
    const has = { id: 'e0e0e0e0', asked: now - 40, until: now + 560, calls: 2, page: null };

    view.paint(null, [], has);
    assert.deepEqual([host.hidden, host.cls.has('editor'), part('apv-h').textContent, yes.hidden, no.hidden, seen.hidden,
                      part('mem-acts').hidden],
      [false, true, 'YOUR CODE EDITOR HAS 2 CALLS OF HIS · IT HAS NOT COME BACK', true, true, true, true],
      'said as what it is, with nothing to press: the answer is the editor\'s to take');
    assert.match(part('apv-u').textContent, /^handed over 0:4[01] ago$/);
    assert.match(part('apv-t').textContent, /the answer is given there/);
    no.click();
    assert.deepEqual(posts, [], 'and a button that answers, pressed all the same, sends nothing');

    view.paint(null, [], { ...has, page: { at: now - 5, why: '', sent: { to: 1, of: 1 }, acked: null, acked_via: '' } });
    assert.deepEqual([host.cls.has('paged'), seen.hidden, part('mem-acts').hidden, yes.hidden, no.hidden, part('apv-w').hidden],
      [true, false, false, true, true, true], 'paged about it: SEEN, and nothing else');
    seen.click();
    assert.deepEqual(posts, [['/api/douglas/approval', { id: 'e0e0e0e0', ack: true, via: 'deck' }]]);
    assert.equal(part('mem-note').textContent, 'He knows you have seen it. The answer is still the editor\'s to take.');

    view.paint(WAITS, [], has);
    assert.deepEqual([host.cls.has('editor'), yes.hidden, no.hidden, part('apv-t').textContent],
      [false, false, false, 'This would forget 2 things.'], 'a change that can be answered here comes first');

    view.paint(null, [], has);
    view.paint(null, [{ id: 'e0e0e0e0', kind: 'editor', how: 'returned', via: 'editor', at: now - 1 }], null);
    assert.deepEqual([host.hidden, part('apv-o').textContent, part('mem-acts').hidden], [false, 'THE EDITOR CAME BACK', true],
      'and when the editor is back, the screen that showed it says so for a moment');
  } finally { delete globalThis.document; }

  assert.equal(own.handedHead({ calls: 1 }), 'YOUR CODE EDITOR HAS 1 CALL OF HIS · IT HAS NOT COME BACK');
  assert.equal(own.handedHead({}), 'YOUR CODE EDITOR HAS CALLS OF HIS · IT HAS NOT COME BACK');
  const w = { id: 'e0e0e0e0', asked: 1000, until: 1600, what: 'editor', page: null };
  assert.equal(own.cueText(w, 1042), 'DOUGLAS WAITING · EDITOR · 0:42');
  assert.equal(own.cueText({ ...w, page: { at: 1030 } }, 1042), 'DOUGLAS PAGING · EDITOR · 0:42');
  assert.equal(own.cueText({ ...w, page: { at: 1030, acked: 1040 } }, 1042), 'DOUGLAS WAITING · EDITOR · SEEN · 0:42');
  assert.deepEqual([w, { ...w, page: { at: 1030 } }, { ...w, page: { at: 1030, acked: 1040 } }].map(own.cueShort),
    ['waiting at the editor', 'paging you · the editor', 'at the editor · seen']);
  assert.equal(own.settledLine({ kind: 'editor', how: 'left' }), 'THE EDITOR WENT ON TO SOMETHING ELSE');
  assert.equal(own.settledLine({ kind: 'editor', how: 'expired' }), 'THE EDITOR DID NOT COME BACK · NO LONGER WAITED ON');
  assert.equal(own.settledLine({ kind: 'editor', how: 'approved' }), '', 'what the editor had is never said to be approved');
});

test('the job in his workshop is a line: under way and for how long, or ended and how long ago', () => {
  assert.equal(own.jobLine({ running: true, began: 1000 - 240 }, 1000), 'IN THE WORKSHOP · under way for 4 m');
  assert.equal(own.jobLine({ running: true }, 1000), 'IN THE WORKSHOP · under way');
  assert.equal(own.jobLine({ running: false, ended: 1000 - 720 }, 1000), 'IN THE WORKSHOP · ended 12 m ago');
  assert.equal(own.jobLine({ running: false }, 1000), 'IN THE WORKSHOP · ended a while ago');
  assert.equal(own.jobLine(null, 1000), '', 'no job is no line');
});

test('a job handed requirements says how many are done, and one that ended with some left is not shown as done', () => {
  const needs = [{ n: 1, text: 'Retry the fetch', accept: 'it retries twice', state: 'done', note: 'server.py' },
                 { n: 2, text: 'Add a test', accept: 'a test passes', state: 'outstanding', note: 'not written' },
                 { n: 3, text: 'Publish it', accept: '', state: 'blocked', note: 'no network' }];
  const job = { running: false, ended: 1000 - 720, report: { needs } };
  assert.equal(own.needsLine(job.report), '1 OF 3 DONE · 1 OUTSTANDING · 1 BLOCKED');
  assert.equal(own.jobLine(job, 1000), 'IN THE WORKSHOP · ended 12 m ago · 1 OF 3 DONE · 1 OUTSTANDING · 1 BLOCKED');
  assert.equal(own.jobShort(job), true);
  const all = { running: false, ended: 900, report: { needs: needs.map(n => ({ ...n, state: 'done' })) } };
  assert.equal(own.needsLine(all.report), '3 OF 3 DONE');
  assert.equal(own.jobShort(all), false);
  const going = { running: true, began: 760, report: { needs: needs.map(n => ({ ...n, state: 'pending' })) } };
  assert.equal(own.jobLine(going, 1000), 'IN THE WORKSHOP · under way for 4 m · 3 REQUIREMENTS');
  assert.equal(own.jobShort(going), false, 'a job under way has fallen short of nothing yet');
  assert.equal(own.needsLine({ needs: [] }), '');
  assert.equal(own.needsLine(null), '');
  assert.equal(own.jobShort({ running: false, report: null }), false, 'a job handed none is as it was');
});

test('what a job was handed and what became of it are rows: its words, its requirements, the files, what was run', () => {
  const rows = own.jobRows({
    asked: 'Then create a new branch off main and execute those improvements.', repo: 'acme/kettle',
    base_branch: 'main', base: 'f64e28a4de9d', branch: 'douglas/then-create-a-new-branch-875c0c', state: 'done',
    before: ['Look into it.'], context: [{ from: 'the report of job aa11bb22', text: 'Three things.' }],
    needs: [{ n: 1, text: 'Retry the fetch', accept: 'it retries twice', state: 'done', note: '' },
            { n: 2, text: 'Add a test', accept: '', state: 'outstanding', note: 'not written' }],
    stat: '1 file changed', files: ['server.py'], checks: [{ what: 'Python syntax', ok: false, said: 'line 3' }],
    ran: [{ cmd: 'pytest -q', code: 1 }, { cmd: 'sleep 999', code: null }], looked: 'found',
    summary: 'Made it retry.', error: '', pr: '' });
  assert.deepEqual(rows.filter(r => r[0] === 'k').map(r => r[1]), [
    'ASKED', 'WHERE', 'SAID JUST BEFORE', 'HANDED OVER WITH IT · the report of job aa11bb22',
    'REQUIREMENTS · 1 OF 2 DONE · 1 OUTSTANDING · his own word on each', 'CHANGED', 'CHECKS AND WHAT WAS RUN',
    'HIS OWN ACCOUNT · not checked']);
  assert.deepEqual(rows.filter(r => r[0] === 'n'), [
    ['n', '1. Retry the fetch\nDone when: it retries twice', 'done'],
    ['n', '2. Add a test\nnot written', 'outstanding']]);
  const text = rows.map(r => r[1]).join('\n');
  assert.ok(text.includes('acme/kettle · from main @ f64e28a4de9d · on douglas/then-create-a-new-branch-875c0c'));
  assert.ok(text.includes('FAILED · Python syntax (line 3)\nexit 1 · pytest -q\ndid not finish · sleep 999\n'
                          + 'a second look found things to put right, and he went back to them'));
  assert.deepEqual(own.jobRows({ state: 'done', kind: 'task' }),
                   [['k', 'CHECKS AND WHAT WAS RUN'], ['v', 'nothing was run on the result']]);
  assert.deepEqual(own.jobRows({ state: 'running' }), [], 'a job under way has no result to have run anything on');
  assert.deepEqual(own.jobRows(null), []);
});

test('his conversations are rows, the one in front of him marked, each with how much was said and when', () => {
  const chats = { id: 'bbbbbbbbbbbb', title: 'The boiler', kept: 2, list: [
    { id: 'aaaaaaaaaaaa', title: 'Goat names', updated: 1000 - 240, turns: 1, via: 'webui' },
    { id: 'bbbbbbbbbbbb', title: '', updated: 1000 - 7200, turns: 3, via: 'phone' }] };
  assert.deepEqual(own.chatRows(chats, 1000), [
    { id: 'aaaaaaaaaaaa', title: 'Goat names', here: false, sub: '1 exchange · 4 m ago · chat page' },
    { id: 'bbbbbbbbbbbb', title: '(no name yet)', here: true, sub: '3 exchanges · 2 h 0 m ago · phone' }]);
  assert.equal(own.chatsCount(chats), '2 KEPT');
  assert.equal(own.chatsCount(null), '', 'where none are kept there is no count');
  assert.deepEqual(own.chatRows(null, 1000), []);
  assert.deepEqual(own.chatRows({ id: 'x' }, 1000), [], 'a state with no list in it is no rows');
});

test('every tool he has is a row with its state, and one this page has no words for is not hidden', () => {
  const rows = own.switchRows({ search: 'off', memory: 'on', draw: 'absent', teleport: 'on' });
  assert.deepEqual(rows.map(r => [r.name, r.state]),
                   [['memory', 'on'], ['search', 'off'], ['draw', 'absent'], ['teleport', 'on']]);
  assert.equal(rows[3].label, 'teleport');
  assert.deepEqual(own.switchRows(null), [], 'not read is no rows, which the view says in words');
  assert.equal(new Set(own.TOOLS.map(t => t[0])).size, own.TOOLS.length, 'no tool is listed twice');
});

/* ── what the watch raised ──────────────────────────────────────────────── */

test('how many notices are open, and how bad the worst is; not read is not none', () => {
  assert.deepEqual(ntc.summary({ ok: true, open: [] }), { text: 'NONE', cls: 'ok' });
  assert.deepEqual(ntc.summary({ ok: true, open: [{ severity: 'warning' }, { severity: 'information' }] }),
                   { text: '2 OPEN', cls: 'busy' });
  assert.deepEqual(ntc.summary({ ok: true, open: [{ severity: 'warning', acked: 1 }, { severity: 'critical' }] }),
                   { text: '2 OPEN · 1 NEW', cls: 'bad' });
  assert.deepEqual(ntc.summary({ ok: true, open: [{ severity: 'information' }] }), { text: '1 OPEN', cls: '' });
  assert.deepEqual(ntc.summary({ ok: false, text: 'Douglas has no memory installed.' }), { text: '—', cls: '' });
  assert.deepEqual(ntc.summary(null), { text: '—', cls: '' }, 'no answer is a dash, never NONE');
});

test('the top bar says how many notices nobody has seen, and nothing when there is none or it is not known', () => {
  assert.deepEqual(ntc.navNotices({ open: 3, new: 2, worst: 'critical' }), { text: '2 notices', critical: true });
  assert.deepEqual(ntc.navNotices({ open: 1, new: 1, worst: 'warning' }), { text: '1 notice', critical: false });
  assert.equal(ntc.navNotices({ open: 2, new: 0, worst: null }), null, 'seen ones are not for the bar');
  assert.equal(ntc.navNotices(null), null, 'not read: the bar says what it always said');
  assert.equal(ntc.navNotices(undefined), null);
});

test('the quiet hours step an hour at a time, round midnight', () => {
  assert.equal(ntc.hourStep(22, 1), 23);
  assert.equal(ntc.hourStep(23, 1), 0);
  assert.equal(ntc.hourStep(0, -1), 23);
  assert.equal(ntc.hourStep(8, -1), 7);
  assert.equal(ntc.hourStep(undefined, 1), 1, 'an hour not known is taken as midnight, never NaN');
});

test('a notice says since when, and what has become of it', () => {
  const now = 2000000000, at = fmt.fmtClock(now - 600);
  assert.equal(ntc.meta({ raised: now - 600 }, now), 'since ' + at + ' · 10 m · not yet mentioned');
  assert.equal(ntc.meta({ raised: now - 600, told: now - 500, times: 2 }, now),
               'since ' + at + ' · 10 m · got worse · Douglas has mentioned it');
  assert.equal(ntc.meta({ raised: now - 600, acked: now - 100, spoken: now - 400 }, now),
               'since ' + at + ' · 10 m · seen · said aloud');
  assert.equal(ntc.meta({ raised: now - 600, cleared: now - 300, acked: now - 400 }, now),
               'over since ' + fmt.fmtClock(now - 300) + ' · lasted 5 m',
               'one that is over says how long it lasted, not how long ago it began');
});

/* ── the conversation log, scrolled back ─────────────────────────────────── */

test('earlier lines and the newest merge oldest first, each line once', () => {
  const a = { ts: 10, who: 'user', text: 'Is the kettle on?', via: 'phone' };
  const b = { ts: 11, who: 'douglas', text: 'It is.', via: 'phone' };
  const c = { ts: 12, who: 'user', text: 'Thank you.', via: 'voice' };
  const d = { ts: 13, who: 'douglas', text: 'You are welcome.', via: 'voice' };
  assert.deepEqual(convo.mergeTurns([a, b, c], [c, d]), [a, b, c, d], 'the overlap is kept once');
  assert.deepEqual(convo.mergeTurns([c, d], [a, b]), [a, b, c, d], 'whichever way round they come');
  assert.deepEqual(convo.mergeTurns([], [b, a]), [a, b]);
  assert.deepEqual(convo.mergeTurns(null, undefined), []);
  const same = { ts: 11, who: 'user', text: 'It is.', via: 'phone' };
  assert.deepEqual(convo.mergeTurns([b], [same]), [b, same], 'two speakers in the same second are two lines');
  const untimed = { who: 'douglas', text: 'no clock' };
  assert.deepEqual(convo.mergeTurns([untimed, a], []), [a, untimed], 'a line without a time goes last');
  assert.equal(convo.oldestTs([untimed, b, a]), 11);
  assert.equal(convo.oldestTs([]), null);
});

test('only a log already at its newest line follows a new one down', () => {
  assert.equal(convo.atBottom(600, 1000, 400), true);
  assert.equal(convo.atBottom(590, 1000, 400), true, 'a finger short of the end is still the end');
  assert.equal(convo.atBottom(300, 1000, 400), false, 'scrolled up to read stays where it is');
  assert.equal(convo.atBottom(0, 300, 400), true, 'a log shorter than its box is at its end');
});

test('the earlier lines are asked for by a number only', () => {
  assert.equal(convo.earlierPath(1795566756.75), '/api/douglas/transcript?before=1795566756.75&limit=30');
  assert.equal(convo.earlierPath(5, 10), '/api/douglas/transcript?before=5&limit=10');
  assert.equal(convo.earlierPath(5, 10, 'a1b2c3d4e5f6'), '/api/douglas/transcript?before=5&limit=10&chat=a1b2c3d4e5f6');
});

test('a line ChatGPT said is named CHATGPT, not YOU', () => {
  assert.equal(convo.whoLabel({ who: 'user', via: 'chatgpt' }), 'CHATGPT');
  assert.equal(convo.whoLabel({ who: 'user', via: 'phone' }), 'YOU');
  assert.equal(convo.whoLabel({ who: 'douglas', via: 'chatgpt' }), 'DOUGLAS', 'his reply to it is still his');
  assert.equal(convo.whoLabel(null), 'DOUGLAS');
});

/* ── retro ──────────────────────────────────────────────────────────────── */

test('bytes as a person says them, and a dash for a number that is not known', () => {
  assert.equal(rl.fmtBytes(0), '0 B');
  assert.equal(rl.fmtBytes(901120), '880 KB');
  assert.equal(rl.fmtBytes(4 * 1048576), '4.0 MB');
  assert.equal(rl.fmtBytes(1.5 * 1099511627776), '1.5 TB');
  assert.equal(rl.fmtBytes(null), '—');
  assert.equal(rl.fmtBytes(undefined), '—', 'not known is not nothing');
});

test('a job says how far it is, how fast, how long, and what could not be read', () => {
  const j = { state: 'running', progress: { phase: 'reading the drive', done: 1073741824, total: 4294967296,
                                            rate: 20971520, eta: 153, bad: 4096, areas: 2 } };
  assert.equal(rl.jobPct(j), 25);
  assert.equal(rl.jobLine(j, 0),
    'reading the drive · 1.0 GB of 4.0 GB · 20.0 MB/s · 3 min to go · 4.0 KB unreadable in 2 places');
  assert.equal(rl.jobPct({ state: 'running', progress: {} }), null, 'no figure is no bar, not an empty one');
  assert.equal(rl.jobPct({ state: 'done', progress: {} }), 100);
  assert.equal(rl.jobLine({ state: 'queued' }, 0), 'waiting its turn');
  assert.equal(rl.jobLine({ state: 'failed', error: 'ddrescue could not read the drive', ended: 100 }, 160),
    'ddrescue could not read the drive · ' + fmt.fmtAgo(100, 160) + ' ago');
  assert.equal(rl.jobLine({ state: 'partial', result: { bad: 8192 } }, 0),
    '8.0 KB could not be read: the drive is failing there');
  assert.equal(rl.jobLine({ state: 'partial', result: { gone: true, bad: 0, untried: 998460973056, rescued: 1743912960 } }, 0),
    'the drive went away after ' + rl.fmtBytes(1743912960) + ': connect it again and try again · ' +
    rl.fmtBytes(998460973056) + ' not tried yet');
  assert.equal(rl.jobLine({ state: 'done', image: 7, result: { verified: false } }, 0),
    'image 7 · the drive did not read the same twice');
});

test('what can be done with a job: what cannot be taken back is a hold, and a finished job has nothing', () => {
  assert.deepEqual(rl.jobActions({ state: 'running' }), [['cancel', 'STOP', 'tap']]);
  assert.deepEqual(rl.jobActions({ state: 'queued' }), [['cancel', 'STOP', 'tap']]);
  assert.deepEqual(rl.jobActions({ state: 'partial' }).map(a => [a[0], a[2]]), [['retry', 'tap'], ['keep', 'hold']]);
  assert.deepEqual(rl.jobActions({ state: 'failed' }).map(a => a[0]), ['retry']);
  assert.deepEqual(rl.jobActions({ state: 'done' }), []);
});

test('an image and a drive, each in a line', () => {
  assert.equal(rl.imageLine({ size: 4194304, kind: 'computers', machine: 'Performa 6400', complete: true,
                              summary: 'Apple Partition Map: HFS "Performa HD"', sound: true, verified: 100 }, 160),
    '4.0 MB · computers · Performa 6400 · Apple Partition Map: HFS "Performa HD" · checked ' + fmt.fmtAgo(100, 160) + ' ago');
  assert.match(rl.imageLine({ size: 1, kind: 'floppies', complete: false, bad_bytes: 8192, sound: false }, 0),
    /8\.0 KB unread · NO LONGER MATCHES ITS CHECKSUM$/);
  assert.equal(rl.deviceLine({ size: 4194304, interface: 'usb', serial: 'QF1', type: 'disk', parts: [{}], can_image: true }),
    '4.0 MB · USB · serial QF1 · 1 partition · can be imaged');
  assert.match(rl.deviceLine({ size: 1, type: 'disk', can_image: false, why_not: 'it is mounted (/media/x)' }),
    /cannot be imaged: it is mounted/);
  assert.match(rl.deviceLine({ size: 1, type: 'disk', system: true, can_image: false, why_not: 'x' }), /the system’s own disk$/);
});

test('what Retro Lab can do is read in order: what works, what is missing now, what is not built', () => {
  const caps = [{ id: 'games', state: 'not_built' }, { id: 'archive', state: 'ready' },
                { id: 'acquire', state: 'no_software' }, { id: 'import', state: 'ready' }];
  assert.deepEqual(rl.capGroups(caps).map(g => [g[0], g[1].map(c => c.id)]),
    [['WORKING', ['archive', 'import']], ['A PROGRAM IS MISSING', ['acquire']], ['NOT BUILT YET', ['games']]]);
  assert.deepEqual(rl.capGroups(null), []);
});

test('the card says how it stands in a few words; not read is not empty, and not installed is neither', () => {
  const st = (s) => ({ ok: true, storage: s });
  assert.deepEqual(rl.summary(st({ images: 3 }), { jobs: [] }), { text: '3 IMAGES', cls: 'ok' });
  assert.deepEqual(rl.summary(st({ images: 1 }), null), { text: '1 IMAGE', cls: 'ok' });
  assert.deepEqual(rl.summary(st({ images: 3 }), { jobs: [{ state: 'running' }, { state: 'queued' }, { state: 'done' }] }),
    { text: '2 RUNNING', cls: 'busy' });
  assert.deepEqual(rl.summary(st({ images: 3 }), { jobs: [{ state: 'running' }, { state: 'partial' }] }),
    { text: '1 WAITING FOR YOU', cls: 'busy' }, 'what waits for the owner is said before what is merely running');
  assert.deepEqual(rl.summary(st({ images: 3, unsound: 1 }), { jobs: [{ state: 'running' }] }), { text: '1 DAMAGED', cls: 'bad' });
  assert.deepEqual(rl.summary(st({ images: 3, low: true }), { jobs: [] }), { text: 'NEARLY FULL', cls: 'busy' });
  assert.deepEqual(rl.summary({ ok: false, absent: true }, null), { text: 'NOT INSTALLED', cls: '' });
  assert.deepEqual(rl.summary(null, null), { text: '—', cls: '' });
  assert.deepEqual(rl.summary({ ok: false, text: 'did not answer' }, null), { text: '—', cls: '' });
});

test('a file that was found says what it is, when, and where it came from; a table row what is done with a filesystem', () => {
  assert.equal(rl.hitLine({ type: 'TEXT', size: 289, modified: 811090000, path: 'Performa HD:School:English:Fahrenheit 451 essay',
                            label: 'Performa hard drive', machine: 'Performa 6400', state: 'recovered', words: 'plain' }, 0),
    'TEXT · 289 B · last changed 1995-09-14 · Performa HD:School:English:Fahrenheit 451 essay · on Performa hard drive (Performa 6400)');
  assert.match(rl.hitLine({ type: '', size: 1, path: 'x', label: 'y', state: 'damaged', words: 'salvaged' }, 0),
    /^no type · 1 B · x · on y · DAMAGED · words salvaged, not converted$/);
  assert.match(rl.hitLine({ type: 'W8BN', size: 1, path: 'x', label: 'y', words: 'converted', converted: 'converted/1/2-x.pdf' }, 0),
    /on y · converted to PDF$/);
  assert.match(rl.hitLine({ type: 'TIFF', size: 1, path: 'x', label: 'y', words: 'read', media: 'converted/1/2-media.png' }, 0),
    /on y · words read off the picture · converted to PNG$/);
  assert.equal(rl.matrixLine({ identify: 'ready', extract: 'ready', metadata: 'ready', encrypted: 'na' }),
    'identified yes · files yes · metadata yes · encrypted n/a');
  assert.equal(rl.matrixLine({ identify: 'ready', extract: 'not_built', metadata: 'not_built', encrypted: 'not_built',
                               encrypted_how: 'FileVault 2 (Core Storage), with libfvde' }),
    'identified yes · files not built · metadata not built · encrypted not built (FileVault 2 (Core Storage), with libfvde)');
});

test('how far a part is proven is said as it is: a stand-in is never called hardware', () => {
  assert.equal(rl.proofWord('simulated'), 'tested against a stand-in, not real hardware');
  assert.equal(rl.proofWord('reference'), 'tested on volumes other programs made');
  assert.equal(rl.proofWord('physical'), 'verified on real hardware');
  assert.equal(rl.proofWord(undefined), '');
  assert.deepEqual(rl.capGroups([{ id: 'backup', state: 'no_setting' }]).map(g => g[0]), ['A SETTING IS MISSING']);
});

test('a game in a line, the games a console at a time, and where a touch on a machine\u2019s screen lands', () => {
  assert.equal(rl.gameLine({ platform: 'Super Nintendo', region: 'USA', revision: '1', size: 262144, known: 'x', saves: 2 }, 0),
    'Super Nintendo · USA · revision 1 · 256 KB · a known good copy · 2 saves');
  assert.equal(rl.gameLine({ platform: 'NES', size: 40976, known: '' }, 0), 'NES · 40.0 KB · not in any catalogue brought in');
  assert.deepEqual(rl.byConsole([{ platform: 'NES', id: 1 }, { platform: 'Game Boy', id: 2 }, { platform: 'NES', id: 3 }])
    .map(g => [g[0], g[1].map(x => x.id)]), [['Game Boy', [2]], ['NES', [1, 3]]]);
  assert.deepEqual(rl.byConsole(null), []);
  assert.deepEqual(rl.screenPoint(180, 100, 360, 200, 720, 400), { x: 360, y: 200 }, 'shown at half size, a touch is twice as far in');
  assert.deepEqual(rl.screenPoint(0, 0, 360, 200, 720, 400), { x: 0, y: 0 });
  assert.deepEqual(rl.screenPoint(359.9, 199.9, 360, 200, 720, 400), { x: 719, y: 399 });
  assert.equal(rl.screenPoint(360, 10, 360, 200, 720, 400), null, 'off the picture is nowhere on the screen');
  assert.equal(rl.screenPoint(10, 10, 0, 0, 720, 400), null, 'a picture not laid out yet takes no touch');
  assert.equal(rl.proofWord('booted'), 'run with the real QEMU on a test boot disk; no old system started in it yet');
});

test('a machine played from this screen: its keyboard, a controller and the sound, as the service takes them', () => {
  const key = (key, code) => rl.keyName({ key, code });
  assert.deepEqual([key('Enter', 'Enter'), key('ArrowUp', 'ArrowUp'), key(' ', 'Space'), key('F5', 'F5'), key('Escape', 'Escape')],
    ['enter', 'up', 'space', 'f5', 'esc']);
  assert.deepEqual([key('A', 'KeyA'), key('é', 'KeyE'), key('!', 'Digit1'), key('/', 'Slash')], ['a', 'e', '1', '/'],
    'the key that was struck, whatever Shift or a layout makes of it');
  assert.deepEqual([key('Control', 'ControlRight'), key('Control', 'ControlLeft'), key('Shift', 'ShiftRight')], ['rctrl', 'ctrl', 'rshift'],
    'the right-hand ones are told apart: an Amiga\u2019s fire button is one');
  assert.deepEqual([key('AudioVolumeUp', 'AudioVolumeUp'), key('é', ''), key('', '')], ['', '', ''], 'a key it has no name for is not sent');
  const gp = { buttons: [{ pressed: true }, { pressed: false, value: 0 }, 0, 0, 0, 0, 0, 0, 0, { pressed: true }, 0, 0, 0, 0, { value: 1 }, 0],
               axes: [0.9, -0.7] };
  assert.deepEqual(rl.padButtons(gp), ['b', 'left', 'right', 'start', 'up'], 'buttons by the standard layout, and the stick as the cross');
  assert.deepEqual(rl.padButtons(null), []);
  assert.deepEqual(rl.padButtons({ buttons: [], axes: [0.2, 0.3] }), [], 'a stick at rest holds nothing down');
  assert.deepEqual(rl.padChanges(['a', 'left'], ['a', 'right']), [['left', false], ['right', true]], 'what was let go first, then what went down');
  assert.deepEqual(rl.padChanges([], []), []);
  const one = rl.pcmFloats(new Uint8Array([0x00, 0x40, 0x00, 0xc0, 0xff]), null);
  assert.deepEqual([Array.from(one.floats), Array.from(one.carry)], [[0.5, -0.5], [0xff]], 'low byte first, and half a sample kept for the next piece');
  const two = rl.pcmFloats(new Uint8Array([0x7f]), one.carry);
  assert.deepEqual([two.floats.length, Math.round(two.floats[0] * 1000), two.carry], [1, 1000, null]);
  assert.deepEqual(['ABCD-EF12-GH34-IJ56-KL78-MN90', ' ABCD-EF12-GH34-IJ56-KL78-MN90 ', 'correct horse battery', 'abcd-ef12-gh34-ij56-kl78-mn90', '']
    .map(rl.looksLikeRecoveryKey), [true, true, false, false, false], 'a recovery key is told from a password by its shape');
  assert.equal(rl.machineUse({ used: { cpu_s: 12.5, mb: 96 }, lent: 4 }), ' · 12.5 s of the processor, 96 MB held · lent the files of image 4');
  assert.equal(rl.machineUse({ used: {} }), '', 'what is not known is not said');
  assert.equal(rl.stationLine({ what: 'ST3491A', phase: 'reading', done: 107 * 1048576, total: 428 * 1048576, bad: 4096 }, false),
    'ST3491A · 107 MB of 428 MB · 4.0 KB could not be read');
  assert.equal(rl.stationLine({ what: 'ST3491A', phase: 'done', done: 1, total: 1, bad: 0 }, false), 'ST3491A');
  assert.equal(rl.stationLine({ drives: 'sdc (ST3491A, 428 MB)' }, true), 'sdc (ST3491A, 428 MB) · read there with tools/retro-acquire.py, and sent here');
  const ev = { installed: true, running: false, waiting: false, when: '2026-12-01 10:00:00', parts: {
    router: { right: 57, of: 60 }, tools: { right: 49, of: 60 }, live: { answered: 12, of: 12 } } };
  assert.deepEqual([rl.evalTitle(ev), rl.evalLine(ev)],
    ['Measured 2026-12-01 10:00:00', 'the router right 57 of 60 · by himself 49 of 60 · 12 of 12 lookups answered']);
  assert.deepEqual([rl.evalTitle({ installed: true, running: true, done: 20, of: 78, part: 'asking the router' }),
                    rl.evalLine({ installed: true, running: true, part: 'asking the router' })],
    ['Being measured now · 20 of 78', 'asking the router']);
  assert.deepEqual([rl.evalTitle({ installed: false }), rl.evalTitle({ installed: true }), rl.evalTitle({ installed: true, waiting: true })],
    ['Not set up on Douglas', 'Not measured yet', 'Asked for: about to start']);
  assert.equal(rl.proofWord('played'), 'played in the real RetroArch on a game the test makes; no cartridge from the shelf yet');
});

test('Retro Lab is among the tools the owner can switch', () => {
  assert.ok(own.TOOLS.some(t => t[0] === 'retro'));
});

/* ── avatar: his face follows the voice, and never the other way ───── */

function frameStream(frames, opts = {}) {
  const parts = [new TextEncoder().encode(JSON.stringify({ v: opts.v ?? 1, fps: 25, turn: 't' }) + '\n')];
  const rec = (index, pts, data) => {
    const b = new Uint8Array(12 + data.length);
    const v = new DataView(b.buffer);
    v.setUint32(0, index); v.setUint32(4, pts); v.setUint32(8, data.length);
    b.set(data, 12);
    parts.push(b);
  };
  if (opts.clock !== undefined) rec(0xFFFFFFFF, opts.clock, new Uint8Array(0));
  frames.forEach((f, i) => rec(i, i * 40, f));
  if (!opts.cut) rec(frames.length, frames.length * 40, new Uint8Array(0));
  const all = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) { all.set(p, at); at += p.length; }
  return all;
}

function parseAll(bytes, step) {
  const got = { meta: null, frames: [], end: null, clock: null, error: null };
  const p = av.frameParser({
    meta: m => { got.meta = m; }, frame: (i, pts, d) => got.frames.push([i, pts, Array.from(d)]),
    end: n => { got.end = n; }, clock: ms => { got.clock = ms; }, error: e => { got.error = e; },
  });
  for (let i = 0; i < bytes.length; i += step) p.push(bytes.subarray(i, i + step));
  return got;
}

test('the frame stream parses the same however the bytes are cut up', () => {
  const frames = [new Uint8Array([1, 2, 3]), new Uint8Array([4]), new Uint8Array([5, 6, 7, 8, 9])];
  const bytes = frameStream(frames);
  for (const step of [1, 2, 7, 13, bytes.length]) {
    const got = parseAll(bytes, step);
    assert.equal(got.meta.fps, 25, 'step ' + step);
    assert.deepEqual(got.frames, [[0, 0, [1, 2, 3]], [1, 40, [4]], [2, 80, [5, 6, 7, 8, 9]]], 'step ' + step);
    assert.equal(got.end, 3, 'the last record says how many there were');
    assert.equal(got.error, null);
  }
});

test('a stream cut off part-way gives what came and no error, and no end', () => {
  const bytes = frameStream([new Uint8Array([1, 2, 3]), new Uint8Array([4, 5])], { cut: true });
  const got = parseAll(bytes.subarray(0, bytes.length - 1), 5);
  assert.deepEqual(got.frames, [[0, 0, [1, 2, 3]]], 'half a picture is not a picture');
  assert.equal(got.end, null);
  assert.equal(got.error, null);
});

test('a malformed stream is refused rather than drawn', () => {
  assert.equal(parseAll(new TextEncoder().encode('not json\n' + 'x'.repeat(40)), 9).error, 'bad header');
  assert.equal(parseAll(frameStream([new Uint8Array([1])], { v: 2 }), 9).error, 'unknown version');
  assert.equal(parseAll(new Uint8Array(5000).fill(65), 500).error, 'no header', 'no end of line in sight');
  const huge = frameStream([]);
  const bad = new Uint8Array(huge.length + 12);
  bad.set(huge.subarray(0, huge.length - 12));
  new DataView(bad.buffer).setUint32(huge.length - 12 + 8, 0x7fffffff);
  const got = parseAll(bad, 16);
  assert.equal(got.error, 'frame too large');
  assert.deepEqual(got.frames, []);
});

test('the house stream carries how long ago the room began to hear it', () => {
  const got = parseAll(frameStream([new Uint8Array([1])], { clock: 480 }), 3);
  assert.equal(got.clock, 480);
  assert.equal(got.frames.length, 1, 'and the clock record is not taken for a picture');
});

test('the picture shown is the one the voice has reached, never a later one', () => {
  assert.equal(av.pickFrame(0, 25, 500), -1, 'none has come');
  assert.equal(av.pickFrame(100, 25, 0), 0);
  assert.equal(av.pickFrame(100, 25, 39), 0);
  assert.equal(av.pickFrame(100, 25, 40), 1);
  assert.equal(av.pickFrame(100, 25, 1000), 25);
  assert.equal(av.pickFrame(10, 25, 1000), 9, 'the drawing is behind: the newest there is, not a wait');
  assert.equal(av.pickFrame(10, 25, NaN), 0, 'the voice has not started: the first picture');
});

test('the voice waits for a few pictures, but never long and never for none', () => {
  assert.equal(av.prerollDone(0, 0, false), false);
  assert.equal(av.prerollDone(av.PREROLL_FRAMES, 10, false), true, 'enough in hand');
  assert.equal(av.prerollDone(0, av.PREROLL_MAX_MS, false), true, 'it has waited as long as it ever does');
  assert.equal(av.prerollDone(0, 5, true), true, 'there will be none: start at once');
  assert.ok(av.PREROLL_MAX_MS <= 1000, 'a bounded wait');
});

test('what the face does: this screen first, the server after', () => {
  const p = av.presentation;
  assert.equal(p({ on: false, playing: true }), 'off');
  assert.equal(p(null), 'off');
  assert.equal(p({ on: true, meeting: true, recording: true, playing: true }), 'listening');
  assert.equal(av.deckShows('always', p({ on: true, meeting: true }), false), true);
  assert.equal(p({ on: true }), 'idle');
  assert.equal(p({ on: true, recording: true, playing: true, server: 'thinking' }), 'listening',
    'a press is listening at once, before the server knows');
  assert.equal(p({ on: true, playing: true, server: 'idle' }), 'speaking',
    'the server is idle while the phone plays his reply: the phone is the judge');
  assert.equal(p({ on: true, awaiting: true, server: 'idle' }), 'thinking');
  assert.equal(p({ on: true, pending: true, server: 'idle' }), 'approval');
  assert.equal(p({ on: true, pending: true, meeting: true }), 'approval');
  assert.equal(p({ on: true, pending: true, playing: true }), 'speaking');
  assert.equal(p({ on: true, completed: true }), 'completed');
  assert.equal(p({ on: true, pending: true, server: 'thinking' }), 'thinking');
  assert.equal(p({ on: true, server: 'absent' }), 'offline');
  assert.equal(p({ on: true, server: 'sleeping' }), 'sleeping');
  assert.equal(p({ on: true, server: 'error' }), 'error');
  assert.equal(p({ on: true, server: 'idle', error: true }), 'error');
  assert.equal(p({ on: true, server: 'listening', error: true }), 'listening');
  assert.equal(p({ on: true, server: 'thinking' }), 'thinking');
  assert.equal(p({ on: true, server: 'listening' }), 'listening');
  assert.equal(p({ on: true, server: 'speaking' }), 'idle',
    'speech heard somewhere else is not this screen\'s to mouth');
  assert.equal(p({ on: true, server: 'speaking', mirror: true }), 'speaking', 'unless it is a mirror');
  assert.equal(p({ on: true, dropped: true, playing: true, server: 'speaking' }), 'offline',
    'no link: nothing is pretended');
  assert.equal(p({ on: true, server: 'idle' }), 'idle', 'a typed turn answered in writing never moves the mouth');
  assert.equal(p({ on: true, server: 'thinking', quiet: true }), 'idle',
    'a turn typed somewhere else (a chat page, a code editor) is not this screen\'s: the face stays as it was');
  assert.equal(p({ on: true, server: 'listening', quiet: true }), 'idle');
  assert.equal(p({ on: true, server: 'speaking', quiet: true, mirror: true }), 'speaking',
    'what he says aloud in the house is still mouthed');
  assert.equal(p({ on: true, awaiting: true, server: 'thinking', quiet: true }), 'thinking',
    'and what this screen asked itself is this screen\'s, whatever is said of the line');
  assert.equal(av.deckShows('auto', p({ on: true, server: 'thinking', quiet: true }), false), false,
    'so on the panel, in auto, such a turn does not bring the face up');
  assert.equal(av.deckShows('always', p({ on: true, server: 'thinking', quiet: true }), false), true,
    'and where it is kept up always, it stays up and relaxed');
});

test('the Flight Deck shows the face for a turn, and gives the surface back', () => {
  assert.equal(av.deckMode('always'), 'always');
  assert.equal(av.deckMode('classic'), 'classic');
  assert.equal(av.deckMode(undefined), 'auto');
  assert.equal(av.deckMode('nonsense'), 'auto');
  assert.equal(av.deckShows('auto', 'idle', false), false, 'the wallboard is the wallboard');
  assert.equal(av.deckShows('auto', 'listening', false), true);
  assert.equal(av.deckShows('auto', 'thinking', false), true);
  assert.equal(av.deckShows('auto', 'speaking', false), true);
  assert.equal(av.deckShows('always', 'idle', false), true, 'persistent: a relaxed face');
  assert.equal(av.deckShows('classic', 'speaking', false), false);
  assert.equal(av.deckShows('always', 'speaking', true), false, 'a notice or a question waiting for a yes comes first');
  assert.equal(av.deckShows('always', 'off', false), false, 'no renderer: the interface as it was');
  // The real turn states bring the face up in auto, as they did.
  for (const st of ['approval', 'error', 'completed']) {
    assert.equal(av.deckShows('auto', st, false), true, st + ' is a turn');
    assert.equal(av.deckShows('always', st, false), true);
  }
  // Douglas not there is not a turn: auto never covers the dashboard with it, whatever blipped.
  assert.equal(av.deckShows('auto', 'offline', false), false, 'Douglas down: the wallboard is still the wallboard');
  assert.equal(av.deckShows('auto', 'absent', false), false, 'no pipeline: nothing to show');
  assert.equal(av.deckShows('auto', av.presentation({ on: true, dropped: true }), false), false, 'a failed poll');
  assert.equal(av.deckShows('auto', av.presentation({ on: true, server: 'absent' }), false), false, 'an absent pipeline');
  // Where it was chosen to be kept up, it is, and says OFFLINE.
  assert.equal(av.deckShows('always', 'offline', false), true);
  assert.equal(av.deckShows('always', 'absent', false), true);
  assert.equal(av.deckShows('always', 'offline', true), false, 'and a notice still comes first');
  assert.equal(av.deckShows('classic', 'offline', false), false);
});

/* deckface.js's own decision, whether the Flight Deck has a face over it, run
   on stand-ins for the page, its storage and deck-api: the layer itself, and
   a stand-in for anything at all that the avatar underneath touches. */
await atest('the Flight Deck face is not put up for a Douglas that is not there, unless it was asked to be', async () => {
  const doc = standIn(), els = {};
  doc.getElementById = id => els[id] || (els[id] = id === 'deckface-av' ? anything() : doc.createElement('div'));
  // The face is drawn in the talk button on his own surface, and nowhere else.
  const surface = doc.createElement('section');
  surface.classList.add('on');
  doc.querySelector = sel => (sel === '.surface[data-name="douglas"]' ? surface : null);
  globalThis.MutationObserver = class { observe() {} };
  function anything() {
    const f = () => anything();
    return new Proxy(f, {
      get: (t, k) => (k === 'then' ? undefined : k in t ? t[k] : (t[k] = anything())),
      set: (t, k, v) => { t[k] = v; return true; },
    });
  }
  const answers = {}, timers = [];
  const keep = { fetch: globalThis.fetch, setInterval: globalThis.setInterval, clearInterval: globalThis.clearInterval };
  globalThis.document = doc;
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, writable: true,
    value: { getItem: () => null, setItem: () => {} } });
  globalThis.fetch = path => (answers[path] === 'down' ? Promise.reject(new Error('down'))
    : Promise.resolve({ json: () => Promise.resolve(answers[path]) }));
  globalThis.setInterval = f => { timers.push(f); return timers.length; };
  globalThis.clearInterval = id => { timers[id - 1] = null; };
  const settle = async () => { for (let i = 0; i < 8; i++) await new Promise(r => setImmediate(r)); };
  const poll = async () => { timers.forEach(f => f && f()); await settle(); };
  try {
    const df = await import(pathToFileURL(path.join(UI, 'deckface.js')));
    const layer = () => els.deckface.hidden, face = () => !els['dgl-ptt'].cls.has('has-face'), says = () => els['deckface-s'].textContent;
    answers['/api/avatar'] = { configured: true, up: true, animated: false, loops: [] };
    answers['/api/avatar/state'] = { state: 'absent', pending: false };
    df.wireDeckFace();
    await settle();
    assert.equal(face(), true, 'new display, auto, Douglas absent: the dashboard is not covered');
    answers['/api/avatar/state'] = 'down';
    await poll();
    assert.equal(face(), true, 'deck-api not answering: not covered either');
    answers['/api/avatar/state'] = { state: 'idle', pending: false };
    await poll();
    assert.equal(face(), true, 'idle: the wallboard');
    answers['/api/avatar/state'] = { state: 'thinking', pending: false };
    await poll();
    assert.deepEqual([face(), says()], [false, 'THINKING'], 'a turn brings the face up');
    answers['/api/avatar/state'] = 'down';
    await poll();
    assert.equal(face(), true, 'one failed poll is not an OFFLINE face');
    answers['/api/avatar/state'] = { state: 'thinking', pending: false };
    await poll();
    assert.equal(face(), false, 'and the turn is still there when he answers again');
    answers['/api/avatar/state'] = { state: 'absent', pending: false };
    await poll();
    assert.equal(face(), true, 'a deck-api restart in the middle of it: put away, not OFFLINE');
    // The corner button: auto -> always. Kept up on purpose, it may say so.
    els['dgl-face-mode'].on.click[0]({ stopPropagation() {} });
    await settle();
    assert.deepEqual([face(), says()], [false, 'OFFLINE'], 'always: kept up, and says that he is not there');
    answers['/api/avatar/state'] = { state: 'idle', pending: false };
    await poll();
    assert.deepEqual([face(), says()], [false, ''], 'always: relaxed face when he is back');
    surface.classList.remove('on');
    answers['/api/avatar/state'] = { state: 'speaking', pending: false };
    await poll();
    assert.equal(face(), true, 'another surface: no face on the deck, DougVoice shows him');
    assert.equal(layer(), true, 'and never the whole-panel layer');
  } finally {
    Object.assign(globalThis, keep);
    delete globalThis.document;
    delete globalThis.localStorage;
    delete globalThis.MutationObserver;
  }
});

test('a touch always puts the Flight Deck\'s face away, and it comes back for the next turn', () => {
  // Kept up with nothing happening (always + idle): it covers the talk button, so the touch has to hold.
  assert.equal(av.stillAway(true, 'idle'), true, 'put away while idle, it stays away while idle');
  assert.equal(av.stillAway(true, 'off'), true);
  assert.equal(av.stillAway(true, 'listening'), false, 'and is back when a turn begins');
  assert.equal(av.stillAway(true, 'speaking'), false);
  // Put away during a turn: away for the rest of it, whatever it goes through.
  assert.equal(av.stillAway(false, 'listening'), true);
  assert.equal(av.stillAway(false, 'thinking'), true);
  assert.equal(av.stillAway(false, 'speaking'), true);
  assert.equal(av.stillAway(false, 'idle'), false, 'and the dismissal is spent when the turn is over');
  // The case that froze the panel: always, idle, touched. It must not show.
  assert.equal(av.deckShows('always', 'idle', av.stillAway(true, 'idle')), false);
});

test('the portrait and the loops are asked for by which portrait they are of', () => {
  assert.equal(av.byLook('/api/avatar/portrait', '70592be3d5dd2470'), '/api/avatar/portrait?v=70592be3d5dd2470');
  assert.equal(av.byLook('/api/avatar/loop?state=idle', 'abc123'), '/api/avatar/loop?state=idle&v=abc123');
  assert.equal(av.byLook('/api/avatar/portrait', ''), '/api/avatar/portrait', 'an older service says nothing: as before');
  assert.equal(av.byLook('/api/avatar/portrait', undefined), '/api/avatar/portrait');
  assert.equal(av.byLook('/api/avatar/portrait', 'x&token=1'), '/api/avatar/portrait', 'only what a look can be goes in an address');
});

test('base64 of a reply longer than one call can take', () => {
  const big = new Uint8Array(100000).map((_, i) => i % 251);
  assert.equal(av.toBase64(big), Buffer.from(big).toString('base64'));
  assert.equal(av.toBase64(new Uint8Array(0)), '');
});

/* ── meetings ───────────────────────────────────────────────────────────── */

test('a recording is named by this device, afresh each time, in what the service takes for a name', () => {
  const a = sec.sessionId(1800000000000, () => 0.5), b = sec.sessionId();
  assert.match(a, /^[A-Za-z0-9][A-Za-z0-9-]{5,39}$/);
  assert.match(b, /^[A-Za-z0-9][A-Za-z0-9-]{5,39}$/);
  assert.equal(a, 'm' + (1800000000).toString(36) + '-ssssssss');
  assert.notEqual(sec.sessionId(), sec.sessionId());
});

test('the mark every screen shows: none without a recording, counted from the service and not from this screen', () => {
  assert.equal(sec.recMark(null, 0, 0), null);

  // Who has the house's microphone, in words: as his pipeline says it.
  assert.equal(sec.micView(null), null, 'a pipeline that does not say is not guessed at');
  assert.equal(sec.micView({ muted: true }), null);
  var mv = sec.micView({ mode: 'standby', mic: '', muted: false, wake: false, word: 'off' });
  assert.deepEqual([mv.short, mv.text, mv.muted, mv.canMute, mv.press, mv.warn],
    ['on a press', 'It is heard on a press of the button, and not otherwise.', false, true, '', false]);
  mv = sec.micView({ mode: 'standby', mic: 'wake', muted: false, wake: true, word: 'on' });
  assert.deepEqual([mv.short, mv.text, mv.warn], ['the wake word', 'The wake word is listened for.', false]);
  mv = sec.micView({ mode: 'standby', mic: '', muted: false, wake: false, word: 'away' });
  assert.deepEqual([mv.short, mv.warn], ['no detector', true], 'a word switched on with nothing listening for it is said');
  mv = sec.micView({ mode: 'muted', mic: '', muted: true, wake: false, word: 'on' });
  assert.deepEqual([mv.short, mv.text, mv.muted, mv.press, mv.warn],
    ['muted', 'Muted: no press is heard, and no wake word.', true, 'THE MICROPHONE IS MUTED', false]);
  assert.equal(sec.micView({ mode: 'muted', muted: true, word: 'off' }).text, 'Muted: no press is heard.');
  mv = sec.micView({ mode: 'recording', mic: '', muted: false, word: 'on', session: { scope: 'phone', state: 'recording' } });
  assert.deepEqual([mv.short, mv.meeting, mv.canMute, mv.press],
    ['silent for a meeting', true, true, 'A MEETING IS BEING RECORDED']);
  assert.ok(mv.text.indexOf('says nothing in the house') > 0);
  mv = sec.micView({ mode: 'recording', mic: 'session', muted: false, word: 'off',
                     session: { scope: 'house', state: 'recording', fed: true } });
  assert.deepEqual([mv.short, mv.text, mv.canMute, mv.warn],
    ['a meeting has it', 'A meeting is being recorded with it.', false, false],
    'a meeting that has the microphone is paused or stopped, never muted from under');
  mv = sec.micView({ mode: 'recording', mic: 'session', word: 'off', session: { scope: 'house', state: 'recording', fed: false } });
  assert.ok(mv.warn && mv.text.indexOf('not taking the sound') > 0, 'sound that is going nowhere is said');
  assert.equal(sec.micView({ mode: 'recording_paused', word: 'off', session: { scope: 'house', state: 'paused' } }).short,
    'a meeting, paused');
  assert.equal(sec.micView({ mode: 'listening', mic: 'turn', word: 'on' }).short, 'he is listening');
  assert.equal(sec.micView({ mode: 'speaking', mic: '', word: 'on' }).press, '');
  assert.equal(sec.recMark({ state: 'stopped', elapsed_s: 40 }, 0, 0), null, 'a stopped one is not under way');
  assert.equal(sec.recMark(undefined), null);
  const cur = { id: 'm1', state: 'recording', scope: 'phone', elapsed_s: 754.4 };
  assert.deepEqual(sec.recMark(cur, 1000, 1000), { state: 'recording', scope: 'phone', asked: false, text: 'REC 12:34' });
  assert.equal(sec.recMark(cur, 1000, 8000).text, 'REC 12:41', 'it goes on between tellings');
  assert.equal(sec.recMark(cur, 8000, 1000).text, 'REC 12:34', 'and never backwards');
  assert.equal(sec.recMark({ state: 'recording', elapsed_s: 3725 }, 0, 0).text, 'REC 1:02:05');
  assert.equal(sec.recMark({ state: 'paused', elapsed_s: 61 }, 0, 0).text, 'PAUSED 01:01');
  const lost = sec.recMark({ state: 'recording', elapsed_s: 900, interrupted: true, asked: true, scope: 'house' }, 0, 0);
  assert.deepEqual([lost.state, lost.text, lost.asked, lost.scope], ['interrupted', 'REC · NO SOUND 15:00', true, 'house']);
});

test('where a kept meeting stands, in a few words', () => {
  const line = s => sec.sessionLine(s).text;
  assert.equal(line({ state: 'recording' }), 'recording');
  assert.deepEqual(sec.sessionLine({ state: 'recording', interrupted: true }),
    { text: 'recording · no sound has arrived for some time', cls: 'bad' });
  assert.equal(line({ state: 'paused' }), 'paused');
  assert.equal(line({ state: 'stopped', stage: '', awaited: 2 }), 'waiting for 2 more pieces of its sound');
  assert.equal(line({ state: 'stopped', stage: '', awaited: 1 }), 'waiting for 1 more piece of its sound');
  assert.equal(line({ state: 'stopped', stage: '' }), 'waiting for the last of its sound');
  assert.equal(line({ state: 'stopped', stage: 'transcribing', progress: 0.404 }), 'being written down · 40%');
  assert.equal(line({ state: 'stopped', stage: 'preparing', progress: null }), 'being written down');
  assert.deepEqual(sec.sessionLine({ state: 'stopped', stage: 'ready', summary: 'partial' }),
    { text: 'written down · incomplete synopsis', cls: 'warn' });
  assert.equal(line({ state: 'stopped', stage: 'summarizing' }), 'written down · being summarized');
  assert.equal(line({ state: 'stopped', stage: 'ready', summary: 'done', waiting: 3 }),
    'written down · summarized · 3 waiting for your yes');
  assert.deepEqual(sec.sessionLine({ state: 'stopped', stage: 'ready', summary: 'none', holes: 1 }),
    { text: 'written down · 1 part missing', cls: 'warn' });
  assert.deepEqual(sec.sessionLine({ state: 'stopped', stage: 'failed', why: 'none of it could be written down' }),
    { text: 'could not be written down: none of it could be written down', cls: 'bad' });
});

test('the list of meetings: not installed, not answering and nothing kept are three different things', () => {
  assert.deepEqual(sec.overviewView(null), { error: 'node1 did not answer', rows: [] });
  assert.deepEqual(sec.overviewView({ ok: false, absent: true, text: 'douglas-secretary is not installed on Douglas.' }),
    { absent: true, text: 'douglas-secretary is not installed on Douglas.', rows: [] });
  assert.equal(sec.overviewView({ ok: false, text: 'douglas-secretary on Douglas did not answer.' }).error,
    'douglas-secretary on Douglas did not answer.');
  const v = sec.overviewView({
    ok: true, text: 'Nothing is being recorded. 2 sessions kept.', current: null, kept: 2, waiting: 1, house: false,
    model: true, compute: true, disk: { used: 52428800, quota: 4294967296, full: false },
    keeps: { keep_audio_d: 7, keep_d: 90, drop_audio: false },
    sessions: [{ id: 'm1', title: 'Kitchen planning', started: 1800000000, state: 'stopped', stage: 'ready',
                 summary: 'done', waiting: 1, recorded_s: 2520, private: false },
               { id: 'm2', title: '', started: 1800003600, state: 'stopped', stage: 'transcribing', progress: 0.5,
                 recorded_s: 45, private: true }],
    gone: [{ at: 1, day: '2026-12-01', what: 'deleted' }],
  });
  assert.deepEqual(v.rows[0], { id: 'm1', name: 'Kitchen planning', line: 'written down · summarized · 1 waiting for your yes',
                                cls: '', private: false, length: '42 min' });
  assert.equal(v.rows[1].name, 'Meeting of ' + sec.whenOf(1800003600), 'one with no title is named by when it was begun');
  assert.deepEqual([v.rows[1].line, v.rows[1].cls, v.rows[1].private, v.rows[1].length],
    ['being written down · 50%', 'busy', true, '45 s']);
  assert.deepEqual(v.gone, ['2026-12-01: a meeting was deleted']);
  assert.equal(v.keeps, 'The sound is kept 7 days after it has been written down, a meeting 90 days. ' +
    'On Douglas\'s own disk, and nowhere else · 50 of 4096 MB used.');
  assert.equal(sec.keepsText({ keeps: { keep_audio_d: 1, keep_d: 30, drop_audio: true } }),
    'The sound is dropped once it has been written down, a meeting 30 days. On Douglas\'s own disk, and nowhere else.');
});

test('what is known of a meeting besides what was said, and what may be done with something proposed from it', () => {
  const facts = sec.sessionFacts({
    session: { started: 1800000000, recorded_s: 2520, private: true, audio: false },
    consent: { confirmed: true, by: 'phone', at: 1800000000 }, gaps: 2, gaps_s: 185,
    timeline: [{ kind: 'bookmark', at: 5 }, { kind: 'pause', at: 9, len: 4 }, { kind: 'bookmark', at: 12 }],
  });
  assert.deepEqual(facts, [
    'begun ' + sec.whenOf(1800000000) + ' · 42 min of sound',
    'those present agreed to it: confirmed on the phone at ' + fmt.fmtClock(1800000000),
    '2 gaps in the sound, 3 min in all', '2 places marked',
    'private: written down on Douglas only, and nothing is proposed from it',
    'its sound has been dropped: the words are what is kept']);
  const c = { n: 0, kind: 'memory', text: 'Harlow quoted 14000 pounds.', stamp: '12:07', due: '', state: 'proposed', written: false };
  assert.deepEqual(sec.candidateView(c), { n: 0, text: 'Harlow quoted 14000 pounds.', stamp: '12:07', due: '',
    kind: 'TO REMEMBER', state: 'proposed', said: '', acts: ['approve', 'reword', 'dismiss'] });
  assert.equal(sec.candidateView({ ...c, kind: 'reminder' }).kind, 'TO DO');
  // Approved and refused by the memory: it can be tried again, or dismissed.
  assert.deepEqual([sec.candidateView({ ...c, state: 'approved' }).said, sec.candidateView({ ...c, state: 'approved' }).acts],
    ['approved, and not in his memory yet', ['approve', 'dismiss']]);
  assert.deepEqual([sec.candidateView({ ...c, state: 'approved', written: true }).said,
                    sec.candidateView({ ...c, state: 'approved', written: true }).acts], ['in his memory', []]);
  assert.deepEqual(sec.candidateView({ ...c, state: 'dismissed' }).acts, []);
});

test('sound from a microphone as what is sent: 16 kHz, as long at the end of an hour as at the start', () => {
  const tone = new Float32Array(48000).fill(0.5);
  const whole = sec.createResampler(48000, 16000)(tone);
  assert.equal(whole.length, 16000);
  assert.ok(whole.every(v => v === 16383), 'the mean of what each sample spans');
  // However the microphone hands it over, it is the same sound.
  const wave = Float32Array.from({ length: 44100 * 3 }, (_, i) => Math.sin(i / 7) * 0.8);
  const once = sec.createResampler(44100, 16000)(wave);
  const bits = sec.createResampler(44100, 16000), parts = [];
  for (let i = 0; i < wave.length; i += 4096) parts.push(...bits(wave.subarray(i, i + 4096)));
  assert.deepEqual(parts, [...once]);
  assert.ok(Math.abs(once.length - 48000) <= 1, 'three seconds are three seconds: ' + once.length);
  const loud = sec.createResampler(16000, 16000)(Float32Array.of(2, -2, 1, -1, 0));
  assert.deepEqual([...loud], [32767, -32768, 32767, -32768, 0], 'too loud is as loud as can be, and no louder');
});

test('sound cut into pieces of one length, and what is left when it ends', () => {
  const cut = sec.createCutter(5);
  assert.deepEqual(cut.push(Int16Array.of(1, 2, 3)), []);
  assert.equal(cut.held(), 3);
  const out = cut.push(Int16Array.of(4, 5, 6, 7, 8, 9, 10, 11, 12));
  assert.deepEqual(out.map(p => [...p]), [[1, 2, 3, 4, 5], [6, 7, 8, 9, 10]]);
  assert.deepEqual([...cut.rest()], [11, 12]);
  assert.deepEqual([...cut.rest()], [], 'given once');
  assert.equal(sec.toBase64(Int16Array.of(1, 2, 258)), Buffer.from([1, 0, 2, 0, 2, 1]).toString('base64'));
});

// The phone's side of sending, against a stand-in that keeps the service's
// own rules for a piece: the one wanted is taken, one it has is said to be
// there already, one ahead is refused with the number wanted.
function meetingRig() {
  const store = sec.memoryStore();
  const r = {
    store, meta: { id: 'm-test-0001', made: 0, shift: 0, todo: [] }, timers: [], cleared: 0,
    svc: { next: 0, got: [], ops: [], stage: '', down: 0, lose: 0, room: true, known: true, hold: null },
  };
  const svc = r.svc;
  function post(body) {
    if (svc.down) { svc.down--; return Promise.resolve(null); }
    let a;
    if (!svc.known) a = { ok: false, why: 'unknown', text: 'There is no such session.' };
    else if (body.op === 'piece') {
      if (body.n < svc.next) a = { ok: true, again: true, next: svc.next };
      else if (svc.stage) a = { ok: false, why: 'over', next: svc.next, text: 'That session\'s sound has been closed.' };
      else if (body.n > svc.next) a = { ok: false, why: 'out of order', next: svc.next };
      else if (!body.audio) a = { ok: false, why: 'empty', next: svc.next };
      else if (!svc.room) a = { ok: false, why: 'no room', next: svc.next, text: 'There is no room for more sound.' };
      else { svc.got.push({ n: body.n, t0: body.t0, last: body.last, audio: body.audio }); svc.next++; a = { ok: true, next: svc.next }; }
    } else {
      svc.ops.push(body);
      a = body.op === 'pause' && svc.ops.filter(o => o.op === 'pause').length > 1
        ? { ok: false, why: 'state', text: 'That session is paused.' } : { ok: true };
      if (body.op === 'finish') svc.stage = 'preparing';
    }
    if (svc.lose) { svc.lose--; return Promise.resolve(null); }
    if (svc.hold) return new Promise(res => { const go = svc.hold; svc.hold = null; go(() => res(a)); });
    return Promise.resolve(a);
  }
  r.sender = sec.createSender({
    store, post, meta: () => r.meta, save: () => store.setMeta(r.meta),
    clear: () => { r.meta = null; r.cleared++; return store.clear(); },
    later: (fn, ms) => { r.timers.push({ fn, ms }); return r.timers.length; }, cancel: () => {},
  });
  r.add = (k, t0, last, pcm) => { r.meta.made = Math.max(r.meta.made, k + 1);
                                  return store.add({ k, t0, last: !!last, pcm: pcm || Int16Array.of(k, k, k) }); };
  r.settle = () => new Promise(res => setTimeout(res, 5));
  r.fire = async () => { const t = r.timers.shift(); t.fn(); await r.settle(); return t.ms; };
  return r;
}
const b64 = k => Buffer.from(new Int16Array([k, k, k]).buffer).toString('base64');

await atest('pieces go to Douglas in order, and leave the phone only when he has said he has them', async () => {
  const r = meetingRig();
  await r.add(0, 0); await r.add(1, 20); await r.add(2, 40);
  await r.sender.pump();
  assert.deepEqual(r.svc.got.map(g => [g.n, g.t0, g.audio]), [[0, 0, b64(0)], [1, 20, b64(1)], [2, 40, b64(2)]]);
  assert.equal(await r.store.count(), 0);
  assert.deepEqual([r.sender.state().left, r.sender.state().failing, r.cleared], [0, false, 0],
    'and a recording that is still going on is not closed by an empty phone');
});

await atest('Douglas not answering: everything stays on the phone, is tried again later and later, and then goes', async () => {
  const r = meetingRig();
  await r.add(0, 0); await r.add(1, 20);
  r.svc.down = 3;
  await r.sender.pump();
  assert.deepEqual([await r.store.count(), r.svc.got.length, r.sender.state().failing, r.sender.state().left], [2, 0, true, 2]);
  assert.equal(r.timers.length, 1, 'one wait, however often it is asked meanwhile');
  await r.sender.pump();
  assert.equal(r.timers.length, 1);
  const waits = [await r.fire(), await r.fire(), await r.fire()];
  assert.deepEqual(waits, [2000, 4000, 8000]);
  assert.deepEqual([await r.store.count(), r.svc.got.map(g => g.n), r.sender.state().failing], [0, [0, 1], false]);
});

await atest('an answer lost on the way back: the piece is sent again, said to be there already, and is there once', async () => {
  const r = meetingRig();
  await r.add(0, 0); await r.add(1, 20);
  r.svc.lose = 1;
  await r.sender.pump();
  assert.deepEqual([r.svc.got.length, await r.store.count()], [1, 2], 'taken there, and still here: nothing said so');
  await r.fire();
  assert.deepEqual([r.svc.got.map(g => g.n), await r.store.count()], [[0, 1], 0]);
});

await atest('a piece the phone no longer has does not stop the rest: they are numbered down, and their times say where they go', async () => {
  const r = meetingRig();
  await r.add(0, 0); await r.add(1, 20); await r.add(3, 60); await r.add(4, 80);
  r.meta.stopped = true;
  r.meta.todo = [{ op: 'stop' }];
  await r.sender.pump();
  assert.deepEqual(r.svc.got.map(g => [g.n, g.t0, g.audio]), [[0, 0, b64(0)], [1, 20, b64(1)], [2, 60, b64(3)], [3, 80, b64(4)]]);
  assert.deepEqual(r.svc.ops.map(o => o.op), ['stop', 'finish'], 'and when the phone has no more, it says that this is all');
});

await atest('what was done goes before the sound, in the order it was done, and a stop says how many pieces there are', async () => {
  const r = meetingRig();
  await r.add(0, 0); await r.add(1, 20, true);
  r.meta.todo = [{ op: 'pause', at: 12.5 }, { op: 'resume', at: 15 }, { op: 'bookmark', at: 18, note: 'the quote' }, { op: 'stop' }];
  r.meta.stopped = true;
  let closed = null;
  const st = r.sender.state();
  await r.sender.pump();
  closed = [st.done, st.id, st.cancelled];
  assert.deepEqual(r.svc.ops, [{ op: 'pause', id: 'm-test-0001', at: 12.5 }, { op: 'resume', id: 'm-test-0001', at: 15 },
    { op: 'bookmark', id: 'm-test-0001', at: 18, note: 'the quote' }, { op: 'stop', id: 'm-test-0001', pieces: 2 },
    { op: 'finish', id: 'm-test-0001' }]);
  assert.deepEqual(r.svc.got.map(g => [g.n, g.last]), [[0, false], [1, true]]);
  assert.deepEqual([closed, r.meta, r.cleared, await r.store.meta()], [[true, 'm-test-0001', false], null, 1, null],
    'all of it is on Douglas: the phone keeps nothing of it');
});

await atest('something done while something else is being sent is not lost, and one Douglas refuses is not asked twice', async () => {
  const r = meetingRig();
  r.meta.todo = [{ op: 'pause', at: 5 }];
  let let_go;
  r.svc.hold = go => { let_go = go; };
  const going = r.sender.pump();
  await r.settle();
  r.meta.todo = r.meta.todo.concat([{ op: 'pause', at: 6 }, { op: 'bookmark', at: 7, note: '' }]);   // pressed meanwhile
  r.sender.pump();
  let_go();
  await going;
  await r.settle();
  assert.deepEqual(r.svc.ops.map(o => [o.op, o.at]), [['pause', 5], ['pause', 6], ['bookmark', 7]]);
  assert.deepEqual(r.meta.todo, [], 'the second pause was refused (it is paused), and that is an answer');
});

await atest('Douglas closed it, has no room, or no longer has it: the sending stops, says which, and loses nothing by itself', async () => {
  let r = meetingRig();
  await r.add(0, 0); await r.add(1, 20);
  r.svc.stage = 'transcribing';
  await r.sender.pump();
  assert.deepEqual([r.sender.state().blocked, await r.store.count(), r.timers.length], ['over', 2, 0]);

  r = meetingRig();
  await r.add(0, 0); await r.add(1, 20);
  r.svc.room = false;
  await r.sender.pump();
  assert.deepEqual([r.sender.state().blocked, r.sender.state().text, await r.store.count()],
    ['no room', 'There is no room for more sound.', 2]);
  await r.sender.pump();
  assert.equal(r.svc.got.length, 0, 'and it is not asked again until something has changed');
  r.svc.room = true;
  await r.sender.unblock();
  assert.deepEqual([r.sender.state().blocked, r.svc.got.length, await r.store.count()], ['', 2, 0]);

  r = meetingRig();
  await r.add(0, 0);
  r.svc.known = false;
  await r.sender.pump();
  assert.deepEqual([r.sender.state().blocked, await r.store.count()], ['gone', 1]);
});

await atest('a piece that is no sound at all is dropped, and what follows it still arrives', async () => {
  const r = meetingRig();
  await r.add(0, 0); await r.add(1, 20, false, new Int16Array(0)); await r.add(2, 40);
  await r.sender.pump();
  assert.deepEqual(r.svc.got.map(g => [g.n, g.t0, g.audio]), [[0, 0, b64(0)], [1, 40, b64(2)]]);
  assert.deepEqual([await r.store.count(), r.meta.shift], [0, 1]);
});

await atest('a recording thrown away is taken back on Douglas as soon as he can be told, and then the phone forgets it', async () => {
  const r = meetingRig();
  r.meta.cancelled = true;
  r.meta.todo = [{ op: 'cancel' }];
  r.svc.down = 1;
  await r.sender.pump();
  assert.deepEqual([r.meta !== null, r.timers.length], [true, 1], 'not until he has been told');
  await r.fire();
  const st = r.sender.state();
  assert.deepEqual([r.svc.ops, r.meta, st.done, st.cancelled], [[{ op: 'cancel', id: 'm-test-0001' }], null, true, true]);
});

test('after a reload the page says what it holds and waits to be told: the microphone is never one of its own acts', () => {
  const meta = { id: 'm1', made: 5, todo: [] };
  const live = { ok: true, session: { id: 'm1', state: 'recording', stage: '' } };
  assert.equal(sec.resumePlan(null, 0, live), null);
  let p = sec.resumePlan(meta, 3, live);
  assert.deepEqual([p.kind, p.acts], ['live', ['resume', 'finish', 'discard']]);
  assert.equal(p.text, 'A recording begun on this phone is still open on Douglas, and this page is not listening. ' +
    '3 pieces of it are here, not yet sent. Record on, send what there is and finish, or throw it away.');
  p = sec.resumePlan(meta, 1, { ok: true, session: { id: 'm1', state: 'stopped', stage: '' } });
  assert.deepEqual([p.kind, p.acts, p.text], ['unsent', ['finish', 'discard'],
    'A recording begun on this phone was stopped, and 1 piece of it is here, not yet sent. Send what there is and finish, or throw it away.']);
  p = sec.resumePlan(meta, 2, { ok: true, session: { id: 'm1', state: 'stopped', stage: 'ready' } });
  assert.deepEqual([p.kind, p.acts], ['late', ['forget']]);
  assert.deepEqual(sec.resumePlan(meta, 0, { ok: true, session: { id: 'm1', state: 'stopped', stage: 'ready' } }),
    { kind: 'done', acts: [], text: '' });
  p = sec.resumePlan(meta, 2, { ok: false, why: 'unknown' });
  assert.deepEqual([p.kind, p.acts], ['gone', ['forget']]);
  p = sec.resumePlan(meta, 2, null);
  assert.deepEqual([p.kind, p.acts], ['unasked', ['discard']], 'Douglas cannot be asked: nothing is assumed about it');
  assert.deepEqual(sec.resumePlan(meta, 0, null).acts, []);
  // Stopped or thrown away before the reload: the sending goes on by itself, and nothing is offered.
  assert.deepEqual([sec.resumePlan({ ...meta, stopped: true }, 2, null).kind, sec.resumePlan({ ...meta, stopped: true }, 2, live).acts],
    ['sending', []]);
  assert.equal(sec.resumePlan({ ...meta, cancelled: true }, 0, live).text, 'The recording is being thrown away.');
  p = sec.resumePlan(meta, 4, live, 'no room');
  assert.deepEqual([p.kind, p.acts], ['full', ['retry', 'discard']]);
  assert.equal(sec.resumePlan({ ...meta, stopped: true }, 4, null, 'over').kind, 'late');
  for (const plan of [sec.resumePlan(meta, 3, live), sec.resumePlan(meta, 3, null), sec.resumePlan(meta, 4, live, 'no room')]) {
    assert.ok(!/listening again|recording again/.test(plan.text));
  }
});

/* ── demeanor: how he carries himself between words ─────────────────── */

/* An idle stretch, stepped at 30 frames a second, recording what he did. */
function evening(seed, seconds, setup) {
  const d = dm.createDemeanor({ random: dm.seeded(seed), now: 0 });
  d.setContext({ state: 'idle' });
  if (setup) setup(d);
  const log = { moods: [], fidgets: [], blinks: [], stills: [], poses: [] };
  let lastF = '', wasBlink = false, lastStill = 0;
  for (let i = 0; i <= seconds * 30; i++) {
    const t = i / 30, p = d.step(t);
    if (i % 30 === 0) log.poses.push(p);
    if (!log.moods.length || log.moods[log.moods.length - 1].mood !== d.mood) log.moods.push({ t, mood: d.mood });
    if (d.lastFidget !== lastF || (d.lastFidget && log.fidgets.length && false)) { lastF = d.lastFidget; }
    if (d.blinking && !wasBlink) log.blinks.push(t);
    wasBlink = d.blinking;
    if (d.stillUntil !== lastStill) { lastStill = d.stillUntil; log.stills.push(t); }
    for (const k of dm.CHANNELS) if (!Number.isFinite(p[k])) throw new Error(`${k} is ${p[k]} at ${t}`);
  }
  return { d, log };
}

test('demeanor: boredom grows through its stages, in order, and he comes to rest', () => {
  const { log } = evening(7, 20 * 60);
  const order = log.moods.map(m => m.mood);
  assert.deepEqual(order, ['attentive', 'neutral', 'bored', 'resting']);
  const at = Object.fromEntries(log.moods.map(m => [m.mood, m.t]));
  assert.ok(at.neutral >= dm.PACE.attentive - 0.1 && at.bored >= dm.PACE.bored - 0.1 && at.resting >= dm.PACE.resting - 0.1);
  const p = log.poses;
  const mean = (a, b, k) => p.slice(a, b).reduce((s, x) => s + x[k], 0) / (b - a);
  assert.ok(mean(60, 200, 'lidL') < mean(300, 800, 'lidL'), 'the lids droop as he gets bored');
  assert.ok(mean(900, 1200, 'lidL') > 0.6 && mean(900, 1200, 'dim') > 0.2, 'resting: eyes nearly shut, dimmer');
});

test('demeanor: idle movements do not repeat in short cycles, and sometimes he sits still', () => {
  for (const seed of [1, 2, 3]) {
    const d = dm.createDemeanor({ random: dm.seeded(seed), now: 0 });
    d.setContext({ state: 'idle' });
    const fid = [];
    let last = '', lastAt = -1;
    const blinks = [];
    let was = false;
    for (let i = 0; i <= 600 * 30; i++) {
      const t = i / 30;
      d.step(t);
      // lastFidget changes on a new one; the same one twice in a row is not allowed to count as nothing
      if (d.lastFidget && (d.lastFidget !== last || fid.length && fid[fid.length - 1].t !== lastAt)) {
        if (d.lastFidget !== last) { fid.push({ t, name: d.lastFidget }); last = d.lastFidget; lastAt = t; }
      }
      if (d.blinking && !was) blinks.push(t);
      was = d.blinking;
    }
    assert.ok(fid.length >= 12, `seed ${seed}: ${fid.length} fidgets in ten minutes`);
    assert.ok(fid.some(f => f.name === 'still'), `seed ${seed}: never sat still`);
    const kinds = new Set(fid.map(f => f.name));
    assert.ok(kinds.size >= 5, `seed ${seed}: only ${[...kinds]}`);
    // No period: the sequence of what he did is not the same sequence again a few steps on.
    const names = fid.map(f => f.name);
    for (let period = 1; period <= 8; period++) {
      let same = 0;
      for (let i = period; i < names.length; i++) same += names[i] === names[i - period];
      assert.ok(same / (names.length - period) < 0.6, `seed ${seed}: repeats every ${period}`);
    }
    const gaps = fid.slice(1).map((f, i) => f.t - fid[i].t);
    const m = gaps.reduce((a, b) => a + b, 0) / gaps.length;
    const sd = Math.sqrt(gaps.reduce((a, b) => a + (b - m) ** 2, 0) / gaps.length);
    assert.ok(sd / m > 0.3, `seed ${seed}: fidgets too regular (cv ${(sd / m).toFixed(2)})`);
    const bg = blinks.slice(1).map((b, i) => b - blinks[i]);
    const bm = bg.reduce((a, b) => a + b, 0) / bg.length;
    const bsd = Math.sqrt(bg.reduce((a, b) => a + (b - bm) ** 2, 0) / bg.length);
    assert.ok(bsd / bm > 0.3, `seed ${seed}: blinks too regular`);
    assert.ok(bm > 1.5 && bm < 9, `seed ${seed}: blinks every ${bm.toFixed(1)} s`);
  }
});

test('demeanor: addressed, he is attentive at once, whatever he was in the middle of', () => {
  for (const [what, setup] of [
    ['resting', null],
    ['exasperated', d => d.event('exasperated')],
    ['glancing', d => d.event('notice')],
  ]) {
    const d = dm.createDemeanor({ random: dm.seeded(11), now: 0 });
    d.setContext({ state: 'idle' });
    let t = 0;
    const until = what === 'resting' ? 1000 : 60;
    for (; t < until; t += 1 / 30) d.step(t);
    if (setup) { setup(d); for (let k = 0; k < 12; k++) { t += 1 / 30; d.step(t); } }
    d.setContext({ state: 'listening' });
    const t0 = t;
    let p, ready = -1;
    for (; t < t0 + 1.5; t += 1 / 30) {
      p = d.step(t);
      if (ready < 0 && p.lidL < 0.15 && p.lidR < 0.15 && Math.hypot(p.gx, p.gy) < 0.15 && p.dim < 0.1) ready = t - t0;
    }
    assert.ok(ready >= 0 && ready <= 0.5, `from ${what}: attentive after ${ready.toFixed(3)} s`);
    assert.equal(d.mood, 'listening');
    assert.equal(d.expression, '', `from ${what}: the gesture is dropped`);
  }
});

test('demeanor: the expressions can be told apart, and from his moods', () => {
  const peak = (name, at) => {
    const d = dm.createDemeanor({ random: dm.seeded(5), now: 0 });
    d.setContext({ state: 'idle' });
    let t = 0;
    for (; t < 3; t += 1 / 30) d.step(t);
    d.event(name);
    let p;
    for (const end = t + at; t < end; t += 1 / 30) p = d.step(t);
    return p;
  };
  const poses = { amused: peak('amused', 1.0), exasperated: peak('exasperated', 0.55), curious: peak('curious', 1.4),
                  satisfied: peak('satisfied', 0.35), excited: peak('excited', 1.2) };
  const bored = evening(5, 400).log.poses.slice(250, 400);
  const avg = {}; for (const k of dm.CHANNELS) avg[k] = bored.reduce((s, x) => s + x[k], 0) / bored.length;
  poses.bored = avg;
  const names = Object.keys(poses);
  for (let i = 0; i < names.length; i++) for (let j = i + 1; j < names.length; j++) {
    const dd = dm.poseDistance(poses[names[i]], poses[names[j]]);
    assert.ok(dd > 3, `${names[i]} and ${names[j]} look alike (${dd.toFixed(2)})`);
  }
  assert.ok(poses.exasperated.lidL > 0.6 && poses.exasperated.gy > 0.3, 'exasperated: the slow blink, eyes going up');
  assert.ok(Math.abs(poses.curious.tilt) > 2.5 && Math.abs(poses.curious.antL - poses.curious.antR) > 0.4, 'curious: tilt, antennas uneven');
  assert.ok(poses.amused.smile > 0.3 && Math.abs(poses.amused.tilt) > 1.5, 'amused: a tilt and the corners up');
  assert.ok(poses.excited.glow > 0.12 && poses.excited.lidL < 0.05, 'excited: brighter, wide');
  assert.ok(poses.excited.glow < 0.4 && poses.excited.lean < 0.05, 'excited, but not a mascot');
});

test('demeanor: while he speaks he holds still; a cue in his reply waits for the end of it', () => {
  const d = dm.createDemeanor({ random: dm.seeded(3), now: 0 });
  d.setContext({ state: 'idle' });
  let t = 0;
  for (; t < 5; t += 1 / 30) d.step(t);
  d.setContext({ state: 'speaking', cue: 'amused' });
  let maxGaze = 0;
  for (const end = t + 8; t < end; t += 1 / 30) {
    const p = d.step(t);
    if (t > 5.6) maxGaze = Math.max(maxGaze, Math.hypot(p.gx, p.gy));
    assert.equal(d.expression, '', 'nothing played over his speech');
  }
  assert.ok(maxGaze < 0.1, `gaze wandered to ${maxGaze.toFixed(2)} while speaking`);
  d.setContext({ state: 'idle', cue: 'amused' });
  d.step(t);
  assert.equal(d.expression, 'amused', 'the held cue plays when he stops');
  // Bounded: an unknown word is no expression at all, and nothing breaks.
  assert.equal(d.event('furious'), false);
  d.setContext({ state: 'idle', cue: '<script>' });
  for (const end = t + 2; t < end; t += 1 / 30) d.step(t);
});

test('demeanor: events he is told of come out as the gesture they mean', () => {
  const d = dm.createDemeanor({ random: dm.seeded(9), now: 0 });
  let t = 0;
  const run = s => { for (const end = t + s; t < end; t += 1 / 30) d.step(t); };
  d.setContext({ state: 'idle' }); run(2);
  d.setContext({ state: 'thinking', job: 'running' }); run(1);
  assert.equal(d.mood, 'working');
  d.setContext({ state: 'thinking' }); run(1);
  assert.equal(d.mood, 'thinking');
  d.setContext({ state: 'idle', job: 'done' }); run(0.1);
  assert.equal(d.expression, 'satisfied');
  run(3);
  d.setContext({ state: 'idle', job: 'failed' }); run(0.1);
  assert.equal(d.expression, 'exasperated');
  run(3);
  d.setContext({ state: 'idle', recorder: 'recording' }); run(400);
  assert.equal(d.mood, 'secretary', 'a meeting being recorded: no boredom, no fuss');
  d.setContext({ state: 'offline' }); run(1);
  assert.equal(d.mood, 'away');
});

/* ── crew: Old Man Doug's acquisitions, and PhotoLab ────────────────────── */

const crewAcq = (name) => crew.acqView(CREW.acq[name], CREW.now);
const crewLab = (name) => crew.labView(CREW.lab[name][0], CREW.lab[name][1], CREW.now);
const crewRow = (v, k) => (v.rows.filter(r => r.k === k)[0] || {}).v;
const crewTiles = (v) => v.meters.map(m => m.v == null ? '—' : m.v + ' ' + m.u);

test('crew: a deck that does not know Old Man Doug shows nothing for him', () => {
  assert.equal(crew.acqView(undefined, CREW.now), null);
  assert.equal(crew.acqView(null, CREW.now), null);
});

test('crew: Old Man Doug idle says what he did, and how he is', () => {
  const v = crewAcq('idle');
  assert.deepEqual([v.name, v.title, v.pill, v.says, v.bad],
    ['OLD MAN DOUG', 'OLD MAN DOUG · ACQUISITIONS', { text: 'IDLE', cls: 'ok' }, 'idle · 2 done today', false]);
  assert.deepEqual(crewTiles(v), ['0 of 2 jobs', '0 jobs', '2 jobs', '0 jobs', '10 so far', '3 %']);
  assert.deepEqual(v.rows.map(r => r.k), ['now', 'last day', 'last job', 'lookups', 'watches', 'workers', 'laptop', 'drives']);
  assert.equal(crewRow(v, 'now'), 'nothing under way');
  assert.equal(crewRow(v, 'last day'), '2 finished · about 38 s each');
  assert.equal(crewRow(v, 'last job'), 'finished 23 m ago · took 41 s', 'the age of the reading is added to the age it gives');
  assert.equal(crewRow(v, 'lookups'), '10 searches · 1 refused · 1 failed since he began');
  assert.equal(crewRow(v, 'laptop'), 'RAM 4 % · 60 °C · battery 96 % full · up 25 h');
  assert.equal(crewRow(v, 'drives'), 'SSDs 2/2 passed · system 3 % full · recovery 1 % full');
  assert.deepEqual(v.short, v.rows.slice(0, 2), 'in a row or two: what he is doing, and the last day');
});

test('crew: a job under way is said by its kind, its stage and how long, never by what it is about', () => {
  const v = crewAcq('working');
  assert.deepEqual([v.pill, v.says], [{ text: 'WORKING', cls: 'ok' }, '2 jobs · searching']);
  assert.equal(crewRow(v, 'now'), 'research · searching · 35 s · and 1 more · a lookup for Douglas');
  assert.equal(crewRow(v, 'waiting'), '1 job · the oldest for 16 s');
  assert.equal(crewRow(v, 'watches'), '3 kept · 1 matched');
  assert.deepEqual([v.meters[0].pct, v.meters[0].us, v.meters[3].pct], [100, 'of 2', null],
    'both workers busy fills the bar; no failures, no bar');
  assert.equal(crewRow(crewAcq('one job, nothing said of it'), 'now'), '1 job', 'a kind the deck was not told is not guessed');
});

test('crew: each job he was handed has a row, by the id Douglas gives for it', () => {
  const v = crewAcq('jobs handed over');
  assert.deepEqual(v.rows.map(r => r.k), ['now', 'last day', 'waiting', 'job 3e45fcdd', 'job 91164071', 'job 0a1b2c3d',
    'job deadbeef', 'job feedface', 'lookups', 'watches', 'workers', 'laptop', 'drives'],
    'five of them, newest first, and no separate line for the last one');
  assert.equal(crewRow(v, 'now'), 'prices · reading a page · 8 s');
  assert.equal(crewRow(v, 'job 3e45fcdd'), 'prices · reading a page · 8 s', 'under way: its kind, its stage, how long');
  assert.equal(crewRow(v, 'job 91164071'), 'research · waiting 6 s');
  assert.equal(crewRow(v, 'job 0a1b2c3d'), 'prices · finished 10 m ago · took 44 s');
  assert.equal(crewRow(v, 'job deadbeef'), 'one listing · FAILED 50 m ago · took 2 s');
  assert.equal(crewRow(v, 'job feedface'), 'a comparison · finished 2 h 0 m ago · took 61 s · begun again after a restart');
  assert.deepEqual(v.rows.filter(r => r.bad).map(r => r.k), ['job deadbeef'], 'a failed job is red');
  assert.deepEqual(v.short.map(r => r.k), ['now', 'last day', 'job deadbeef']);
  // A job that is asking a shop's own API is at a stage of its own, said as that.
  const asking = crewAcq("a job asking a shop's API");
  assert.equal(asking.says, "1 job · asking a shop's API");
  assert.equal(crewRow(asking, 'now'), "prices · asking a shop's API · 8 s");
  assert.equal(crewRow(asking, 'job 3e45fcdd'), "prices · asking a shop's API · 8 s");
  const bare = crewAcq('jobs with little said of them');
  assert.deepEqual([crewRow(bare, 'job aaaaaaaa'), crewRow(bare, 'job bbbbbbbb'), crewRow(bare, 'job cccccccc')],
    ['a job · running', 'a job · cut short by a restart', 'a job · ran out of time more than 11 d ago · took 75 s'],
    'what the deck was not told is left out, not guessed');
  assert.equal(crewRow(bare, 'last job'), undefined);
  assert.equal(crewRow(crewAcq('idle'), 'last job'), 'finished 23 m ago · took 41 s', 'a collector that lists none keeps its one line');
});

test('crew: what is wrong with Old Man Doug is red, and named on his button', () => {
  const down = crewAcq('a worker down');
  assert.deepEqual([down.pill, down.says, down.bad], [{ text: 'CHECK', cls: 'bad' }, 'check', true]);
  assert.equal(crewRow(down, 'workers'), 'DOWN: shopping');
  assert.deepEqual(down.rows.filter(r => r.bad).map(r => r.k), ['last day', 'last job', 'workers']);
  assert.deepEqual(down.short.map(r => r.k), ['now', 'last day', 'last job', 'workers'], 'a wrong row is never folded away');
  assert.deepEqual([down.meters[3].v, down.meters[3].pct, down.meters[3].hot], ['2', 100, true]);
  assert.equal(crewAcq('a failed ssd').pill.text, 'CHECK');
  assert.equal(crewRow(crewAcq('a failed ssd'), 'drives'), 'SSDs 1/2 passed · 1 FAILED · system 3 % full · recovery 1 % full');
});

test('crew: a count that is not there is a dash and is said to be missing, never a zero', () => {
  const v = crewAcq('no job count');
  assert.deepEqual(crewTiles(v), ['—', '—', '—', '—', '—', '—']);
  assert.deepEqual([crewRow(v, 'now'), crewRow(v, 'jobs'), v.bad],
    ['a lookup for Douglas', 'no count: his job collector is not answering', true]);
  assert.deepEqual([crewAcq('no reading').pill.text, crewRow(crewAcq('no reading'), 'readings')],
    ['NO READING', 'none from his collector in the last minute and a half']);
  assert.deepEqual([crewRow(crewAcq('no ssh'), 'readings'), crewAcq('no ssh').bad], ['he answers, but not on ssh', true]);
  assert.deepEqual([crewAcq('offline').pill, crewRow(crewAcq('offline'), 'laptop'), crewTiles(crewAcq('offline'))[0]],
    [{ text: 'OFFLINE', cls: '' }, 'not answering · last seen 2 h 0 m ago', '—'],
    'offline: what he last reported is not shown as if it were now');
  assert.equal(crewRow(crewAcq('never seen'), 'laptop'), 'not answering');
  assert.equal(crewRow(crewAcq('an old reading'), 'reading'), '70 s old');
  assert.equal(crewRow(crewAcq('idle'), 'reading'), undefined);
  assert.equal(crewRow(crewAcq('long ago'), 'last job'), 'finished more than 11 d ago · took 41 s');
});

test('crew: the card is PhotoLab while it makes his pictures, with its live readings', () => {
  const v = crewLab('ready');
  assert.deepEqual([v.name, v.title, v.pill, v.says, v.bad],
    ['PHOTOLAB', 'PHOTOLAB · LINUX', { text: 'READY', cls: 'ok' }, 'ready · 7 %', false]);
  assert.deepEqual(crewTiles(v), ['7 %', '1.2 / 16 GB', '50 °C', '5 made'], "the deck's own reading of the card, not the worker's");
  assert.equal(v.meters[1].us, '/16G');
  assert.equal(crewRow(v, 'photolab'), 'ready to draw and edit · the model loads with the next picture');
  assert.equal(crewRow(v, 'pictures'), '5 pictures since it started');
  assert.equal(crewRow(v, 'card'), 'RTX 5060 Ti · driver 595.112.07');
  const d = crewLab('drawing');
  assert.deepEqual([d.pill.text, d.says, crewRow(d, 'photolab')], ['DRAWING', 'drawing · 7 %', 'drawing · 40 %']);
  assert.equal(crewLab('working, no job named').pill.text, 'WORKING');
  assert.equal(crewLab('loading').pill.text, 'LOADING');
  assert.deepEqual([crewLab('held for a moment').name, crewLab('held for a moment').pill.text], ['PHOTOLAB', 'HELD']);
});

test('crew: with a game on it, switched off or under a system with no picture engine, it is the eGPU', () => {
  const game = crewLab('a game has it');
  assert.deepEqual([game.title, game.pill, game.says], ['EGPU · LINUX', { text: 'IN USE', cls: 'busy' }, 'in use · 7 %']);
  assert.equal(crewRow(game, 'photolab'), 'not to be had: a game or the simulator is running (FlightSimulator.exe)');
  const win = crewLab('windows, no worker');
  assert.deepEqual([win.title, win.pill.text, win.says], ['EGPU · WINDOWS', 'NO PHOTOLAB', 'windows · 64 %']);
  assert.deepEqual(crewTiles(win), ['64 %', '57 %', '66 °C', '—'], 'the readings come under Windows too, without the worker');
  assert.equal(crewRow(win, 'photolab'), 'not running under Windows: his pictures are made on Douglas');
  assert.equal(crewLab('windows, with the worker').title, 'PHOTOLAB · WINDOWS');
  assert.deepEqual([crewLab('engine off').name, crewLab('card switched off').name], ['EGPU', 'EGPU']);
  assert.equal(crewRow(crewLab('made on Douglas instead'), 'instead'),
    'now on Douglas: a game or the simulator is running · 3 jobs done on Douglas instead in the last day');
});

test('crew: a card with no reading shows dashes and says so; a dead engine is a fault', () => {
  const stale = crewLab('a stale deck reading');
  assert.deepEqual([crewTiles(stale).slice(0, 3), crewRow(stale, 'readings'), stale.bad],
    [['—', '—', '—'], 'none from the card under Linux', true]);
  assert.deepEqual(crewTiles(crewLab('no deck reading, the worker has one')).slice(0, 3), ['17 %', '1.2 / 16 GB', '50 °C']);
  const failed = crewLab('engine failed');
  assert.deepEqual([failed.pill, crewRow(failed, 'photolab'), crewRow(failed, 'pictures')],
    [{ text: 'FAILED', cls: 'bad' }, 'its picture engine FAILED (no room)', '5 pictures since it started · its engine died 2×']);
  assert.deepEqual([crewLab('no compute').name, crewRow(crewLab('no compute'), 'photolab'), crewTiles(crewLab('no compute'))[0]],
    ['EGPU', 'not known: Douglas is not answering', '7 %'], 'the readings do not come through Douglas');
  assert.equal(crewLab('compute did not answer').bad, true);
  assert.deepEqual([crewLab('off').title, crewLab('off').pill.text, crewLab('off').says, crewRow(crewLab('off'), 'photolab')],
    ['EGPU', 'OFF', 'off', 'the workstation is off']);
  assert.deepEqual([crewLab('booting').pill.text, crewRow(crewLab('booting'), 'photolab')], ['STARTING', 'the workstation is starting']);
});

/* ── AI usage ───────────────────────────────────────────────────────────── */

test('time to a reset reads in the two coarsest units', () => {
  const now = 1_797_600_000;
  assert.equal(use.useLeft(0, now), '', 'no reset time is no countdown');
  assert.equal(use.useLeft(now - 5, now), 'now');
  assert.equal(use.useLeft(now + 20, now), '< 1 m');
  assert.equal(use.useLeft(now + 45 * 60, now), '45 m');
  assert.equal(use.useLeft(now + 5 * 3600 + 48 * 60, now), '5 h 48 m');
  assert.equal(use.useLeft(now + 29 * 3600 + 120, now), '1 d 5 h');
});

test('a reset today is a clock time, another day carries its day', () => {
  const now = new Date(2026, 11, 18, 18, 40).getTime() / 1000;      // a Friday
  assert.equal(use.useWhen(new Date(2026, 11, 18, 23, 5).getTime() / 1000, now), '23:05');
  assert.equal(use.useWhen(new Date(2026, 11, 19, 0, 26).getTime() / 1000, now), 'SAT 00:26');
  assert.equal(use.useWhen(0, now), '');
});

test('a window shows what was read, and how far the clock is through it', () => {
  const now = 1_797_600_000, week = 10080;
  const w = use.useWindow({ label: 'WEEKLY', used_pct: 68.4, window_min: week,
                            resets_at: now + week * 60 * 0.25 }, now);
  assert.equal(w.pctText, '68%');
  assert.equal(w.level, 'ok');
  assert.ok(Math.abs(w.pace - 0.75) < 1e-9, 'three quarters of the week gone');
  assert.equal(use.useWindow({ used_pct: 80, resets_at: now + 60 }, now).level, 'warn');
  assert.equal(use.useWindow({ used_pct: 95, resets_at: now + 60 }, now).level, 'bad');
  assert.equal(use.useWindow({ used_pct: 140, resets_at: now + 60 }, now).fill, 100, 'the bar stops at its end');
  assert.equal(use.useWindow({ used_pct: 12 }, now).pace, null, 'no reset time, no pace to draw');
});

test('a reading from before the reset is unknown, never zero', () => {
  const now = 1_797_600_000;
  const w = use.useWindow({ label: '5 HOUR', used_pct: 41, resets_at: now - 600, window_min: 300 }, now);
  assert.equal(w.over, true);
  assert.equal(w.pct, null);
  assert.equal(w.pctText, '—');
  assert.equal(w.level, 'none', 'and it does not colour anything');
  assert.equal(w.left, '');
});

test('a provider is live, old, or never read', () => {
  const now = 1_797_600_000;
  const win = [{ label: 'WEEKLY', used_pct: 27, resets_at: now + 9000, window_min: 10080 }];
  assert.equal(use.useProvider({ id: 'claude', ok: true, at: now - 30, windows: win, plan: 'ultra' }, now).state, 'live');
  assert.equal(use.useProvider({ id: 'claude', ok: true, at: now - use.STALE_S - 1, windows: win }, now).state, 'stale',
    'numbers past a quarter of an hour are said to be old');
  assert.equal(use.useProvider({ id: 'claude', ok: false, at: now - 30, windows: win }, now).state, 'stale',
    'and so are numbers whose last asking failed');
  const none = use.useProvider({ id: 'claude', ok: false, at: now, windows: [], note: 'no sign-in' }, now);
  assert.deepEqual([none.state, none.name, none.note], ['none', 'CLAUDE', 'no sign-in']);
  assert.equal(use.useProvider({ id: 'chatgpt', plan: 'prolite', windows: win, ok: true, at: now }, now).plan, 'PROLITE');
});

test('the DECK line names each plan by its fullest window', () => {
  const now = 1_797_600_000, at = now - 10;
  const w = (pct, left) => ({ label: 'W', used_pct: pct, resets_at: now + left, window_min: 10080 });
  const data = { providers: [
    { id: 'claude', ok: true, at, windows: [w(27, 9000), w(48, 9000), w(99, -60)] },
    { id: 'chatgpt', ok: true, at, windows: [w(84, 9000)] }] };
  assert.deepEqual(use.useSummary(data, now), { text: 'CLAUDE 48% · CHATGPT 84%', level: 'warn' },
    'a window that has reset since its reading is not the fullest: it is unknown');
  assert.deepEqual(use.useSummary({ providers: [{ id: 'claude', ok: false, windows: [] },
                                                { id: 'chatgpt', ok: true, at, windows: [w(68, 9000)] }] }, now),
    { text: 'CLAUDE — · CHATGPT 68%', level: 'ok' });
  assert.deepEqual(use.useSummary(null, now), { text: '—', level: 'none' }, 'no answer is a dash, not zero percent');
});

/* ── WALL-E ─────────────────────────────────────────────────────────────── */

const WL = (over = {}) => ({
  installed: true, name: 'WALL-E', state: 'docked', battery: 100, charging: true, docked: true, error: null,
  age_s: 212, reachable: true, trouble: null, needs_signin: false, rooms: ['Kitchen', 'Hall', 'Living Room'],
  switches: { on: true, clean: true, pause: true, dock: true, douglas: false, word: false },
  bridge: 'online', robot: 'ab12', pending: null, ...over,
});

test('WALL-E: what he is doing, his battery and how old the reading is, in words; never live', () => {
  assert.deepEqual(['docked', 'cleaning', 'paused', 'returning', 'idle', 'error', 'unknown', 'mopping'].map(s => wl.wlDoing({ state: s })),
    ['docked', 'cleaning', 'paused', 'returning to the dock', 'idle off the dock', 'stopped with an error', 'not known', 'not known']);
  assert.equal(wl.wlBattery(WL()), '100% · charging');
  assert.equal(wl.wlBattery(WL({ battery: 41.6, charging: false })), '42%');
  assert.equal(wl.wlBattery(WL({ battery: null })), 'not known', 'no number is not zero');
  assert.equal(wl.wlSuction(WL({ suction: 'eco' })), 'eco · number 0', 'the number beside the word: which is which is being checked');
  assert.equal(wl.wlSuction(WL({ suction: 'normal' })), 'normal · number 1');
  assert.equal(wl.wlSuction(WL({ suction: 'max' })), 'max · number 2');
  assert.equal(wl.wlSuction(WL()), 'not known', 'no reading is not a setting');
  assert.equal(wl.wlSuction(WL({ suction: 'constructor' })), 'constructor', 'a word that is not one of the three is shown as it came');
  assert.equal(wl.wlAge(212), 'read 3 m ago');
  assert.equal(wl.wlAge(20), 'read 20 s ago');
  assert.equal(wl.wlAge(wl.OLD_S + 60), 'read 16 m ago · OLD');
  assert.equal(wl.wlAge(undefined), 'how old is not known');
  assert.ok(![0, 5, 212, 4000].some(s => /live/i.test(wl.wlAge(s))), 'a reading is never called live');
  assert.equal(wl.wlError(WL({ error: { code: 7, text: 'Brush stuck' } })), 'Brush stuck (code 7)');
  assert.equal(wl.wlError(WL()), '');
});

test('WALL-E: unreachable is said three ways, because they fail separately', () => {
  assert.deepEqual(wl.wlReach(WL()), { kind: null, text: 'reachable', why: '' });
  const net = wl.wlReach(WL({ reachable: false, trouble: 'WALL-E has not been heard from for 15 minutes' }));
  assert.deepEqual([net.kind, net.text, net.why], ['network', 'WALL-E is off the network', 'WALL-E has not been heard from for 15 minutes']);
  assert.equal(wl.wlReach(WL({ reachable: false, trouble: 'the bridge is offline', bridge: 'offline' })).kind, 'bridge');
  assert.equal(wl.wlReach(WL({ reachable: false, trouble: 'no broker', bridge: 'no broker' })).text, 'the bridge is down (no broker)');
  const si = wl.wlReach(WL({ reachable: false, trouble: 'sign-in ended', needs_signin: true, bridge: 'auth_error' }));
  assert.deepEqual([si.kind, si.text], ['signin', 'the sign-in has ended: needs the owner to sign in again']);
  assert.equal(wl.wlReach(WL({ bridge: 'auth_error', reachable: false, trouble: 'x' })).kind, 'signin', 'the bridge refused the sign-in');
  assert.deepEqual([wl.wlSummary(WL({ needs_signin: true, reachable: false, trouble: 'x' })).text,
                    wl.wlSummary(WL({ bridge: 'offline', reachable: false, trouble: 'x' })).text,
                    wl.wlSummary(WL({ reachable: false, trouble: 'x' })).text],
    ['SIGN IN AGAIN', 'BRIDGE DOWN', 'OFF THE NETWORK']);
  assert.equal(wl.wlReach({ installed: false }), null, 'not installed is not unreachable');
});

test('WALL-E: the word beside his name, and the line on IDLE', () => {
  assert.deepEqual(wl.wlSummary(WL()), { text: 'DOCKED · 100%', cls: 'ok' });
  assert.deepEqual(wl.wlSummary(WL({ state: 'cleaning', battery: 64 })), { text: 'CLEANING · 64%', cls: 'ok' });
  assert.deepEqual(wl.wlSummary(WL({ state: 'error', error: { code: 2, text: 'Stuck' } })), { text: 'ERROR', cls: 'bad' });
  assert.deepEqual(wl.wlSummary(WL({ pending: { id: 'r1' } })), { text: 'WAITING FOR YOUR YES', cls: 'busy' });
  assert.deepEqual(wl.wlSummary({ installed: false }), { text: 'NOT INSTALLED', cls: '' }, 'quiet: nothing is wrong');
  assert.deepEqual(wl.wlSummary(null), { text: '—', cls: '' });
  assert.deepEqual(wl.wlIdleLine(WL()), { text: 'docked · 100% · charging · read 3 m ago', cls: 'up' });
  assert.deepEqual(wl.wlIdleLine({ installed: false }), { text: 'not installed', cls: '' });
  assert.equal(wl.wlIdleLine(WL({ needs_signin: true, reachable: false, trouble: 'x' })).cls, 'bad');
  assert.match(wl.wlIdleLine(WL({ pending: { id: 'r1' } })).text, /^Douglas asked for a clean · waiting for your yes/);
  assert.deepEqual([wl.wlBusy(WL()), wl.wlBusy(WL({ state: 'cleaning' })), wl.wlBusy(WL({ state: 'returning' })),
                    wl.wlBusy(WL({ pending: { id: 'r1' } })), wl.wlBusy({ installed: false, state: 'cleaning' })],
    [false, true, true, true, false], 'read quicker while he moves or a request waits');
  assert.ok(wl.BUSY_MS < wl.EVERY_MS);
});

test('WALL-E: a clean is the rooms picked in his own order, and two passes needs rooms', () => {
  const rooms = ['Kitchen', 'Hall', 'Living Room'];
  assert.deepEqual(wl.wlCleanBody(rooms, [], 1), { body: { rooms: [], passes: 1 } }, 'none picked is the whole floor');
  assert.deepEqual(wl.wlCleanBody(rooms, ['Living Room', 'Kitchen'], 1), { body: { rooms: ['Kitchen', 'Living Room'], passes: 1 } });
  assert.deepEqual(wl.wlCleanBody(rooms, ['Hall'], 2), { body: { rooms: ['Hall'], passes: 2 } });
  assert.ok(wl.wlCleanBody(rooms, [], 2).why, 'two passes of the whole floor is not asked for');
  assert.deepEqual(wl.wlCleanBody(rooms, ['Attic'], 1), { body: { rooms: [], passes: 1 } }, 'a room he does not have is never sent');
});

test('WALL-E: what came of a command, and the journal in a line', () => {
  assert.equal(wl.wlRefusal({ ok: true, started: 'clean', rooms: [], passes: 1 }), '');
  assert.equal(wl.wlRefusal({ switches: { on: true } }), '', 'a switch answers with the switches');
  assert.equal(wl.wlRefusal({ error: 'refused', why: 'Clean is switched off.' }), 'Clean is switched off.');
  assert.equal(wl.wlRefusal(null), 'node1 did not answer');
  const now = 1_797_600_000;
  assert.deepEqual(wl.wlJournalLine({ at: (now - 120) * 1000, role: 'owner', what: 'clean', rooms: ['Kitchen'], passes: 2,
                                      screen: 'panel', result: 'ok' }, now),
    { text: '2 m ago · you · clean · Kitchen · two passes · on the panel · ok', bad: false });
  assert.deepEqual(wl.wlJournalLine({ at: (now - 30) * 1000, role: 'douglas', what: 'clean', rooms: [],
                                      result: 'refused: Douglas is switched off' }, now),
    { text: '30 s ago · Douglas · clean · the whole floor · refused: Douglas is switched off', bad: true });
  assert.equal(wl.wlJournalLine({ at: (now - 5) * 1000, role: 'owner', what: 'switch', switch: 'word', after: true,
                                  result: 'ok' }, now).text, '5 s ago · you · switch · A clean goes on my word on · ok');
});

/* A stand-in page, enough of one for the card and the hold. Every
   innerHTML written that is not '' is kept, so that a test can say no
   words from the account were ever put on the page as markup. */
function walleDoc() {
  const markup = [];
  class El {
    constructor(tag) {
      this.tag = tag; this.children = []; this.hidden = false; this.disabled = false; this.textContent = '';
      this.attrs = {}; this.on = {}; this.cls = new Set(); this.style = {}; this.dataset = {};
      const own = this;
      this.classList = {
        add: (...c) => c.forEach(x => own.cls.add(x)), remove: c => own.cls.delete(c), contains: c => own.cls.has(c),
        toggle: (c, want) => { (want ? own.cls.add(c) : own.cls.delete(c)); return !!want; },
      };
    }
    get className() { return [...this.cls].join(' '); }
    set className(v) { this.cls = new Set(String(v).split(/\s+/).filter(Boolean)); }
    set innerHTML(v) { if (v) markup.push(v); this.children = []; }
    appendChild(e) { this.children.push(e); return e; }
    addEventListener(t, f) { (this.on[t] = this.on[t] || []).push(f); }
    setAttribute(k, v) { this.attrs[k] = String(v); }
    fire(t) { (this.on[t] || []).forEach(f => f({ preventDefault() {} })); }
    click() { if (!this.disabled) this.fire('click'); }
    all() { return this.children.flatMap(c => [c, ...c.all()]); }
    querySelector(sel) { return this.all().find(e => e.cls.has(sel.replace(/^\./, ''))) || null; }
    get text() { return this.textContent + this.children.map(c => c.text).join(''); }
  }
  return { createElement: t => new El(t), markup };
}

/* A hold, held to the end: the clock moves on past it at the first frame. */
function hold(b) {
  let clock = 0;
  const was = [globalThis.requestAnimationFrame, globalThis.cancelAnimationFrame, performance.now];
  globalThis.requestAnimationFrame = f => { clock += 5000; f(); return 0; };
  globalThis.cancelAnimationFrame = () => {};
  performance.now = () => clock;
  try { b.fire('pointerdown'); } finally {
    [globalThis.requestAnimationFrame, globalThis.cancelAnimationFrame] = was;
    performance.now = was[2];
  }
}

function walleRig(reading, replies = {}) {
  const doc = globalThis.document = walleDoc();
  const host = doc.createElement('div'), count = doc.createElement('small'), posts = [];
  let now = reading;
  const view = wl.walleView(host, {
    count, countClass: 'ntc-n',
    get: p => ({ then: f => f(p === '/api/walle' ? now : { journal: replies.journal || [] }) }),
    post: (p, body) => { posts.push([p, body]); return { then: f => f(p in replies ? replies[p] : { ok: true }) }; },
  });
  const all = () => host.all();
  const by = c => all().find(e => e.cls.has(c));
  const btn = t => all().find(e => e.tag === 'button' && e.text === t);
  const row = k => { const r = by('wl-rows').children.find(d => d.children[0].textContent === k); return r && r.children[1]; };
  return { doc, host, count, posts, view, all, by, btn, row, set: r => { now = r; },
           done: () => { view.close(); delete globalThis.document; } };
}

test('WALL-E card: each state from a reading, with his battery, the error in words and how old it is', () => {
  const rig = walleRig(null);
  try {
    for (const [state, words] of [['docked', 'docked'], ['cleaning', 'cleaning'], ['paused', 'paused'],
                                  ['returning', 'returning to the dock'], ['idle', 'idle off the dock']]) {
      rig.view.paint(WL({ state }));
      assert.equal(rig.row('doing').textContent, words, state);
      assert.equal(rig.by('wl-head').children[1].textContent, words.toUpperCase());
    }
    rig.view.paint(WL({ state: 'error', battery: 37, charging: false, error: { code: 7, text: 'Brush is stuck' }, age_s: 40 }));
    assert.deepEqual([rig.row('doing').textContent, rig.row('battery').textContent, rig.row('error').textContent,
                      rig.row('error').cls.has('bad'), rig.row('reading').textContent, rig.count.textContent, rig.count.className],
      ['stopped with an error', '37%', 'Brush is stuck (code 7)', true, 'read 40 s ago', 'ERROR', 'ntc-n bad']);
    rig.view.paint(WL());
    assert.deepEqual([rig.row('battery').textContent, rig.row('error').textContent, rig.row('reachable').textContent,
                      rig.row('reading').textContent], ['100% · charging', 'none', 'reachable', 'read 3 m ago']);
    assert.ok(!/live/i.test(rig.host.text), 'nothing on the card calls a reading live');
  } finally { rig.done(); }
});

test('WALL-E card: off the network, the bridge down and the sign-in ended are three different lines', () => {
  const rig = walleRig(null);
  try {
    rig.view.paint(WL({ reachable: false, trouble: 'not heard from for 15 minutes' }));
    assert.equal(rig.row('reachable').textContent, 'WALL-E is off the network · not heard from for 15 minutes');
    assert.ok(rig.row('reachable').cls.has('bad'));
    rig.view.paint(WL({ reachable: false, trouble: 'the bridge is not running', bridge: 'offline' }));
    assert.equal(rig.row('reachable').textContent, 'the bridge is down · the bridge is not running');
    rig.view.paint(WL({ reachable: false, trouble: 'SharkNinja refused the sign-in', bridge: 'auth_error', needs_signin: true }));
    assert.equal(rig.row('reachable').textContent,
      'the sign-in has ended: needs the owner to sign in again · SharkNinja refused the sign-in');
    assert.equal(rig.count.textContent, 'SIGN IN AGAIN');
  } finally { rig.done(); }
});

test('WALL-E card: not installed is quiet, with no controls', () => {
  const rig = walleRig(null);
  try {
    rig.view.paint({ installed: false });
    const shown = rig.host.children.filter(e => !e.hidden);
    assert.deepEqual(shown.map(e => e.textContent), ['WALL-E is not installed on node1.']);
    assert.deepEqual([rig.count.textContent, rig.count.className], ['NOT INSTALLED', 'ntc-n']);
    assert.ok(rig.by('wl-ctl').hidden && rig.by('wl-sw').hidden && rig.by('wl-ask').hidden, 'no rooms, no CLEAN, no switches');
    rig.view.paint(null);
    assert.equal(rig.host.children.find(e => !e.hidden).textContent, 'node1 did not answer.');
    // His gateway not answering, as deck-api passes it on: not a reading, and never "reachable".
    rig.view.paint({ error: 'refused', why: 'WALL-E\'s gateway did not answer (TimeoutError)', installed: true });
    assert.deepEqual([rig.host.children.filter(e => !e.hidden).map(e => e.textContent), rig.count.textContent, rig.count.className],
      [['WALL-E could not be read: WALL-E\'s gateway did not answer (TimeoutError)'], 'NO READING', 'ntc-n bad']);
    assert.equal(wl.wlIdleLine({ error: 'refused', why: 'no gateway', installed: true }).cls, 'bad');
    assert.equal(wl.wlBusy({ error: 'refused', why: 'x', installed: true, state: 'cleaning' }), false);
  } finally { rig.done(); }
});

test('WALL-E card: a room name with markup in it is shown as text, never as markup or in an attribute', () => {
  const bad = '<img src=x onerror="alert(1)">Den';
  const rig = walleRig(null, { journal: [{ at: Date.now(), role: 'douglas', what: 'asked', rooms: [bad], words: bad, result: 'waiting: <b>x</b>' }] });
  try {
    rig.view.paint(WL({ rooms: ['Kitchen', bad], error: { code: 1, text: '<script>x</script>' },
                        pending: { id: 'r9', rooms: [bad], passes: 1, line: 'voice', words: 'clean the ' + bad, why: '<i>w</i>', left_s: 100 } }));
    rig.btn('THE JOURNAL').click();
    const chip = rig.all().find(e => e.cls.has('wl-chip') && e.textContent === bad);
    assert.ok(chip, 'the chip carries the name as its text');
    assert.equal(rig.by('wl-words').textContent, '“clean the ' + bad + '”', 'the owner\'s words, quoted, as text');
    assert.ok(rig.by('cam-j').textContent.includes(bad), 'and the journal');
    assert.deepEqual(rig.doc.markup, [], 'nothing was ever written as markup');
    assert.ok(!rig.all().some(e => Object.values(e.attrs).some(v => /<|Den|script/.test(v))), 'nor into an attribute');
  } finally { rig.done(); }
});

test('WALL-E card: rooms picked build the clean, held to start; a touch on CLEAN sends nothing', () => {
  const rig = walleRig(WL());
  try {
    rig.view.paint(WL());
    const clean = rig.all().find(e => e.attrs['aria-label'] === 'hold to start a clean');
    clean.click();
    assert.deepEqual(rig.posts, [], 'CLEAN is held, not tapped');
    hold(clean);
    assert.deepEqual(rig.posts.pop(), ['/api/walle/clean', { rooms: [], passes: 1 }], 'none picked: the whole floor');
    rig.btn('Living Room').click();
    rig.btn('Kitchen').click();
    assert.equal(rig.by('wl-plan').textContent, 'Will clean Kitchen, Living Room · one pass');
    hold(clean);
    assert.deepEqual(rig.posts.pop(), ['/api/walle/clean', { rooms: ['Kitchen', 'Living Room'], passes: 1 }],
      'in his own order, not the order they were touched');
    assert.match(rig.by('wl-ctl').children.find(e => e.cls.has('mem-note')).textContent, /^Sent: clean Kitchen, Living Room\./);
    rig.view.paint(WL({ age_s: 30 }));
    hold(clean);
    assert.deepEqual(rig.posts.pop()[1].rooms, ['Kitchen', 'Living Room'], 'a new reading keeps what was picked');
    const dock = rig.all().find(e => e.attrs['aria-label'] === 'hold to send WALL-E to the dock');
    dock.click();
    assert.deepEqual(rig.posts, [], 'DOCK is held too');
    hold(dock);
    rig.btn('PAUSE').click();
    assert.deepEqual(rig.posts, [['/api/walle/dock', {}], ['/api/walle/pause', {}]], 'PAUSE stops him, and is a touch');
  } finally { rig.done(); }
});

test('WALL-E card: two passes needs rooms', () => {
  const rig = walleRig(WL());
  try {
    rig.view.paint(WL());
    const two = rig.btn('TWO PASSES'), clean = rig.all().find(e => e.attrs['aria-label'] === 'hold to start a clean');
    assert.equal(two.disabled, true, 'with no room picked there is no second pass to choose');
    rig.btn('Hall').click();
    assert.equal(two.disabled, false);
    two.click();
    assert.equal(rig.by('wl-plan').textContent, 'Will clean Hall · two passes');
    hold(clean);
    assert.deepEqual(rig.posts.pop(), ['/api/walle/clean', { rooms: ['Hall'], passes: 2 }]);
    rig.btn('Hall').click();
    assert.deepEqual([two.disabled, rig.by('wl-plan').textContent], [true, 'Will clean the whole floor · one pass'],
      'the last room unpicked: back to one pass');
    hold(clean);
    assert.deepEqual(rig.posts.pop(), ['/api/walle/clean', { rooms: [], passes: 1 }]);
  } finally { rig.done(); }
});

test('WALL-E card: a refusal says why, in the gateway\'s words; a switch off is said before it is pressed', () => {
  const rig = walleRig(WL(), { '/api/walle/pause': { error: 'refused', why: 'He is docked: there is nothing to pause.' } });
  try {
    rig.view.paint(WL());
    rig.btn('PAUSE').click();
    const note = rig.by('wl-ctl').children.find(e => e.cls.has('mem-note'));
    assert.deepEqual([note.textContent, note.cls.has('bad')], ['Not sent: He is docked: there is nothing to pause.', true]);
    rig.view.paint(WL({ switches: { on: true, clean: false, pause: true, dock: false, douglas: false, word: false } }));
    assert.equal(rig.by('wl-off').textContent, 'Switched off below: Clean, Dock.');
    assert.deepEqual([rig.all().find(e => e.attrs['aria-label'] === 'hold to start a clean').disabled, rig.btn('PAUSE').disabled],
      [true, false]);
    rig.view.paint(WL({ switches: { on: false, clean: true, pause: true, dock: true, douglas: false, word: false } }));
    assert.equal(rig.by('wl-off').textContent, 'WALL-E is switched off below: nothing can be sent to him.');
    assert.equal(rig.btn('PAUSE').disabled, true);
  } finally { rig.done(); }
});

test('WALL-E card: a clean Douglas asked for shows what, his words and why, and APPROVE and DENY send its id', () => {
  const rig = walleRig(WL());
  try {
    const p = { id: 'req-7f3a', rooms: ['Living Room'], passes: 2, line: 'voice', words: 'clean the living room twice',
                why: 'two passes were not in your words', left_s: 142 };
    rig.set(WL({ pending: p }));                 // still waiting when it is read again after APPROVE
    rig.view.paint(WL({ pending: p }));
    const ask = rig.by('wl-ask');
    assert.equal(ask.hidden, false);
    assert.deepEqual([rig.by('apv-h').textContent, rig.by('apv-t').textContent, rig.by('wl-words').textContent],
      ['DOUGLAS ASKED FOR A CLEAN · WAITING FOR YOUR YES', 'Clean Living Room · two passes', '“clean the living room twice”']);
    assert.ok(ask.children.some(e => e.textContent === 'WHY IT WAITS · two passes were not in your words'));
    assert.ok(ask.children.some(e => e.textContent === 'YOUR WORDS · on the voice line'));
    assert.match(rig.by('apv-u').textContent, /^14[12] s left$/);
    assert.equal(rig.count.textContent, 'WAITING FOR YOUR YES');
    const approve = ask.all().find(e => e.attrs['aria-label'] === 'hold to approve the clean Douglas asked for');
    approve.click();
    assert.deepEqual(rig.posts, [], 'APPROVE is held');
    hold(approve);
    rig.btn('DENY').click();
    assert.deepEqual(rig.posts, [['/api/walle/yes', { id: 'req-7f3a' }], ['/api/walle/no', { id: 'req-7f3a' }]]);
    rig.view.paint(WL({ pending: { ...p, left_s: 0 } }));
    assert.deepEqual([rig.by('apv-u').textContent, approve.disabled], ['no longer waiting', true]);
    rig.view.paint(WL());
    assert.equal(ask.hidden, true, 'answered or gone: nothing waits');
  } finally { rig.done(); }
});

test('WALL-E card: the switches send {name, on}: a touch switches off, a hold switches on', () => {
  const rig = walleRig(WL());
  try {
    rig.view.paint(WL());
    const rows = rig.by('wl-sw').children;
    assert.deepEqual(rows.map(r => r.children[0].children[0].textContent),
      ['WALL-E', 'Clean', 'Pause', 'Dock', 'Douglas may ask', 'A clean goes on my word']);
    rig.all().find(e => e.attrs['aria-label'] === 'switch WALL-E off').click();
    const on = rig.all().find(e => e.attrs['aria-label'] === 'hold to switch Douglas may ask on');
    on.click();
    assert.equal(rig.posts.length, 1, 'switching on is not a touch');
    hold(on);
    hold(rig.all().find(e => e.attrs['aria-label'] === 'hold to switch A clean goes on my word on'));
    assert.deepEqual(rig.posts, [['/api/walle/switch', { name: 'on', on: false }],
                                 ['/api/walle/switch', { name: 'douglas', on: true }],
                                 ['/api/walle/switch', { name: 'word', on: true }]]);
    rig.view.paint(WL({ switches: { on: false, clean: false, pause: false, dock: false, douglas: false, word: false } }));
    assert.ok(rig.by('wl-sw').children.every(r => r.cls.has('off')), 'everything off until switched on');
  } finally { rig.done(); }
});

test('WALL-E card: the journal is read when it is opened', () => {
  const at = Date.now() - 60000;
  const rig = walleRig(WL(), { journal: [{ at, role: 'owner', what: 'dock', screen: 'phone', result: 'ok' },
                                          { at, role: 'douglas', what: 'clean', rooms: ['Hall'], result: 'refused: Clean is switched off' }] });
  try {
    rig.view.paint(WL());
    assert.equal(rig.by('wl-journal').hidden, true);
    rig.btn('THE JOURNAL').click();
    const lines = rig.by('wl-journal').children;
    assert.deepEqual(lines.map(l => l.textContent), ['60 s ago · you · dock · on the phone · ok',
                                                     '60 s ago · Douglas · clean · Hall · refused: Clean is switched off']);
    assert.ok(lines[1].cls.has('bad'));
  } finally { rig.done(); }
});

test('WALL-E: the view writes no markup but the fixed line on IDLE', () => {
  const src = readFileSync(path.join(UI, 'walle.js'), 'utf8');
  const writes = src.match(/innerHTML\s*=\s*[^;]+/g);
  assert.deepEqual(writes.filter(w => !/=\s*''$/.test(w)), ["innerHTML = '<i></i><b>wall-e</b><span></span>'"]);
});

/* ── DougBeacon: the lamp's card ────────────────────────────────────────── */

const LAMP = (more = {}) => Object.assign({
  installed: true, up: true, ok: true, now: 1_800_000_100, mode: 'runtime', testing: false, override: null,
  wanted: { state: 'thinking', why: 'word' }, runtime: { state: 'thinking', why: 'word' },
  showing: { state: 'thinking', why: 'word', mode: 'runtime', since: 1_800_000_090,
             look: { on: true, color: [0, 60, 255], brightness: 60, motion: 'breathe' } },
  lamp: { online: true, last_ok: 1_800_000_098, last_error: '', firmware: '17.0.0', leds: 110, signal_pct: 96, retry_in_s: 0 },
  douglas: { reach: 'ok', last_ok: 1_800_000_099, word: 'thinking', recording: '', pending: false, job: '', editor: false },
  reasons: { word: "his pipeline's word", recording: 'a meeting is being recorded', silent: 'Douglas did not answer',
             pending: 'something of his waits for a yes' },
  states: ['idle', 'thinking'], motions: ['steady', 'breathe'], journal: [],
  settings: { brightness: 100, quiet_now: false, quiet: { on: false, from: '22:00', to: '07:00', max: 15 },
              map: { idle: { color: [0, 200, 255], brightness: 12, motion: 'steady', changed: false } } },
}, more);

test('the lamp card says what is shown, why, and who decides', () => {
  const now = 1_800_000_100;
  let h = bcn.beaconHead(LAMP(), now);
  assert.deepEqual([h.title, h.cls, h.count, h.color], ['THINKING', 'ok', 'THINKING', '#003cff']);
  assert.match(h.sub, /his pipeline's word · following Douglas/);

  h = bcn.beaconHead(LAMP({ wanted: { state: 'error', why: 'silent' }, runtime: { state: 'error', why: 'silent' },
    showing: { state: 'error', why: 'silent', mode: 'runtime', look: { on: true, color: [255, 0, 0] } } }), now);
  assert.deepEqual([h.title, h.cls], ['ERROR', 'bad'], 'red on the lamp is red on the card');
  assert.match(h.sub, /Douglas did not answer/);

  const byHand = LAMP({ mode: 'manual', wanted: { state: 'speaking', why: 'manual' },
    override: { kind: 'state', state: 'speaking', set: now - 60, until: now + 29 * 60 },
    showing: { state: 'speaking', why: 'manual', mode: 'manual', look: { on: true, color: [255, 170, 90] } } });
  h = bcn.beaconHead(byHand, now);
  assert.deepEqual([h.title, h.cls, h.count], ['SET BY HAND: SPEAKING', 'busy', 'BY HAND']);
  assert.match(h.sub, /follows Douglas again in 29 min/, 'when it ends is always said');
  assert.match(h.sub, /Douglas: THINKING/, 'what he is doing is still said under what was set');

  h = bcn.beaconHead(LAMP({ mode: 'manual', wanted: { state: 'off', why: 'manual' },
    override: { kind: 'off', until: now + 600 }, showing: { state: 'off', mode: 'manual', look: { on: false } } }), now);
  assert.deepEqual([h.title, h.count, h.color], ['SET BY HAND: OFF', 'OFF', ''], 'a lamp that is off has no colour');

  h = bcn.beaconHead(LAMP({ mode: 'lamp', wanted: { state: '', why: 'lamp' }, override: { kind: 'lamp', until: now + 3600 },
    showing: { state: '', why: 'lamp', mode: 'lamp', look: null } }), now);
  assert.deepEqual([h.title, h.count, h.color], ['LEFT TO ITS OWN PAGE', 'OWN PAGE', '']);
  assert.match(h.sub, /nothing is sent to it for another 60 min/);

  h = bcn.beaconHead(LAMP({ mode: 'test', testing: true, wanted: { state: 'approval', why: 'test' } }), now);
  assert.deepEqual([h.title, h.count], ['TEST: APPROVAL', 'TEST']);

  h = bcn.beaconHead(LAMP({ mode: 'starting', wanted: { state: '', why: '' }, runtime: { state: '', why: '' }, showing: null }), now);
  assert.equal(h.title, 'STARTING');
});

test('a lamp or a service that is away is never drawn as a state', () => {
  const now = 1_800_000_100;
  let h = bcn.beaconHead(LAMP({ lamp: { online: false, last_ok: now - 400, last_error: 'timeout', retry_in_s: 7.2 } }), now);
  assert.deepEqual([h.cls, h.count, h.color], ['bad', 'NO LAMP', ''], 'no colour is claimed for a lamp that did not answer');
  assert.match(h.sub, /the lamp is not answering, so it does not show this/);
  assert.equal(h.title, 'THINKING', 'what it would show is still said');

  h = bcn.beaconHead(LAMP({ wanted: { state: 'speaking', why: 'word' } }), now);
  assert.match(h.sub, /^not on the lamp yet/, 'wanted and shown differ: said, not smoothed over');

  assert.deepEqual(bcn.beaconHead(null, now).title, 'NO ANSWER');
  h = bcn.beaconHead({ installed: false, up: false, message: 'DougBeacon is not installed on node1 (dougbeacon/setup.sh)' }, now);
  assert.deepEqual([h.title, h.count], ['NOT INSTALLED', '—']);
  h = bcn.beaconHead({ installed: true, up: false, message: 'DougBeacon did not answer' }, now);
  assert.deepEqual([h.title, h.cls, h.count], ['NOT ANSWERING', 'bad', 'DOWN']);

  let l = bcn.lampLine(LAMP(), now);
  assert.deepEqual(l, { text: 'answering · last 2 s ago · WLED 17.0.0 · 110 LEDs · Wi-Fi 96 %', bad: false });
  l = bcn.lampLine(LAMP({ lamp: { online: false, last_ok: now - 400, last_error: 'timeout', retry_in_s: 7.2 } }), now);
  assert.deepEqual(l, { text: 'NOT ANSWERING: no answer in time · last answered 6 m ago · next try in 8 s', bad: true });
  l = bcn.lampLine(LAMP({ lamp: { online: false, last_ok: 0, last_error: 'refused' } }), now);
  assert.match(l.text, /last answered never/, 'never is said, not a date in 1970');
  assert.deepEqual(bcn.lampLine({ installed: true, up: false }, now), { text: '', bad: false });

  assert.deepEqual(bcn.douglasLine(LAMP(), now), { text: 'thinking', bad: false });
  assert.deepEqual(bcn.douglasLine(LAMP({ douglas: { reach: 'ok', word: 'idle', recording: 'paused', pending: true,
    job: 'running', editor: true } }), now),
    { text: 'idle · recording paused · waiting for a yes · job running · work at his editor', bad: false });
  assert.deepEqual(bcn.douglasLine(LAMP({ douglas: { reach: 'lost', last_ok: now - 45, word: 'thinking' } }), now),
    { text: 'NOT ANSWERING · last read 45 s ago', bad: true }, 'his last word is not repeated as if it still held');
});

test('what is typed for a colour or a time is taken or refused, never guessed', () => {
  assert.deepEqual(bcn.parseColor('#00c8ff'), [0, 200, 255]);
  assert.deepEqual(bcn.parseColor('00C8FF'), [0, 200, 255], 'the panel keyboard has no #');
  assert.deepEqual(bcn.parseColor(' 0cf '), [0, 204, 255]);
  assert.deepEqual(bcn.parseColor('0, 200, 255'), [0, 200, 255]);
  assert.deepEqual(bcn.parseColor('0 200 255'), [0, 200, 255]);
  for (const bad of ['', 'red', '#12', '12345', '0,200', '0,200,256', '0,200,255,1', 'gggggg', null, undefined, '-1,0,0']) {
    assert.equal(bcn.parseColor(bad), null, String(bad));
  }
  assert.equal(bcn.hex([0, 200, 255]), '#00c8ff');
  for (const bad of [null, [1, 2], [1, 2, 300], ['a', 1, 2], [1, 2, -1], 'red']) assert.equal(bcn.hex(bad), '', String(bad));
  assert.deepEqual(bcn.parseColor(bcn.hex([18, 52, 86])), [18, 52, 86], 'there and back');

  assert.equal(bcn.parseClock('22:00'), '22:00');
  assert.equal(bcn.parseClock('7'), '07:00');
  assert.equal(bcn.parseClock('7:30'), '07:30');
  assert.equal(bcn.parseClock('0730'), '07:30', 'the panel keyboard has no colon');
  assert.equal(bcn.parseClock('22.15'), '22:15');
  assert.equal(bcn.parseClock('0'), '00:00');
  for (const bad of ['', '24', '24:00', '7:60', 'noon', '7:3', '-1', '12:00:00', null]) {
    assert.equal(bcn.parseClock(bad), null, String(bad));
  }
});

test('brightness steps stay on the ladder and inside what the service takes', () => {
  assert.equal(bcn.stepPct(100, 1), 100);
  assert.equal(bcn.stepPct(100, -1), 90);
  assert.equal(bcn.stepPct(10, -1), 5);
  assert.equal(bcn.stepPct(5, -1), 5, 'never under the floor');
  assert.equal(bcn.stepPct(12, 1), 20, 'a level off the ladder steps onto it');
  assert.equal(bcn.stepPct(12, -1), 10);
  assert.equal(bcn.stepPct(5, -1, 1), 1, 'quiet hours may go down to 1');
  assert.equal(bcn.stepPct(1, 1, 1), 5);
  assert.equal(bcn.stepPct(undefined, -1), 90, 'no reading is taken as full, not as zero');
  let b = 100;
  const seen = [];
  for (let i = 0; i < 20; i++) { b = bcn.stepPct(b, -1); seen.push(b); }
  assert.ok(seen.every(x => x >= 5 && x <= 100) && seen[seen.length - 1] === 5);
  assert.deepEqual(bcn.SPANS.map(bcn.spanSaid), ['15 MIN', '30 MIN', '1 H', '4 H', '12 H']);
  assert.ok(bcn.SPANS.every(m => m >= 1 && m <= 1440), 'every length on offer is one the service takes');
});

test('the lamp card is redrawn for a change and not for the clock', () => {
  const a = LAMP(), b = LAMP({ now: 1_800_000_160 });
  b.lamp = Object.assign({}, a.lamp, { last_ok: 1_800_000_159, retry_in_s: 3 });
  b.douglas = Object.assign({}, a.douglas, { last_ok: 1_800_000_159 });
  assert.equal(bcn.beaconKey(a), bcn.beaconKey(b), 'a minute later, nothing else changed: a hold under way is left alone');
  assert.notEqual(bcn.beaconKey(a), bcn.beaconKey(LAMP({ wanted: { state: 'idle', why: 'word' } })));
  assert.notEqual(bcn.beaconKey(a), bcn.beaconKey(LAMP({ mode: 'manual' })));
  assert.notEqual(bcn.beaconKey(a), bcn.beaconKey(LAMP({ lamp: { online: false } })));
  const s = JSON.parse(JSON.stringify(a.settings));
  s.brightness = 90;
  assert.notEqual(bcn.beaconKey(a), bcn.beaconKey(LAMP({ settings: s })));
  assert.notEqual(bcn.beaconKey(null), bcn.beaconKey({ installed: true, up: false }));
  assert.equal(bcn.quietSaid({ on: true, from: '22:00', to: '07:00', max: 15 }, true), '22:00 to 07:00, at most 15 % · in force now');
  assert.equal(bcn.quietSaid({ on: false, from: '22:00', to: '07:00', max: 15 }, false), 'off (22:00 to 07:00)');
});

test('the lamp has a line in the fleet only where it is installed', () => {
  const now = 1_800_000_100;
  assert.equal(fleet.beaconLine(undefined, now), null, 'no lamp in the fleet is no row');
  assert.equal(fleet.beaconLine({ id: 'douglas', up: true }, now), null);
  assert.deepEqual(fleet.beaconLine({ id: 'dougbeacon', up: true, state: 'thinking', doors: { service: true, lamp: true } }, now),
    { text: 'showing thinking', up: true });
  assert.deepEqual(fleet.beaconLine({ id: 'dougbeacon', up: true, state: '' }, now), { text: 'up', up: true });
  assert.deepEqual(fleet.beaconLine({ id: 'dougbeacon', up: false, seen: now - 300, doors: { service: true, lamp: false } }, now),
    { text: 'lamp not answering · seen 5 m', up: false });
  assert.deepEqual(fleet.beaconLine({ id: 'dougbeacon', up: false, seen: null, doors: { service: false, lamp: false } }, now),
    { text: 'its service is down', up: false });
  assert.deepEqual(fleet.machineLine({ id: 'dougbeacon', up: true, state: 'thinking' }, now), { text: '', bad: false },
    'it reports nothing of a machine, and none is invented');
});

if (failures.length) {
  console.error(`FAIL: deck-ui pure logic (${failures.length} of ${passed + failures.length})`);
  failures.forEach(f => console.error('  - ' + f));
  process.exit(1);
}
console.log(`deck-ui pure logic tests passed (${passed} assertions groups)`);
