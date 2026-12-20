/* Crew.tsx — the two machines that work for Douglas, a line each under his
   own meters and opened by a tap: Old Man Doug, who does his acquisitions,
   and PhotoLab, the workstation's card while it makes his pictures (EGPU
   when it does not). What they say is lib/crew.ts; the readings are the
   live frame's, and what the card is doing for him is his own state's. */

import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { useDeck } from '../deck';
import { acqView, CrewView, labView } from '../lib/crew';
import { C, Pill, T } from '../ui';

function Line({ v }: { v: CrewView }) {
  const [open, setOpen] = useState(false);
  return (
    <View style={st.crew}>
      <Pressable onPress={() => setOpen(!open)} accessibilityRole="button" accessibilityState={{ expanded: open }}
                 accessibilityLabel={v.title + ', ' + v.pill.text + ', ' + v.says} hitSlop={6} style={st.head}>
        <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
          <T size={12} ls={0.14}>{v.title}</T>
          <T size={12} tone="mut" numberOfLines={1}>{v.says}</T>
        </View>
        <Pill text={v.pill.text} tone={v.pill.cls || undefined} />
      </Pressable>
      {open ? (
        <View style={{ gap: 8 }}>
          <View style={st.meters}>
            {v.meters.map((m) => (
              <View key={m.k} style={st.m}>
                <T size={10} ls={0.14} tone="mut" numberOfLines={1}>{m.k}</T>
                <T size={20} tone={m.v == null ? 'mut' : m.hot && m.pct != null ? 'warn' : undefined} numberOfLines={1}>
                  {m.v == null ? '—' : m.v}<T size={11} tone="mut">{' ' + m.us}</T>
                </T>
              </View>
            ))}
          </View>
          {v.rows.map((r, i) => (
            <View key={i} style={{ flexDirection: 'row', gap: 10 }}>
              <T size={11} ls={0.1} tone="mut" style={{ width: 84 }}>{r.k}</T>
              <T size={13} tone={r.bad ? 'bad' : undefined} style={{ flex: 1 }}>{r.v}</T>
            </View>
          ))}
        </View>
      ) : null}
    </View>
  );
}

/** Both lines. `compute` is the "compute" part of his state, or null when
    his agent did not answer: the card's readings are shown all the same. */
export function Crew({ compute }: { compute: any }) {
  const { state } = useDeck();
  if (!state) return null;
  const now = Date.now() / 1000;
  const acq = acqView(state.dougacq, now);
  return (
    <View>
      {acq ? <Line v={acq} /> : null}
      <Line v={labView(state, compute, now)} />
    </View>
  );
}

const st = StyleSheet.create({
  crew: { borderTopWidth: 1, borderTopColor: C.ln, paddingTop: 8, marginTop: 8, gap: 8 },
  head: { flexDirection: 'row', alignItems: 'center', gap: 10, minHeight: 40 },
  meters: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  m: { borderWidth: 1, borderColor: C.ln, padding: 8, flexBasis: '30%', flexGrow: 1, minWidth: 0 },
});
