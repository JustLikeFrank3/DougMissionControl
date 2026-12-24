/* fleet.js — what a machine reports, in the few words a screen has room for.

   Pure: no DOM and no clock of its own, so all of it runs in node. The
   readings come from /api/fleet (and, for Douglas, from /api/douglas); this
   only words them. The rule is the panel's rule: a reading that is not there
   is left out or shown as a dash, never as a zero, and a reading that has
   gone stale says how old it is. */

import { fmtAgo } from './format.js';

var STALE_S = 90;

/** How full a disk is, as a whole percentage, or null when it does not say. */
export function diskPct(d) {
  if (!d || !d.total_bytes || d.used_bytes == null) return null;
  return Math.round(100 * d.used_bytes / d.total_bytes);
}

/**
 * A machine's services in a phrase, and whether anything is wrong.
 * `units` is null when the machine could not be asked, which is not the
 * same as having none. A service that is switched off on purpose is not
 * down, and is not counted as one that should be running.
 */
export function servicesLine(units) {
  if (units == null) return { text: 'services not readable', bad: false, known: false };
  units = units.filter(function (u) { return u && u.unit; });
  if (!units.length) return { text: '', bad: false, known: true };
  var off = units.filter(function (u) {
    return u.state === 'inactive' && (u.enabled === 'disabled' || u.enabled === 'masked');
  });
  var down = units.filter(function (u) { return u.state !== 'active' && off.indexOf(u) < 0; });
  var up = units.filter(function (u) { return u.state === 'active'; });
  var again = units.filter(function (u) { return u.restarts > 0; });
  var text = up.length + ' of ' + (units.length - off.length) + ' services up';
  if (down.length) text += ' · DOWN: ' + down.map(function (u) { return u.unit; }).join(', ');
  if (again.length) {
    text += ' · restarted: ' + again.map(function (u) { return u.unit + ' ' + u.restarts + '×'; }).join(', ');
  }
  if (off.length) text += ' · off: ' + off.map(function (u) { return u.unit; }).join(', ');
  return { text: text, bad: down.length > 0, known: true };
}

/**
 * What one machine of /api/fleet reports, in a line: { text, bad }.
 * Empty text for a machine that reports nothing about itself.
 */
export function machineLine(m, now) {
  if (!m || !m.up) return { text: '', bad: false };
  var r = m.reports || {}, host = r.host || r, bits = [];
  function add(v, unit, lead) { if (v != null && isFinite(v)) bits.push((lead || '') + Math.round(v) + unit); }
  if (m.id === 'dougacq') {
    add(r.memory_pct, '%', 'RAM ');
    add(r.battery_pct, '%', 'battery ');
    add(r.ssd_ok, '/2 SSDs passed');
    if (r.ssd_failed) add(r.ssd_failed, ' failed');
    if (r.recovery) bits.push('recovery');
    if (r.research) bits.push('research');
  } else if (m.id === 'dougsilentpartner') {
    add(r.raw_tb, ' TB raw');
    add(r.drive_c, ' °C', 'max ');
    add(r.testing, ' testing');
    if (r.warnings) add(r.warnings, r.warnings === 1 ? ' SMART warning' : ' SMART warnings');
    if (r.test_errors) add(r.test_errors, r.test_errors === 1 ? ' test error' : ' test errors');
    if (r.skipped) add(r.skipped, ' skipped');
    if (r.degraded) bits.push('degraded');
  }
  add(host.temp_c, ' °C');
  add(host.power_w, ' W');
  add(r.gpu_temp_c, ' °C', 'GPU ');
  add(r.gpu_util_pct, ' %', 'GPU ');
  if (host.load != null && isFinite(host.load)) bits.push('load ' + Number(host.load).toFixed(2));
  var disk = r.disk || (r.disks && r.disks[0]);
  add(diskPct(disk), ' %', 'disk ');
  var svc = 'services' in m ? servicesLine(m.services) : { text: '', bad: false };
  if (svc.text) bits.push(svc.text);
  if (m.as_of && now - m.as_of > STALE_S && bits.length) bits.push(fmtAgo(m.as_of, now) + ' old');
  return { text: bits.join(' · '), bad: svc.bad || !!(r.ssd_failed || r.degraded || r.test_errors || r.warnings || r.skipped) };
}

