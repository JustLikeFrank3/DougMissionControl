/* card.ts — the workstation's graphics card and the work sent to it, in the
   few words a screen has room for. A port of cardView in
   pi/deck-ui/js/fleet.js, which is the specification. A reading that is not
   there is left out, never drawn as a zero. */

const CARD_WHY: Record<string, string> = {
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
  private: 'marked private',
  'the card is switched off here': 'the card is switched off',
};

export function cardWhy(why: string | undefined): string {
  return (why && CARD_WHY[why]) || why || 'not known';
}

const ENGINE_SAID: Record<string, string> = { stopped: 'not started', starting: 'starting', ready: 'ready', busy: 'working',
                                               failed: 'FAILED' };

function engineSaid(e: any): string {
  return e.off ? 'off' : ENGINE_SAID[e.state] || e.state || '—';
}

/** A length of time in the unit that reads honestly: 40 s, 4 min, 2 h 5 min. */
function span(s: number): string {
  s = Math.max(0, Math.round(s || 0));
  if (s < 90) return s + ' s';
  const m = Math.round(s / 60);
  return m < 90 ? m + ' min' : Math.floor(m / 60) + ' h ' + (m % 60) + ' min';
}

function many(n: number, one: string): string { return n + ' ' + one + (n === 1 ? '' : 's'); }

export type CardRow = { k: string; v: string; bad?: boolean };
export type CardSwitch = { name: string; label: string; state: 'on' | 'off' | 'absent'; does: string;
                           on: Record<string, unknown>; off: Record<string, unknown> };
export type CardPill = { text: string; cls: '' | 'ok' | 'busy' | 'bad' };
export type CardView = { title: string; pill: CardPill; rows: CardRow[]; short: CardRow[]; switches: CardSwitch[];
                         bad: boolean };

/** The "compute" part of /api/douglas as rows for a screen. null where
    douglas-compute is not installed, and then nothing is shown at all. */
