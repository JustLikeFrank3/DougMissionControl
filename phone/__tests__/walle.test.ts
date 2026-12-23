/* WALL-E's card: what the reading says in words, what goes to node1, and
   the clean that waits for the owner's yes (docs/agent/walle.md). */

import { fleetRows } from '../src/lib/fleet';
import { badge, menuMark, pageForPush, pushTarget } from '../src/lib/pages';
import {
  ageLine, answerLine, approveWords, batteryLine, blocked, cleanBody, cleanLabel, doingWord, errorLine, fleetRow,
  frameBadge, frameWaiting, headPill, isRefusal, journalLine, leftWords, pendingRows, picked, pollMs, reachLine,
  roomsWords, silentLine, SWITCHES, toggle,
} from '../src/lib/walle';

const reading = {
  installed: true, name: 'WALL-E', state: 'docked', battery: 100, charging: true, docked: true, error: null,
  age_s: 212, reachable: true, trouble: null, needs_signin: false, rooms: ['Kitchen', 'Hall', 'Living Room'],
  switches: { on: true, clean: true, pause: true, dock: true, douglas: false, word: false },
  bridge: 'online', robot: 'A1B2', pending: null,
};

describe('WALL-E: what the reading says', () => {
  test('what he is doing, and the battery, with a dash for a missing reading', () => {
    expect(['docked', 'cleaning', 'paused', 'returning', 'idle', 'error', 'unknown', 'nonsense']
      .map((state) => doingWord({ state })))
      .toEqual(['docked', 'cleaning', 'paused', 'returning to the dock', 'idle, off the dock', 'stopped with an error',
                'not known', 'not known']);
    expect(batteryLine(reading)).toBe('battery 100 % · charging');
    expect(batteryLine({ battery: 41.6, charging: false })).toBe('battery 42 % · not charging');
    expect(batteryLine({})).toBe('battery —');
    expect(batteryLine({ battery: null })).toBe('battery —');
  });

  test('a reading is never live: it says how old it is', () => {
    expect(ageLine(212)).toBe('read from SharkNinja 3 m ago, not live');
    expect(ageLine(20, 5)).toBe('read from SharkNinja 25 s ago, not live');
    expect(ageLine(null)).toBe('how old the reading is: not known');
    expect(ageLine(undefined)).toBe('how old the reading is: not known');
    expect(ageLine(0)).toBe('read from SharkNinja 0 s ago, not live');
  });

  test('not reachable is said three ways, with the gateway\'s words beside', () => {
    expect(reachLine(reading)).toEqual({ text: 'reachable', why: '', bad: false });
    expect(reachLine({ reachable: false, trouble: 'the sign-in ended', needs_signin: true, bridge: 'auth_error' }))
      .toEqual({ text: 'not reachable: the sign-in to SharkNinja ended, and needs the owner to sign in again',
                 why: 'the sign-in ended', bad: true });
    expect(reachLine({ reachable: false, trouble: 'bridge offline', bridge: 'offline' }).text)
      .toBe('not reachable: the bridge to SharkNinja is down');
    expect(reachLine({ reachable: false, trouble: 'no broker', bridge: 'no broker' }).text)
      .toBe('not reachable: the bridge to SharkNinja is down (no broker)');
    expect(reachLine({ reachable: false, trouble: 'WALL-E has not been seen for 15 minutes', bridge: 'online' }))
      .toEqual({ text: 'not reachable: WALL-E is off the network', why: 'WALL-E has not been seen for 15 minutes', bad: true });
    expect(reachLine({ reachable: false }).text).toBe('not reachable');
  });

  test('the error in words, as given', () => {
    expect(errorLine(reading)).toBe('');
    expect(errorLine({ error: { code: 7, text: 'Brush roll stuck' } })).toBe('error 7: Brush roll stuck');
    expect(errorLine({ error: { code: 7 } })).toBe('error 7: no words given');
  });

  test('the pill, and how often it is read again', () => {
    expect(headPill(undefined)).toEqual({ text: '—', tone: '' });
    expect(headPill(null)).toEqual({ text: '—', tone: '' });
    expect(headPill({ installed: false })).toEqual({ text: 'NOT INSTALLED', tone: 'mut' });
    expect(headPill(reading)).toEqual({ text: 'DOCKED', tone: 'ok' });
    expect(headPill({ ...reading, state: 'cleaning' })).toEqual({ text: 'CLEANING', tone: 'busy' });
    expect(headPill({ ...reading, state: 'error' }).tone).toBe('bad');
    expect(headPill({ ...reading, reachable: false, needs_signin: true }).text).toBe('SIGN IN AGAIN');
    expect(headPill({ ...reading, reachable: false, trouble: 'x' }).text).toBe('NOT REACHABLE');
    expect(headPill({ ...reading, pending: { id: 'a' } }).text).toBe('WAITING FOR YOUR YES');
    expect([pollMs(reading), pollMs({ ...reading, state: 'cleaning' }), pollMs({ ...reading, pending: { id: 'a' } }),
            pollMs({ installed: false }), pollMs(null)]).toEqual([15000, 5000, 5000, 15000, 15000]);
  });
});

