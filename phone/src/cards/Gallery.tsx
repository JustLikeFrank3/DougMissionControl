/* Gallery.tsx — PhotoLab, a page of its own: the pictures Douglas made, kept
   for good, and what is known about how each was made.

   The featured artwork hangs at the top. Under it, the rest as a wall of
   small ones, two across, to search, sort, and narrow to the favorites, to
   one collection, or to what was deleted. A touch opens one over the whole
   screen: the picture at its full size, its title and caption to write, the
   collections it is in, the share sheet (which has Save Image), and under
   it HOW IT WAS MADE, where a thing that was not recorded says so.

   Delete is a touch, because it can be undone: a deleted picture is kept
   and can be restored from DELETED. Purge is a hold, because it cannot.

   Everything goes through node1's /api/douglas/gallery on the owner's
   credential. A picture's bytes come from /api/douglas/gallery/image with
   the same credential in a header, never in the address. */

import { File, Paths } from 'expo-file-system';
import { Image } from 'expo-image';
import * as Sharing from 'expo-sharing';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, KeyboardAvoidingView, Modal, Pressable, ScrollView, StyleSheet, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Deck, useDeck } from '../deck';
import {
  Art, artAspect, artMime, artSize, artTitle, artWhen, Collection, CollectionId, collectionName, downloadName, galleryCollection,
  galleryItem, galleryList, GalleryList, galleryPill, imagePath, inCollection, listBody, metaRows, PAGE, recoveredNote, refusal, Sort,
  SORTS, tilePath,
} from '../lib/gallery';
import { Btn, C, Card, Chip, Empty, Head, HoldSwitch, Note, s as ui, T } from '../ui';

type Ask = (body: object) => Promise<any>;
type Said = { text: string; bad: boolean };
const QUIET: Said = { text: '', bad: false };
const SEARCH_MS = 350;       // after the last key, before node1 is asked

