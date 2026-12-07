/* Approval.tsx — a change of Douglas's that is waiting for a yes.

   Two shapes of one thing. `Approval` is the change among the other things
   on his pages, where it always was. `ApprovalCard` is a page of its own,
   where a tapped notification or a link leads: who asks, what, when, why he
   paged, the words that were read back, and the three things the owner can
   do about it.

     SEEN     says his page was noticed. It answers nothing: the change
              waits exactly as it did.
     REFUSE   a tap.
     APPROVE  a hold, and then a question that says what is being approved.
              A yes is never one touch.

   All three go through the one route the panel and the phone page use
   (/api/douglas/approval, behind the deck's token), bound to the number of
   the change that was on the screen when the button was pressed. Whether
   that change is still waiting is decided on Douglas, never here: one that
   was answered elsewhere, or has run out of time, is refused there, and the
   refusal is shown in node1's words. Where Douglas cannot be read there is
   nothing to press: an answer is only sent for a change this screen can
   show.

   What his code editor has. In the editor's agent mode he hands the editor
   calls to its tools, and the editor asks the owner, in the editor, before
   it runs what they have not allowed. When it has had them a while and has
   not come back, that is shown here in the same place, with SEEN and
   nothing else: the answer is given in the editor, no button here can give
   it, and nothing is sent that could. */

import { useEffect, useRef, useState } from 'react';
import { Alert, Animated, ScrollView, StyleSheet, View } from 'react-native';

import { useDeck } from '../deck';
import type { Douglas } from '../douglas';
import {
  approvalRows, confirmWords, goneWords, HANDED_SAYS, handedHead, handedRows, left, pageLine, pageState, settledFor,
  settledLine, waited, waitingHead,
} from '../lib/owner';
import { Btn, C, Card, Empty, Head, Hold, s as ui, T, usePulse } from '../ui';

/* For how long what became of a change stays on the screen that showed it. */
const OUTCOME_S = 30;

/**
 * The change that is waiting, and for a short while after, what became of
 * it. `settled` is what became of the last few, as his status has it;
 * `refresh` reads his state again at once after anything is sent; `full`
 * lays it out as the page of its own does, a heading over each part.
 * `handed` is what his code editor has of his and has not come back with:
 * shown where no change is waiting, with SEEN and no way to answer.
 */
