/* FaceView.tsx — Douglas's face, drawn.

   Three layers, bottom to top, as on the page: the still portrait (always
   there), a short loop of him idle, listening or thinking (an MP4, muted,
   played round), and the speaking frames, which are only there while he
   speaks. When the workstation gives no loop, or the phone has been asked
   for less motion, the still stands in. */

import { useEffect, useMemo, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { Image } from 'expo-image';
import { File, Paths } from 'expo-file-system';
import { useVideoPlayer, VideoView } from 'expo-video';

import { Deck, useDeck } from './deck';
import type { Face } from './face';
import { FaceState, loopFor } from './lib/avatar';

/* A loop is fetched whole and played from the phone: a player given
   deck-api's address would ask for it in ranges, which deck-api does not
   serve. Each is fetched once per run of the app. */
const fetched = new Map<string, Promise<string>>();

function loopFile(deck: Deck, name: string): Promise<string> {
  const key = deck.base + ' ' + name;
  let got = fetched.get(key);
  if (!got) {
    got = deck.bytes('/api/avatar/loop?state=' + name).then((bytes) => {
      if (!bytes || !bytes.length) { fetched.delete(key); return ''; }   // asked for again next time
      try {
        const file = new File(Paths.cache, 'douglas-face-' + name + '.mp4');
        if (file.exists) file.delete();
        file.create();
        file.write(bytes);
        return file.uri;
      } catch {
        fetched.delete(key);
        return '';
      }
    });
    fetched.set(key, got);
  }
  return got;
}

function Loop({ uri }: { uri: string }) {
  const player = useVideoPlayer(uri, (p) => {
    p.loop = true;
    p.muted = true;                        // never a sound from here, whatever the file holds
    p.audioMixingMode = 'mixWithOthers';
    p.play();
  });
  return <VideoView player={player} style={StyleSheet.absoluteFill} contentFit="cover" nativeControls={false}
                    allowsPictureInPicture={false} pointerEvents="none" />;
}

function Speaking({ face }: { face: Face }) {
  const [uri, setUri] = useState<string | null>(null);
  useEffect(() => face.watch(setUri), [face]);
  if (!uri) return null;
  return <Image source={{ uri }} style={StyleSheet.absoluteFill} contentFit="cover" cachePolicy="none"
                transition={0} />;
}

export function FaceView({ face, state, loops, still }:
  { face: Face; state: FaceState; loops: string[]; still: boolean }) {
  const { deck } = useDeck();
  const portrait = useMemo(() => deck.image('/api/avatar/portrait'), [deck]);
  const name = loopFor(state, loops, still);
  const [loop, setLoop] = useState({ name: '', uri: '' });
  useEffect(() => {
    if (!name) return;
    let over = false;
    loopFile(deck, name).then((uri) => { if (!over) setLoop({ name, uri }); });
    return () => { over = true; };
  }, [deck, name]);
  if (state === 'off') return null;
  return (
    <View style={st.face} accessible accessibilityRole="image" accessibilityLabel={'Douglas, ' + state}>
      <Image source={portrait} style={StyleSheet.absoluteFill} contentFit="cover" cachePolicy="memory-disk" />
      {name && loop.name === name && loop.uri ? <Loop key={loop.uri} uri={loop.uri} /> : null}
      <Speaking face={face} />
    </View>
  );
}

const st = StyleSheet.create({
  face: { width: 272, height: 272, alignSelf: 'center', borderRadius: 12, overflow: 'hidden',
          backgroundColor: '#1c2630' },
});