/**
 * The lamp's line of /api/fleet in a few words: { text, up }. null when the
 * fleet has no lamp (it is not installed). What it shows is the one word
 * its service gave; a lamp that is away says which half is away.
 */
export function beaconLine(m, now) {
  if (!m || m.id !== 'dougbeacon') return null;
  var doors = m.doors || {};
  if (m.up) return { text: m.state ? 'showing ' + m.state : 'up', up: true };
  return { text: (doors.service ? 'lamp not answering' : 'its service is down') +
    (m.seen ? ' · seen ' + fmtAgo(m.seen, now) : ''), up: false };
}

/* ── the workstation's card ─────────────────────────────────────────────── */

/* Why the card is not doing something, said the way a person would. The
   words on the left are douglas-gpu's own (its contract) and what
   douglas-compute writes on a job; one this does not know is shown as it
   came, which is better than hiding it. */
var CARD_WHY = {
  shut: 'switched off on the workstation, for the system it is in',
  yield: 'a game or the simulator is running',
  foreign: 'something else is using it',
  face: 'his face is being drawn',
  hold: 'someone is talking to him',
  listening: 'kept free for whoever is talking to him',
  busy: 'busy with other work',
  away: 'the workstation is not answering',
  'no engine': 'no engine for it there',
  'no room': 'not enough memory free on it',
  'too large': 'too large for it',
  engine: 'its engine did not start',
  'switched off': 'its engine is switched off',
  'private': 'marked private',
  'the card is switched off here': 'the card is switched off',
};

export function cardWhy(why) {
  return CARD_WHY[why] || why || 'not known';
}

var ENGINE_SAID = { stopped: 'not started', starting: 'starting', ready: 'ready', busy: 'working', failed: 'FAILED' };

function engineSaid(e) {
  return e.off ? 'off' : ENGINE_SAID[e.state] || e.state || '—';
}

/** A length of time in the unit that reads honestly: 40 s, 4 min, 2 h 5 min. */
function span(s) {
  s = Math.max(0, Math.round(s || 0));
  if (s < 90) return s + ' s';
  var m = Math.round(s / 60);
  return m < 90 ? m + ' min' : Math.floor(m / 60) + ' h ' + (m % 60) + ' min';
}

function many(n, one) { return n + ' ' + one + (n === 1 ? '' : 's'); }

/**
 * The workstation's card and the work sent to it, as rows for a screen:
 * { title, pill: { text, cls }, rows: [{ k, v, bad }], short, switches, bad }.
 * `short` is the same in a row or two, for a screen with no room for more.
 * `c` is the "compute" part of /api/douglas, which is douglas-compute's own
 * account in short. null where it is not installed, and then nothing is
 * shown at all; where it is installed and did not answer, that is said.
 *
 * Which system the workstation is in, whether the card is to be had and
 * why not, what its engines say, how much waits, how far along what is
 * under way and where it is being done, and what was done on Douglas
 * instead. A reading that is not there is left out, never drawn as a zero.
 */
