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
    { id: 'abcdef12', at: 1765000000, text: 'ChatGPT kept its facts straight.', conversation: 'c1', participant: 'chatgpt' }]);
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

import { convLine, isConversationId, papersConversation, papersConversations, participantName, participantOf, readingNote }
  from '../src/lib/papers';

test('who was on the other side is only ever one of the two named, or an external AI', () => {
  expect(participantOf('claude')).toBe('claude');
  expect(participantOf('chatgpt')).toBe('chatgpt');
  expect(participantOf(undefined)).toBe('chatgpt');      // an entry from before there was more than one
  expect(participantOf('Frank')).toBe('external');
  expect(participantOf({})).toBe('external');
  expect(participantName('claude')).toBe('Claude');
  expect(participantName('<script>')).toBe('An external AI');
});

test('the journal entries carry who they are about', () => {
  expect(papersEntries({ ok: true, entries: [{ id: 'abcdef12', at: 1, text: 'a', participant: 'claude' },
                                             { id: 'abcdef13', at: 1, text: 'b' }] }).map((e) => e.participant))
    .toEqual(['claude', 'chatgpt']);
});

test('only an id Douglas gave can be asked for', () => {
  for (const ok of ['none', 'yLGK2_wtjGUJu285KVyPMUGf', '-_eFsutm6PbcDS_R9aIARdWT']) expect(isConversationId(ok)).toBe(true);
  for (const bad of ['', 'x', '../../x', 'a/b c', 'none/x', 42, null, undefined, 'x'.repeat(65)]) {
    expect(isConversationId(bad)).toBe(false);
  }
});

test('the list of conversations leaves out what is not one, and says who and when', () => {
  const r = { ok: true, conversations: [
    { id: 'conv-one', participant: 'claude', started: 1765000000, ended: 1765000100, exchanges: 3, answered: 3,
      opening: 'Hello', journal: 1 },
    { id: '../x', exchanges: 1 }, null, { id: 'none', exchanges: 1, started: 1, ended: 2, participant: 'weird' }] };
  const list = papersConversations(r);
  expect(list.map((c) => [c.id, c.participant, c.exchanges])).toEqual([['conv-one', 'claude', 3], ['none', 'external', 1]]);
  expect(convLine(list[0])).toMatch(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2} · Claude · 3 exchanges · 1 note$/);
  expect(convLine({ ...list[0], exchanges: 1, journal: 0 })).toMatch(/ · Claude · 1 exchange$/);
  expect(papersConversations({ ok: false, conversations: r.conversations })).toEqual([]);
});

test('one conversation is read as text, side by side with his notes, or not at all', () => {
  const r = { ok: true, id: 'conv-one', participant: 'chatgpt', earlier: 2, cut: true,
              exchanges: [{ at: 5, participant: 'chatgpt', asked: 'Q', answered: 'A', ok: true, model: 'm' },
                          { at: 6, asked: 7, answered: 'x' }, null,
                          { at: 7, participant: 'claude', asked: 'Q2', answered: '', ok: false }],
              journal: [{ id: 'abcdef12', at: 9, text: 'My note.', participant: 'chatgpt' }, { id: '../x', text: 'no' }] };
  const got = papersConversation(r)!;
  expect(got.exchanges.map((x) => [x.asked, x.answered, x.ok, x.participant])).toEqual(
    [['Q', 'A', true, 'chatgpt'], ['Q2', '', false, 'claude']]);
  expect(got.journal.map((e) => [e.text, e.conversation])).toEqual([['My note.', 'conv-one']]);
  expect(readingNote(got)).toBe('2 earlier exchanges are not shown; a long message is cut short. The exported transcript has all of it.');
  expect(readingNote({ ...got, earlier: 1, cut: false })).toBe('1 earlier exchange is not shown. The exported transcript has all of it.');
  expect(readingNote({ ...got, earlier: 0, cut: false })).toBe('');
  expect(papersConversation({ ok: false })).toBeNull();
  expect(papersConversation({ ok: true, id: '../x', exchanges: [] })).toBeNull();
  expect(papersConversation(null)).toBeNull();
});
