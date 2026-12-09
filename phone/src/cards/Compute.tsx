/* Compute.tsx — the workstation's graphics card, which does work for the
   whole fleet under whichever system the workstation is in: whether it is
   to be had and why not, what is under way and where, what was done on
   Douglas instead, and the owner's two switches for it. Not shown at all
   where douglas-compute is not installed. */

import { useState } from 'react';
import { View } from 'react-native';

import { useDeck } from '../deck';
import { cardView } from '../lib/card';
import { C, Card, Head, HoldSwitch, Note, Row, s as ui, T, TapSwitch } from '../ui';

export function ComputeCard({ compute, changed }: { compute: any; changed: () => void }) {
  const { deck } = useDeck();
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState('');
  const v = cardView(compute);
  if (!v) return null;
  const set = (body: Record<string, unknown>) => {
    setNote('');
    deck.post('/api/douglas/compute', body).then((a) => {
      if (a && a.ok) changed();
      else setNote((a && (a.text || a.message)) || 'node1 did not answer');
    });
  };
  return (
    <Card>
      <Head title={v.title} pill={v.pill.text} tone={v.pill.cls} onPress={() => setOpen(!open)} open={open} />
      {(open ? v.rows : v.short).map((r, i) => (
        <View key={i} style={{ flexDirection: 'row', gap: 10 }}>
          <T size={11} ls={0.1} tone="mut" style={{ width: 96 }}>{r.k}</T>
          <T size={13} tone={r.bad ? 'bad' : undefined} style={{ flex: 1 }}>{r.v}</T>
        </View>
      ))}
      {open ? (
        <View>
          {/* The same rule as his tools: taking away is a touch, giving back a hold. */}
          {v.switches.map((sw, i) => (
            <Row key={sw.name} first={i === 0} title={sw.label} sub={sw.does} dim={sw.state === 'absent'}>
              {sw.state === 'on' ? (
                <TapSwitch label="ON" aria={'switch ' + sw.label + ' off'} onPress={() => set(sw.off)} />
              ) : sw.state === 'off' ? (
                <HoldSwitch label="OFF · HOLD" aria={'hold to switch ' + sw.label + ' on'} onFire={() => set(sw.on)} />
              ) : (
                <View style={[ui.btn, ui.btnSmall, ui.sw, { borderColor: C.ln, borderStyle: 'dashed' }]}>
                  <T size={11} tone="mut">—</T>
                </View>
              )}
            </Row>
          ))}
          <Note text={note} bad />
        </View>
      ) : null}
    </Card>
  );
}