export function cardView(c) {
  if (!c) return null;
  if (!c.ok) {
    var said = [{ k: 'card', v: c.text || 'douglas-compute did not answer', bad: true }];
    return { title: 'THE CARD', pill: { text: '—', cls: '' }, bad: true, switches: [], rows: said, short: said };
  }
  var w = c.worker || {}, lane = c.lane, card = c.card, q = c.queue || {}, fb = c.fallback || {};
  var os = w.os ? w.os.charAt(0).toUpperCase() + w.os.slice(1) : '';
  var rows = [], pill, avail, brief;
  // Longer than changing from one system to the other takes: that is when it is a fault.
  var gone = !!(c.card_on && w.known && !w.present && w.away_s >= 600);

  rows.push({ k: 'workstation', bad: gone, v: !w.known
    ? 'not found' + (w.why && w.why !== 'not found yet' ? ': ' + w.why : ' yet')
    : w.present ? 'in ' + os
    : 'not answering' + (w.away_s ? ' for ' + span(w.away_s) : '') + (os ? ' · last in ' + os : '') });

  if (!c.card_on) {
    avail = 'switched off: everything is done on Douglas';
    pill = { text: 'OFF', cls: 'busy' };
  } else if (!w.known) {
    avail = '—';
    pill = { text: 'NOT FOUND', cls: '' };
  } else if (!w.present) {
    avail = 'not to be had: ' + cardWhy('away');
    pill = { text: 'AWAY', cls: gone ? 'bad' : 'busy' };
  } else if (!lane) {
    avail = 'not read yet';
    pill = { text: '—', cls: '' };
  } else if (lane.open) {
    avail = c.worker_job ? 'working' : 'free for work';
    pill = { text: c.worker_job ? 'WORKING' : 'FREE', cls: 'ok' };
  } else {
    var who = lane.why === 'yield' && lane.yielding_to && lane.yielding_to.length
      ? ' (' + lane.yielding_to.join(', ') + ')' : '';
    avail = 'not to be had: ' + cardWhy(lane.why) + who;
    brief = 'not to be had: ' + cardWhy(lane.why);        // which program it is, is in the whole of it
    pill = { text: 'IN USE', cls: 'busy' };
  }
  rows.push({ k: 'card', v: avail, bad: gone });

  if (w.present && card && card.present) {
    var load = [];
    if (card.util_pct != null) load.push(Math.round(card.util_pct) + ' %');
    if (card.mem_used_mib != null && card.mem_total_mib) {
      load.push((card.mem_used_mib / 1024).toFixed(1) + ' of ' + Math.round(card.mem_total_mib / 1024) + ' GB');
    }
    if (card.temp_c != null) load.push(Math.round(card.temp_c) + ' °C');
    if (load.length) rows.push({ k: 'load', v: load.join(' · ') });
  } else if (w.present && card) {
    rows.push({ k: 'load', v: 'no reading' + (card.why ? ': ' + card.why : ''), bad: true });
  }

  var eng = [], engBad = false;
  Object.keys((w.present && c.engines) || {}).sort().forEach(function (name) {
    var e = c.engines[name];
    if (!e) return;
    eng.push('card: ' + name + ' ' + engineSaid(e) + (e.state === 'failed' && !e.off && e.why ? ' (' + e.why + ')' : ''));
    if (e.state === 'failed' && !e.off) engBad = true;
  });
  var here = c.here && c.here.engine;
  if (here) {
    eng.push('Douglas: ' + engineSaid(here) + (here.state === 'failed' && here.why ? ' (' + here.why + ')' : ''));
    if (here.state === 'failed') engBad = true;
  } else if (c.here && 'engine' in c.here) {
    eng.push('Douglas: none');
  }
  if (eng.length) rows.push({ k: 'engines', v: eng.join(' · '), bad: engBad });

  var work = [];
  if (q.running) work.push(q.running + ' under way');
  if (q.queued) {
    work.push(q.queued + ' waiting' + (q.waiting && q.waiting.length ? ' (' + q.waiting.map(cardWhy).join(', ') + ')' : ''));
  }
  if (work.length && q.audio_s) work.push(span(q.audio_s) + ' of sound to go');
  rows.push({ k: 'work', v: work.length ? work.join(' · ') : 'nothing waiting' });

  var active = c.active || [];
  active.slice(0, 2).forEach(function (j) {
    var said = [j.kind, j.progress != null ? Math.round(100 * j.progress) + ' %' : '',
                j.lane === 'gpu' ? 'on the card' : j.lane === 'cpu' ? 'on Douglas' : ''].filter(Boolean).join(' ');
    if (j.lane === 'cpu' && j.fallback) said += j.fallback === 'private' ? ', private' : ' instead: ' + cardWhy(j.fallback);
    if (j.held) said += ' · held: ' + cardWhy(j.held);
    rows.push({ k: 'doing', v: said });
  });
  var more = Math.max(active.length, q.running || 0) - 2;
  if (more > 0) rows.push({ k: '', v: 'and ' + more + ' more' });

  if (fb.now || fb.jobs_24h) {
    var inst = [];
    if (fb.now) inst.push('now: ' + cardWhy(fb.why));
    if (fb.jobs_24h) inst.push(many(fb.jobs_24h, 'job') + ' done on Douglas instead in the last day');
    if (!fb.now && fb.last && fb.last.why) inst.push('last: ' + cardWhy(fb.last.why));
    rows.push({ k: 'instead', v: inst.join(' · ') });
  }
  var sp = c.speed || {}, fast = [];
  if (sp.card != null) fast.push('card ' + Math.round(sp.card) + '×');
  if (sp.here != null) fast.push('Douglas ' + (sp.here < 10 ? Number(sp.here).toFixed(1) : Math.round(sp.here)) + '×');
  if (fast.length) rows.push({ k: 'speed', v: fast.join(' · ') + ' as fast as it was said' });
  if (w.present && c.measured === false) rows.push({ k: 'limits', v: 'not measured on this card yet' });
  if (c.failed) rows.push({ k: 'failed', v: many(c.failed, 'job') + ' given up on', bad: true });
  if (c.unproven) {
    rows.push({ k: 'not believed', bad: true,
                v: many(c.unproven, 'machine') + ' answering as the worker without its token' });
  }

  var bad = rows.some(function (r) { return r.bad; });
  if (bad && pill.cls !== 'bad' && (engBad || c.failed || c.unproven)) pill = { text: pill.text, cls: 'bad' };
  // In a row or two: which system and whether the card is to be had, and
  // what is wrong by name, so that the row going red says where to look.
  var wrong = rows.filter(function (r) { return r.bad && r.k !== 'workstation' && r.k !== 'card'; })
                  .map(function (r) { return r.k; });
  var short = [{ k: 'card', bad: bad,
                 v: (!c.card_on ? avail : !w.present ? rows[0].v : os + ' · ' + (brief || avail))
                    + (wrong.length ? ' · wrong: ' + wrong.join(', ') : '') }];
  if (work.length) short.push({ k: 'its work', v: work.slice(0, 2).join(' · ') + (fb.now ? ' · on Douglas instead' : '') });
  return {
    title: 'THE CARD' + (w.present && os ? ' · ' + os.toUpperCase() : ''), pill: pill, rows: rows, short: short, bad: bad,
    // The owner's two switches. The first is kept on Douglas and holds
    // whichever system the workstation is in. The second is the worker's
    // own, kept on the workstation for the system it is in now: shut, it
    // takes no work at all there, and what someone is waiting for is done
    // on Douglas at once.
    switches: [
      { name: 'card', label: 'USE THE CARD', state: c.card_on ? 'on' : 'off',
        does: c.card_on ? 'work goes to the workstation when its card is free'
                        : 'everything is done on Douglas, more slowly',
        on: { op: 'card', on: true }, off: { op: 'card', on: false } },
      { name: 'lane', label: 'TAKE WORK ' + (w.present && os ? 'UNDER ' + os.toUpperCase() : 'THERE'),
        state: !w.present || !lane ? 'absent' : lane.switch === 'shut' ? 'off' : 'on',
        does: !w.present || !lane ? 'the workstation is not answering'
          : "the workstation's own switch, for this system only",
        on: { op: 'lane', batch: 'open' }, off: { op: 'lane', batch: 'shut' } },
    ],
  };
}
