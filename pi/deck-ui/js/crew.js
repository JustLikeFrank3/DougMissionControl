/* crew.js — the two machines that work for Douglas, as meters and rows.

   Old Man Doug does his acquisitions: Douglas hands him product research
   and lookups, and he works through them as jobs. PhotoLab is what the
   workstation's eGPU is called while it serves as his picture engine (it
   draws and edits); with a game on it, or under a system where that engine
   does not run, it is the eGPU again and only its readings are shown.

   Pure: no DOM and no clock of its own, so all of it runs in node. The
   panel's rule holds: a reading that is not there is a dash or is left
   out, never a zero, and nothing here says what a job is about, because
   nothing of that reaches the deck (see tools/peer-health/acq.py).

   Both views have one shape, which the panel, the phone page and the app
   draw the same way:
     { name, title, pill: { text, cls }, says, bad,
       meters: [{ k, v, u, us, pct, hot }], v null where there is no reading;
                                            us is the unit for a narrow tile
       rows: [{ k, v, bad }], short: [...] }   short: a row or two */

import { fmtAgo } from './format.js';
import { cardWhy } from './fleet.js';

/** A length of time in the unit that reads honestly: 40 s, 4 min, 2 h 5 min. */
export function span(s) {
  s = Math.max(0, Math.round(s || 0));
  if (s < 90) return s + ' s';
  var m = Math.round(s / 60);
  return m < 90 ? m + ' min' : Math.floor(m / 60) + ' h ' + (m % 60) + ' min';
}

function many(n, one) { return n + ' ' + one + (n === 1 ? '' : 's'); }
function num(v, dp) { return v == null || !isFinite(v) ? null : Number(v).toFixed(dp || 0); }
function meter(k, v, u, pct, hot, us) {
  return { k: k, v: v, u: u, us: us || u, pct: v == null || pct == null ? null : Math.max(0, Math.min(100, pct)),
           hot: !!hot };
}

/* ── Old Man Doug: acquisitions ─────────────────────────────────────────── */

// The worker's own words for a job (douglas/shopping), said plainly. One
// this does not know is left out: deck-api passes on no other.
var MODE = { identify: 'identifying a product', research: 'research', listings: 'listings', prices: 'prices',
             compatibility: 'compatibility', listing: 'one listing', value: 'what it is worth',
             compare: 'a comparison', availability: 'a stock check', study: 'reading up on a subject' };
var STAGE = { queued: 'waiting', planning: 'planning', search: 'searching', retrieve: 'reading a page',
              api: "asking a shop's API", vision: 'looking at a picture' };
var ENDED = { completed: 'finished', incomplete: 'ran out of time', failed: 'FAILED', cancelled: 'cancelled',
              interrupted: 'cut short by a restart' };
var WORKERS = 2;                 // the shopping worker runs two jobs at a time
var QUEUE = 12;                  // and holds twelve
var OLD_S = 45;                  // a reading older than this says how old it is
var CAP_S = 1000000;             // deck-api passes on no number larger
var JOBS = 5;                    // how many of his last jobs get a row each

var ACQ = 'OLD MAN DOUG';

/**
 * One job he was handed, on a row: named by the start of its id, which is
 * what Douglas gives when he hands it over. Its kind, how it stands and its
 * times; never what it is about.
 */
function jobRow(j, age, now) {
  var said = [MODE[j.mode] || 'a job'];
  if (j.state === 'queued') {
    said.push('waiting' + (j.ago_s != null ? ' ' + span(j.ago_s + age) : ''));
  } else if (j.state === 'running') {
    said.push(STAGE[j.stage] && j.stage !== 'queued' ? STAGE[j.stage] : 'running');
    if (j.run_s != null) said.push(span(j.run_s + age));
  } else {
    said.push((ENDED[j.state] || 'ended') + (j.ended_ago_s == null ? ''
      : ' ' + (j.ended_ago_s >= CAP_S ? 'more than 11 d' : fmtAgo(now - j.ended_ago_s - age, now)) + ' ago'));
    if (j.took_s != null) said.push('took ' + span(j.took_s));
  }
  if (j.resumed) said.push('begun again after a restart');
  return { k: 'job ' + j.id, v: said.join(' · '), bad: j.state === 'failed' };
}

