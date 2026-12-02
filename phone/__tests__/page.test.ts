/* A page from Douglas, in the app: how a change stands, where a tapped
   notification or a link leads, what is said of a change that is no longer
   waiting, and the number on the icon. The words are the panel's words
   (tests/test_deck_ui.mjs has the same lines for pi/deck-ui/js/owner.js). */

import {
  approvalRows, confirmWords, cueText, goneWords, HANDED_SAYS, handedHead, handedRows, pageLine, pageState, settledFor,
  settledLine, switchRows, waited,
} from '../src/lib/owner';
import {
  badge, badgeCount, handedOf, linkTarget, markOf, menuMark, presentation, pushTarget, waitingOf,
} from '../src/lib/pages';

const WAITS = { id: 'a1b2c3d4', kind: 'forget', via: 'webui', text: 'This would forget 2 things.',
                asked: 1000, until: 1180, page: null as any };
const paged = (over?: object) => ({ ...WAITS, page: { at: 1010, why: 'They are out.', sent: null, acked: null,
                                                      acked_via: '', ...over } });

describe('how a change that is waiting stands with the owner', () => {
  test('waiting, paged, seen; and none of them when nothing waits', () => {
    expect([pageState(null), pageState({}), pageState(WAITS), pageState({ ...WAITS, page: {} })])
      .toEqual(['none', 'none', 'waiting', 'waiting']);
    expect(pageState(paged())).toBe('paged');
    expect(pageState(paged({ sent: { to: 1, of: 1 } }))).toBe('paged');          // reaching a phone is not being seen
    expect(pageState(paged({ sent: { to: 1, of: 1 }, acked: 1030, acked_via: 'phone' }))).toBe('seen');
    // The short of it that every frame carries reads the same.
    expect(pageState({ id: 'a1b2c3d4', asked: 1000, until: 1180, page: { at: 1010, sent: null, acked: null } })).toBe('paged');
  });
  test('for how long, as a count that can tick', () => {
    expect([waited(1000, 1000), waited(1000, 1007.9), waited(1000, 1161), waited(1000, 4723), waited(1000, 990), waited(null, 1000)])
      .toEqual(['0:00', '0:07', '2:41', '1:02:03', '0:00', '']);
  });
  test('the page in a line, in the panel\'s words', () => {
    expect(pageLine(WAITS, 1020)).toBe('');
    expect(pageLine(paged(), 1022)).toBe('HE PAGED YOU 0:12 AGO · ON ITS WAY TO YOUR PHONE');
    expect(pageLine(paged(), 1050)).toBe('HE PAGED YOU 0:40 AGO · NOT DELIVERED TO A PHONE YET');
    expect(pageLine(paged({ sent: { to: 1, of: 1 } }), 1022)).toBe('HE PAGED YOU 0:12 AGO · IT REACHED YOUR PHONE');
    expect(pageLine(paged({ sent: { to: 1, of: 2 } }), 1022)).toBe('HE PAGED YOU 0:12 AGO · IT REACHED 1 OF 2 PHONES');
    expect(pageLine(paged({ sent: { to: 0, of: 0 } }), 1022)).toBe('HE PAGED YOU 0:12 AGO · IT REACHED NO PHONE: NONE IS REGISTERED');
    expect(pageLine(paged({ sent: { to: 1, of: 1 }, acked: 1040, acked_via: 'phone' }), 1045))
      .toBe('HE PAGED YOU 0:35 AGO · SEEN ON THE PHONE 0:05 AGO');
  });
  test('the mark at the top, in the panel\'s words, and with none of the change\'s', () => {
    expect([cueText(null, 1042), cueText(WAITS, 1042), cueText(paged(), 1042), cueText(paged({ acked: 1040 }), 1042)])
      .toEqual(['', 'DOUGLAS WAITING · 0:42', 'DOUGLAS PAGING · 0:42', 'DOUGLAS WAITING · SEEN · 0:42']);
    expect(/forget|out/i.test(cueText(paged(), 1042))).toBe(false);
  });
  test('paging has a switch of its own, shown only where he is set up to page', () => {
    expect(switchRows({ page_frank: 'off' })).toEqual([{ name: 'page_frank', label: 'paging you', state: 'off',
      does: 'rings your phone about a change that is waiting; cannot answer it' }]);
    expect(switchRows({ memory: 'on' }).some((r) => r.name === 'page_frank')).toBe(false);
  });
});

