/* tools/screenshots.mjs — render Flight Deck surfaces at true panel pixels
   against a scripted state frame.

   The docs prefer live captures of the running panel (docs/assets/README.md
   lists which picture is which). This renders only the surfaces that have
   nothing to show unless the simulator is flying or music is playing — NAV,
   SIM and AUDIO — into docs/assets/flight-deck/. `--all` renders every
   surface, into the scratch folder named by --out, for checking a layout
   change; never over the live captures.

   The panel is 2560 x 720 hardware that lives on a Pi; photographing it gives
   reflections, keystone and a phone's colour balance. This renders the real
   deck-ui against a scripted state frame instead, so the images in the README
   are the actual layout and are reproducible after any change.

   Needs node, playwright-core and a Chromium. It is a documentation tool, not
   a test — nothing in the repo depends on it:
       npm install playwright-core
       node tools/screenshots.mjs [--browser /path/to/chrome]
*/

import { createServer } from 'node:http';
import { readFile, mkdir } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const UI = path.join(here, '..', 'pi', 'deck-ui');
const PORT = Number(process.env.PORT || 8137);

const arg = (name, fallback) => {
  const i = process.argv.indexOf(name);
  return i > -1 ? process.argv[i + 1] : fallback;
};
const ALL = process.argv.includes('--all');
const OUT = ALL ? arg('--out', path.join(here, '..', 'screenshots-all'))
                : path.join(here, '..', 'docs', 'assets', 'flight-deck');

const TYPES = { '.html': 'text/html', '.css': 'text/css',
                '.js': 'application/javascript', '.svg': 'image/svg+xml' };

/* A state frame with everything populated, so the screenshots show the panel
   doing its job rather than a rack of em dashes. Values are plausible for this
   deployment: a Baron on the ground at Orlando, a boot in flight, two HP
   panels on DDC. */
// Real time, not a fixed epoch: the rolling window and every "last seen" on
// the page are relative to the browser's clock, so a frozen timestamp renders
// a fleet last seen 300 days ago and sparklines bunched against the axis.
const now = Math.floor(Date.now() / 1000);
const FRAME = {
  server_time: now,
  version: 'deck-api 0.1',
  workstation: { os: 'windows', since: now - 640, last_alive: now - 2,
                 ip: '192.168.68.50', agent: true },
  boot: { in_flight: true, target: 'windows', intent: 'sim', phase: 4,
          phase_name: 'PING', started: now - 37, elapsed: 37, result: null,
          observable_max: 5, os_up_at: null },
  pi: { temp_c: 44.2, load: 0.41, mem_pct: 38, uptime: '9 d', cpu_pct: 7 },
  telemetry: { ts: now, source: 'windows',
               ws: { gpu_temp_c: 47, gpu_util_pct: 12, vram_pct: 2.8 }, pi: {} },
  sim: { link: true, session: true, aircraft: 'Beechcraft Baron G58', checked: now },
  nav_plan: [ { name: 'ORLANDO EXEC', lat: 28.545, lon: -81.333 },
              { name: 'WALT DISNEY WORLD', lat: 28.385, lon: -81.564 },
              { name: 'LAKELAND LINDER', lat: 27.988, lon: -82.018 } ],
  mini: { up: true, ssh: true, screen: false, ip: '192.168.68.68', last_alive: now - 4 },
  dougacq: { reports: { temp_c: 53, memory_pct: 3, battery_pct: 41, battery: "charging", ssd_ok: 2 }, up: true, ssh: true, last_alive: now - 2 },
  dougsilentpartner: { reports: { drives: 19, raw_tb: 65, drive_c: 45, warnings: 0, testing: 17, test_errors: 1, skipped: 1, arrays: 0, io_mbps: 0 }, up: true, ssh: true, last_alive: now - 2 },
  mobile: { up: false, ssh: false, screen: false, host: 'DougMobile.local', last_alive: now - 5400 },
  douglas: { up: true, ssh: true, chat: true, stt: true, tts: true, host: 'douglas',
             model: { state: 'running', name: 'nemotron-3.5-super-vl' }, last_alive: now - 2 },
  voice: { up: true, ssh: true, satellite: true, host: 'dougvoice', last_alive: now - 3 },
  surface: { active: 'deck', default: 'evals', previous: null, episode: 'boot',
             manual_in_episode: false,
             all: ['deck', 'evals', 'nav', 'sim', 'displays', 'audio', 'douglas', 'idle'] },
  // The jobContext surface is a frame around a Grafana wallboard that is NOT
  // part of this repo. Rendering it against a stand-in shows what Flight Deck
  // contributes — the sub-nav, AUTO pinning, the unreachable overlay — without
  // passing off a picture of someone else's dashboards as our own.
  evals: { grafana: true, mode: 'playlist', url: '/standin', checked: now,
           playlist: 'jcmcp-wallboard-1', view: 'auto', view_url: '/standin',
           dashboards: [
             { uid: 'kiosk-evals',   title: 'Eval throughput' },
             { uid: 'kiosk-latency', title: 'Latency' },
             { uid: 'kiosk-cost',    title: 'Spend' },
           ] },
  events: [
    { t: now - 4,   source: 'probe', text: 'workstation: booting -> windows', level: 'info' },
    { t: now - 37,  source: 'boot',  text: 'reboot requested', level: 'info' },
    { t: now - 37,  source: 'deck',  text: 'auto-switched to deck (boot episode)', level: 'info' },
    { t: now - 38,  source: 'deck',  text: 'trigger: sim -> windows', level: 'info' },
    { t: now - 620, source: 'probe', text: 'workstation: off -> linux', level: 'info' },
  ],
  profiles: {},
};

