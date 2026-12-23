/* WallE.tsx — WALL-E, the Shark vacuum: what he is doing, and the owner's
   own control of him.

   `walle`, on node1, holds the rules and the journal; this card only shows
   them and asks (docs/agent/walle.md, section 2). Started here by the owner
   a clean is his own command: CLEAN and DOCK make WALL-E move, so each is a
   hold, and needs no second yes. PAUSE is a touch: it is the way to stop
   him. A switch is as the camera switches are: a touch switches off, a hold
   switches on.

   A clean Douglas asked for that waits for the owner's yes is shown here
   and on the page where his changes are answered (WalleWaitingCard), with
   APPROVE (a hold, then a question) and DENY (a touch), bound to the number
   of the request that was on the screen.

   Room names, the error and the owner's words come from an account or a
   person: plain text, and nothing else. A reading is never live: the card
   says how old it is. Read when the page is opened, every fifteen seconds,
   and every five while he moves or a clean waits. */

import { useEffect, useRef, useState } from 'react';
import { Alert, StyleSheet, View } from 'react-native';

import { useDeck, usePoll } from '../deck';
import {
  ageLine, answerLine, approveWords, batteryLine, blocked, cleanBody, cleanLabel, doingWord, errorLine, headPill,
  isRefusal, journalLine, Line, passesWords, pendingRows, picked, pollMs, reachLine, roomsWords, silentLine, SWITCHES,
  toggle,
} from '../lib/walle';
import { Btn, C, Card, Chip, Empty, Head, Hold, HoldSwitch, Note, Row, s as ui, T, TapSwitch } from '../ui';

const QUIET: Line = { text: '', bad: false };