/**
 * Old Man Doug's work and his health, from the live frame's `dougacq`.
 * null on a deck that does not know him, and then nothing is shown.
 */
export function acqView(peer, now) {
  if (!peer) return null;
  now = now === undefined ? Date.now() / 1000 : now;
  var title = ACQ + ' · ACQUISITIONS';
  var r = peer.up ? peer.reports : null;
  var q = r || {};
  var meters = [
    meter('RUNNING', num(q.jobs_running), 'of ' + WORKERS + ' jobs', 100 * q.jobs_running / WORKERS, false, 'of ' + WORKERS),
    meter('WAITING', num(q.jobs_queued), 'jobs', 100 * q.jobs_queued / QUEUE),
    meter('DONE 24 H', num(q.jobs_done_24h), 'jobs'),
    meter('FAILED 24 H', num(q.jobs_failed_24h), 'jobs', q.jobs_failed_24h ? 100 : null, true),
    meter('SEARCHES', num(q.searches), 'so far'),
    meter('CPU', num(q.cpu_pct), '%', q.cpu_pct, q.cpu_pct > 90),
  ];
  function view(pill, says, rows, bad) {
    var short = rows.filter(function (x, i) { return i < 2 || x.bad; });
    return { name: ACQ, title: title, pill: pill, says: says, meters: meters, rows: rows, short: short, bad: !!bad };
  }
  if (!peer.up) {
    return view({ text: 'OFFLINE', cls: '' }, 'offline', [{ k: 'laptop', v: 'not answering' +
      (peer.last_alive ? ' · last seen ' + fmtAgo(peer.last_alive, now) + ' ago' : '') }]);
  }
  if (!r) {
    return view({ text: 'NO READING', cls: 'busy' }, 'no reading', [{ k: 'readings', bad: !peer.ssh,
      v: peer.ssh ? 'none from his collector in the last minute and a half' : 'he answers, but not on ssh' }], !peer.ssh);
  }

  var age = peer.as_of ? Math.max(0, now - peer.as_of) : 0;
  var counted = r.jobs_running != null;
  var rows = [], doing = [];
  if (r.jobs_running) {
    var what = [MODE[r.job_mode], STAGE[r.job_stage], r.job_s != null ? span(r.job_s + age) : '']
      .filter(Boolean).join(' · ');
    doing.push(what || many(r.jobs_running, 'job'));
    if (r.jobs_running > 1) doing.push('and ' + (r.jobs_running - 1) + ' more');
  }
  if (r.research) doing.push('a lookup for Douglas');
  if (r.recovery) doing.push('reading an old drive');
  rows.push({ k: 'now', v: doing.length ? doing.join(' · ') : counted ? 'nothing under way' : '—' });

  var day = [];
  if (r.jobs_done_24h) day.push(r.jobs_done_24h + ' finished');
  if (r.jobs_incomplete_24h) day.push(r.jobs_incomplete_24h + ' ran out of time');
  if (r.jobs_failed_24h) day.push(r.jobs_failed_24h + ' failed');
  if (r.jobs_cancelled_24h) day.push(r.jobs_cancelled_24h + ' cancelled');
  if (counted) {
    rows.push({ k: 'last day', bad: !!r.jobs_failed_24h,
                v: (day.length ? day.join(' · ') : 'no jobs') +
                   (r.job_avg_s != null ? ' · about ' + span(r.job_avg_s) + ' each' : '') });
  } else {
    rows.push({ k: 'jobs', v: 'no count: his job collector is not answering', bad: true });
  }
  if (r.jobs_queued) {
    rows.push({ k: 'waiting', v: many(r.jobs_queued, 'job') +
      (r.wait_s != null ? ' · the oldest for ' + span(r.wait_s + age) : '') });
  }
  var jobs = Array.isArray(r.jobs) ? r.jobs.slice(0, JOBS) : [];
  jobs.forEach(function (j) { rows.push(jobRow(j, age, now)); });
  // With each of them on a row of its own, the last one is among them and has no line apart.
  if (!jobs.length && r.last_ago_s != null) {
    rows.push({ k: 'last job', bad: r.last_state === 'failed',
                v: (ENDED[r.last_state] || 'ended') + ' ' +
                   (r.last_ago_s >= CAP_S ? 'more than 11 d' : fmtAgo(now - r.last_ago_s - age, now)) + ' ago' +
                   (r.last_s != null ? ' · took ' + span(r.last_s) : '') });
  } else if (!jobs.length && counted) {
    rows.push({ k: 'last job', v: 'none kept' });
  }
  if (r.searches != null) {
    var looked = [r.searches + (r.searches === 1 ? ' search' : ' searches')];
    if (r.refusals) looked.push(r.refusals + ' refused');
    if (r.failures) looked.push(r.failures + ' failed');
    rows.push({ k: 'lookups', v: looked.join(' · ') + ' since he began' });
  }
  if (r.watches != null) {
    rows.push({ k: 'watches', v: r.watches ? r.watches + ' kept' +
      (r.watches_matched ? ' · ' + r.watches_matched + ' matched' : '') : 'none' });
  }
  var down = [];
  if (r.svc_shopping === 0) down.push('shopping');
  if (r.svc_research === 0) down.push('lookups');
  if (r.svc_shopping != null || r.svc_research != null) {
    var n = (r.svc_shopping != null) + (r.svc_research != null);
    rows.push({ k: 'workers', bad: down.length > 0,
                v: down.length ? 'DOWN: ' + down.join(', ') : n === 2 ? 'shopping and lookups up' : 'up' });
  }
  var lap = [];
  if (r.memory_pct != null) lap.push('RAM ' + Math.round(r.memory_pct) + ' %');
  if (r.temp_c != null) lap.push(Math.round(r.temp_c) + ' °C');
  if (r.battery_pct != null) lap.push('battery ' + Math.round(r.battery_pct) + ' %' + (r.battery ? ' ' + r.battery : ''));
  if (r.up_h != null) {
    lap.push('up ' + (r.up_h >= 48 ? Math.floor(r.up_h / 24) + ' d' : r.up_h >= 2 ? Math.round(r.up_h) + ' h' : span(r.up_h * 3600)));
  }
  if (lap.length) rows.push({ k: 'laptop', v: lap.join(' · ') });
  var disks = [];
  if (r.ssd_ok != null) disks.push('SSDs ' + r.ssd_ok + '/2 passed' + (r.ssd_failed ? ' · ' + r.ssd_failed + ' FAILED' : ''));
  if (r.disk_pct != null) disks.push('system ' + Math.round(r.disk_pct) + ' % full');
  if (r.recovery_pct != null) disks.push('recovery ' + Math.round(r.recovery_pct) + ' % full');
  if (disks.length) rows.push({ k: 'drives', v: disks.join(' · '), bad: !!r.ssd_failed });
  if (age > OLD_S) rows.push({ k: 'reading', v: span(age) + ' old' });

  var bad = rows.some(function (x) { return x.bad; });
  var busy = r.jobs_running || r.jobs_queued || r.research || r.recovery;
  var pill = down.length || r.ssd_failed ? { text: 'CHECK', cls: 'bad' }
    : busy ? { text: 'WORKING', cls: 'ok' }
    : !counted ? { text: 'NO COUNT', cls: 'busy' } : { text: 'IDLE', cls: 'ok' };
  var says = pill.text === 'WORKING'
    ? (r.jobs_running ? many(r.jobs_running, 'job') + (STAGE[r.job_stage] ? ' · ' + STAGE[r.job_stage] : '')
       : r.jobs_queued ? many(r.jobs_queued, 'job') + ' waiting' : r.research ? 'a lookup' : 'reading a drive')
    : pill.text === 'IDLE' && r.jobs_done_24h ? 'idle · ' + r.jobs_done_24h + ' done today' : pill.text.toLowerCase();
  return view(pill, says, rows, bad);
}