describe('where a tapped notification leads', () => {
  test('a page leads to the change it is about, and says it was seen', () => {
    expect(pushTarget({ kind: 'page', approval: 'a1b2c3d4' })).toEqual({ page: 'approval', approval: 'a1b2c3d4', ack: true });
  });
  test('the plainer notice that a yes is waiting leads there too, and says nothing was seen', () => {
    expect(pushTarget({ kind: 'approval', approval: 'a1b2c3d4' })).toEqual({ page: 'approval', approval: 'a1b2c3d4', ack: false });
    expect(pushTarget({ kind: 'approval' })).toEqual({ page: 'approval', approval: '', ack: false });
  });
  test('what does not read as the number of a change is not passed on as one, and nothing is said seen of it', () => {
    for (const approval of ['../../etc', 'A1B2C3D4', 'a1b2', '', 7, null, { id: 'a1b2c3d4' }, 'a1b2c3d4 '.repeat(8)]) {
      expect(pushTarget({ kind: 'page', approval })).toEqual({ page: 'approval', approval: '', ack: false });
    }
  });
  test('a notification can carry nothing that is an answer: only where to go comes out of it', () => {
    const t = pushTarget({ kind: 'page', approval: 'a1b2c3d4', yes: true, ack: false, via: 'deck', id: 'ffff0000' });
    expect(t).toEqual({ page: 'approval', approval: 'a1b2c3d4', ack: true });
    expect(Object.keys(t || {}).sort()).toEqual(['ack', 'approval', 'page']);
  });
  test('the others lead where they did, and one that only sets the badge leads nowhere', () => {
    expect(pushTarget({ kind: 'badge' })).toBeNull();
    expect([pushTarget({ kind: 'probe' }), pushTarget({ kind: 'notice' }), pushTarget({ kind: 'test' }), pushTarget({}),
            pushTarget(null), pushTarget(undefined), pushTarget('page')].map((t) => t && t.page))
      .toEqual(['fleet', 'notices', 'notices', 'notices', 'notices', 'notices', 'notices']);
  });
});

describe('where a link into the app leads', () => {
  test('to the change, by its number or without', () => {
    expect(linkTarget('dougdeck://approval')).toEqual({ page: 'approval', approval: '', ack: false });
    expect(linkTarget('dougdeck://approval/a1b2c3d4')).toEqual({ page: 'approval', approval: 'a1b2c3d4', ack: false });
    expect(linkTarget('dougdeck://approval?id=a1b2c3d4')).toEqual({ page: 'approval', approval: 'a1b2c3d4', ack: false });
    expect(linkTarget(' DOUGDECK://approval/a1b2c3d4 ')).toEqual({ page: 'approval', approval: 'a1b2c3d4', ack: false });
  });
  test('a number that is not one opens the page with none, and a link never says a page was seen', () => {
    for (const url of ['dougdeck://approval/NOPE', 'dougdeck://approval/../../etc', 'dougdeck://approval?id=a1b2c3d4&yes=true',
                       'dougdeck://approval/a1b2c3d4/approve']) {
      expect(linkTarget(url)).toEqual({ page: 'approval', approval: '', ack: false });
    }
  });
  test('anything else is not ours to open', () => {
    for (const url of ['dougdeck://approvals', 'dougdeck://dataUrl=dougdeckShareKey', 'https://example.com/approval/a1b2c3d4',
                       'approval/a1b2c3d4', '', null, undefined, 7]) {
      expect(linkTarget(url)).toBeNull();
    }
  });
});

describe('a notification that arrives with the app in front', () => {
  test('a page sounds; the others are shown without a sound; one that only sets the badge shows nothing', () => {
    expect(presentation('page')).toEqual({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: true, shouldSetBadge: true });
    expect(presentation('approval')).toEqual({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: false, shouldSetBadge: true });
    expect(presentation('badge')).toEqual({ shouldShowBanner: false, shouldShowList: false, shouldPlaySound: false, shouldSetBadge: true });
    for (const kind of ['notice', 'probe', 'test', undefined]) {
      expect(presentation(kind)).toEqual({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: false, shouldSetBadge: false });
    }
  });
});