describe('WALL-E: the owner\'s control', () => {
  test('a refusal is the gateway\'s, in its words; deck-api\'s own 403 is not one', () => {
    expect(isRefusal({ error: 'refused', why: 'the clean switch is off' })).toBe(true);
    expect([isRefusal({ error: 'forbidden' }), isRefusal({ ok: false }), isRefusal({ error: 'refused' }), isRefusal(null)])
      .toEqual([false, false, false, false]);
    expect(answerLine({ error: 'refused', why: 'WALL-E is already cleaning' }, 'Started.'))
      .toEqual({ text: 'Refused: WALL-E is already cleaning', bad: true });
    expect(answerLine({ ok: true, started: 'dock' }, 'On his way.')).toEqual({ text: 'On his way.', bad: false });
    expect(answerLine(null, 'x')).toEqual({ text: 'node1 did not answer', bad: true });
  });

  test('rooms picked from his list, none is the whole floor, and two passes need rooms', () => {
    expect(picked(reading.rooms, ['Hall', 'Gone', 'Kitchen'])).toEqual(['Kitchen', 'Hall']);
    expect(picked(undefined, ['Hall'])).toEqual([]);
    expect(toggle(['Hall'], 'Kitchen')).toEqual(['Hall', 'Kitchen']);
    expect(toggle(['Hall', 'Kitchen'], 'Hall')).toEqual(['Kitchen']);
    expect(cleanBody([], 2)).toEqual({ rooms: [], passes: 1 });
    expect(cleanBody(['Hall'], 2)).toEqual({ rooms: ['Hall'], passes: 2 });
    expect(cleanBody(['Hall'], 1)).toEqual({ rooms: ['Hall'], passes: 1 });
    expect([cleanLabel([], 1), cleanLabel([], 2), cleanLabel(['Hall'], 2), cleanLabel(['Hall', 'Kitchen'], 1)])
      .toEqual(['HOLD TO CLEAN · WHOLE FLOOR', 'HOLD TO CLEAN · WHOLE FLOOR', 'HOLD TO CLEAN · 1 ROOM · TWICE',
                'HOLD TO CLEAN · 2 ROOMS']);
    expect([roomsWords([]), roomsWords(null), roomsWords(['Kitchen', 'Hall'])])
      .toEqual(['the whole floor', 'the whole floor', 'Kitchen, Hall']);
  });

  test('what cannot be sent from here, and why; a switch not reported is not taken for off', () => {
    expect([blocked(reading, 'clean'), blocked(reading, 'pause'), blocked(reading, 'dock')]).toEqual(['', '', '']);
    expect(blocked({ ...reading, switches: { ...reading.switches, on: false } }, 'pause')).toBe('the WALL-E switch is off');
    expect(blocked({ ...reading, switches: { ...reading.switches, clean: false } }, 'clean')).toBe('the Cleaning switch is off');
    expect(blocked({ ...reading, switches: { ...reading.switches, clean: false } }, 'dock')).toBe('');
    expect(blocked({ ...reading, reachable: false, trouble: 'x' }, 'dock')).toBe('nothing can be sent just now');
    expect(blocked({ ...reading, switches: undefined }, 'clean')).toBe('');
    expect(blocked({ installed: false }, 'clean')).toBe('not installed');
  });

  test('every switch the gateway has, each with a plain label', () => {
    expect(SWITCHES.map((s) => s[0])).toEqual(['on', 'clean', 'pause', 'dock', 'douglas', 'word']);
    expect(SWITCHES.every((s) => s[1] && s[2])).toBe(true);
  });
});

describe('WALL-E: the clean that waits for a yes', () => {
  const p = { id: 'r1', rooms: ['Living Room'], passes: 1, line: 'voice', words: 'maybe do the living room later',
              why: 'the rooms are not plainly asked for in your words', left_s: 125 };

  test('what it is, your words quoted, why it waits, and the time left counting down', () => {
    expect(pendingRows(p)).toEqual([
      ['ROOMS', 'Living Room', false],
      ['PASSES', 'one pass', false],
      ['ASKED ON', 'voice', false],
      ['YOUR WORDS · as they were sent with it', '“maybe do the living room later”', true],
      ['WHY IT WAITS', 'the rooms are not plainly asked for in your words', false],
      ['TIME', '2 m 5 s left', false],
    ]);
    expect(pendingRows({ ...p, words: '', line: '' }, 0).map((r) => r[0]))
      .toEqual(['ROOMS', 'PASSES', 'YOUR WORDS · as they were sent with it', 'WHY IT WAITS', 'TIME']);
    expect(pendingRows(null)).toEqual([]);
    expect([leftWords(125, 0), leftWords(125, 70), leftWords(125, 125), leftWords(undefined)])
      .toEqual(['2 m 5 s left', '55 s left', 'no longer waiting', 'no longer waiting']);
  });

  test('the question after the hold says what will move', () => {
    expect(approveWords({ ...p, rooms: [], passes: 1 }).body).toBe(
      'WALL-E will clean the whole floor, one pass. He moves as soon as SharkNinja passes it on.');
  });
});

