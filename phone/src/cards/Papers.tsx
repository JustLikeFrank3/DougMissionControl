/* Papers.tsx — the Douglas Papers, a page of their own: what Douglas and the
   other AIs on his external line (ChatGPT, Claude) said to each other, read as
   conversations, and his own journal about them.

   Two views over one record. CONVERSATIONS is the list, newest first; a touch
   opens one, with each exchange as two sides (theirs, then his) and his notes
   about it underneath. JOURNAL is his entries, one taken back with a hold
   (he will not see it again). The whole transcript still goes to the share
   sheet as a Markdown file, to save to Files, mail or AirDrop.

   Reading changes nothing. What the other side said is shown as what it
   said, in its own colour and under its own name, and is never taken for
   his. Everything goes through node1's /api/douglas/conversation on the
   owner's credential, as the card it replaces did. */

import { File, Paths } from 'expo-file-system';
import { useCallback, useEffect, useState } from 'react';
import { Pressable, Share, View } from 'react-native';

import { useDeck } from '../deck';
import {
  Conv, convLine, Entry, entryWhen, exportName, papersConversation, papersConversations, papersEntries, papersSummary,
  participantName, Reading, readingNote,
} from '../lib/papers';
import { Btn, C, Card, Chip, Empty, Head, HoldSwitch, Note, T } from '../ui';

type View_ = 'conversations' | 'journal';

export function PapersPage() {
  const { deck } = useDeck();
  const [view, setView] = useState<View_>('conversations');
  const [summary, setSummary] = useState('Reading his papers…');
  const [convs, setConvs] = useState<Conv[] | null>(null);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [note, setNote] = useState({ text: '', bad: false });
  const [busy, setBusy] = useState(false);
  const ask = (body: object) => deck.post('/api/douglas/conversation', { ...body, via: 'phone' }, 60000);

  const load = useCallback(() => {
    ask({ op: 'papers_journal' }).then((r) => { setSummary(papersSummary(r)); setEntries(papersEntries(r)); });
    ask({ op: 'papers_conversations' }).then((r) => {
      if (r && r.ok) setConvs(papersConversations(r));
      else { setConvs([]); setNote({ text: (r && (r.text || r.message)) || 'Douglas did not answer.', bad: true }); }
    });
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

  if (open) return <ConversationView id={open} ask={ask} back={() => setOpen(null)} />;

  return (
    <>
      <Card>
        <Head title="DOUGLAS PAPERS" pill={convs ? String(convs.length) : '—'} />
        <T size={12} tone="mut">{summary}</T>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 14, marginTop: 8, flexWrap: 'wrap' }}>
          <Btn label={busy ? 'PREPARING…' : 'EXPORT TRANSCRIPT'} tone="ok" small style={{ paddingHorizontal: 18 }}
               onPress={busy ? () => {} : exportIt} />
          <Btn label="REFRESH" small onPress={load} />
        </View>
        <Note text={note.text} bad={note.bad} style={{ marginTop: 6 }} />
        <View style={{ flexDirection: 'row', gap: 8, marginTop: 10 }}>
          <Chip label="CONVERSATIONS" on={view === 'conversations'} onPress={() => setView('conversations')} />
          <Chip label={'JOURNAL' + (entries.length ? ' · ' + entries.length : '')} on={view === 'journal'}
                onPress={() => setView('journal')} />
        </View>
      </Card>

      {view === 'conversations' ? (
        <Card>
          {convs === null ? <Empty text="Reading the conversations…" /> :
           convs.length === 0 ? <Empty text="No conversation on the external line is kept yet." /> :
           convs.map((c, i) => (
            <Pressable key={c.id} onPress={() => setOpen(c.id)} accessibilityRole="button"
                       accessibilityLabel={'read the conversation of ' + convLine(c)}
                       style={({ pressed }) => [{ paddingVertical: 10, gap: 3, borderTopWidth: i ? 1 : 0,
                                                  borderTopColor: C.ln }, pressed && { opacity: 0.6 }]}>
              <T size={11} tone="mut">{convLine(c)}</T>
              <T size={13} numberOfLines={2}>{c.opening || '(no words)'}</T>
            </Pressable>
          ))}
        </Card>
      ) : (
        <Card>
          {entries.length === 0 ? <Empty text="He has written nothing in his journal yet." /> :
           entries.map((e, i) => (
            <View key={e.id} style={{ paddingVertical: 8, gap: 6, borderTopWidth: i ? 1 : 0, borderTopColor: C.ln }}>
              <T size={11} tone="mut">{entryWhen(e.at) + ' · about ' + participantName(e.participant)}</T>
              <T size={13} selectable>{e.text}</T>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: 14 }}>
                {e.conversation ? <Btn label="READ THE CONVERSATION" small onPress={() => setOpen(e.conversation)} /> : null}
                <HoldSwitch label="HOLD · DELETE" aria={'hold to delete the journal entry of ' + entryWhen(e.at)}
                            onFire={() => remove(e)} />
              </View>
            </View>
          ))}
        </Card>
      )}
    </>
  );
}

