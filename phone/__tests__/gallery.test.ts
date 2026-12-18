/* PhotoLab: what arrives is made what it should be, what was not recorded
   says so, and only an id the gallery made is ever sent back. */

import {
  artAspect, artMeta, artMime, artSize, artTitle, artWhen, backendName, collectionName, downloadName, galleryCollection,
  galleryItem, galleryItems, galleryList, galleryPill, galleryTone, imagePath, inCollection, isArtId, listBody, metaRows,
  NOT_RECORDED, PAGE, recoveredNote, refusal, SORTS, tilePath,
} from '../src/lib/gallery';

const A = 'g-0123456789abcdef', B = 'g-fedcba9876543210';
const made = new Date(2026, 11, 18, 5, 17).getTime() / 1000;

const studio = {
  id: A, at: made, registered: made + 60, kind: 'image/jpeg', bytes: 421888, width: 1024, height: 768,
  title: 'Douglas painting in his studio', caption: 'Asked for on the phone.', favorite: true, featured: true,
  deleted: false, audience: 'owner', origin: 'draw', thumb: true, collections: ['fleet', 3], pids: ['p-cbc11cb9a373'],
};
const answer = {
  ok: true, total: 8,
  items: [
    studio,
    { id: B },
    { id: A, title: 'the same one again' },
    { id: '../../etc/passwd', title: 'not an id' },
    { id: 'g-0123456789ABCDEF' },
    { title: 'no id at all' },
    null, 42, 'g-0123456789abcdef',
  ],
  collections: [
    { id: 'fleet', name: 'Fleet Portraits', count: 3, system: true },
    { id: 3, name: ' Boats ', count: '2' },
    { id: 'a b', name: 'not an id' },
    { id: 'x', name: '' },
    null,
  ],
  featured: studio,
  stats: { count: 8, favorites: 1, deleted: 0, bytes: 3000000, newest: made },
};

describe('an id', () => {
  test('is g- and sixteen hex digits, and nothing else', () => {
    for (const ok of [A, B, 'g-0000000000000000']) expect(isArtId(ok)).toBe(true);
    for (const bad of ['', 'g-', 'g-0123456789abcde', 'g-0123456789abcdef0', 'g-0123456789ABCDEF', 'p-cbc11cb9a373',
                       A + '&download=1', ' ' + A, A + '\n', '../' + A, 42, null, undefined, {}, [A]]) {
      expect(isArtId(bad)).toBe(false);
    }
  });
});