/* ── PhotoLab: the workstation's card, making his pictures ──────────────── */

var G = 1073741824, MIB = 1048576;
var FRESH_S = 30;                // the deck's own reading of the card, no older than this
// The card is held for a moment, and is PhotoLab's again after it.
var MOMENT = { hold: 1, listening: 1, face: 1, busy: 1 };
var MAKING = { draw: 'drawing', edit: 'editing' };

function osName(os) { return os ? os.charAt(0).toUpperCase() + os.slice(1) : ''; }

/**
 * The card's live readings and what it is doing for Douglas. `s` is the
 * live frame: which system the workstation is in, and the card's readings
 * as the deck takes them in either system (from the workstation's own
 * exporter under Linux, from the sim agent under Windows). `c` is the
 * "compute" part of /api/douglas: whether the picture engine is there, and
 * its work. With no `c` the readings are still shown: they do not come
 * through Douglas.
 */
export function labView(s, c, now) {
  s = s || {};
  now = now === undefined ? Date.now() / 1000 : now;
  var ws = s.workstation || {}, tel = s.telemetry || {}, t = tel.ws || {};
  var os = ws.os === 'windows' || ws.os === 'linux' ? ws.os : '';
  var ok = !!(c && c.ok), w = (ok && c.worker) || {}, there = ok && !!w.present;
  var lane = there ? c.lane : null, fb = (ok && c.fallback) || {};
  var eng = (there && c.engines && c.engines.image) || null;
  var shut = !!(lane && !lane.open && !MOMENT[lane.why]);
  var lab = !!(os && eng && !eng.off && c.card_on && !shut);

  // The readings: the deck's own first, which it has in either system; the
  // worker's where the deck has none.
  var g = null, card = there && c.card && c.card.present ? c.card : null;
  if (os && tel.ts && now - tel.ts < FRESH_S &&
      (t.gpu_util_pct != null || t.gpu_temp_c != null || t.vram_used_bytes != null || t.vram_pct != null)) {
    g = { util: t.gpu_util_pct, temp: t.gpu_temp_c, used: t.vram_used_bytes, total: t.vram_total_bytes, pct: t.vram_pct };
  } else if (os && card) {
    g = { util: card.util_pct, temp: card.temp_c,
          used: card.mem_used_mib != null ? card.mem_used_mib * MIB : null,
          total: card.mem_total_mib ? card.mem_total_mib * MIB : null };
  }
  var read = !!g;
  g = g || {};
  var full = g.used != null && g.total ? 100 * g.used / g.total : g.pct;
  var meters = [
    meter('GPU', num(g.util), '%', g.util, g.util > 95),
    g.used != null && g.total
      ? meter('VRAM', (g.used / G).toFixed(1), '/ ' + Math.round(g.total / G) + ' GB', full, full > 90,
              '/' + Math.round(g.total / G) + 'G')
      : meter('VRAM', num(g.pct), '%', g.pct, g.pct > 90),
    meter('TEMP', num(g.temp), '°C', null),
    meter('PICTURES', eng && eng.jobs != null ? String(eng.jobs) : null, 'made'),
  ];

  var job = (ok && c.active || []).filter(function (j) { return j && j.lane === 'gpu' && MAKING[j.kind]; })[0];
  var rows = [], pill, state, bad = false;
  if (!os) {
    state = ws.os === 'booting' ? 'the workstation is starting' : 'the workstation is off';
    pill = { text: ws.os === 'booting' ? 'STARTING' : 'OFF', cls: '' };
  } else if (!c) {
    state = 'not known: Douglas is not answering';
    pill = { text: '—', cls: '' };
  } else if (!ok) {
    state = c.text || 'douglas-compute did not answer'; bad = true;
    pill = { text: '—', cls: 'bad' };
  } else if (!c.card_on) {
    state = 'switched off: his pictures are made on Douglas';
    pill = { text: 'OFF', cls: 'busy' };
  } else if (!there) {
    state = 'not running under ' + osName(os) + ': his pictures are made on Douglas';
    pill = { text: 'NO PHOTOLAB', cls: '' };
  } else if (!eng) {
    state = 'no picture engine on the card';
    pill = { text: 'NO PHOTOLAB', cls: '' };
  } else if (eng.off) {
    state = 'its picture engine is switched off';
    pill = { text: 'OFF', cls: 'busy' };
  } else if (eng.state === 'failed') {
    state = 'its picture engine FAILED' + (eng.why ? ' (' + eng.why + ')' : ''); bad = true;
    pill = { text: 'FAILED', cls: 'bad' };
  } else if (job || eng.state === 'busy') {
    state = (job ? MAKING[job.kind] : 'working') +
            (job && job.progress != null ? ' · ' + Math.round(100 * job.progress) + ' %' : '');
    pill = { text: (job ? MAKING[job.kind] : 'working').toUpperCase(), cls: 'ok' };
  } else if (lane && !lane.open) {
    state = 'not to be had: ' + cardWhy(lane.why) +
            (lane.why === 'yield' && lane.yielding_to && lane.yielding_to.length ? ' (' + lane.yielding_to.join(', ') + ')' : '');
    pill = { text: shut ? 'IN USE' : 'HELD', cls: 'busy' };
  } else if (eng.state === 'starting') {
    state = 'loading its model';
    pill = { text: 'LOADING', cls: 'busy' };
  } else {
    state = 'ready to draw and edit · ' + (eng.loaded ? 'model loaded' : 'the model loads with the next picture');
    pill = { text: 'READY', cls: 'ok' };
  }
  rows.push({ k: 'photolab', v: state, bad: bad });
  if (os && !read) rows.push({ k: 'readings', v: 'none from the card under ' + osName(os), bad: true });
  if (eng && eng.jobs != null) {
    rows.push({ k: 'pictures', bad: !!eng.deaths,
                v: many(eng.jobs, 'picture') + ' since it started' + (eng.failed ? ' · ' + eng.failed + ' failed' : '') +
                   (eng.deaths ? ' · its engine died ' + eng.deaths + '×' : '') });
  }
  if (fb.now || fb.jobs_24h) {
    var inst = [];
    if (fb.now) inst.push('now on Douglas: ' + cardWhy(fb.why));
    if (fb.jobs_24h) inst.push(many(fb.jobs_24h, 'job') + ' done on Douglas instead in the last day');
    rows.push({ k: 'instead', v: inst.join(' · ') });
  }
  if (card && card.name) {
    rows.push({ k: 'card', v: String(card.name).replace(/^NVIDIA GeForce /, '') +
                              (card.driver ? ' · driver ' + card.driver : '') });
  }

  bad = rows.some(function (x) { return x.bad; });
  var name = lab ? 'PHOTOLAB' : 'EGPU';
  return {
    name: name, title: name + (os ? ' · ' + os.toUpperCase() : ''), pill: pill, bad: bad,
    // On its button: what PhotoLab is doing; for the eGPU, that it is taken or off, or else which system has it.
    says: (lab || pill.cls === 'busy' || !os ? pill.text.toLowerCase() : os) +
          (g.util != null ? ' · ' + Math.round(g.util) + ' %' : ''),
    meters: meters, rows: rows, short: rows.filter(function (x, i) { return i < 1 || x.bad; }),
  };
}