describe('what is waiting, and the number on the icon', () => {
  const frame = (waiting: any, up = true) => ({ douglas: { up, model: { state: 'running' }, waiting } });
  const read = (pending: any) => ({ agent: true, voice: { pending } });
  const short = { id: 'a1b2c3d4', asked: 1000, until: 1180, page: null as any };
  test('from his own state where that has been read: it is the fresher', () => {
    expect(waitingOf(frame(null), read(WAITS), 1100)).toBe(WAITS);
    expect(waitingOf(frame(short), read(null), 1100)).toBeNull();      // answered since the frame was made
    expect([badgeCount(frame(null), read(WAITS), 1100), badgeCount(frame(short), read(null), 1100)]).toEqual([1, 0]);
  });
  test('and from the frame where it has not: with Douglas unread, the mark still shows', () => {
    for (const d of [undefined, null, { agent: false, why: 'douglas-agent did not answer' }]) {
      expect(waitingOf(frame(short), d, 1100)).toBe(short);
      expect(badgeCount(frame(short), d, 1100)).toBe(1);
    }
    expect(badgeCount(frame(short, false), null, 1100)).toBe(0);       // a frame of a machine that is down says nothing
    expect(badgeCount(null, null, 1100)).toBe(0);
  });
  test('a change whose time has run out is not waiting: it can no longer be answered', () => {
    expect([badgeCount(frame(short), null, 1180), badgeCount(frame(null), read(WAITS), 1181)]).toEqual([0, 0]);
    expect(menuMark(frame(short), null, 1181)).toBe('');
  });
  test('the menu says how it stands, beside the page it is answered on and beside Douglas', () => {
    expect(badge('approval', frame(null), read(null), 1100)).toBeNull();
    expect(badge('approval', frame(short), null, 1100)).toEqual({ text: 'WAITING', tone: 'busy' });
    expect(badge('approval', frame(null), read(paged()), 1100)).toEqual({ text: 'PAGING YOU', tone: 'busy' });
    expect(badge('approval', frame(null), read(paged({ acked: 1050, acked_via: 'deck' })), 1100))
      .toEqual({ text: 'WAITING · SEEN', tone: 'busy' });
    expect(badge('douglas', frame(short), null, 1100)).toEqual({ text: 'WAITING FOR A YES', tone: 'busy' });
    expect(menuMark(frame(short), null, 1100)).toBe('busy');
    expect(badge('approval', null, null, 1100)).toBeNull();
  });
});

describe('the screen a change is answered on', () => {
  test('who asks, what, when; and where he paged, how that stands and why, headed as his own words', () => {
    expect(approvalRows(null, 1042)).toEqual([]);
    const plain = approvalRows(WAITS, 1042);
    expect(plain.map((r) => r[0])).toEqual(['FROM', 'WHAT HE ASKS', 'WHEN']);
    expect(plain[0][1]).toBe('DOUGLAS · asked on the chat page');
    expect(plain[1][1]).toBe('FORGETTING');
    expect(plain[2][1]).toMatch(/^asked at \d\d:\d\d · 0:42 ago · 2 m 18 s left$/);
    const rung = approvalRows(paged({ sent: { to: 1, of: 1 } }), 1042);
    expect(rung.map((r) => r[0])).toEqual(['FROM', 'WHAT HE ASKS', 'WHEN', 'HIS PAGE', 'HIS REASON FOR PAGING · his own words']);
    expect(rung.slice(3).map((r) => r[1])).toEqual(['HE PAGED YOU 0:32 AGO · IT REACHED YOUR PHONE', 'They are out.']);
    expect(approvalRows({ ...WAITS, kind: 'new', via: 'elsewhere' }, 1042).slice(0, 2).map((r) => r[1]))
      .toEqual(['DOUGLAS · asked on another line', 'A CHANGE']);
  });
  test('an approval is asked about in full before it is sent', () => {
    expect(confirmWords({ kind: 'push' })).toEqual({
      title: 'Approve this push?', yes: 'Approve', no: 'Not yet',
      body: 'Douglas will do exactly what was read back to you, and nothing else. ' +
            'This is your yes, and it cannot be taken back once he has acted on it.',
    });
    expect([confirmWords({ kind: 'records' }).title, confirmWords({ kind: 'new' }).title, confirmWords(null).title])
      .toEqual(['Approve this change to your records?', 'Approve this change?', 'Approve this change?']);
  });
});