describe('a list answer', () => {
  test('only real artworks are shown, each once, in the order sent', () => {
    const items = galleryItems(answer);
    expect(items.map((a) => a.id)).toEqual([A, B]);
    expect(items[0]).toEqual({
      id: A, at: made, registered: made + 60, kind: 'image/jpeg', bytes: 421888, width: 1024, height: 768,
      title: 'Douglas painting in his studio', caption: 'Asked for on the phone.', favorite: true, featured: true,
      deleted: false, audience: 'owner', origin: 'draw', thumb: true, collections: ['fleet', 3], pids: ['p-cbc11cb9a373'],
    });
  });
  test('an artwork with nothing but an id has nothing invented for it', () => {
    expect(galleryItems(answer)[1]).toEqual({
      id: B, at: null, registered: null, kind: '', bytes: null, width: null, height: null, title: '', caption: '',
      favorite: false, featured: false, deleted: false, audience: '', origin: '', thumb: false, collections: [], pids: [],
    });
  });
  test('fields of the wrong shape are dropped, and long ones cut', () => {
    const [a] = galleryItems({ ok: true, items: [{
      id: A, at: 'soon', bytes: -4, width: 0, height: 'tall', title: 42, caption: 'c'.repeat(900), favorite: 'yes',
      thumb: 1, deleted: 1, collections: ['ok', 'a b', {}, null, 7, -1, 1.5], pids: ['p-cbc11cb9a373', '../x', 9],
    }] });
    expect([a.at, a.bytes, a.width, a.height, a.title, a.favorite, a.thumb, a.deleted])
      .toEqual([null, null, null, null, '', false, true, true]);
    expect(a.caption.length).toBe(500);
    expect(a.collections).toEqual(['ok', 7]);
    expect(a.pids).toEqual(['p-cbc11cb9a373']);
  });
  test('a time may be seconds, milliseconds or a written date', () => {
    const at = (v: unknown) => galleryItems({ ok: true, items: [{ id: A, at: v }] })[0].at;
    expect(at(made)).toBe(made);
    expect(at(made * 1000)).toBe(made);
    expect(at('2026-12-18T05:17:00Z')).toBe(Date.UTC(2026, 11, 18, 5, 17) / 1000);
    for (const none of [0, -5, null, undefined, '', 'yesterday', {}, NaN]) expect(at(none)).toBeNull();
  });
  test('a refusal, no answer, or junk has no artworks', () => {
    for (const bad of [null, undefined, 42, 'ok', {}, { ok: false, items: answer.items }, { ok: true },
                       { ok: true, items: 'many' }, { ok: true, items: {} }]) {
      expect(galleryItems(bad)).toEqual([]);
    }
  });
  test('the whole of it: the total, the collections, the featured one, the counts', () => {
    const got = galleryList(answer)!;
    expect(got.total).toBe(8);
    expect(got.items.length).toBe(2);
    expect(got.collections).toEqual([
      { id: 'fleet', name: 'Fleet Portraits', count: 3, system: true },
      { id: 3, name: 'Boats', count: 2, system: false },
    ]);
    expect(got.featured && got.featured.id).toBe(A);
    expect(got.stats).toEqual({ count: 8, favorites: 1, deleted: 0, bytes: 3000000, newest: made });
  });
  test('the featured one may be named by its id, and is none when it is not among them', () => {
    expect(galleryList({ ...answer, featured: B })!.featured!.id).toBe(B);
    for (const none of ['g-aaaaaaaaaaaaaaaa', 'studio', null, undefined, 42, { id: 'x' }]) {
      expect(galleryList({ ...answer, featured: none })!.featured).toBeNull();
    }
  });
  test('a total that is missing or too small is never less than what is shown', () => {
    expect(galleryList({ ok: true, items: [studio] })!.total).toBe(1);
    expect(galleryList({ ok: true, total: 0, items: [studio] })!.total).toBe(1);
    expect(galleryList({ ok: true, total: 'x', items: [] })!.total).toBe(0);
  });
  test('counts that did not arrive are not zeros', () => {
    expect(galleryList({ ok: true, items: [] })!.stats)
      .toEqual({ count: null, favorites: null, deleted: null, bytes: null, newest: null });
  });
  test('no answer and a refusal are not a list, and say why', () => {
    expect(galleryList(null)).toBeNull();
    expect(galleryList({ ok: false, text: 'The gallery is switched off on Douglas.' })).toBeNull();
    expect(refusal(null)).toBe('Douglas did not answer.');
    expect(refusal({ ok: false })).toBe('Douglas did not answer.');
    expect(refusal({ ok: false, text: 'The gallery is switched off on Douglas.' })).toBe('The gallery is switched off on Douglas.');
    expect(refusal({ ok: false, text: 42 }, 'Not saved.')).toBe('Not saved.');
  });
});

describe('one artwork, and a collection', () => {
  test('the item of an answer, or null', () => {
    expect(galleryItem({ ok: true, item: studio })!.id).toBe(A);
    for (const bad of [null, {}, { ok: true }, { ok: false, item: studio }, { ok: true, item: { id: 'x' } }, { ok: true, item: A }]) {
      expect(galleryItem(bad)).toBeNull();
    }
  });
  test('the collection of an answer, or null', () => {
    expect(galleryCollection({ ok: true, collection: { id: 9, name: 'Barns', count: 0 } }))
      .toEqual({ id: 9, name: 'Barns', count: 0, system: false });
    for (const bad of [null, { ok: true }, { ok: false, collection: { id: 9, name: 'Barns' } },
                       { ok: true, collection: { id: '../x', name: 'Barns' } }, { ok: true, collection: { id: 9 } }]) {
      expect(galleryCollection(bad)).toBeNull();
    }
  });
  test('membership does not depend on whether the id came as a word or a number', () => {
    const a = galleryItem({ ok: true, item: studio })!;
    expect([inCollection(a, 'fleet'), inCollection(a, 3), inCollection(a, '3'), inCollection(a, 4), inCollection(a, '')])
      .toEqual([true, true, true, false, false]);
  });
  test('a name for a new collection is one line of sixty characters at most', () => {
    expect(collectionName('  Fleet\n  Portraits ')).toBe('Fleet Portraits');
    expect(collectionName('x'.repeat(90)).length).toBe(60);
    for (const none of ['', '   ', '\n', null, undefined, 42]) expect(collectionName(none)).toBe('');
  });
});