/* What the fast-polling surfaces fetch directly, outside the SSE frame. */
/* The sim payload deck.js actually reads — control keys and units taken from
   paintSim, not invented. An almost-right shape is worse than none: paintSim
   paints what it recognises and then throws on what it does not, and simTick's
   .catch repaints the whole surface as "NO LINK", so a missing field looks
   exactly like a missing agent. */
const SIM = { link: true, session: true, state: {
  aircraft: 'Beechcraft Baron G58', seq: 482,
  readouts: { lat: 28.545, lon: -81.333, gs_kt: 142, trk_true: 214, alt_ft: 3200,
              ias_kt: 148, hdg_mag: 212, vs_fpm: -240, rpm_1: 2400, rpm_2: 2395,
              fuel_gal: 146.6, pitch_deg: -2.5, bank_deg: 8,
              throttles: [72, 68] },
  // A GPS block with a NUMERIC waypoint id — the shape that broke NAV.
  gps: { count: 3, prev: { i: 0, id: 1234, lat: 28.545, lon: -81.333 },
         next: { i: 1, id: 'KISM', lat: 28.290, lon: -81.437 } },
  controls: {
    // Lower case, as the agent actually sends it. The panel compares these
    // against its own vocabulary and upper-cases for display, so a fixture
    // shouting 'ON' matched nothing and screenshotted every control as
    // inactive while showing the word ON above it.
    gear:           { state: 'down', pct: 100, handle: 'down' },
    flaps:          { index: 1, detents: 3, angle_deg: 15 },
    parking_brake:  { state: 'off' },
    landing_lights: { state: 'on' },
    ap_master:      { state: 'engaged' },
    ap_hdg:         { deg: 212, mode: 'on' },
    ap_alt:         { ft: 3000, mode: 'off' },
    ap_vs:          { fpm: -500, mode: 'on' },
    ap_spd:         { kt: 145, mode: 'off' },
    com1:           { act: 124.300, sby: 119.100 },
    com2:           { act: 121.900, sby: 118.750 },
    nav1:           { act: 110.500, sby: 113.200 },
    nav2:           { act: 112.300, sby: 115.900 },
    xpdr:           { code: '4721', mode: 'alt' },
    baro:           { inhg: 29.92 },
  } } };

// Three panels, because two identical ones hid two bugs for months. The middle
// one is the awkward case on purpose: it names itself "Generic PnP Monitor"
// (so the card must fall back to its position rather than borrow a model that
// belongs to a different make), and it sits on DisplayPort, which the
// operator's default input list does not mention — the card has to offer DP
// anyway, or the panel can move that monitor somewhere it cannot return from.
const MONITORS = { available: true, default_inputs: ['vga', 'hdmi1', 'hdmi2'],
  monitors: [
    { index: 1, desc: 'HP M32f FHD', position: 'LEFT',  x: 0,    y: 0,
      w: 1920, h: 1080, primary: true,  ddc: true, input_raw: 18, input: 'hdmi2', inputs: null },
    { index: 2, desc: 'Generic PnP Monitor', position: 'CENTRE', x: 1920, y: 0,
      w: 2560, h: 1440, primary: false, ddc: true, input_raw: 15, input: 'dp1', inputs: null },
    { index: 0, desc: 'HP M32f FHD', position: 'RIGHT', x: 4480, y: 0,
      w: 1920, h: 1080, primary: false, ddc: true, input_raw: 17, input: 'hdmi1', inputs: null },
  ] };

const MEDIA = { source: 'windows', active: true, playing: true,
  title: 'Rondo Alla Turca', artist: 'Mozart', album: 'Sonata No. 11',
  app: 'spotify', position_s: 74, duration_s: 213, art_id: 'x',
  can: { play_pause: true, next: true, prev: true } };