describe('WALL-E: the journal and the fleet', () => {
  test('a journal line says when, who, what, and a refusal in its words', () => {
    const now = 1_000_000;
    expect(journalLine({ at: (now - 120) * 1000, role: 'douglas', what: 'clean', rooms: ['Kitchen'], passes: 2,
                         line: 'voice', how: 'his word', words: 'clean the kitchen twice', result: 'ok' }, now))
      .toEqual({ text: '2 m ago · Douglas · clean · Kitchen · twice · on voice · his word · “clean the kitchen twice”',
                 bad: false });
    expect(journalLine({ at: (now - 5) * 1000, role: 'owner', what: 'switch', switch: 'clean', after: false,
                         screen: 'app', result: 'ok' }, now).text)
      .toBe('5 s ago · you · switch · clean off · from the app');
    expect(journalLine({ at: (now - 5) * 1000, role: 'owner', what: 'dock', result: 'refused: the dock switch is off' }, now))
      .toEqual({ text: '5 s ago · you · dock · refused: the dock switch is off', bad: true });
  });

  test('he is in the fleet list where /api/fleet lists him, and nowhere else', () => {
    const now = 1_000_000;
    expect(fleetRow(null)).toBeNull();
    expect(fleetRow({ machines: [{ id: 'node1', up: true }] })).toBeNull();
    const fleet = { machines: [{ id: 'walle', name: 'WALL-E', role: 'physical operations', up: true }] };
    expect(fleetRow(fleet)).toEqual({ name: 'WALL-E', says: 'up', up: true, bad: false,
                                      more: { text: 'physical operations', bad: false } });
    const rows = fleetRows({}, fleet, now);
    expect(rows.map((r) => r.name)).toEqual(['DOUG DUALBOOT', 'DOUG PRIME', 'MINIDOUG4', 'DOUGMOBILE', 'DOUGLAS', 'DOUGVOICE',
                                              'WALL-E']);
    expect(fleetRows({}, { machines: [] }, now).length).toBe(6);
  });
});

describe('WALL-E: a gateway that gives no reading, and the menu', () => {
  const silent = { installed: true, error: 'refused', why: "WALL-E's gateway did not answer (TimeoutError)" };

  test('installed with no reading says so in its words, and nothing can be sent', () => {
    expect(silentLine(silent)).toBe("WALL-E's gateway on node1 gave no reading: WALL-E's gateway did not answer (TimeoutError)");
    expect(silentLine(reading)).toBe('');
    expect(silentLine({ installed: false })).toBe('');
    expect(headPill(silent)).toEqual({ text: 'NO READING', tone: 'bad' });
    expect(blocked(silent, 'pause')).toBe('there is no reading of him');
    // His own error is an error, not a refusal.
    expect(isRefusal({ ...reading, error: { code: 7, text: 'Stuck' } })).toBe(false);
  });

  test('the frame says when a clean waits, and the menu marks it', () => {
    const p = { id: 'r1', rooms: ['Hall'], passes: 1, why: 'w', left_s: 100 };
    const frame = { walle: { ...reading, answering: true, pending: p } };
    expect(frameWaiting(frame)).toEqual(p);
    expect(frameWaiting({ walle: { installed: true, answering: false, pending: p } })).toBeNull();
    expect(frameWaiting({})).toBeNull();
    expect(frameWaiting(null)).toBeNull();
    expect(badge('approval', frame, null)).toEqual({ text: 'WALL-E WAITING', tone: 'busy' });
    expect(badge('walle', frame, null)).toEqual({ text: 'WAITING FOR YOUR YES', tone: 'busy' });
    expect(menuMark(frame, null)).toBe('busy');
    expect(badge('approval', { walle: { ...reading, answering: true } }, null)).toBeNull();
    expect(menuMark({ walle: { ...reading, answering: true } }, null)).toBe('');
  });

  test('his page in the menu: nothing before he is installed, his state after', () => {
    expect(frameBadge({ walle: { installed: false } })).toBeNull();
    expect(badge('walle', { walle: { installed: false } }, null)).toBeNull();
    expect(badge('walle', {}, null)).toBeNull();
    expect(badge('walle', { walle: { installed: true, answering: false } }, null)).toEqual({ text: 'NO READING', tone: 'bad' });
    expect(badge('walle', { walle: { ...reading, answering: true } }, null)).toEqual({ text: 'DOCKED', tone: 'ok' });
    expect(badge('walle', { walle: { ...reading, answering: true, state: 'paused' } }, null)).toEqual({ text: 'PAUSED', tone: 'busy' });
  });

  test('a notification about him opens his page', () => {
    expect(pageForPush('walle')).toBe('walle');
    expect(pushTarget({ kind: 'walle' })).toEqual({ page: 'walle', approval: '', ack: false });
  });
});