/** The reading, and how many seconds ago it reached this phone, ticking. */
function useReading(): { v: any; since: number; refresh: () => void } {
  // How often depends on what the last reading said: quicker while he
  // moves or a clean waits.
  const [every, setEvery] = useState(15000);
  const [v, refresh] = usePoll('/api/walle', every);
  const got = useRef<{ v: any; at: number }>({ v: undefined, at: Date.now() });
  if (v !== got.current.v) got.current = { v, at: Date.now() };
  const want = pollMs(v);
  useEffect(() => { setEvery(want); }, [want]);
  const [, tick] = useState(0);
  const on = !!(v && v.installed);
  useEffect(() => {
    if (!on) return;
    const t = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, [on]);
  return { v, since: (Date.now() - got.current.at) / 1000, refresh };
}

/**
 * The clean that waits for the owner's yes: what it is, the owner's words
 * as they were sent with it, why it waits, how long it still waits, and
 * APPROVE and DENY. What is sent is the number of the request on the screen
 * when the button was pressed; whether it still waits is decided on node1,
 * and a refusal is shown in its words.
 */
function WaitingClean({ p, since, refresh, onNote }:
  { p: any; since: number; refresh: () => void; onNote: (l: Line) => void }) {
  const { deck } = useDeck();
  const busy = useRef(false);
  const send = (path: string, done: string) => {
    if (busy.current) return;
    busy.current = true;
    onNote(QUIET);
    deck.command(path, { id: p.id }).then((a) => {
      busy.current = false;
      onNote(answerLine(a, done));
      refresh();
    });
  };
  const approve = () => {
    const w = approveWords(p);
    Alert.alert(w.title, w.body, [
      { text: w.no, style: 'cancel' },
      { text: w.yes, onPress: () => send('/api/walle/yes', 'Approved: WALL-E is to clean ' + roomsWords(p.rooms) + '.') },
    ], { userInterfaceStyle: 'dark' });
  };
  return (
    <View style={st.apv}>
      <T size={11} ls={0.14} tone="warn">DOUGLAS ASKED FOR A CLEAN · IT WAITS FOR YOUR YES</T>
      {pendingRows(p, since).map((r) => (
        <View key={r[0]} style={{ gap: 2 }}>
          <T size={10} ls={0.14} tone="mut">{r[0]}</T>
          <T size={13} tone={r[0] === 'TIME' ? 'warn' : undefined} style={r[2] ? st.quote : undefined} selectable>{r[1]}</T>
        </View>
      ))}
      <View style={ui.acts}>
        <Hold onFire={approve} aria="hold to approve the clean, then confirm" tone="acc"
              style={{ flex: 1, minHeight: 44, borderColor: C.acc }}>
          <T size={12} ls={0.12} tone="acc">HOLD TO APPROVE</T>
        </Hold>
        <Btn label="DENY" aria="deny the clean: nothing moves" style={{ flex: 1 }}
             onPress={() => send('/api/walle/no', 'Denied. Nothing was sent to WALL-E.')} />
      </View>
    </View>
  );
}

/** The WALL-E page. */
export function WallECard() {
  const { deck } = useDeck();
  const { v, since, refresh } = useReading();
  const installed = !!(v && v.installed);
  const [journal, reJournal] = usePoll('/api/walle/journal', 30000, installed);
  const [chosen, setChosen] = useState<string[]>([]);
  const [passes, setPasses] = useState(1);
  const [note, setNote] = useState<Line>(QUIET);

  const rooms: string[] = installed && Array.isArray(v.rooms) ? v.rooms.filter((x: unknown) => typeof x === 'string') : [];
  const sel = picked(rooms, chosen);
  const two = passes === 2 && sel.length > 0;

  const after = () => { refresh(); reJournal(); };
  const command = (path: string, body: object, done: (a: any) => string) => {
    setNote(QUIET);
    deck.command(path, body).then((a) => {
      setNote(answerLine(a, a && a.ok ? done(a) : ''));
      after();
    });
  };
  const clean = () => {
    const b = cleanBody(sel, passes);
    command('/api/walle/clean', b, (a) => a.waiting
      ? 'It waits: ' + (a.why || 'for a yes') + '.'
      : 'Started: cleaning ' + roomsWords(a.rooms || b.rooms) + ', ' + passesWords(a.passes || b.passes) + '.');
  };
  const flip = (name: string, on: boolean, label: string) => {
    setNote(QUIET);
    deck.command('/api/walle/switch', { name, on }).then((a) => {
      setNote(answerLine(a && a.switches ? { ok: true } : a, label + (on ? ' is on.' : ' is off.')));
      after();
    });
  };

  const pill = headPill(v);
  const reach = installed ? reachLine(v) : null;
  const err = installed ? errorLine(v) : '';
  const sw = installed && v.switches && typeof v.switches === 'object' ? v.switches : null;
  const no = { clean: blocked(v, 'clean'), pause: blocked(v, 'pause'), dock: blocked(v, 'dock') };
  const entries: any[] = journal && Array.isArray(journal.journal) ? journal.journal : [];

  return (
    <Card>
      <Head title="WALL-E" pill={pill.text} tone={pill.tone} />
      {v === undefined ? <Empty text="Asking node1…" /> : !v ? (
        <Empty text="node1 did not answer." />
      ) : !v.installed ? (
        <Empty text="Not installed on node1." />
      ) : isRefusal(v) ? (
        <T size={13} tone="bad" accessibilityRole="alert">{silentLine(v)}</T>
      ) : (
        <View style={{ gap: 8 }}>
          {/* what he is doing */}
          <View style={{ gap: 3 }}>
            <T size={22} ls={0.04} tone={v.state === 'error' ? 'bad' : undefined}>{doingWord(v)}</T>
            <T size={13}>{batteryLine(v)}</T>
            {err ? <T size={13} tone="bad" accessibilityRole="alert">{err}</T> : null}
            <T size={13} tone={reach && reach.bad ? 'bad' : 'ok'}>{reach ? reach.text : ''}</T>
            {reach && reach.why ? <T size={12} tone="mut">{'in its words · ' + reach.why}</T> : null}
            <T size={12} tone="mut">{ageLine(v.age_s, since)}</T>
          </View>

          {v.pending && v.pending.id ? (
            <WaitingClean p={v.pending} since={since} refresh={after} onNote={setNote} />
          ) : null}

          {/* the owner's own control */}
          <View style={{ gap: 6, paddingTop: 6, borderTopWidth: 1, borderTopColor: C.ln }}>
            <T size={12} ls={0.08} tone="mut">ROOMS · none picked is the whole floor</T>
            {rooms.length ? (
              <View style={st.chips}>
                {rooms.map((r) => (
                  <Chip key={r} label={r} on={sel.indexOf(r) >= 0} aria={(sel.indexOf(r) >= 0 ? 'leave out ' : 'pick ') + r}
                        onPress={() => setChosen((c) => toggle(picked(rooms, c), r))} />
                ))}
              </View>
            ) : <Empty text="He reports no rooms: a clean is the whole floor." />}
            <View style={st.chips}>
              <Chip label="ONE PASS" on={!two} onPress={() => setPasses(1)} aria="one pass" />
              <Chip label={sel.length ? 'TWO PASSES' : 'TWO PASSES · PICK ROOMS'} on={two}
                    aria={sel.length ? 'two passes' : 'two passes need rooms picked'}
                    onPress={() => setPasses(2)} />
            </View>
            <Hold onFire={clean} disabled={!!no.clean} tone="ok" aria={'hold to clean ' + roomsWords(sel)}
                  style={[st.wide, { borderColor: C.gr }]}>
              <T size={13} ls={0.12} tone="ok">{cleanLabel(sel, passes)}</T>
            </Hold>
            {no.clean ? <T size={11} tone="mut">{'CLEAN: ' + no.clean}</T> : null}
            <View style={ui.acts}>
              <Btn label="PAUSE" tone="warn" aria="pause WALL-E" disabled={!!no.pause} style={{ flex: 1 }}
                   onPress={() => command('/api/walle/pause', {}, () => 'Paused.')} />
              <Hold onFire={() => command('/api/walle/dock', {}, () => 'On his way to the dock.')} disabled={!!no.dock}
                    tone="warn" aria="hold to send WALL-E to the dock" style={[{ flex: 1, minHeight: 44, borderColor: C.am }]}>
                <T size={12} ls={0.12} tone="warn">HOLD TO DOCK</T>
              </Hold>
            </View>
            {no.pause || no.dock ? (
              <T size={11} tone="mut">
                {[no.pause ? 'PAUSE: ' + no.pause : '', no.dock ? 'DOCK: ' + no.dock : ''].filter(Boolean).join(' · ')}
              </T>
            ) : null}
            <Note text={note.text} bad={note.bad} />
          </View>

          {/* the owner's switches */}
          {sw ? (
            <View>
              <T size={12} ls={0.08} tone="mut" style={{ marginTop: 8, marginBottom: 2 }}>SWITCHES</T>
              {SWITCHES.map(([name, label, says], i) => (
                <Row key={name} first={i === 0} title={label} sub={says} dim={name !== 'on' && sw.on === false}>
                  {sw[name] ? (
                    <TapSwitch label="ON" aria={'switch ' + label + ' off'} onPress={() => flip(name, false, label)} />
                  ) : (
                    <HoldSwitch label="OFF · HOLD" aria={'hold to switch ' + label + ' on'} onFire={() => flip(name, true, label)} />
                  )}
                </Row>
              ))}
            </View>
          ) : null}

          {/* the link and the machine */}
          <View style={{ gap: 4, paddingTop: 6, borderTopWidth: 1, borderTopColor: C.ln }}>
            {([
              ['bridge', v.bridge != null ? String(v.bridge) : '—'],
              ['robot', [v.model, v.robot ? '…' + v.robot : ''].filter(Boolean).map(String).join(' · ') || '—'],
              ['signal', v.signal != null ? String(v.signal) : '—'],
              ['suction', v.suction != null ? String(v.suction) : '—'],
            ] as [string, string][]).map((r) => (
              <View key={r[0]} style={{ flexDirection: 'row', gap: 10 }}>
                <T size={12} tone="mut" style={{ width: 92 }}>{r[0]}</T>
                <T size={12} style={{ flex: 1 }}>{r[1]}</T>
              </View>
            ))}
          </View>

          {/* the journal */}
          <View>
            <T size={12} ls={0.08} tone="mut" style={{ marginTop: 8, marginBottom: 2 }}>JOURNAL</T>
            {entries.slice(0, 20).map((j, i) => {
              const line = journalLine(j);
              return <T key={i} size={12} tone={line.bad ? 'bad' : undefined} style={{ paddingVertical: 2 }}>{line.text}</T>;
            })}
            {journal === undefined ? <Empty text="Reading the journal…" />
              : !journal ? <Empty text="The journal could not be read: node1 did not answer." />
              : isRefusal(journal) ? <Empty text={'The journal could not be read: ' + journal.why} />
              : !entries.length ? <Empty text="Nothing yet." /> : null}
          </View>
        </View>
      )}
    </Card>
  );
}

/** On the page where changes are answered: a clean of WALL-E's that waits
    for the owner's yes, and for a short while after, what became of it.
    Nothing at all when none waits, or WALL-E is not installed. */
export function WalleWaitingCard() {
  const { v, since, refresh } = useReading();
  const [note, setNote] = useState<Line>(QUIET);
  const p = v && v.installed && v.pending && v.pending.id ? v.pending : null;
  useEffect(() => {
    if (!note.text) return;
    const t = setTimeout(() => setNote(QUIET), 30000);
    return () => clearTimeout(t);
  }, [note]);
  if (!p && !note.text) return null;
  return (
    <Card>
      <Head title="WALL-E · A CLEAN" pill={p ? 'WAITING' : undefined} tone={p ? 'busy' : ''} />
      {p ? <WaitingClean p={p} since={since} refresh={refresh} onNote={setNote} /> : null}
      <Note text={note.text} bad={note.bad} />
    </Card>
  );
}

const st = StyleSheet.create({
  apv: { gap: 6, padding: 12, borderWidth: 1, borderLeftWidth: 4, borderColor: C.am, backgroundColor: '#1b160c' },
  quote: { fontStyle: 'italic' },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  wide: { minHeight: 52 },
});