// A plausible spectrum: bass-heavy, rolling off with frequency, the way music
// actually looks. A flat row of equal bars would screenshot as "working" while
// hiding a band-mapping bug that put everything in one bin.
const BANDS = Array.from({ length: 64 }, (_, i) =>
  Math.max(0.05, Math.min(1, 0.95 * Math.pow(1 - i / 64, 1.6)
    + 0.22 * Math.sin(i * 1.7) * Math.sin(i * 0.4))));
const AUDIO = { active: true, peak: Math.max(...BANDS), bands: BANDS.map(b => +b.toFixed(3)) };

// Douglas mid-conversation: an answer being spoken, real-shaped metrics for
// a ~100 GB MoE model resident in GTT on the A9 Mega.
const DOUGLAS = { agent: true, ts: now,
  host: { cpu_pct: 14, mem_total_bytes: 128 * 2 ** 30, mem_used_bytes: 104.2 * 2 ** 30,
          uptime_s: 3 * 86400 + 4 * 3600, temp_c: 68.5, power_w: 112 },
  gpu: { busy_pct: 91, vram_used_bytes: 0.4 * 2 ** 30, vram_total_bytes: 0.5 * 2 ** 30,
         gtt_used_bytes: 98.6 * 2 ** 30, gtt_total_bytes: 110 * 2 ** 30 },
  llm: { state: 'running', model: 'nemotron-3.5-super-vl', ctx: 32768,
         prompt_tps: 386, gen_tps: 21.4, processing: 1, deferred: 0 },
  voice: { state: 'speaking', satellite: true, last_turn: now - 6 },
  transcript: [
    { ts: now - 260, who: 'user', via: 'chat', text: 'What is on the calendar tomorrow?' },
    { ts: now - 255, who: 'douglas', via: 'chat',
      text: 'A dentist appointment at 9:30, then nothing until the 2 pm design review.' },
    { ts: now - 40, who: 'user', via: 'voice', text: 'Douglas, what is the weather at Orlando Exec?' },
    { ts: now - 34, who: 'douglas', via: 'voice',
      text: 'Wind 210 at 8, ten miles visibility, few clouds at 4,500. A good afternoon for the Baron.' },
    { ts: now - 12, who: 'user', via: 'deck', text: 'Start the flight sim.' },
    { ts: now - 6, who: 'douglas', via: 'deck',
      text: 'Booting the workstation into Windows for the sim. About ninety seconds.' },
  ] };

const streams = new Set();
/** Push a frame naming the surface to show. The page owns which surface is
    active — it is state, not a class the harness can set behind its back. */
const showSurface = (name) => {
  const frame = { ...FRAME, surface: { ...FRAME.surface, active: name } };
  for (const res of streams) res.write('data: ' + JSON.stringify(frame) + '\n\n');
};

const server = createServer(async (req, res) => {
  const url = new URL(req.url, 'http://x');
  const json = (o) => { res.writeHead(200, { 'Content-Type': 'application/json' });
                        res.end(JSON.stringify(o)); };
  if (url.pathname === '/api/events') {
    res.writeHead(200, { 'Content-Type': 'text/event-stream' });
    streams.add(res);
    req.on('close', () => streams.delete(res));
    // A short history, not one frame: the sparklines and the stat tiles plot
    // the rolling window, and a single sample draws nothing at all.
    const trace = [44, 45, 46, 45, 47, 49, 52, 50, 48, 47];
    // Stamped per REQUEST, not at startup. --serve can sit for an hour; a
    // timestamp frozen at boot makes the newest sample two minutes stale by
    // the time a page loads, and the stat tiles correctly refuse to show a
    // reading that old — which looks exactly like the gauges being broken.
    const t0 = Math.floor(Date.now() / 1000);
    const body = trace.map((t, i) => 'data: ' + JSON.stringify({
      ...FRAME,
      server_time: t0 - (trace.length - 1 - i) * 30,
      telemetry: { ts: t0 - (trace.length - 1 - i) * 30, source: 'windows',
                   ws: { gpu_temp_c: t, gpu_util_pct: 8 + i * 2, vram_pct: 2.4 + i / 20 },
                   pi: {} },
    }) + '\n\n').join('');
    res.write(body);
    return;   // held open: closing it makes the page reconnect and re-render
  }
  if (url.pathname === '/switch') {
    showSurface(url.searchParams.get('s') || 'deck');
    res.writeHead(200); return res.end('ok');
  }
  if (url.pathname === '/standin') {
    res.writeHead(200, { 'Content-Type': 'text/html' });
    return res.end(`<!doctype html><meta charset=utf-8><style>
      html,body{height:100%;margin:0;background:#0b0f15;color:#7f8da2;
        font:14px ui-monospace,monospace;display:grid;place-items:center}
      div{text-align:center;line-height:1.7}b{color:#e2e9f2;letter-spacing:.2em}
    </style><div><b>GRAFANA WALLBOARD</b><br>
      third-party, not part of this repo<br>
      Flight Deck only frames it — the strip, the sub-nav and AUTO are ours
    </div>`);
  }
  if (url.pathname === '/api/state')   return json(FRAME);
  if (url.pathname === '/api/sim')     return json(SIM);
  if (url.pathname === '/api/monitor') return json(MONITORS);
  if (url.pathname === '/api/media')   return json(MEDIA);
  if (url.pathname === '/api/audio')   return json(AUDIO);
  if (url.pathname === '/api/douglas') return json(DOUGLAS);
  if (url.pathname.startsWith('/api/')) return json({});
  const rel = url.pathname === '/' ? 'index.html' : url.pathname.slice(1);
  try {
    const body = await readFile(path.join(UI, rel));
    res.writeHead(200, { 'Content-Type': TYPES[path.extname(rel)] || 'text/plain' });
    res.end(body);
  } catch { res.writeHead(404); res.end('not found'); }
});