export function cardView(c: any): CardView | null {
  if (!c) return null;
  if (!c.ok) {
    const said = [{ k: 'card', v: c.text || 'douglas-compute did not answer', bad: true }];
    return { title: 'THE CARD', pill: { text: '—', cls: '' }, bad: true, switches: [], rows: said, short: said };
  }
  const w = c.worker || {}, lane = c.lane, card = c.card, q = c.queue || {}, fb = c.fallback || {};
  const os = w.os ? w.os.charAt(0).toUpperCase() + w.os.slice(1) : '';
  const rows: CardRow[] = [];
  let pill: CardPill, avail: string, brief = '';
  // Longer than changing from one system to the other takes: that is when it is a fault.
  const gone = !!(c.card_on && w.known && !w.present && w.away_s >= 600);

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
    const who = lane.why === 'yield' && lane.yielding_to && lane.yielding_to.length
      ? ' (' + lane.yielding_to.join(', ') + ')' : '';
    avail = 'not to be had: ' + cardWhy(lane.why) + who;
    brief = 'not to be had: ' + cardWhy(lane.why);
    pill = { text: 'IN USE', cls: 'busy' };
  }
  rows.push({ k: 'card', v: avail, bad: gone });

  if (w.present && card && card.present) {
    const load: string[] = [];
    if (card.util_pct != null) load.push(Math.round(card.util_pct) + ' %');
    if (card.mem_used_mib != null && card.mem_total_mib) {
      load.push((card.mem_used_mib / 1024).toFixed(1) + ' of ' + Math.round(card.mem_total_mib / 1024) + ' GB');
    }
    if (card.temp_c != null) load.push(Math.round(card.temp_c) + ' °C');
    if (load.length) rows.push({ k: 'load', v: load.join(' · ') });
  } else if (w.present && card) {
    rows.push({ k: 'load', v: 'no reading' + (card.why ? ': ' + card.why : ''), bad: true });
  }

  const eng: string[] = [];
  let engBad = false;
  Object.keys((w.present && c.engines) || {}).sort().forEach((name) => {
    const e = c.engines[name];
    if (!e) return;
    eng.push('card: ' + name + ' ' + engineSaid(e) + (e.state === 'failed' && !e.off && e.why ? ' (' + e.why + ')' : ''));
    if (e.state === 'failed' && !e.off) engBad = true;
  });
  const here = c.here && c.here.engine;
  if (here) {
    eng.push('Douglas: ' + engineSaid(here) + (here.state === 'failed' && here.why ? ' (' + here.why + ')' : ''));
    if (here.state === 'failed') engBad = true;
  } else if (c.here && 'engine' in c.here) {
    eng.push('Douglas: none');
  }
  if (eng.length) rows.push({ k: 'engines', v: eng.join(' · '), bad: engBad });

  const work: string[] = [];
  if (q.running) work.push(q.running + ' under way');
  if (q.queued) {
    work.push(q.queued + ' waiting' + (q.waiting && q.waiting.length ? ' (' + q.waiting.map(cardWhy).join(', ') + ')' : ''));
  }
  if (work.length && q.audio_s) work.push(span(q.audio_s) + ' of sound to go');
  rows.push({ k: 'work', v: work.length ? work.join(' · ') : 'nothing waiting' });

  const active = c.active || [];
  active.slice(0, 2).forEach((j: any) => {
    let said = [j.kind, j.progress != null ? Math.round(100 * j.progress) + ' %' : '',
                j.lane === 'gpu' ? 'on the card' : j.lane === 'cpu' ? 'on Douglas' : ''].filter(Boolean).join(' ');
    if (j.lane === 'cpu' && j.fallback) said += j.fallback === 'private' ? ', private' : ' instead: ' + cardWhy(j.fallback);
    if (j.held) said += ' · held: ' + cardWhy(j.held);
    rows.push({ k: 'doing', v: said });
  });
  const more = Math.max(active.length, q.running || 0) - 2;
  if (more > 0) rows.push({ k: '', v: 'and ' + more + ' more' });

  if (fb.now || fb.jobs_24h) {
    const inst: string[] = [];
    if (fb.now) inst.push('now: ' + cardWhy(fb.why));
    if (fb.jobs_24h) inst.push(many(fb.jobs_24h, 'job') + ' done on Douglas instead in the last day');
    if (!fb.now && fb.last && fb.last.why) inst.push('last: ' + cardWhy(fb.last.why));
    rows.push({ k: 'instead', v: inst.join(' · ') });
  }
  const sp = c.speed || {}, fast: string[] = [];
  if (sp.card != null) fast.push('card ' + Math.round(sp.card) + '×');
  if (sp.here != null) fast.push('Douglas ' + (sp.here < 10 ? Number(sp.here).toFixed(1) : Math.round(sp.here)) + '×');
  if (fast.length) rows.push({ k: 'speed', v: fast.join(' · ') + ' as fast as it was said' });
  if (w.present && c.measured === false) rows.push({ k: 'limits', v: 'not measured on this card yet' });
  if (c.failed) rows.push({ k: 'failed', v: many(c.failed, 'job') + ' given up on', bad: true });
  if (c.unproven) {
    rows.push({ k: 'not believed', bad: true, v: many(c.unproven, 'machine') + ' answering as the worker without its token' });
  }

  const bad = rows.some((r) => r.bad);
  if (bad && pill.cls !== 'bad' && (engBad || c.failed || c.unproven)) pill = { text: pill.text, cls: 'bad' };
  const wrong = rows.filter((r) => r.bad && r.k !== 'workstation' && r.k !== 'card').map((r) => r.k);
  const short: CardRow[] = [{ k: 'card', bad,
                              v: (!c.card_on ? avail : !w.present ? rows[0].v : os + ' · ' + (brief || avail)) +
                                 (wrong.length ? ' · wrong: ' + wrong.join(', ') : '') }];
  if (work.length) short.push({ k: 'its work', v: work.slice(0, 2).join(' · ') + (fb.now ? ' · on Douglas instead' : '') });
  return {
    title: 'THE CARD' + (w.present && os ? ' · ' + os.toUpperCase() : ''), pill, rows, short, bad,
    // The owner's two switches: the first kept on Douglas, for whichever
    // system the workstation is in; the second the worker's own, for the
    // system it is in now.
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