export function PhotoLabPage() {
  const { deck, active } = useDeck();
  const [typed, setTyped] = useState('');
  const [q, setQ] = useState('');
  const [sort, setSort] = useState<Sort>('newest');
  const [favorites, setFavorites] = useState(false);
  const [deleted, setDeleted] = useState(false);
  const [collection, setCollection] = useState<CollectionId>('');
  const [got, setGot] = useState<GalleryList | null>(null);
  const [why, setWhy] = useState('');
  const [note, setNote] = useState<Said>(QUIET);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<Art | null>(null);
  const turn = useRef(0), shown = useRef(0);
  const ask: Ask = (body) => deck.post('/api/douglas/gallery', { ...body, via: 'phone' }, 30000);

  // The search is asked for once the typing has stopped.
  useEffect(() => {
    const t = setTimeout(() => setQ(typed.trim()), SEARCH_MS);
    return () => clearTimeout(t);
  }, [typed]);

  /** Read the wall: from the top, or the next piece of it after `offset`.
      An answer to a question that has since been asked again is dropped. */
  const load = useCallback((offset: number = 0, limit: number = PAGE) => {
    const mine = ++turn.current;
    setBusy(true);
    ask(listBody({ q, sort, collection, favorites, deleted, limit, offset })).then((r) => {
      if (mine !== turn.current) return;
      setBusy(false);
      const list = galleryList(r);
      if (!list) { setWhy(refusal(r)); setGot((was) => (offset ? was : null)); return; }
      setWhy('');
      setGot((was) => {
        const next = offset && was ? { ...list, items: joined(was.items, list.items) } : list;
        shown.current = next.items.length;
        return next;
      });
    });
  }, [deck, q, sort, collection, favorites, deleted]); // eslint-disable-line react-hooks/exhaustive-deps

  // Read again whenever what is asked for changes, and when the app comes
  // back to the front.
  useEffect(() => { if (active) load(); }, [active, load]);

  /** After a change: the same stretch of the wall, read again. */
  const reload = () => load(0, Math.min(200, Math.max(PAGE, shown.current)));

  const newCollection = () => {
    Alert.prompt('Name the collection', undefined, (name) => {
      const clean = collectionName(name);
      if (!clean) return;
      setNote(QUIET);
      ask({ op: 'collection_new', name: clean }).then((r) => {
        if (!r || !r.ok) { setNote({ text: refusal(r), bad: true }); return; }
        const made = galleryCollection(r);
        setNote({ text: made ? 'Made the collection ' + made.name + '.' : 'Made.', bad: false });
        reload();
      });
    });
  };

  const items = got ? got.items : [];
  const collections = got ? got.collections : [];
  const featured = got && !deleted ? got.featured : null;
  const more = got ? got.total - items.length : 0;

  return (
    <>
      <Card>
        <Head title="PHOTOLAB" pill={got ? galleryPill(got.stats) || String(got.total) : '—'} />
        <T size={12} tone="mut">The pictures he made, kept, and how each was made.</T>
        <TextInput value={typed} onChangeText={setTyped} placeholder="Search his pictures…" placeholderTextColor={C.mut}
                   maxLength={200} returnKeyType="search" clearButtonMode="while-editing" autoCorrect={false}
                   autoCapitalize="none" keyboardAppearance="dark" style={ui.input}
                   accessibilityLabel="search his pictures" onSubmitEditing={() => setQ(typed.trim())} />
        <View style={st.chips} accessibilityLabel="the order of the pictures">
          {SORTS.map(([key, label]) => (
            <Chip key={key} label={label} on={sort === key} aria={'sort by ' + label.toLowerCase()} onPress={() => setSort(key)} />
          ))}
        </View>
        <View style={st.chips}>
          <Chip label={'FAVORITES' + counted(got && got.stats.favorites)} on={favorites} aria="only the favorites"
                onPress={() => setFavorites(!favorites)} />
          <Chip label={'DELETED' + counted(got && got.stats.deleted)} on={deleted} aria="what was deleted"
                onPress={() => { setDeleted(!deleted); setNote(QUIET); }} />
          <Btn label={busy ? 'READING…' : 'REFRESH'} small aria="read the gallery again" onPress={busy ? undefined : reload} />
        </View>
        <View style={st.chips}>
          {collections.map((c) => (
            <Chip key={String(c.id)} label={c.name.toUpperCase() + ' · ' + c.count} on={collection === c.id}
                  aria={'only the collection ' + c.name + ', ' + c.count + ' in it'}
                  onPress={() => setCollection(collection === c.id ? '' : c.id)} />
          ))}
          <Btn label="+ NEW COLLECTION" small aria="make a new collection" onPress={newCollection} />
        </View>
        <Note text={why} bad />
        <Note text={note.text} bad={note.bad} />
        {deleted ? (
          <T size={11} tone="mut">Deleted pictures are kept, out of his reach. Open one to restore it, or to purge it for good.</T>
        ) : null}
      </Card>

      {featured ? <Featured art={featured} deck={deck} onPress={() => setOpen(featured)} /> : null}

      <Card>
        {got === null ? <Empty text={why ? 'Nothing to show.' : 'Reading the gallery…'} /> :
         items.length === 0 ? <Empty text={nothing(q, favorites, deleted, collection !== '')} /> : (
          <View style={st.wall}>
            {items.map((a) => <Tile key={a.id} art={a} deck={deck} onPress={() => setOpen(a)} />)}
          </View>
        )}
        {got && more > 0 ? (
          <Btn label={busy ? 'READING…' : 'MORE · ' + more + ' NOT SHOWN'} small aria={'show more pictures, ' + more + ' not shown'}
               onPress={busy ? undefined : () => load(items.length)} />
        ) : null}
      </Card>

      {open ? (
        <Viewer key={open.id} art={open} collections={collections} deck={deck} ask={ask} changed={reload}
                gone={(text) => { setOpen(null); setNote({ text, bad: false }); reload(); }} close={() => setOpen(null)} />
      ) : null}
    </>
  );
}