export function Approval({ pending, settled, handed, refresh, full }:
  { pending: any; settled?: unknown; handed?: any; refresh?: () => void; full?: boolean }) {
  const { deck } = useDeck();
  const change = pending && pending.id ? pending : null;
  // With no change to answer: what his code editor has, if it has anything.
  // A change comes first, because it can be answered here.
  const h = !change && handed && handed.id ? handed : null;
  const p = change || h;
  const [note, setNote] = useState({ text: '', bad: false });
  const [, tick] = useState(0);
  const busy = useRef(false);
  const was = useRef('');                       // the change last on this screen
  const id = p ? p.id : '';
  if (id) was.current = id;
  const state = pageState(p);
  const pulse = usePulse(state === 'paged');
  useEffect(() => { setNote({ text: '', bad: false }); }, [id]);
  useEffect(() => {
    if (!id) return;
    const t = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, [id]);
  const now = Date.now() / 1000;

  if (!p) {
    // Answered on another screen, or out of time: this one says so, briefly.
    const row = was.current ? settledFor(settled, was.current) : null;
    const gone = row && now - (row.at || 0) < OUTCOME_S ? settledLine(row) : '';
    if (!gone) return null;
    return (
      <View style={[st.apv, st.done]} accessibilityLiveRegion="polite">
        <T size={11} ls={0.14} tone={row && row.how === 'approved' ? 'ok' : 'mut'}>{gone}</T>
      </View>
    );
  }

  const send = (body: { yes: boolean } | { ack: true }, done?: string) => {
    if (busy.current) return;
    busy.current = true;
    setNote({ text: '', bad: false });
    // The number is the one that was on the screen when it was pressed.
    deck.post('/api/douglas/approval', { id: p.id, via: 'phone', ...body }).then((a) => {
      busy.current = false;
      if (!a || !a.ok) setNote({ text: (a && (a.message || a.text)) || 'node1 did not answer', bad: true });
      else if (done) setNote({ text: done, bad: false });
      if (refresh) refresh();
    });
  };
  // The hold arms it; the question is the yes. What it asks about is the
  // change on the screen now, and that number is the one that is sent.
  const approve = () => {
    const w = confirmWords(p);
    Alert.alert(w.title, w.body, [
      { text: w.no, style: 'cancel' },
      { text: w.yes, onPress: () => send({ yes: true }) },
    ], { userInterfaceStyle: 'dark' });
  };

  const line = pageLine(p, now);
  if (h) {
    // What the editor has: where it is, since when, and SEEN once he has
    // rung about it. The two buttons that answer a change are not here.
    return (
      <Animated.View style={[st.apv,
                             { backgroundColor: pulse.v.interpolate({ inputRange: [0, 1], outputRange: ['#1b160c', '#3d2e10'] }) },
                             state === 'paged' && pulse.still && { borderWidth: 3 }]}>
        {full ? handedRows(h, now).map((r) => (
          <View key={r[0]} style={{ gap: 2 }}>
            <T size={10} ls={0.14} tone="mut">{r[0]}</T>
            <T size={13} tone={r[0] === 'HIS PAGE' ? 'warn' : undefined}>{r[1]}</T>
          </View>
        )) : (
          <>
            <T size={11} ls={0.14} tone="warn">{handedHead(h)}</T>
            <T size={11} tone="mut">{'handed over ' + waited(h.asked, now) + ' ago'}</T>
            {line ? <T size={11} ls={0.1} tone="warn">{line}</T> : null}
          </>
        )}
        <T size={12} tone="mut">{HANDED_SAYS}</T>
        {state === 'paged' ? (
          <Btn label="SEEN" tone="warn" aria="say you have seen his page: this is not an answer"
               onPress={() => send({ ack: true }, "He knows you have seen it. The answer is still the editor's to take.")} />
        ) : null}
        {note.text ? <T size={12} tone={note.bad ? 'bad' : 'mut'} accessibilityRole={note.bad ? 'alert' : undefined}>{note.text}</T> : null}
      </Animated.View>
    );
  }
  return (
    <Animated.View style={[st.apv,
                           { backgroundColor: pulse.v.interpolate({ inputRange: [0, 1], outputRange: ['#1b160c', '#3d2e10'] }) },
                           state === 'paged' && pulse.still && { borderWidth: 3 }]}>
      {full ? approvalRows(p, now).map((r) => (
        <View key={r[0]} style={{ gap: 2 }}>
          <T size={10} ls={0.14} tone="mut">{r[0]}</T>
          <T size={13} tone={r[0] === 'HIS PAGE' ? 'warn' : undefined} selectable>{r[1]}</T>
        </View>
      )) : (
        <>
          <T size={11} ls={0.14} tone="warn">{waitingHead(p)}</T>
          <T size={11} tone="mut">{(p.asked ? 'asked ' + waited(p.asked, now) + ' ago · ' : '') + left(p.until, now)}</T>
          {line ? <T size={11} ls={0.1} tone="warn">{line}</T> : null}
          {p.page && p.page.why ? <T size={12} tone="mut">{'HIS REASON FOR PAGING · ' + p.page.why}</T> : null}
        </>
      )}
      {full ? <T size={10} ls={0.14} tone="mut">WHAT WOULD BE DONE · read back word for word</T> : null}
      <ScrollView style={{ maxHeight: full ? 340 : 280 }} nestedScrollEnabled><T selectable>{p.text || ''}</T></ScrollView>
      <View style={ui.acts}>
        <Hold onFire={approve} aria="hold to approve, then confirm" tone="acc"
              style={{ flex: 1, minHeight: 44, borderColor: C.acc }}>
          <T size={12} ls={0.12} tone="acc">HOLD TO APPROVE</T>
        </Hold>
        <Btn label="REFUSE" onPress={() => send({ yes: false })} style={{ flex: 1 }} />
      </View>
      {state === 'paged' ? (
        <Btn label="SEEN" tone="warn" aria="say you have seen his page: this is not an answer"
             onPress={() => send({ ack: true }, 'He knows you have seen it. It still waits for your answer.')} />
      ) : null}
      {note.text ? <T size={12} tone={note.bad ? 'bad' : 'mut'} accessibilityRole={note.bad ? 'alert' : undefined}>{note.text}</T> : null}
    </Animated.View>
  );
}

/**
 * The page a notification or a link leads to. `want` is the number of the
 * change that was come for, or '' when the page was opened from the menu.
 */
export function ApprovalCard({ dgl, want }: { dgl: Douglas; want: string }) {
  const d = dgl.d;
  const agent = !!(d && d.agent);
  const voice = agent && d.voice ? d.voice : null;
  const p = voice && voice.pending && voice.pending.id ? voice.pending : null;
  // What his code editor has, where no change waits: shown here too, since
  // this is where a page about it leads. Nothing here answers it.
  const h = voice && !p && voice.handed && voice.handed.id ? { ...voice.handed, what: 'editor' } : null;
  const state = pageState(p || h);
  // What was come for and is not the one waiting: what became of it, where
  // that is still known. Said only once his state has been read.
  const gone = voice ? goneWords(want, p || h, voice.settled, Date.now() / 1000) : '';
  return (
    <Card>
      <Head title="WAITING FOR YOUR YES"
            pill={!voice ? '—' : state === 'paged' ? 'PAGING YOU' : state === 'seen' ? 'SEEN' : p ? 'WAITING'
              : h ? 'AT THE EDITOR' : 'NOTHING'}
            tone={!voice ? '' : p || h ? 'busy' : 'ok'} />
      {d === undefined ? <Empty text="Asking Douglas what is waiting…" /> : null}
      {d !== undefined && !voice ? (
        <T size={13} tone="warn" accessibilityRole="alert">
          {'Douglas cannot be read right now' + (d && d.why ? ' (' + d.why + ')' : d ? '' : ' (node1 did not answer)') +
           '. Nothing can be answered from here until he can: an answer is only sent for a change this screen can show.'}
        </T>
      ) : null}
      {gone ? <T size={13} tone="mut" accessibilityLiveRegion="polite">{gone}</T> : null}
      {voice && !p && !h && !gone ? <Empty text="Nothing of his is waiting for a yes." /> : null}
      {voice && h ? <T size={13} tone="mut">Nothing of his is waiting for a yes here. This is in your code editor:</T> : null}
      {voice ? <Approval pending={p} settled={voice.settled} handed={h} refresh={dgl.refresh} full /> : null}
      <T size={11} tone="mut">
        A page is a doorbell. Seeing it, or not seeing it, changes nothing: only APPROVE and REFUSE answer a change,
        here, on the panel, or said to him on the line it was asked on.
      </T>
    </Card>
  );
}

const st = StyleSheet.create({
  apv: { gap: 6, padding: 12, borderWidth: 1, borderLeftWidth: 4, borderColor: C.am, backgroundColor: '#1b160c' },
  done: { borderColor: C.ln, borderLeftWidth: 1, backgroundColor: 'transparent' },
});
