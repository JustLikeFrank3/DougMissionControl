/* ChatPicture.tsx — a picture Douglas drew in the owner's conversation,
   under the turn it came with.

   It is the owner's: asked for through the owner's own channel (op
   "picture"), never by the address the house's screens fetch pictures from.
   It is kept as a file in this app's own cache only while its turn is in
   the log, in a folder emptied when the app starts, so that the share sheet
   has a file to hand on. A tap fills the screen with it; SHARE there, or a
   hold on the picture in the log, opens the share sheet. */

import { useEffect, useState } from 'react';
import { Modal, Pressable, Share, StyleSheet, View } from 'react-native';
import { Image } from 'expo-image';
import { Directory, File, Paths } from 'expo-file-system';
import * as Haptics from 'expo-haptics';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { Deck, useDeck } from '../deck';
import { pictureOf, pictureWhy } from '../lib/picture';
import { Btn, C, T } from '../ui';

type Kept = { uri: string; kind: string };
type Asked = Kept | { why: string };

const kept = new Map<string, Kept>();
const asking = new Map<string, Promise<Asked>>();
let folder: Directory | null = null;

/** The folder the pictures are kept in. What an earlier run left is thrown away first. */
function place(): Directory {
  if (!folder) {
    const dir = new Directory(Paths.cache, 'douglas-pictures');
    try { if (dir.exists) dir.delete(); } catch { /* it is written over below */ }
    dir.create({ idempotent: true, intermediates: true });
    folder = dir;
  }
  return folder;
}

/** One request for a picture however many times it is drawn. */
function ask(deck: Deck, id: string): Promise<Asked> {
  const have = kept.get(id);
  if (have) return Promise.resolve(have);
  let going = asking.get(id);
  if (!going) {
    going = deck.post('/api/douglas/conversation', { op: 'picture', id, via: 'phone' }, 60000).then((r): Asked => {
      const got = pictureOf(r, id);
      if (!got) return { why: pictureWhy(r) };
      try {
        const file = new File(place(), got.name);
        if (file.exists) file.delete();
        file.create();
        file.write(got.b64, { encoding: 'base64' });
        const pic = { uri: file.uri, kind: got.kind };
        kept.set(id, pic);
        return pic;
      } catch {
        return { why: pictureWhy(null) };
      }
    }).finally(() => { asking.delete(id); });
    asking.set(id, going);
  }
  return going;
}

/** Pictures whose turns are no longer in the log are let go of, file and all. */
export function keepPictures(ids: string[]) {
  for (const [id, pic] of kept) {
    if (ids.indexOf(id) >= 0) continue;
    kept.delete(id);
    try { const f = new File(pic.uri); if (f.exists) f.delete(); } catch { /* the folder is emptied at the next start */ }
  }
}

function share(pic: Kept) {
  Haptics.selectionAsync().catch(() => {});
  Share.share({ url: pic.uri }).catch(() => {});
}

export function ChatPicture({ id }: { id: string }) {
  const { deck } = useDeck();
  const inset = useSafeAreaInsets();
  const [pic, setPic] = useState<Kept | null>(kept.get(id) || null);
  const [why, setWhy] = useState('');
  const [tries, setTries] = useState(0);
  const [ratio, setRatio] = useState(1);
  const [big, setBig] = useState(false);

  useEffect(() => {
    let live = true;
    setWhy('');
    ask(deck, id).then((got) => {
      if (!live) return;
      if ('uri' in got) setPic(got); else setWhy(got.why);
    });
    return () => { live = false; };
  }, [deck, id, tries]);

  if (!pic) {
    return (
      <Pressable onPress={why ? () => setTries(tries + 1) : undefined} accessibilityRole={why ? 'button' : undefined}
                 style={[st.pic, st.wait]}>
        <T size={12} tone={why ? 'warn' : 'mut'}>{why || 'His picture is on its way…'}</T>
      </Pressable>
    );
  }
  return (
    <>
      <Pressable onPress={() => setBig(true)} onLongPress={() => share(pic)} accessibilityRole="imagebutton"
                 accessibilityLabel="a picture Douglas drew" accessibilityHint="Tap to fill the screen, hold to share">
        <Image source={{ uri: pic.uri }} style={[st.pic, { aspectRatio: ratio }]} contentFit="contain"
               onLoad={(e) => { if (e.source.width > 0 && e.source.height > 0) setRatio(e.source.width / e.source.height); }}
               onError={() => { kept.delete(id); setPic(null); setWhy(pictureWhy(null)); }} />
      </Pressable>
      <Modal visible={big} animationType="fade" presentationStyle="fullScreen" statusBarTranslucent
             onRequestClose={() => setBig(false)}>
        <View style={st.big}>
          <Pressable style={{ flex: 1 }} onPress={() => setBig(false)} onLongPress={() => share(pic)}
                     accessibilityRole="imagebutton" accessibilityLabel="a picture Douglas drew"
                     accessibilityHint="Tap to put it back, hold to share">
            <Image source={{ uri: pic.uri }} style={{ flex: 1 }} contentFit="contain" />
          </Pressable>
          <View style={[st.bar, { paddingBottom: Math.max(inset.bottom, 12) }]}>
            <Btn label="SHARE" aria="share this picture" tone="cy" onPress={() => share(pic)} style={{ flex: 1 }} />
            <Btn label="CLOSE" aria="close the picture" onPress={() => setBig(false)} style={{ flex: 1 }} />
          </View>
        </View>
      </Modal>
    </>
  );
}

const st = StyleSheet.create({
  pic: { alignSelf: 'stretch', width: '100%', marginTop: 4, backgroundColor: C.well, borderWidth: 1, borderColor: C.ln },
  wait: { minHeight: 44, paddingHorizontal: 10, justifyContent: 'center' },
  big: { flex: 1, backgroundColor: '#000' },
  bar: { flexDirection: 'row', gap: 8, paddingHorizontal: 12, paddingTop: 12, backgroundColor: C.bg },
});