const SHOTS = [
  ['deck',    'deck',     'DECK — boot in flight, fleet, rolling telemetry'],
  ['nav',     'nav',      'NAV — moving map, flight plan, steer'],
  ['sim',     'sim',      'SIM — observed aircraft state and controls'],
  ['screens', 'displays', 'SCREENS — one card per monitor, DDC input switching'],
  ['audio',   'audio',     'AUDIO — now playing, and the workstation\'s real output spectrum'],
  ['douglas', 'douglas',   'DOUGLAS — push-to-talk, the conversation, and what the AI is spending'],
  ['idle',    'idle',      'IDLE — the resting state: clock, boot tiles, the fleet'],
  ['evals',   'evals',    'jobContext — the existing Grafana wallboard, framed'],
];

const main = async () => {
  await mkdir(OUT, { recursive: true });
  await new Promise(r => server.listen(PORT, '127.0.0.1', r));
  // --serve leaves the harness up so the panel can be opened in a real browser
  // against a scripted state frame — the only way to look at a surface that
  // needs a sim, a booting workstation and two monitors all at once.
  if (process.argv.includes('--serve')) {
    console.log(`harness on http://127.0.0.1:${PORT}/  (ctrl-c to stop)`);
    return new Promise(() => {});
  }
  const { chromium } = await import('playwright-core');
  // Where Chrome lives, per platform. The default used to be one hardcoded
  // Linux path — the sandbox this tool was written in — which meant it only
  // ran on that one machine and failed everywhere else with a path nobody
  // recognised. Explicit --browser still wins.
  const CANDIDATES = [
    process.env.CHROMIUM,
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
    'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
    '/opt/pw-browsers/chromium-1194/chrome-linux/chrome',
    '/usr/bin/chromium', '/usr/bin/chromium-browser', '/usr/bin/google-chrome',
    '/snap/bin/chromium',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  ].filter(Boolean);
  const { existsSync } = await import('node:fs');
  const exe = arg('--browser', CANDIDATES.find(existsSync));
  if (!exe) {
    console.error('No Chrome or Chromium found. Pass one:\n' +
      '  node tools/screenshots.mjs --browser "<path to chrome>"\n' +
      'Looked in:\n' + CANDIDATES.map(c => '  ' + c).join('\n'));
    process.exit(1);
  }
  // playwright-core drives an installed browser; it downloads nothing.
  const browser = await chromium.launch({ executablePath: exe });
  const page = await browser.newPage({ viewport: { width: 2560, height: 720 } });
  await page.goto(`http://127.0.0.1:${PORT}/index.html`);
  await page.waitForTimeout(1200);

  const SCRIPTED_ONLY = new Set(['nav', 'sim', 'audio']);
  for (const [file, surface, caption] of SHOTS.filter(([f]) => ALL || SCRIPTED_ONLY.has(f))) {
    showSurface(surface);
    await page.waitForTimeout(400);
    await page.evaluate((s) => {
      // The live panes are revealed by their own poll; force them for the shot
      // so a screenshot never depends on poll timing.
      const show = (liveId, phId) => {
        const live = document.getElementById(liveId), ph = document.getElementById(phId);
        if (live) live.hidden = false;
        if (ph) ph.hidden = true;
      };
      if (s === 'sim') show('sim-live', 'sim-ph');
      if (s === 'nav') show('navp-live', 'navp-ph');
      if (s === 'displays') show('dsp-live', 'dsp-ph');
    }, surface);
    await page.waitForTimeout(700);
    const out = path.join(OUT, `${file}.png`);
    await page.screenshot({ path: out });
    console.log(`  ${path.relative(process.cwd(), out)}  — ${caption}`);
  }

  await browser.close();
  server.close();
};

main().catch(e => { console.error(e); process.exit(1); });
