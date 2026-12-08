/* FaceView.tsx — Douglas's face, drawn.

   Three layers, bottom to top, as on the page: the still portrait (always
   there), a short loop of him idle, listening or thinking (an MP4, muted,
   played round), and the speaking frames, which are only there while he
   speaks. The robot portrait is not looped: LiveFace moves it here, as the
   panel does. When the workstation gives no loop, or the phone has been
   asked for less motion, the still stands in. */

import { useEffect, useMemo, useRef, useState } from 'react';
import { Animated, StyleSheet, Text, View } from 'react-native';
import { Image } from 'expo-image';
import { File, Paths } from 'expo-file-system';
import { useVideoPlayer, VideoView } from 'expo-video';

import { Deck, useDeck } from './deck';
import type { Face } from './face';
import { byLook, FaceState, loopFor } from './lib/avatar';
import { LiveFace } from './LiveFace';

/* A loop is fetched whole and played from the phone: a player given
   deck-api's address would ask for it in ranges, which deck-api does not
   serve. Each is fetched once per run of the app and per portrait: `look`
   is which portrait it is of, so a new portrait is a new loop, in a file
   of its own (a player keeps to the file it was given). */
const fetched = new Map<string, Promise<string>>();

function loopFile(deck: Deck, name: string, look: string): Promise<string> {
  const key = deck.base + ' ' + name + ' ' + look;
  let got = fetched.get(key);
  if (!got) {
    got = deck.bytes(byLook('/api/avatar/loop?state=' + name, look)).then((bytes) => {
      if (!bytes || !bytes.length) { fetched.delete(key); return ''; }   // asked for again next time
      try {
        const file = new File(Paths.cache, 'douglas-face-' + name + (look ? '-' + look : '') + '.mp4');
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

function Loop({ uri, once }: { uri: string; once: boolean }) {
  const player = useVideoPlayer(uri, (p) => {
    p.loop = !once;
    p.muted = true;                        // never a sound from here, whatever the file holds
    p.audioMixingMode = 'mixWithOthers';
    p.play();
  });
  return <VideoView player={player} style={StyleSheet.absoluteFill} contentFit="contain" nativeControls={false}
                    allowsPictureInPicture={false} pointerEvents="none" />;
}

function Speaking({ face }: { face: Face }) {
  const [uri, setUri] = useState<string | null>(null);
  useEffect(() => face.watch(setUri), [face]);
  if (!uri) return null;
  return <Image source={{ uri }} style={StyleSheet.absoluteFill} contentFit="contain" cachePolicy="none"
                transition={0} />;
}

export function FaceView({ face, state, loops, look, still, identity, pending, muted, recorder }:
  { face: Face; state: FaceState; loops: string[]; look: string; still: boolean; identity?: string; pending: boolean; muted: boolean; recorder: string }) {
  const { deck } = useDeck();
  const portrait = useMemo(() => identity === "robot" ? require("../assets/douglas-robot.jpg") : deck.image(byLook('/api/avatar/portrait', look)), [deck, look, identity]);
  // The robot is drawn here between words, as on the panel; a loop only
  // where it cannot be (another portrait, less motion asked, no shader).
  const [liveFailed, setLiveFailed] = useState(false);
  const live = identity === 'robot' && !still && !liveFailed;
  const name = live ? '' : loopFor(state, loops, still);
  const [loop, setLoop] = useState({ name: '', look: '', uri: '' });
  useEffect(() => {
    if (!name) return;
    let over = false;
    loopFile(deck, name, look).then((uri) => { if (!over) setLoop({ name, look, uri }); });
    return () => { over = true; };
  }, [deck, name, look]);
  const opacity = useRef(new Animated.Value(.75)).current;
  useEffect(() => {
    if (!pending || still || state === 'offline' || state === 'off') return;
    const pulse = Animated.loop(Animated.sequence([.35, .95].map(toValue =>
      Animated.timing(opacity, {toValue, duration: 1150, useNativeDriver: true, isInteraction: false}))));
    pulse.start();
    return () => { pulse.stop(); opacity.setValue(.75); };
  }, [pending, still, state === 'offline', state === 'off', opacity]);
  const labels = [recorder === 'recording' ? '● REC' : recorder === 'paused' ? 'REC PAUSED' : '',
    muted && 'MIC MUTED', pending && 'APPROVAL', state === 'offline' && 'OFFLINE'].filter(Boolean).join(' · ');
  if (state === 'off') return null;
  return (
    <View style={st.face} accessible accessibilityRole="image" accessibilityLabel={['Douglas', state, labels].filter(Boolean).join(', ')}>
      <Image source={portrait} style={StyleSheet.absoluteFill} contentFit="contain" cachePolicy="memory-disk" />
      {live && <LiveFace state={state} pending={pending} muted={muted} recorder={recorder} onFail={() => setLiveFailed(true)} />}
      {name && loop.name === name && loop.look === look && loop.uri ? <Loop key={loop.uri} uri={loop.uri} once={name === 'completed'} /> : null}
      {state === 'speaking' && <Speaking face={face} />}
      {state === 'offline' && <View style={[StyleSheet.absoluteFill, {backgroundColor: '#1117'}]} />}
      {pending && state !== 'offline' && <Animated.View pointerEvents="none" style={[StyleSheet.absoluteFill,{opacity}]}>
        <View style={[st.tip,{left:'29%',top:'3.7%'}]} /><View style={[st.tip,{left:'62.4%',top:'2.3%'}]} />
      </Animated.View>}
      {!!labels && <Text style={[st.status, recorder === 'recording' && {borderBottomWidth:2,borderColor:'#f27172'}]}>{labels}</Text>}
    </View>
  );
}

const st = StyleSheet.create({
  tip: { position:'absolute', width:'6%', height:'6%', borderRadius:16, backgroundColor:'#ffce77b0' },
  status: { position:'absolute', bottom:8, alignSelf:'center', color:'white', backgroundColor:'#222e',
            borderRadius:4, paddingHorizontal:6, paddingVertical:3, fontSize:12, fontWeight:'600' },
  face: { width: 272, height: 272, alignSelf: 'center', borderRadius: 12, overflow: 'hidden',
          backgroundColor: '#373737' },
});
