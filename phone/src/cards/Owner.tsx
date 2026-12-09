/* Owner.tsx — his conversations, and what he may use.

   Conversations: the one in front of him, the ones kept, a new one. Opening
   one is a touch, deleting one a hold.

   Switches: each thing he could use, and whether he has it. A touch takes
   one away and giving it back takes a hold; he finds out at his next turn
   and cannot reach the switches himself. A switch takes a tool away, not a
   subject: with web pages or the search still on, he can read by them what
   the tool read. */

import { File, Paths } from 'expo-file-system';
import { useCallback, useEffect, useState } from 'react';
import { Alert, Share, View } from 'react-native';

import { useDeck } from '../deck';
import { chatRows, chatsCount, switchesPill, switchRows } from '../lib/owner';
import { Entry, entryWhen, exportName, papersEntries, papersSummary } from '../lib/papers';
import { Btn, C, Card, Empty, Head, HoldSwitch, Note, Row, s as ui, T, TapSwitch } from '../ui';

export function ChatsCard({ chats, changed, alone }: { chats: any; changed: () => void; alone?: boolean }) {
  const { deck } = useDeck();
  const [opened, setOpen] = useState(false);
  const open = alone || opened;
  const [note, setNote] = useState({ text: '', bad: false });
  const ask = (body: object, done: string) => {
    setNote({ text: '', bad: false });
    deck.post('/api/douglas/chat', body).then((a) => {
      const ok = !!(a && a.ok);
      setNote({ text: ok ? done : (a && (a.message || a.text)) || 'node1 did not answer', bad: !ok });
      if (ok) changed();
    });
  };
  const rows = chatRows(chats, Date.now() / 1000);
  return (
    <Card>
      <Head title="CONVERSATIONS" pill={chats ? chatsCount(chats) : '—'} onPress={alone ? undefined : () => setOpen(!open)}
            open={open} />
      {chats && chats.title ? <T size={13} tone="mut" numberOfLines={1}>{chats.title}</T> : null}
      {open ? (
        <View style={{ gap: 8 }}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 14 }}>
            {chats ? (
              <Btn label="NEW CONVERSATION" tone="ok" small style={{ paddingHorizontal: 18 }}
                   onPress={() => ask({ op: 'new' }, 'A new one is in front of him.')} />
            ) : null}
            <Note text={note.text} bad={note.bad} style={{ flex: 1 }} />
          </View>
          {!chats ? (
            <Empty text={'His conversations are not kept: the voice pipeline on Douglas is not answering, is older ' +
                         'than this, or has VOICE_CHATS_DIR set to "-".'} />
          ) : !rows.length ? (
            <Empty text="None is kept yet. One is, from the first thing said in it." />
          ) : null}
          {rows.map((r, i) => (
            <View key={r.id} style={[{ paddingVertical: 8, gap: 8, borderTopWidth: i ? 1 : 0, borderTopColor: C.ln }]}>
              <View style={{ gap: 2 }}>
                <T tone={r.here ? 'acc' : undefined}>{r.title}</T>
                <T size={11} tone="mut">{r.sub}</T>
              </View>
              <View style={{ flexDirection: 'row', gap: 8 }}>
                {r.here ? (
                  <View style={[ui.btn, ui.btnSmall, { flex: 1, borderColor: C.ln, borderStyle: 'dashed' }]}>
                    <T size={10} ls={0.12} tone="mut">IN FRONT OF HIM</T>
                  </View>
                ) : (
                  <Btn label="OPEN" aria={'open ' + r.title} tone="ok" small style={{ flex: 1 }}
                       onPress={() => ask({ op: 'switch', id: r.id }, 'It is in front of him.')} />
                )}
                <Btn label="NAME" small style={{ flex: 1 }} onPress={() => {
                  Alert.prompt('Name the conversation', undefined, (text) => {
                    if (text && text.trim()) ask({ op: 'rename', id: r.id, title: text }, 'Named.');
                  }, 'plain-text', r.title);
                }} />
                <HoldSwitch label="HOLD · DELETE" aria={'hold to delete ' + r.title}
                            onFire={() => ask({ op: 'delete', id: r.id }, 'Deleted.')} />
              </View>
            </View>
          ))}
        </View>
      ) : null}
    </Card>
  );
}

/* The Douglas Papers: his conversations with ChatGPT, for the owner's study.
   His journal about them, an entry taken back with a hold (he will not see it
   again), and the whole transcript handed to the share sheet as a Markdown
   file, to save to Files, mail or AirDrop. */