/** One conversation: each exchange as the other side's words and then his,
    his journal entries about it after. */
function ConversationView({ id, ask, back }: { id: string; ask: (b: object) => Promise<any>; back: () => void }) {
  const [reading, setReading] = useState<Reading | null | undefined>(undefined);
  const [why, setWhy] = useState('');
  useEffect(() => {
    let live = true;
    ask({ op: 'papers_conversation', id }).then((r) => {
      if (!live) return;
      const got = papersConversation(r);
      setReading(got);
      if (!got) setWhy((r && (r.text || r.message)) || 'Douglas did not answer.');
    });
    return () => { live = false; };
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  const said = reading ? readingNote(reading) : '';
  return (
    <>
      <Card>
        <Head title="CONVERSATION" pill={reading ? participantName(reading.participant).toUpperCase() : '—'} />
        <View style={{ flexDirection: 'row', marginTop: 6 }}>
          <Btn label="‹ ALL CONVERSATIONS" small onPress={back} />
        </View>
        {reading === undefined ? <Empty text="Reading the conversation…" /> : null}
        {reading === null ? <Note text={why} bad /> : null}
        {reading && reading.exchanges.length ? (
          <T size={11} tone="mut" style={{ marginTop: 6 }}>
            {entryWhen(reading.exchanges[0].at) + ' to ' + entryWhen(reading.exchanges[reading.exchanges.length - 1].at) +
              ' · ' + reading.exchanges.length + (reading.exchanges.length === 1 ? ' exchange' : ' exchanges')}
          </T>
        ) : null}
        <Note text={said} style={{ marginTop: 4 }} />
      </Card>
      {reading ? (
        <>
          {reading.exchanges.map((x, i) => (
            <Card key={i}>
              <T size={11} tone="mut">{entryWhen(x.at)}</T>
              <T size={11} ls={0.12} tone="warn" style={{ marginTop: 6 }}>{participantName(x.participant).toUpperCase()}</T>
              <T size={13} selectable>{x.asked}</T>
              <T size={11} ls={0.12} tone="ok" style={{ marginTop: 10 }}>
                {'DOUGLAS' + (x.ok ? '' : ' · NO ANSWER')}
              </T>
              <T size={13} selectable>{x.answered || '(nothing)'}</T>
            </Card>
          ))}
          {reading.journal.length ? (
            <Card>
              <Head title="HIS JOURNAL ABOUT IT" pill={String(reading.journal.length)} />
              {reading.journal.map((e, i) => (
                <View key={e.id} style={{ paddingVertical: 8, gap: 4, borderTopWidth: i ? 1 : 0, borderTopColor: C.ln }}>
                  <T size={11} tone="mut">{entryWhen(e.at)}</T>
                  <T size={13} selectable>{e.text}</T>
                </View>
              ))}
            </Card>
          ) : null}
        </>
      ) : null}
    </>
  );
}