describe('how it was made', () => {
  const full = {
    prompt_original: 'paint yourself in your studio', prompt_effective: 'an old man painting at an easel, oil',
    model: 'sdxl-turbo', seed: 1234, size: '1024x768', steps: 4, guidance: 0, backend: 'card', device: 'cuda:0',
    decision: 'card', fallback: 'the card was busy', queue_s: 0, load_s: 3.21, infer_s: 12.34, total_s: 15.55,
    conversation: 'yLGK2_wtjGUJu285KVyPMUGf', line: 'phone', parent: null, source: 'recorded',
  };
  const value = (meta: unknown, k: string) => metaRows(meta).filter((r) => r.k === k)[0].v;

  test('every field, in one order, when all of it was recorded', () => {
    expect(metaRows(full)).toEqual([
      { k: 'ORIGINAL PROMPT', v: 'paint yourself in your studio' },
      { k: 'EFFECTIVE PROMPT', v: 'an old man painting at an easel, oil' },
      { k: 'MODEL', v: 'sdxl-turbo' },
      { k: 'SEED', v: '1234' },
      { k: 'SIZE', v: '1024x768' },
      { k: 'STEPS', v: '4' },
      { k: 'GUIDANCE', v: '0' },
      { k: 'BACKEND', v: 'RTX eGPU (workstation)' },
      { k: 'DEVICE', v: 'cuda:0' },
      { k: 'DECISION', v: 'card' },
      { k: 'FALLBACK REASON', v: 'the card was busy' },
      { k: 'QUEUE', v: '0.0 s' },
      { k: 'MODEL LOAD', v: '3.2 s' },
      { k: 'INFERENCE', v: '12.3 s' },
      { k: 'TOTAL', v: '15.6 s' },
      { k: 'CONVERSATION', v: 'yLGK2_wtjGUJu285KVyPMUGf' },
      { k: 'LINE', v: 'phone' },
    ]);
  });
  test('each field that is missing says "not recorded", and the others are untouched', () => {
    const fields: [string, string][] = [
      ['prompt_original', 'ORIGINAL PROMPT'], ['prompt_effective', 'EFFECTIVE PROMPT'], ['model', 'MODEL'], ['seed', 'SEED'],
      ['size', 'SIZE'], ['steps', 'STEPS'], ['guidance', 'GUIDANCE'], ['backend', 'BACKEND'], ['device', 'DEVICE'],
      ['decision', 'DECISION'], ['fallback', 'FALLBACK REASON'], ['queue_s', 'QUEUE'], ['load_s', 'MODEL LOAD'],
      ['infer_s', 'INFERENCE'], ['total_s', 'TOTAL'], ['conversation', 'CONVERSATION'], ['line', 'LINE'],
    ];
    expect(fields.length).toBe(metaRows(full).length);
    for (const [field, k] of fields) {
      for (const missing of [null, undefined, '', '   ', {}, [], NaN, false]) {
        const rows = metaRows({ ...full, [field]: missing });
        expect(rows.filter((r) => r.k === k)[0].v).toBe('not recorded');
        expect(rows.filter((r) => r.v === 'not recorded').length).toBe(1);
      }
      const { [field]: _gone, ...rest } = full as Record<string, unknown>;
      expect(value(rest, k)).toBe('not recorded');
    }
  });
  test('no record at all is seventeen rows of "not recorded", never a blank or a zero', () => {
    for (const none of [null, undefined, {}, 'meta', 42, []]) {
      const rows = metaRows(none);
      expect(rows.length).toBe(17);
      expect(rows.every((r) => r.v === NOT_RECORDED && r.k.length > 0)).toBe(true);
    }
    expect(NOT_RECORDED).toBe('not recorded');
  });
  test('a zero that was recorded is a zero, and a time below zero is not a time', () => {
    expect(value({ queue_s: 0 }, 'QUEUE')).toBe('0.0 s');
    expect(value({ steps: 0 }, 'STEPS')).toBe('0');
    expect(value({ total_s: -1 }, 'TOTAL')).toBe('not recorded');
    expect(value({ infer_s: '12.34' }, 'INFERENCE')).toBe('12.3 s');
    expect(value({ infer_s: 'fast' }, 'INFERENCE')).toBe('not recorded');
  });
  test('the engine is named in words, and one that is neither as it came', () => {
    expect(backendName('card')).toBe('RTX eGPU (workstation)');
    expect(backendName('local')).toBe("Douglas's own engine");
    expect(backendName('cloud')).toBe('cloud');
    expect(backendName(null)).toBe('not recorded');
    expect(value({ backend: 'local' }, 'BACKEND')).toBe("Douglas's own engine");
  });
  test('the record itself: what should be a number is one, or null', () => {
    const m = artMeta({ ...full, steps: '4', seed: null, guidance: 'high' });
    expect([m.steps, m.seed, m.guidance, m.parent, m.source]).toEqual([4, null, null, null, 'recorded']);
  });
  test('a record put together afterwards says so, and one written at the time says nothing', () => {
    expect(recoveredNote({ source: 'recovered' })).toMatch(/recovered afterwards/);
    expect(recoveredNote({ source: 'recovered' })).toMatch(/not recorded/);
    for (const not of [{ source: 'recorded' }, {}, null, undefined, { source: 1 }, 'recovered']) expect(recoveredNote(not)).toBe('');
  });
});

