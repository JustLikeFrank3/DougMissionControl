/* The two machines that work for Douglas, and the addresses in what he says.

   lib/crew.ts is a port of pi/deck-ui/js/crew.js, which is the
   specification and has its own tests (tests/test_deck_ui.mjs). Here the
   port is held to it: for every case both suites share, the app says what
   the panel says, to the letter. */

declare const require: any, __dirname: string;   // the test runner's, not the phone's
const fs = require('fs'), path = require('path');

import { acqView, labView } from '../src/lib/crew';
import { linkPieces, opens } from '../src/lib/links';

const panel = require('../../pi/deck-ui/js/crew.js');
const CASES = JSON.parse(fs.readFileSync(path.join(__dirname, '..', '..', 'tests', 'fixtures', 'crew_cases.json'), 'utf8'));
const plain = (v: unknown) => JSON.parse(JSON.stringify(v));

describe('Old Man Doug and PhotoLab, as the panel says them', () => {
  test.each(Object.keys(CASES.acq))('Old Man Doug: %s', (name) => {
    expect(plain(acqView(CASES.acq[name], CASES.now))).toEqual(plain(panel.acqView(CASES.acq[name], CASES.now)));
  });
  test.each(Object.keys(CASES.lab))('the card: %s', (name) => {
    const [frame, compute] = CASES.lab[name];
    expect(plain(labView(frame, compute, CASES.now))).toEqual(plain(panel.labView(frame, compute, CASES.now)));
  });
  test('a deck that does not know Old Man Doug shows nothing for him', () => {
    expect(acqView(undefined, CASES.now)).toBeNull();
  });
  test('the app has the readings it needs for a narrow tile', () => {
    const v = labView(CASES.lab.ready[0], CASES.lab.ready[1], CASES.now);
    expect(v.meters.map((m) => [m.k, m.v, m.us])).toEqual(
      [['GPU', '7', '%'], ['VRAM', '1.2', '/16G'], ['TEMP', '50', '°C'], ['PICTURES', '5', 'made']]);
    expect(acqView(CASES.acq.working, CASES.now)!.meters[0]).toMatchObject({ k: 'RUNNING', v: '2', us: 'of 2' });
  });
});

describe('a web address in something he said', () => {
  const urls = (text: string) => linkPieces(text).filter((p) => p.url).map((p) => p.url);
  const whole = (text: string) => linkPieces(text).map((p) => p.text).join('');

  test('is found among the words, and the line is still the line', () => {
    const line = 'The visor is listed at https://www.example.com/agv/k6-s-visor and nowhere else.';
    expect(linkPieces(line)).toEqual([
      { text: 'The visor is listed at ' },
      { text: 'https://www.example.com/agv/k6-s-visor', url: 'https://www.example.com/agv/k6-s-visor' },
      { text: ' and nowhere else.' }]);
    expect(whole(line)).toBe(line);
  });
  test('ends where the sentence goes on', () => {
    expect(urls('See https://example.com/a.')).toEqual(['https://example.com/a']);
    expect(urls('Two: https://example.com/a, https://example.org/b; done')).toEqual(
      ['https://example.com/a', 'https://example.org/b']);
    expect(urls('(source: https://example.com/a)')).toEqual(['https://example.com/a']);
    expect(urls('[the page](https://example.com/a?x=1&y=2)')).toEqual(['https://example.com/a?x=1&y=2']);
    expect(urls('**https://example.com/a**')).toEqual(['https://example.com/a']);
    expect(urls('<https://example.com/a>')).toEqual(['https://example.com/a']);
    expect(urls('1. A visor (2025) https://example.com/a\n2. Another https://example.org/b')).toEqual(
      ['https://example.com/a', 'https://example.org/b']);
  });
  test('keeps a bracket that is its own', () => {
    expect(urls('https://en.wikipedia.org/wiki/Visor_(helmet) is the article')).toEqual(
      ['https://en.wikipedia.org/wiki/Visor_(helmet)']);
    expect(urls('(https://en.wikipedia.org/wiki/Visor_(helmet))')).toEqual(
      ['https://en.wikipedia.org/wiki/Visor_(helmet)']);
  });
  test('is the address shown: nothing is opened that is not on the screen', () => {
    for (const p of linkPieces('a https://example.com/x b http://example.org/y?z=1#top c')) {
      if (p.url) expect(p.url).toBe(p.text);
    }
  });
  test('only http and https, written out', () => {
    expect(urls('call tel:5551234, open file:///etc/passwd, or dougdeck://approval, or javascript:alert(1)')).toEqual([]);
    expect(urls('example.com and www.example.com are only words')).toEqual([]);
    expect(urls('HTTPS://EXAMPLE.COM/A works')).toEqual(['HTTPS://EXAMPLE.COM/A']);
  });
  test('not one that carries a name and a password, or has no host', () => {
    expect(urls('https://user:pass@example.com/a')).toEqual([]);
    expect(urls('https://example.com@evil.example/a')).toEqual([]);
    expect(urls('https:// and http://? are not addresses')).toEqual([]);
    expect(opens('https://example.com')).toBe(true);
    expect(opens('https://example.com:8443/a')).toBe(true);
    expect(opens('https://-bad.example')).toBe(false);
    expect(whole('https://user:pass@example.com/a stays as words')).toBe('https://user:pass@example.com/a stays as words');
  });
  test('a line with none is one piece, and nothing at all is none', () => {
    expect(linkPieces('It is 19:08 on Tuesday.')).toEqual([{ text: 'It is 19:08 on Tuesday.' }]);
    expect(linkPieces('')).toEqual([]);
    expect(linkPieces(undefined as unknown as string)).toEqual([]);
  });
});