/** The pieces of the wall already read, and the next piece after them. */
function joined(was: Art[], next: Art[]): Art[] {
  const have = new Set(was.map((a) => a.id));
  return was.concat(next.filter((a) => !have.has(a.id)));
}

const counted = (n: number | null | undefined | false): string => (n ? ' · ' + n : '');

function nothing(q: string, favorites: boolean, deleted: boolean, collection: boolean): string {
  if (q) return 'No picture matches that.';
  if (deleted) return 'Nothing is deleted.';
  if (favorites) return 'No favorites yet.';
  return collection ? 'Nothing is in this collection yet.' : 'He has made no pictures yet.';
}

/** A picture in its frame: a thin edge, a mat, and the picture inside. */
function Hung({ art, deck, path, fit, square }:
  { art: Art; deck: Deck; path: string; fit: 'cover' | 'contain'; square?: boolean }) {
  return (
    <View style={st.frame}>
      <View style={[st.mat, { aspectRatio: square ? 1 : artAspect(art) }]}>
        {path ? (
          <Image source={deck.image(path)} recyclingKey={path} contentFit={fit} transition={120} style={st.picture}
                 accessibilityIgnoresInvertColors accessible={false} />
        ) : null}
      </View>
    </View>
  );
}

/** The quiet label beside a hung work: its title, when, and its caption. */
function Label({ art, lines }: { art: Art; lines?: number }) {
  return (
    <View style={st.label}>
      <T size={13} numberOfLines={lines ? 1 : undefined}>{artTitle(art)}</T>
      <T size={11} tone="mut" numberOfLines={1}>{artWhen(art)}</T>
      {art.caption && art.title ? <T size={11} tone="mut" numberOfLines={lines}>{art.caption}</T> : null}
    </View>
  );
}

function Featured({ art, deck, onPress }: { art: Art; deck: Deck; onPress: () => void }) {
  return (
    <Card>
      <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={'open the featured picture, ' + artTitle(art)}
                 style={({ pressed }) => [{ gap: 10 }, pressed && { opacity: 0.7 }]}>
        <T size={10} ls={0.24} tone="mut">FEATURED</T>
        <Hung art={art} deck={deck} path={imagePath(art.id, 'full')} fit="contain" />
        <Label art={art} lines={3} />
      </Pressable>
    </Card>
  );
}

function Tile({ art, deck, onPress }: { art: Art; deck: Deck; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button"
               accessibilityLabel={'open the picture ' + artTitle(art) + ', ' + artWhen(art) + (art.favorite ? ', a favorite' : '')}
               style={({ pressed }) => [st.tile, pressed && { opacity: 0.6 }]}>
      <Hung art={art} deck={deck} path={tilePath(art)} fit="cover" square />
      <T size={11} numberOfLines={1}>{artTitle(art)}</T>
      <T size={10} tone="mut" numberOfLines={1}>{artWhen(art) + (art.favorite ? ' · FAVORITE' : '')}</T>
    </Pressable>
  );
}

/** One picture over the whole screen: to look at, to name, to file, to hand
    on, and to read how it was made. */