describe('a change that was come for and is no longer waiting', () => {
  const rows = [{ id: 'a1b2c3d4', how: 'refused', via: 'voice', at: 500 }, { id: 'ffff0000', how: 'expired', via: '', at: 700 },
                { id: 'a1b2c3d4', how: 'approved', via: 'deck', at: 880 }, { id: 'eeee1111', how: 'dropped', via: 'webui', at: 940 }];
  test('nothing is said where none was come for, or where it is the one waiting', () => {
    expect([goneWords('', WAITS, rows, 1000), goneWords('a1b2c3d4', WAITS, rows, 1000), goneWords('', null, rows, 1000)])
      .toEqual(['', '', '']);
  });
  test('what became of it, where that is still known', () => {
    expect(settledFor(rows, 'a1b2c3d4')).toBe(rows[2]);                  // the last word on it
    expect(goneWords('a1b2c3d4', null, rows, 1000))
      .toBe('The change you came for was approved on the panel, 2 m ago. There is nothing left to answer.');
    expect(goneWords('ffff0000', null, rows, 1000))
      .toBe('The change you came for was not answered in time, 5 m ago. Nothing was changed. Ask him again if it is still wanted.');
    expect(goneWords('eeee1111', null, rows, 1000)).toBe('The change you came for was set aside, 60 s ago. Nothing was changed.');
    expect(goneWords('a1b2c3d4', null, [rows[0]], 1000)).toBe('The change you came for was refused by voice, 8 m ago. Nothing was changed.');
  });
  test('and where it is not, no more than that it can no longer be answered: never a guess', () => {
    for (const settled of [[], null, undefined, 'approved', [{ id: 'a1b2c3d4', how: 'paged' }]]) {
      expect(goneWords('deadbeef', null, settled, 1000))
        .toBe('The change you came for is no longer waiting. It cannot be answered from here.');
    }
  });
  test('with another change waiting, it says that one is not the one come for', () => {
    expect(goneWords('ffff0000', WAITS, rows, 1000)).toMatch(/not answered in time.* Another change is waiting now, below\.$/);
  });
  test('what became of a change, in the panel\'s words', () => {
    expect([settledLine(rows[2]), settledLine(rows[0]), settledLine(rows[1]), settledLine(rows[3]),
            settledLine({ id: 'x', how: 'approved', via: 'phone' }), settledLine({ id: 'x', how: 'paged' }), settledLine(null)])
      .toEqual(['APPROVED ON THE PANEL', 'REFUSED BY VOICE', 'NOT ANSWERED IN TIME · NOTHING WAS CHANGED',
                'SET ASIDE · NOTHING WAS CHANGED', 'APPROVED ON THE PHONE', '', '']);
  });
});

