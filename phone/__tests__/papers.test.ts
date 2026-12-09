import { entryWhen, exportName, papersEntries, papersSummary } from '../src/lib/papers';

const list = { ok: true, exchanges: 12, conversations: 3, entries: [
  { id: 'abcdef12', at: 1765000000, text: 'ChatGPT kept its facts straight.', conversation: 'c1' },
  { id: '../../x', at: 1, text: 'not an id' },
  { id: 'ffffffff', at: 2, text: 42 },
  null,
] };

test('the line over the journal says how much there is, or why there is nothing', () => {
  expect(papersSummary(list)).toBe('12 exchanges in 3 conversations · 1 journal entry');
  expect(papersSummary({ ok: true, exchanges: 1, conversations: 1, entries: [] }))
    .toBe('1 exchange in 1 conversation · no journal entries yet');
  expect(papersSummary({ ok: false, text: 'The Douglas Papers are switched off on Douglas.' }))
    .toBe('The Douglas Papers are switched off on Douglas.');
  expect(papersSummary(null)).toBe('Douglas did not answer.');
});

test('only real entries are shown, and only with an id that can be sent back', () => {
  expect(papersEntries(list)).toEqual([
    { id: 'abcdef12', at: 1765000000, text: 'ChatGPT kept its facts straight.', conversation: 'c1' }]);
  expect(papersEntries({ ok: false, entries: list.entries })).toEqual([]);
});

test('the exported file has a safe name', () => {
  const day = new Date(2026, 11, 8);
  expect(exportName('douglas-papers-2026-12-08.md', day)).toBe('douglas-papers-2026-12-08.md');
  for (const bad of ['../etc/passwd.md', '.hidden.md', 'a/b.md', 'x.sh', 42, undefined]) {
    expect(exportName(bad, day)).toBe('douglas-papers-2026-12-08.md');
  }
});

test('an entry shows its date and time', () => {
  expect(entryWhen(new Date(2026, 11, 8, 9, 5).getTime() / 1000)).toBe('2026-12-08 09:05');
});