export function PapersCard() {
  const { deck } = useDeck();
  const [state, setState] = useState<{ summary: string; entries: Entry[] }>({ summary: 'Reading his journal…', entries: [] });
  const [note, setNote] = useState({ text: '', bad: false });
  const [busy, setBusy] = useState(false);
  const ask = (body: object) => deck.post('/api/douglas/conversation', { ...body, via: 'phone' }, 60000);
  const load = useCallback(() => {
    ask({ op: 'papers_journal' }).then((r) => setState({ summary: papersSummary(r), entries: papersEntries(r) }));
  }, [deck]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(load, [load]);
  const exportIt = async () => {
    setBusy(true);
    setNote({ text: 'Preparing the transcript…', bad: false });
    try {
      const r = await ask({ op: 'papers_export' });
      if (!r || !r.ok || typeof r.markdown !== 'string') {
        setNote({ text: (r && (r.text || r.message)) || 'Douglas did not answer.', bad: true });
        return;
      }
      const file = new File(Paths.cache, exportName(r.filename));
      if (file.exists) file.delete();
      file.create();
      file.write(r.markdown);
      await Share.share({ url: file.uri, title: 'The Douglas Papers' });
      setNote({ text: '', bad: false });
    } catch (e) {
      setNote({ text: 'Not exported: ' + String((e as Error)?.message || e), bad: true });
    } finally {
      setBusy(false);
    }
  };
  const remove = (e: Entry) => {
    setNote({ text: '', bad: false });
    ask({ op: 'papers_journal_delete', id: e.id }).then((r) => {
      if (r && r.ok) {
        setNote({ text: 'Deleted. He will not see it again.', bad: false });
        load();
      } else setNote({ text: (r && (r.text || r.message)) || 'Not deleted.', bad: true });
    });
  };
  return (
    <Card>
      <Head title="DOUGLAS PAPERS" pill={state.entries.length ? String(state.entries.length) : '—'} />
      <T size={12} tone="mut">{state.summary}</T>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 14, marginTop: 8 }}>
        <Btn label={busy ? 'PREPARING…' : 'EXPORT TRANSCRIPT'} tone="ok" small style={{ paddingHorizontal: 18 }}
             onPress={busy ? () => {} : exportIt} />
        <Btn label="REFRESH" small onPress={load} />
      </View>
      <Note text={note.text} bad={note.bad} />
      {state.entries.map((e, i) => (
        <View key={e.id} style={{ paddingVertical: 8, gap: 6, borderTopWidth: i ? 1 : 0, borderTopColor: C.ln }}>
          <T size={11} tone="mut">{entryWhen(e.at)}</T>
          <T size={13}>{e.text}</T>
          <View style={{ flexDirection: 'row' }}>
            <HoldSwitch label="HOLD · DELETE" aria={'hold to delete the journal entry of ' + entryWhen(e.at)}
                        onFire={() => remove(e)} />
          </View>
        </View>
      ))}
    </Card>
  );
}

export function SwitchesCard({ tools, changed, alone }:
  { tools: Record<string, string> | null; changed: () => void; alone?: boolean }) {
  const { deck } = useDeck();
  const [opened, setOpen] = useState(false);
  const open = alone || opened;
  const [note, setNote] = useState({ text: '', bad: false });
  const pill = switchesPill(tools);
  const rows = switchRows(tools);
  const set = (tool: string, on: boolean) => {
    setNote({ text: '', bad: false });
    deck.post('/api/douglas/switch', { tool, on }).then((a) => {
      const ok = !!(a && a.ok);
      setNote({ text: ok ? 'He finds out at his next turn.' : (a && (a.message || a.text)) || 'node1 did not answer',
                bad: !ok });
      if (ok) changed();
    });
  };
  return (
    <Card>
      <Head title="WHAT HE MAY USE" pill={pill.text} tone={pill.cls} onPress={alone ? undefined : () => setOpen(!open)}
            open={open} />
      {open ? (
        <View>
          {!rows.length ? (
            <Empty text={'His switches could not be read: the voice pipeline on Douglas is not answering, or is ' +
                         'older than the switches.'} />
          ) : null}
          {rows.map((r, i) => (
            <Row key={r.name} first={i === 0} title={r.label} dim={r.state === 'absent'}
                 sub={r.state === 'absent' ? 'not set up on Douglas' : r.does}>
              {r.state === 'on' ? (
                <TapSwitch label="ON" aria={'switch ' + r.label + ' off'} onPress={() => set(r.name, false)} />
              ) : r.state === 'off' ? (
                // Giving something back takes a hold; taking it away, a touch.
                <HoldSwitch label="OFF · HOLD" aria={'hold to switch ' + r.label + ' on'}
                            onFire={() => set(r.name, true)} />
              ) : (
                <View style={[ui.btn, ui.btnSmall, ui.sw, { borderColor: C.ln, borderStyle: 'dashed' }]}>
                  <T size={11} tone="mut">—</T>
                </View>
              )}
            </Row>
          ))}
          <Note text={note.text} bad={note.bad} />
        </View>
      ) : null}
    </Card>
  );
}