describe('what his code editor has of his: shown, said seen, and never answered here', () => {
  const HAS = { id: 'c0ffee11', asked: 1000, until: 1600, calls: 2, page: null as any };
  const rung = (over?: object) => ({ ...HAS, page: { at: 1090, why: '', sent: { to: 1, of: 1 }, acked: null,
                                                     acked_via: '', ...over } });
  const frame = (waiting: any, up = true) => ({ douglas: { up, model: { state: 'running' }, waiting } });
  const read = (pending: any, handed: any) => ({ agent: true, voice: { pending, handed } });
  const short = { id: 'c0ffee11', asked: 1000, until: 1600, page: null as any, what: 'editor' };

  test('the words over it say how many calls, and none of what they are', () => {
    expect([handedHead(HAS), handedHead({ ...HAS, calls: 1 }), handedHead({ ...HAS, calls: 0 }), handedHead(null)])
      .toEqual(['YOUR CODE EDITOR HAS 2 CALLS OF HIS · IT HAS NOT COME BACK',
                'YOUR CODE EDITOR HAS 1 CALL OF HIS · IT HAS NOT COME BACK',
                'YOUR CODE EDITOR HAS CALLS OF HIS · IT HAS NOT COME BACK',
                'YOUR CODE EDITOR HAS CALLS OF HIS · IT HAS NOT COME BACK']);
    expect(HANDED_SAYS).toMatch(/the answer is given there: nothing on this screen can give it/);
    expect(HANDED_SAYS).toMatch(/still running looks the same/);                 // it is a guess, and says so
  });
  test('the mark says it is at the editor, in the panel\'s words', () => {
    expect([cueText(short, 1042), cueText({ ...rung(), what: 'editor' }, 1100),
            cueText({ ...rung({ acked: 1095 }), what: 'editor' }, 1100)])
      .toEqual(['DOUGLAS WAITING · EDITOR · 0:42', 'DOUGLAS PAGING · EDITOR · 1:40', 'DOUGLAS WAITING · EDITOR · SEEN · 1:40']);
  });
  test('it is not a change: it is never what is waiting for a yes, and puts no number on the icon', () => {
    for (const d of [undefined, null, { agent: false }]) {
      expect(waitingOf(frame(short), d, 1100)).toBeNull();
      expect(badgeCount(frame(short), d, 1100)).toBe(0);
      expect(handedOf(frame(short), d, 1100)).toEqual(short);
      expect(markOf(frame(short), d, 1100)).toEqual(short);
    }
    expect(waitingOf(frame(null), read(null, HAS), 1100)).toBeNull();
    expect(badgeCount(frame(null), read(null, HAS), 1100)).toBe(0);
    expect(handedOf(frame(null), read(null, HAS), 1100)).toEqual({ ...HAS, what: 'editor' });
  });
  test('a change that can be answered comes first', () => {
    const change = { id: 'a1b2c3d4', kind: 'forget', via: 'phone', text: 'x', asked: 1050, until: 1230, page: null as any };
    expect(handedOf(frame(null), read(change, HAS), 1100)).toBeNull();
    expect(markOf(frame(null), read(change, HAS), 1100)).toBe(change);
    expect(badgeCount(frame(null), read(change, HAS), 1100)).toBe(1);
  });
  test('gone when it is no longer said, when the machine is down, and from his own state where that is read', () => {
    expect([handedOf(frame(short), null, 1600), handedOf(frame(short, false), null, 1100), handedOf(null, null, 1100),
            handedOf(frame(short), read(null, null), 1100)])
      .toEqual([null, null, null, null]);
    // A frame's plain change is not taken for what the editor has.
    expect(handedOf(frame({ id: 'a1b2c3d4', asked: 1000, until: 1180, page: null }), null, 1181)).toBeNull();
  });
  test('the menu says where it is, and marks that something wants looking at', () => {
    expect(badge('approval', frame(short), null, 1100)).toEqual({ text: 'AT THE EDITOR', tone: 'busy' });
    expect(badge('approval', frame(null), read(null, rung()), 1100)).toEqual({ text: 'PAGING · EDITOR', tone: 'busy' });
    expect(badge('approval', frame(null), read(null, rung({ acked: 1095, acked_via: 'phone' })), 1100))
      .toEqual({ text: 'EDITOR · SEEN', tone: 'busy' });
    expect(menuMark(frame(short), null, 1100)).toBe('busy');
    expect(badge('douglas', frame(short), null, 1100)).not.toEqual({ text: 'WAITING FOR A YES', tone: 'busy' });
  });
  test('the page a tapped notification leads to: where, what, since when, the page; nothing to answer', () => {
    const rows = handedRows(rung(), 1100);
    expect(rows.map((r) => r[0])).toEqual(['WHERE', 'WHAT IT IS', 'WHEN', 'HIS PAGE']);
    expect(rows[0][1]).toBe('IN YOUR CODE EDITOR · not on this screen');
    expect(rows[2][1]).toMatch(/^handed over at \d\d:\d\d · 1:40 ago$/);
    expect(rows[3][1]).toBe('HE PAGED YOU 0:10 AGO · IT REACHED YOUR PHONE');
    expect(handedRows(HAS, 1100).map((r) => r[0])).toEqual(['WHERE', 'WHAT IT IS', 'WHEN']);
    expect(handedRows(null, 1100)).toEqual([]);
    // A page about it leads where every page leads, and says it was seen: that is not an answer.
    expect(pushTarget({ kind: 'page', approval: 'c0ffee11' })).toEqual({ page: 'approval', approval: 'c0ffee11', ack: true });
  });
  test('what became of it, in the panel\'s words and in a sentence', () => {
    const row = (how: string) => ({ id: 'c0ffee11', kind: 'editor', how, via: 'editor', at: 940 });
    expect([settledLine(row('returned')), settledLine(row('left')), settledLine(row('expired')), settledLine(row('approved'))])
      .toEqual(['THE EDITOR CAME BACK', 'THE EDITOR WENT ON TO SOMETHING ELSE',
                'THE EDITOR DID NOT COME BACK · NO LONGER WAITED ON', '']);
    expect(goneWords('c0ffee11', null, [row('returned')], 1000))
      .toBe('What you came for is over: your code editor came back to him, 60 s ago. There was nothing to answer here.');
    expect(goneWords('c0ffee11', null, [row('left')], 1000))
      .toBe('What you came for is over: your code editor went on to something else, 60 s ago. There was nothing to answer here.');
    expect(goneWords('c0ffee11', null, [row('expired')], 1000))
      .toBe('What you came for is no longer waited on: your code editor did not come back, 60 s ago. ' +
            'There was nothing to answer here.');
    expect(goneWords('c0ffee11', { ...HAS, what: 'editor' }, [], 1000)).toBe('');     // it is the one on the screen
    expect(goneWords('ffff0000', { ...HAS, what: 'editor' }, [], 1000))
      .toMatch(/no longer waiting.* His code editor has other calls of his now, below\.$/);
  });
});