describe('the words beside a picture', () => {
  test('its title, else the first words of its caption, else Untitled', () => {
    expect(artTitle({ title: ' A red barn in snow ', caption: 'x' })).toBe('A red barn in snow');
    expect(artTitle({ title: '', caption: 'a lighthouse at dusk' })).toBe('a lighthouse at dusk');
    expect(artTitle({ title: '  ', caption: 'one two three four five six seven eight' })).toBe('one two three four five six…');
    expect(artTitle({ caption: 'x'.repeat(80) })).toBe('x'.repeat(48) + '…');
    for (const none of [null, undefined, {}, { title: 42, caption: [] }, { title: '', caption: '  ' }]) {
      expect(artTitle(none as any)).toBe('Untitled');
    }
  });
  test('when it was made, or that this was not recorded', () => {
    expect(artWhen({ at: made })).toBe('2026-12-18 05:17');
    for (const none of [null, undefined, {}, { at: null }, { at: 0 }, { at: 'x' }]) {
      expect(artWhen(none as any)).toBe('date not recorded');
    }
  });
  test('its dimensions and size, as far as they are known', () => {
    const [a, b] = galleryItems(answer);
    expect(artSize(a)).toBe('1024 × 768 · 412 KB');
    expect(artSize(b)).toBe('dimensions not recorded · size not recorded');
    expect(artSize({ ...a, bytes: 2621440 })).toBe('1024 × 768 · 2.5 MB');
    expect(artSize({ ...a, bytes: 512 })).toBe('1024 × 768 · 512 B');
  });
  test('the space it hangs in: its own shape, a square when that is not known, never a sliver', () => {
    const [a, b] = galleryItems(answer);
    expect(artAspect(a)).toBeCloseTo(4 / 3);
    expect(artAspect(b)).toBe(1);
    expect(artAspect({ ...a, width: 9000, height: 10 })).toBe(3);
    expect(artAspect({ ...a, width: 10, height: 9000 })).toBeCloseTo(1 / 3);
  });
  test('what kind of file it is', () => {
    expect([artMime({ kind: 'image/png' }), artMime({ kind: 'png' }), artMime({ kind: 'PNG' })])
      .toEqual(['image/png', 'image/png', 'image/png']);
    for (const jpeg of [{ kind: 'image/jpeg' }, { kind: 'jpg' }, { kind: '' }, { kind: 42 }, {}, null, undefined]) {
      expect(artMime(jpeg)).toBe('image/jpeg');
    }
  });
});