function Viewer({ art, collections, deck, ask, changed, gone, close }:
  { art: Art; collections: Collection[]; deck: Deck; ask: Ask; changed: () => void; gone: (text: string) => void;
    close: () => void }) {
  const inset = useSafeAreaInsets();
  const [item, setItem] = useState(art);
  const [meta, setMeta] = useState<unknown>(undefined);       // undefined: not read yet. null: not read, and why is said
  const [metaWhy, setMetaWhy] = useState('');
  const [title, setTitle] = useState(art.title);
  const [caption, setCaption] = useState(art.caption);
  const [note, setNote] = useState<Said>(QUIET);
  const [busy, setBusy] = useState(false);
  const id = art.id;

  useEffect(() => {
    let live = true;
    ask({ op: 'get', id }).then((r) => {
      if (!live) return;
      const read = galleryItem(r);
      if (!read) { setMeta(null); setMetaWhy(refusal(r)); return; }
      setItem(read);
      setTitle(read.title);
      setCaption(read.caption);
      setMeta(r.item.meta === undefined ? {} : r.item.meta);
    });
    return () => { live = false; };
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  /** One change to this picture: what Douglas sends back is what is shown. */
  const change = (body: object, done?: string) => {
    if (busy) return;
    setBusy(true);
    setNote(QUIET);
    ask({ ...body, id }).then((r) => {
      setBusy(false);
      if (!r || !r.ok) { setNote({ text: refusal(r), bad: true }); return; }
      const now = galleryItem(r);
      if (now) setItem(now);
      if (done) setNote({ text: done, bad: false });
      changed();
    });
  };

  /** A change after which the picture is no longer in this view. */
  const leave = (body: object, done: string) => {
    if (busy) return;
    setBusy(true);
    setNote(QUIET);
    ask({ ...body, id }).then((r) => {
      setBusy(false);
      if (r && r.ok) gone(done);
      else setNote({ text: refusal(r), bad: true });
    });
  };

  const share = async () => {
    if (busy) return;
    setBusy(true);
    setNote({ text: 'Fetching the picture…', bad: false });
    try {
      const file = await deck.file(imagePath(id, 'full') + '&download=1');
      if ('error' in file) { setNote({ text: file.error, bad: true }); return; }
      const f = new File(Paths.cache, downloadName(item));
      if (f.exists) f.delete();
      f.create();
      f.write(file.bytes);
      setNote(QUIET);
      await Sharing.shareAsync(f.uri, { mimeType: artMime(item), dialogTitle: artTitle(item) });
    } catch {
      setNote({ text: 'This phone could not hand the picture on.', bad: true });
    } finally {
      setBusy(false);
    }
  };

  const dirty = title.trim() !== item.title || caption.trim() !== item.caption;
  const note_ = recoveredNote(meta);

  return (
    <Modal visible animationType="slide" presentationStyle="fullScreen" onRequestClose={close}>
      <KeyboardAvoidingView behavior="padding" style={{ flex: 1, backgroundColor: C.bg }}>
        <ScrollView contentContainerStyle={[st.sheet, { paddingTop: inset.top + 10, paddingBottom: inset.bottom + 24 }]}
                    keyboardShouldPersistTaps="handled" keyboardDismissMode="interactive">
          <View style={st.bar}>
            <Btn label="‹ GALLERY" small aria="close the picture, back to the gallery" onPress={close} />
            <T size={10} ls={0.24} tone="mut">{item.deleted ? 'DELETED' : item.featured ? 'FEATURED' : 'PHOTOLAB'}</T>
          </View>

          <Hung art={item} deck={deck} path={imagePath(id, 'full')} fit="contain" />
          <View style={st.label}>
            <T size={15} selectable>{artTitle(item)}</T>
            <T size={11} tone="mut">{artWhen(item) + ' · ' + artSize(item)}</T>
            {item.caption ? <T size={12} tone="mut" selectable>{item.caption}</T> : null}
          </View>
          <Note text={note.text} bad={note.bad} />

          {item.deleted ? (
            <View style={st.chips}>
              <Btn label="RESTORE" tone="ok" small aria="restore this picture to the gallery" disabled={busy}
                   onPress={() => leave({ op: 'restore' }, 'Restored.')} />
              <HoldSwitch label="HOLD · PURGE" aria="hold to purge this picture for good; it cannot be undone"
                          onFire={() => leave({ op: 'purge', confirm: true }, 'Purged. It is gone for good.')} />
            </View>
          ) : (
            <>
              <View style={st.chips}>
                <Chip label={item.favorite ? 'FAVORITE' : 'MAKE A FAVORITE'} on={item.favorite}
                      aria={item.favorite ? 'a favorite; touch to make it not one' : 'make this a favorite'}
                      onPress={() => change({ op: 'update', favorite: !item.favorite })} />
                <Chip label={item.featured ? 'FEATURED' : 'FEATURE THIS'} on={item.featured}
                      aria={item.featured ? 'the featured picture; touch to take it down' : 'feature this picture'}
                      onPress={() => change({ op: 'update', featured: !item.featured })} />
                <Btn label={busy ? '…' : 'SHARE / SAVE'} small aria="share this picture, or save it to Photos" disabled={busy}
                     onPress={share} />
                <Btn label="DELETE" small aria="delete this picture; it can be restored" disabled={busy}
                     onPress={() => leave({ op: 'delete' }, 'Deleted. It is kept, and can be restored from DELETED.')} />
              </View>

              <T size={11} ls={0.18} tone="mut" style={st.over}>TITLE AND CAPTION</T>
              <TextInput value={title} onChangeText={setTitle} placeholder="A title" placeholderTextColor={C.mut}
                         maxLength={120} keyboardAppearance="dark" style={ui.input} accessibilityLabel="the title" />
              <TextInput value={caption} onChangeText={setCaption} placeholder="A caption" placeholderTextColor={C.mut}
                         maxLength={500} multiline keyboardAppearance="dark" style={[ui.input, { minHeight: 72 }]}
                         accessibilityLabel="the caption" />
              {dirty ? (
                <View style={st.chips}>
                  <Btn label="SAVE" tone="ok" small aria="save the title and the caption" disabled={busy}
                       onPress={() => change({ op: 'update', title: title.trim(), caption: caption.trim() }, 'Saved.')} />
                  <Btn label="UNDO" small aria="put the title and the caption back as they were"
                       onPress={() => { setTitle(item.title); setCaption(item.caption); }} />
                </View>
              ) : null}

              <T size={11} ls={0.18} tone="mut" style={st.over}>COLLECTIONS</T>
              {collections.length === 0 ? <Empty text="There are no collections yet." /> : (
                <View style={st.chips}>
                  {collections.map((c) => {
                    const on = inCollection(item, c.id);
                    return (
                      <Chip key={String(c.id)} label={c.name.toUpperCase()} on={on}
                            aria={on ? 'in the collection ' + c.name + '; touch to take it out' : 'put it in the collection ' + c.name}
                            onPress={() => change({ op: 'collect', collection: c.id, on: !on })} />
                    );
                  })}
                </View>
              )}
            </>
          )}

          <T size={11} ls={0.18} tone="mut" style={st.over}>HOW IT WAS MADE</T>
          {meta === undefined ? <Empty text="Reading how it was made…" /> :
           meta === null ? <Note text={metaWhy} bad /> : (
            <View>
              <Note text={note_} style={{ marginBottom: 6 }} />
              {metaRows(meta).map((row, i) => (
                <View key={row.k} style={[st.row, !i && { borderTopWidth: 0 }]}>
                  <T size={10} ls={0.14} tone="mut">{row.k}</T>
                  <T size={13} selectable>{row.v}</T>
                </View>
              ))}
            </View>
          )}
          <T size={10} tone="mut" selectable>{id}</T>
        </ScrollView>
      </KeyboardAvoidingView>
    </Modal>
  );
}

const st = StyleSheet.create({
  chips: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8 },
  wall: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', rowGap: 14 },
  tile: { width: '48.4%', gap: 4 },
  frame: { borderWidth: 1, borderColor: C.ln, backgroundColor: C.well, padding: 6 },
  mat: { width: '100%', backgroundColor: C.bg, borderWidth: 1, borderColor: C.ln },
  picture: { flex: 1 },
  label: { borderLeftWidth: 2, borderLeftColor: C.ln, paddingLeft: 10, gap: 2 },
  sheet: { paddingHorizontal: 14, gap: 12 },
  bar: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  over: { marginTop: 8 },
  row: { paddingVertical: 7, gap: 2, borderTopWidth: 1, borderTopColor: C.ln },
});
