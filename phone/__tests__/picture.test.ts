import { pictureId, pictureIds, pictureOf, pictureWhy } from '../src/lib/picture';

const ID = 'p-0123456789ab';

test('a picture is on a turn of his own, with an id in his own form, and nowhere else', () => {
  expect(pictureId({ role: 'assistant', text: 'Here it is.', image: ID })).toBe(ID);
  expect(pictureId({ role: 'user', text: 'draw a fox', image: ID })).toBeNull();
  expect(pictureId({ role: 'assistant', text: 'overheard', image: ID, external: true })).toBeNull();
  for (const image of ['p-0123456789AB', 'p-0123456789abc', '../p-0123456789ab', 'https://x/p-0123456789ab', 42, null, undefined]) {
    expect(pictureId({ role: 'assistant', text: '', image })).toBeNull();
  }
  expect(pictureId(null)).toBeNull();
});

test('the pictures still wanted are the ones in the log, each once', () => {
  const other = 'p-ffffffffffff';
  expect(pictureIds([
    { role: 'user', text: 'a fox' }, { role: 'assistant', text: 'done', image: ID },
    { role: 'user', text: 'again', image: other }, { role: 'assistant', text: 'the same one', image: ID },
    { role: 'assistant', text: 'and another', image: other },
  ])).toEqual([ID, other]);
  expect(pictureIds(null)).toEqual([]);
});

test('an answer is a picture only when it is the one asked for, and a JPEG or a PNG', () => {
  const answer = { ok: true, id: ID, kind: 'image/png', picture: 'iVBORw0KGgo=' };
  expect(pictureOf(answer, ID)).toEqual({ kind: 'image/png', b64: 'iVBORw0KGgo=', name: 'douglas-' + ID + '.png' });
  expect(pictureOf({ ...answer, kind: 'image/jpeg' }, ID)!.name).toBe('douglas-' + ID + '.jpg');
  expect(pictureOf(answer, 'p-ffffffffffff')).toBeNull();
  expect(pictureOf({ ...answer, ok: false }, ID)).toBeNull();
  for (const kind of ['image/svg+xml', 'text/html', 'toString', 'constructor', '', undefined]) {
    expect(pictureOf({ ...answer, kind }, ID)).toBeNull();
  }
  for (const picture of ['', 'not base64!', 'abc', 'data:image/png;base64,iVBORw0KGgo=', 42, null]) {
    expect(pictureOf({ ...answer, picture }, ID)).toBeNull();
  }
  expect(pictureOf(null, ID)).toBeNull();
});

test('a picture larger than Douglas sends is not taken', () => {
  const most = Math.ceil(6 * 1024 * 1024 / 3) * 4;
  expect(pictureOf({ ok: true, id: ID, kind: 'image/jpeg', picture: 'A'.repeat(most) }, ID)).not.toBeNull();
  expect(pictureOf({ ok: true, id: ID, kind: 'image/jpeg', picture: 'A'.repeat(most + 4) }, ID)).toBeNull();
});

test('why there is no picture: his words when he gave any', () => {
  expect(pictureWhy({ ok: false, text: 'That picture is no longer kept.' }))
    .toBe('That picture is no longer kept. Tap to try again.');
  expect(pictureWhy(null)).toBe('His picture did not load. Tap to try again.');
  expect(pictureWhy({ ok: true, text: 'ignored' })).toBe('His picture did not load. Tap to try again.');
});