describe('what is asked', () => {
  test('nothing chosen is the newest sixty from the top, and nothing else', () => {
    for (const none of [null, undefined, {}]) {
      expect(listBody(none)).toEqual({ op: 'list', sort: 'newest', limit: 60, offset: 0 });
    }
    expect(PAGE).toBe(60);
  });
  test('the search is trimmed and capped at two hundred', () => {
    expect(listBody({ q: '  barn  ' }).q).toBe('barn');
    expect((listBody({ q: 'x'.repeat(500) }).q as string).length).toBe(200);
    for (const none of ['', '   ', 42, null, {}]) expect('q' in listBody({ q: none })).toBe(false);
  });
  test('a sort is only one of the four there are', () => {
    expect(SORTS.map(([k]) => k)).toEqual(['newest', 'oldest', 'largest', 'title']);
    for (const [k] of SORTS) expect(listBody({ sort: k }).sort).toBe(k);
    for (const bad of ['random', 'NEWEST', '', 42, null, 'title; drop']) expect(listBody({ sort: bad }).sort).toBe('newest');
  });
  test('a page is 1 to 200, and starts nowhere before the top', () => {
    const lim = (v: unknown) => listBody({ limit: v }).limit, off = (v: unknown) => listBody({ offset: v }).offset;
    expect([lim(1), lim(200), lim(201), lim(100000), lim(0), lim(-9), lim(12.9), lim('30')]).toEqual([1, 200, 200, 200, 1, 1, 12, 30]);
    expect([lim(null), lim('many'), lim(NaN), lim(Infinity)]).toEqual([60, 60, 60, 60]);
    expect([off(60), off(0), off(-1), off(59.9), off('120'), off(null), off('x')]).toEqual([60, 0, 0, 59, 120, 0, 0]);
  });
  test('only the switches that are on are sent, and a collection only by an id', () => {
    expect(listBody({ favorites: true, deleted: true, collection: 'fleet' }))
      .toEqual({ op: 'list', sort: 'newest', limit: 60, offset: 0, favorites: true, deleted: true, collection: 'fleet' });
    expect(listBody({ collection: 3 }).collection).toBe(3);
    const b = listBody({ favorites: 'yes', deleted: 1, collection: 'a b/../c' });
    expect(['favorites' in b, 'deleted' in b, 'collection' in b]).toEqual([false, false, false]);
    expect('collection' in listBody({ collection: '' })).toBe(false);
  });
});

describe('the names and the addresses', () => {
  test('the saved file is photolab-<id> with its kind, and nothing unsafe', () => {
    expect(downloadName({ id: A, kind: 'image/jpeg' })).toBe('photolab-' + A + '.jpg');
    expect(downloadName({ id: A, kind: 'image/png' })).toBe('photolab-' + A + '.png');
    expect(downloadName({ id: A })).toBe('photolab-' + A + '.jpg');
    for (const bad of [{ id: '../../etc/passwd', kind: 'image/png/../x' }, { id: 'a b', kind: 'sh' }, { id: 42 }, {}, null, undefined]) {
      expect(downloadName(bad)).toMatch(/^photolab-artwork\.(jpg|png)$/);
    }
    expect(downloadName({ id: A, kind: '../../x.sh' })).toMatch(/^[A-Za-z0-9._-]+$/);
  });
  test('the address of a picture is only ever made from a real id', () => {
    expect(imagePath(A, 'thumb')).toBe('/api/douglas/gallery/image?id=' + A + '&size=thumb');
    expect(imagePath(A, 'full')).toBe('/api/douglas/gallery/image?id=' + A + '&size=full');
    expect(imagePath(A, 'huge' as any)).toBe('/api/douglas/gallery/image?id=' + A + '&size=full');
    for (const bad of ['', 'x', A + '&size=full', '../' + A, 'p-cbc11cb9a373', 42, null, undefined]) {
      expect(imagePath(bad, 'full')).toBe('');
    }
  });
  test('the wall shows the smaller copy where there is one, and the original where there is not', () => {
    const [a, b] = galleryItems(answer);
    expect(tilePath(a)).toBe(imagePath(A, 'thumb'));
    expect(tilePath(b)).toBe(imagePath(B, 'full'));
  });
});

describe('what the menu says of the gallery', () => {
  test('how many are kept, and how many wait to be handed in', () => {
    expect(galleryPill({ count: 8 })).toBe('8 KEPT');
    expect(galleryPill({ ok: true, count: 0, pending: 0 })).toBe('0 KEPT');
    expect(galleryPill({ ok: true, count: 8, pending: 2 })).toBe('8 KEPT · 2 WAITING');
    expect(galleryPill({ pending: 1 })).toBe('1 WAITING');
    expect(galleryPill({ ok: false, count: 8 })).toBe('NOT ANSWERING');
  });
  test('nothing where there is nothing to say', () => {
    for (const none of [null, undefined, {}, 42, 'eight', { count: 'many' }, { count: -1 }, { count: null }]) {
      expect(galleryPill(none)).toBe('');
    }
  });
  test('red for a gallery that is silent, amber while pictures wait, and no colour otherwise', () => {
    expect([galleryTone({ ok: false }), galleryTone({ ok: true, pending: 2 }), galleryTone({ ok: true, count: 8, pending: 0 }),
            galleryTone(null), galleryTone({})]).toEqual(['bad', 'busy', '', '', '']);
  });
});
