/* Meetings.tsx — recorded when the owner asks and those present have
   agreed, kept and written down on Douglas, read here. A port of the view
   half of pi/deck-ui/js/secretary.js: the same words, the same holds.

   This phone records one with its own microphone, and goes on with the
   screen locked. Anywhere, the page says that one is under way and can
   stop it, and reads what was made of each: the transcript with its times,
   the summary, and what is proposed for his memory, which goes there by a
   hold on this screen and no other way. */

import { useCallback, useEffect, useRef, useState } from 'react';
import { Pressable, StyleSheet, TextInput, View } from 'react-native';
import { File, Paths } from 'expo-file-system';
import * as Sharing from 'expo-sharing';

import { useDeck } from '../deck';
import type { Meeting } from '../meeting';
import {
  candidateView, count, micView, Overview, overviewView, recMark, sessionFacts, sessionId, sessionLine, sessionName,
  span,
} from '../lib/secretary';
import { Btn, C, Card, Chip, Empty, Head, Hold, Note, s as ui, T, Tone } from '../ui';

const ROUTE = '/api/douglas/secretary';
const PAGE = 120;

export type Heard = { cur: any; at: number };

function HoldBtn({ label, tone, onFire }: { label: string; tone: Tone; onFire: () => void }) {
  return (
    <Hold onFire={onFire} aria={label.toLowerCase()} tone={tone}
          style={{ minHeight: 44, flexGrow: 1, borderColor: C.ln, paddingHorizontal: 10 }}>
      <T size={11} ls={0.12} tone={tone}>{label}</T>
    </Hold>
  );
}

function Acts({ children }: { children: React.ReactNode }) {
  return <View style={st.acts}>{children}</View>;
}

const clsTone = (c: string): Tone => (c === 'bad' ? 'bad' : c === 'busy' || c === 'warn' ? 'warn' : c === 'live' ? 'acc' : 'mut');

/* ── the mark under the top bar, on every page ──────────────────────────── */

/** For as long as a recording goes on: counted from Douglas's clock, and
    from this phone's own only where it is the one recording and he has not
    been heard from. A touch goes to where it is stopped; it stops nothing. */
export function RecMark({ meet, heard, onPress }: { meet: Meeting; heard: Heard; onPress: () => void }) {
  const [, tick] = useState(0);
  const v = meet.view;
  const mine = v.state === 'recording' || v.state === 'paused';
  const mark = recMark(heard.cur, heard.at, Date.now()) ||
    (mine ? { state: v.state, scope: 'phone', asked: false,
              text: (v.state === 'paused' ? 'PAUSED ' : 'REC ') + count(v.elapsed) } : null);
  useEffect(() => {
    if (!mark) return;
    const t = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, [!!mark]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!mark) return null;
  const where = mark.scope === 'house' ? ' · THE HOUSE\'S MICROPHONES' : mine ? ' · THIS PHONE'
    : mark.scope === 'phone' ? ' · A PHONE' : '';
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={'a meeting is being recorded: ' + mark.text}>
      <View style={[st.mark, mark.state !== 'recording' && { borderColor: C.ln, backgroundColor: C.well }]}>
        {mark.state === 'recording' ? <View style={st.dot} /> : null}
        <T size={12} ls={0.12} tone={mark.state === 'interrupted' ? 'bad' : 'acc'} style={{ fontVariant: ['tabular-nums'] }}>
          {mark.text + where}
        </T>
      </View>
    </Pressable>
  );
}

/* ── before a recording: the word that those present have agreed ───────── */

function Consent({ house, keeps, onGo, onNo }:
  { house: boolean; keeps: string; onGo: (title: string, priv: boolean) => void; onNo: () => void }) {
  const [title, setTitle] = useState('');
  const [priv, setPriv] = useState(false);
  return (
    <View style={st.sheet}>
      <T size={12} ls={0.14} tone="acc">BEFORE YOU RECORD</T>
      <T size={13}>Everyone who can be heard has to know that this is being recorded, and to have agreed to it. Say so
        out loud before you hold the button.</T>
      {house ? (
        <T size={13}>It is recorded with DougVoice's microphone, where that stands in the house. Douglas says nothing
          aloud, and takes no press, until it is over.</T>
      ) : (
        <T size={13}>It is recorded with this phone's microphone, and goes on with the screen locked. Keep the phone
          near whoever is speaking.</T>
      )}
      <T size={12} tone="mut">{(keeps ? keeps + ' ' : '') + 'It shows on every screen while it goes on, and can be stopped from any of them.'}</T>
      <TextInput value={title} onChangeText={setTitle} maxLength={80} placeholder="what it is about (if you like)"
                 placeholderTextColor={C.mut} keyboardAppearance="dark" autoCorrect style={ui.input} />
      <Chip label={priv ? 'PRIVATE · ON DOUGLAS ONLY' : 'NOT PRIVATE'} on={priv} onPress={() => setPriv(!priv)}
            aria="private: written down on Douglas only, never on the workstation, and nothing is proposed from it" />
      <Acts>
        <HoldBtn label="THEY HAVE AGREED · HOLD TO RECORD" tone="acc" onFire={() => onGo(title.trim(), priv)} />
        <Btn label="NOT NOW" onPress={onNo} />
      </Acts>
    </View>
  );
}

/* ── the recording: this phone's, another's, or none ────────────────────── */

function Recording({ meet, heard, over, post, refresh }:
  { meet: Meeting; heard: Heard; over: Overview | null; post: (b: Record<string, unknown>) => Promise<any>;
    refresh: () => void }) {
  const [sheet, setSheet] = useState<'' | 'phone' | 'house'>('');
  const [said, setSaid] = useState({ text: '', bad: false });
  const v = meet.view, cur = heard.cur;
  const mark = recMark(cur, heard.at, Date.now());
  const mine = v.state === 'recording' || v.state === 'paused' || v.state === 'starting' || v.state === 'stopping';
  const say = (a: any, good: string) => {
    setSaid(a && a.ok ? { text: good, bad: false } : { text: (a && (a.text || a.message)) || 'node1 did not answer', bad: true });
    refresh();
  };
  if (sheet) {
    return (
      <Consent house={sheet === 'house'} keeps={over && over.keeps ? over.keeps : ''} onNo={() => setSheet('')}
               onGo={(title, priv) => {
                 setSheet('');
                 if (sheet === 'phone') { meet.begin(title, priv); return; }
                 post({ op: 'start', id: sessionId(), scope: 'house', consent: true, by: 'phone', title, private: priv })
                   .then((a) => say(a, 'Recording, with the house\'s microphones.'));
               }} />
    );
  }
  let body: React.ReactNode = null;
  if (mine) {
    body = (
      <>
        <T size={28} ls={0.08} tone="acc" style={{ fontVariant: ['tabular-nums'] }}>
          {v.state === 'starting' ? 'STARTING…' : v.state === 'stopping' ? 'STOPPED'
            : (v.state === 'paused' ? 'PAUSED ' : 'REC ') + count(v.elapsed)}
        </T>
        <T size={12} tone="mut">
          {v.state === 'stopping'
            ? (v.left ? v.left + ' piece' + (v.left === 1 ? '' : 's') + ' still to send to Douglas' +
                        (v.failing ? ': he is not answering, and they are kept here until he does' : '')
              : 'the last of it is on its way to Douglas')
            : v.state === 'paused' ? 'This phone is not listening.'
            : 'This phone is listening, with the screen locked too' + (v.private ? ' · private' : '') +
              (v.left > 1 ? ' · ' + v.left + ' pieces here, not yet on Douglas' : '') +
              (v.failing ? ' · Douglas is not answering: the sound is kept here until he does' : '')}
        </T>
        <Acts>
          {v.state === 'recording' ? <Btn label="PAUSE" tone="warn" onPress={() => meet.pause()} /> : null}
          {v.state === 'recording' ? (
            <Btn label="MARK THIS PLACE" onPress={() => meet.mark('').then(() => setSaid({ text: 'Marked.', bad: false }))} />
          ) : null}
          {v.state === 'paused' ? <Btn label="RECORD ON" tone="acc" onPress={() => meet.resume()} /> : null}
          {v.state === 'recording' || v.state === 'paused' ? (
            <HoldBtn label="HOLD TO STOP" tone="warn" onFire={() => meet.stop()} />
          ) : null}
        </Acts>
      </>
    );
  } else if (v.plan && v.plan.kind !== 'done') {
    body = (
      <>
        <T size={13}>{v.plan.text}</T>
        <Acts>
          {v.plan.acts.map((a) => a === 'resume' ? <Btn key={a} label="RECORD ON" tone="acc" onPress={() => meet.resume()} />
            : a === 'finish' ? <Btn key={a} label="SEND IT AND FINISH" onPress={() => meet.stop()} />
            : a === 'discard' ? <HoldBtn key={a} label="HOLD TO THROW AWAY" tone="bad" onFire={() => meet.discard()} />
            : a === 'forget' ? <HoldBtn key={a} label="HOLD TO CLEAR IT FROM THIS PHONE" tone="bad" onFire={() => meet.forget()} />
            : <Btn key={a} label="TRY AGAIN" onPress={() => meet.retry()} />)}
        </Acts>
      </>
    );
  } else if (mark) {
    // Under way, and not by this phone: said, and stoppable.
    const house = mark.scope === 'house';
    body = (
      <>
        <T size={28} ls={0.08} tone="acc" style={{ fontVariant: ['tabular-nums'] }}>{mark.text}</T>
        <T size={12} tone="mut">
          {(!house ? 'A phone is listening.' : mark.state === 'paused' ? 'The house\'s microphones are not listening.'
            : 'The house\'s microphones are listening.') +
           (mark.state === 'interrupted' ? ' No sound has arrived for some time.' : '') +
           (mark.asked ? ' It has been going a long time: is it still wanted?' : '')}
        </T>
        <Acts>
          {house && mark.state === 'paused' ? (
            <Btn label="RECORD ON" tone="acc" onPress={() => post({ op: 'resume', id: cur.id }).then((a) => say(a, 'Recording.'))} />
          ) : house ? (
            <>
              <Btn label="PAUSE" tone="warn" onPress={() => post({ op: 'pause', id: cur.id }).then((a) => say(a, 'Paused.'))} />
              <Btn label="MARK THIS PLACE"
                   onPress={() => post({ op: 'bookmark', id: cur.id, note: '' }).then((a) => say(a, 'Marked.'))} />
            </>
          ) : null}
          <HoldBtn label="HOLD TO STOP" tone="warn"
                   onFire={() => post({ op: 'stop', id: cur.id }).then((a) => say(a, 'Stopped.'))} />
        </Acts>
      </>
    );
  } else if (over && !over.absent && !over.error) {
    body = (
      <>
        <Acts>
          <Btn label="RECORD A MEETING" tone="acc" disabled={!!over.full} onPress={() => setSheet('phone')} />
          {over.house ? (
            <Btn label="RECORD WITH THE HOUSE'S MICROPHONES" disabled={!!over.full} onPress={() => setSheet('house')} />
          ) : null}
        </Acts>
        {over.full ? <Note text="There is no room for more sound: delete a meeting first." bad /> : null}
      </>
    );
  }
  return (
    <View style={{ gap: 8 }}>
      {body}
      <Note text={v.note} bad />
      <Note text={said.text} bad={said.bad} />
    </View>
  );
}

/* ── the house's microphone ─────────────────────────────────────────────── */

function HouseMic({ audio, changed }: { audio: any; changed: () => void }) {
  const { deck } = useDeck();
  const [said, setSaid] = useState({ text: '', bad: false });
  const v = micView(audio);
  if (!v) return null;
  const mute = (on: boolean) => deck.post('/api/douglas/mute', { on }).then((a) => {
    setSaid(a && a.ok ? { text: a.message === 'muted' ? 'Muted.' : 'No longer muted.', bad: false }
      : { text: (a && (a.text || a.message)) || 'node1 did not answer', bad: true });
    changed();
  });
  return (
    <View style={st.box}>
      <T size={11} ls={0.14} tone="mut">THE HOUSE'S MICROPHONE</T>
      <T size={13} tone={v.warn ? 'bad' : undefined}>{v.text}</T>
      {/* A touch takes away, a hold gives back. */}
      {v.muted ? <Acts><HoldBtn label="HOLD TO UN-MUTE" tone="ok" onFire={() => mute(false)} /></Acts>
        : v.canMute ? <Acts><Btn label="MUTE IT" tone="warn" onPress={() => mute(true)} /></Acts> : null}
      <Note text={said.text} bad={said.bad} />
    </View>
  );
}

/* ── one meeting ────────────────────────────────────────────────────────── */

function Line({ at, text }: { at: string; text: string }) {
  return (
    <View style={{ flexDirection: 'row', gap: 10 }}>
      <T size={11} tone="mut" style={{ width: 58, fontVariant: ['tabular-nums'] }}>{at}</T>
      <T size={13} style={{ flex: 1 }} selectable>{text}</T>
    </View>
  );
}

function Proposed({ c, id, post, done }: { c: any; id: string; post: (b: Record<string, unknown>) => Promise<any>;
                                           done: (a: any) => void }) {
  const v = candidateView(c);
  const [edit, setEdit] = useState<string | null>(null);
  return (
    <View style={[st.box, v.state === 'dismissed' && { opacity: 0.5 }]}>
      <T size={10} ls={0.14} tone="cy">{v.kind + (v.stamp ? ' · ' + v.stamp : '')}</T>
      {edit === null ? <T size={13}>{v.text + (v.due ? ' · by ' + v.due : '')}</T> : (
        <TextInput value={edit} onChangeText={setEdit} maxLength={240} multiline keyboardAppearance="dark"
                   style={[ui.input, { minHeight: 64 }]} />
      )}
      {v.said ? <T size={11} tone="mut">{v.said}</T> : null}
      <Acts>
        {edit !== null ? (
          <>
            <HoldBtn label="HOLD TO PUT THIS IN HIS MEMORY" tone="ok"
                     onFire={() => { const t = edit.trim(); if (t) post({ op: 'approve', id, n: v.n, text: t }).then(done); }} />
            <Btn label="CANCEL" onPress={() => setEdit(null)} />
          </>
        ) : v.acts.map((a) => a === 'approve'
          ? <HoldBtn key={a} label="HOLD TO PUT IN HIS MEMORY" tone="ok" onFire={() => post({ op: 'approve', id, n: v.n }).then(done)} />
          : a === 'reword' ? <Btn key={a} label="REWORD" onPress={() => setEdit(v.text)} />
          : <Btn key={a} label="DISMISS" tone="warn" onPress={() => post({ op: 'dismiss', id, n: v.n }).then(done)} />)}
      </Acts>
    </View>
  );
}

function Detail({ id, over, post, onBack, refreshList }:
  { id: string; over: Overview | null; post: (b: Record<string, unknown>) => Promise<any>; onBack: () => void;
    refreshList: () => void }) {
  const { deck } = useDeck();
  const [a, setA] = useState<any>(undefined);
  const [m, setM] = useState<any>(null);
  const [lines, setLines] = useState<any[]>([]);
  const [more, setMore] = useState(false);
  const [missing, setMissing] = useState<any[]>([]);
  const [said, setSaid] = useState({ text: '', bad: false });
  const [rename, setRename] = useState<string | null>(null);
  const editing = useRef(false);
  editing.current = rename !== null;
  const q = 'id=' + encodeURIComponent(id);

  const load = useCallback(() => Promise.all([deck.get(ROUTE + '?op=session&' + q), deck.get(ROUTE + '?op=summary&' + q)])
    .then(([sa, sm]) => { setA(sa); setM(sm); return sa; }), [deck, q]);
  const page = useCallback((from: number) => deck.get(ROUTE + '?op=transcript&' + q + '&from=' + from + '&limit=' + PAGE)
    .then((t) => {
      if (!t || !t.ok) return;
      setLines((was) => (from ? was.concat(t.lines) : t.lines));
      setMore(!!t.more);
      if (!from) setMissing(t.missing || []);
    }), [deck, q]);

  useEffect(() => { load().then((sa) => { if (sa && sa.ok && sa.session.stage) page(0); }); }, [load, page]);
  // A meeting still being made is read again, though not from under a
  // thumb that is typing.
  const s = a && a.ok ? a.session : null;
  const where = s ? sessionLine(s) : null;
  const busy = !!where && (where.cls === 'busy' || where.cls === 'live');
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => { if (!editing.current) load().then((sa) => { if (sa && sa.ok && sa.session.stage) page(0); }); }, 5000);
    return () => clearInterval(t);
  }, [busy, load, page]);

  const answered = (r: any, good?: string) => {
    setSaid(r && r.ok ? { text: good || r.text || '', bad: false }
      : { text: (r && (r.text || r.message)) || 'node1 did not answer', bad: true });
    load();
    refreshList();
  };
  const pdf = (what: 'all' | 'notes') => {
    setSaid({ text: 'Making the document…', bad: false });
    deck.file('/api/douglas/secretary/pdf?' + q + '&what=' + what).then(async (got) => {
      if ('error' in got) { setSaid({ text: got.error, bad: true }); return; }
      try {
        const f = new File(Paths.cache, got.name.replace(/[^A-Za-z0-9._-]/g, '_') || 'meeting.pdf');
        if (f.exists) f.delete();
        f.create();
        f.write(got.bytes);
        setSaid({ text: '', bad: false });
        await Sharing.shareAsync(f.uri, { mimeType: 'application/pdf', UTI: 'com.adobe.pdf', dialogTitle: got.name });
      } catch {
        setSaid({ text: 'This phone could not hand the document on.', bad: true });
      }
    });
  };

  const back = <Btn label="‹ ALL MEETINGS" small onPress={onBack} style={{ alignSelf: 'flex-start' }} />;
  if (a === undefined) return <View style={{ gap: 8 }}>{back}<Empty text="Reading…" /></View>;
  if (!s) return <View style={{ gap: 8 }}>{back}<Note text={(a && a.text) || 'node1 did not answer'} bad /></View>;
  const sum = m && m.ok && m.summary;
  const live = s.state === 'recording' || s.state === 'paused';
  const marks = (a.timeline || []).filter((e: any) => e.kind === 'bookmark');
  const dropped = sum && sum.counts && sum.counts.dropped
    ? Object.keys(sum.counts.dropped).reduce((n: number, k: string) => n + sum.counts.dropped[k], 0) : 0;
  return (
    <View style={{ gap: 8 }}>
      {back}
      <T size={16}>{sessionName(s)}</T>
      <T size={12} tone={clsTone(where!.cls)}>{where!.text}</T>
      {sessionFacts(a).map((f, i) => <T key={i} size={12} tone="mut">{f}</T>)}
      {marks.map((e: any, i: number) => <T key={'b' + i} size={12} tone="cy">{count(e.at) + ' · marked' + (e.note ? ': ' + e.note : '')}</T>)}

      {sum ? (
        <View style={{ gap: 6 }}>
          <T size={11} ls={0.14} tone="mut" style={{ marginTop: 6 }}>SUMMARY</T>
          {sum.state === 'done' ? (
            <>
              <T size={14} selectable>{sum.text}</T>
              <T size={11} tone="mut">
                {'Written by the model on Douglas from ' + ((sum.counts && sum.counts.kept) || 0) + ' note' +
                 ((sum.counts && sum.counts.kept) === 1 ? '' : 's') + ', each checked against the lines it names' +
                 (dropped ? '; ' + dropped + ' it proposed did not hold up and were left out' : '') + '.'}
              </T>
              {(m.items || []).map((it: any, i: number) => (
                <Line key={i} at={it.stamp} text={it.kind.toUpperCase() + ' · ' + it.text + (it.owner ? ' · ' + it.owner : '') +
                                                  (it.due ? ' · by ' + it.due : '')} />
              ))}
            </>
          ) : (
            <T size={12} tone="mut">
              {sum.state === 'none' ? 'Not summarized' + (sum.why ? ': ' + sum.why : '') + '.'
                : 'Being summarized' + (sum.parts ? ' · part ' + Math.min(sum.parts, (sum.parts_done || 0) + 1) + ' of ' + sum.parts : '') +
                  (sum.why ? ' · ' + sum.why : '') + '.'}
            </T>
          )}
          {(m.candidates || []).length ? (
            <>
              <T size={11} ls={0.14} tone="mut" style={{ marginTop: 6 }}>PROPOSED FOR HIS MEMORY</T>
              <T size={12} tone="mut">Nothing of a meeting is in his memory unless you put it there.</T>
              {m.candidates.map((c: any) => (
                <Proposed key={c.n} c={c} id={id} post={post}
                          done={(r) => answered(r, r && r.ok && r.memory ? 'It is in his memory.' : '')} />
              ))}
            </>
          ) : null}
        </View>
      ) : null}

      {s.stage ? (
        <View style={{ gap: 6 }}>
          <T size={11} ls={0.14} tone="mut" style={{ marginTop: 6 }}>WHAT WAS SAID</T>
          {missing.map((x, i) => (
            <T key={'m' + i} size={12} tone="warn">
              {'From ' + count(x.t0) + ' for ' + span(x.len) + ': could not be written down' + (x.why ? ' (' + x.why + ')' : '')}
            </T>
          ))}
          {lines.length ? lines.map((l, i) => <Line key={i} at={l.at} text={l.text} />)
            : <Empty text="Nothing has been written down yet." />}
          {more ? <Btn label="MORE" small onPress={() => page(lines.length)} style={{ alignSelf: 'flex-start' }} /> : null}
        </View>
      ) : null}

      {rename !== null ? (
        <View style={{ gap: 8 }}>
          <TextInput value={rename} onChangeText={setRename} maxLength={80} autoFocus keyboardAppearance="dark"
                     placeholder="what it was about" placeholderTextColor={C.mut} style={ui.input} />
          <Acts>
            <Btn label="SAVE" tone="acc" onPress={() => {
              post({ op: 'title', id, title: rename.trim() }).then((r) => { setRename(null); answered(r); });
            }} />
            <Btn label="CANCEL" onPress={() => setRename(null)} />
          </Acts>
        </View>
      ) : (
        <Acts>
          <Btn label="RENAME" onPress={() => setRename(s.title || '')} />
          {!s.private ? <Btn label="MAKE PRIVATE" onPress={() => post({ op: 'private', id, on: true }).then((r) => answered(r))} /> : null}
          {!live && (s.stage === 'failed' || s.holes) ? (
            <Btn label="TRY WRITING IT DOWN AGAIN" onPress={() => post({ op: 'again', id }).then((r) => answered(r))} />
          ) : null}
          {s.stage === 'ready' && s.lines && over && over.model ? (
            <Btn label={sum && sum.state === 'done' ? 'SUMMARIZE AGAIN' : 'SUMMARIZE'}
                 onPress={() => post({ op: 'summarize', id }).then((r) => answered(r))} />
          ) : null}
          {!s.stage && !live ? (
            <Btn label="WRITE DOWN WHAT IS THERE" onPress={() => post({ op: 'finish', id }).then((r) => answered(r))} />
          ) : null}
          {!live && (s.lines || sum) ? <Btn label="SAVE AS PDF" onPress={() => pdf('all')} /> : null}
          {!live && s.lines && sum && sum.state === 'done' ? <Btn label="PDF OF THE NOTES ONLY" onPress={() => pdf('notes')} /> : null}
          {!live ? (
            <HoldBtn label="HOLD TO DELETE: SOUND, WORDS AND ALL" tone="bad" onFire={() => {
              post({ op: 'delete', id }).then((r) => {
                if (r && r.ok) { refreshList(); onBack(); } else answered(r);
              });
            }} />
          ) : null}
        </Acts>
      )}
      <Note text={said.text} bad={said.bad} />
    </View>
  );
}

/* ── the page ───────────────────────────────────────────────────────────── */

export function MeetingsCard({ meet, heard, sec, audio, changed }:
  { meet: Meeting; heard: Heard; sec: any; audio: any; changed: () => void }) {
  const { deck, active } = useDeck();
  const [raw, setRaw] = useState<any>(undefined);
  const [open, setOpen] = useState('');
  const over = raw === undefined ? null : overviewView(raw);
  const post = useCallback((b: Record<string, unknown>) => deck.post(ROUTE, b), [deck]);
  const refresh = useCallback(() => { deck.get(ROUTE + '?op=overview').then(setRaw); changed(); }, [deck, changed]);
  useEffect(() => {
    if (!active) return;
    deck.get(ROUTE + '?op=overview').then(setRaw);
    const t = setInterval(() => deck.get(ROUTE + '?op=overview').then(setRaw), 5000);
    return () => clearInterval(t);
  }, [deck, active]);
  // A recording closed with all of it on Douglas: opened, to be watched
  // being written down.
  useEffect(() => {
    meet.onDone.current = (id) => { refresh(); setOpen(id); };
    return () => { meet.onDone.current = null; };
  }, [meet.onDone, refresh]);

  const holds = meet.view.state !== 'idle';
  if (!sec && !holds && raw !== undefined && over && over.absent) {
    return <Card><Head title="MEETINGS" pill="—" /><Empty text={over.text || 'douglas-secretary is not installed on Douglas.'} /></Card>;
  }
  const pill = !over ? '—' : over.error ? 'NO ANSWER' : over.current ? (over.current.state === 'paused' ? 'PAUSED' : 'REC')
    : over.waiting ? over.waiting + ' WAITING' : over.kept ? over.kept + ' KEPT' : 'NONE';
  return (
    <>
      <Card>
        <Head title="MEETINGS" pill={pill} tone={over && over.current ? 'acc' : over && over.waiting ? 'busy' : ''} />
        <Recording meet={meet} heard={heard} over={over} post={post} refresh={refresh} />
      </Card>
      {!open ? <HouseMic audio={audio} changed={changed} /> : null}
      <Card>
        {open ? (
          <Detail id={open} over={over} post={post} onBack={() => setOpen('')} refreshList={refresh} />
        ) : !over ? <Empty text="Reading…" />
          : over.absent || over.error ? <Note text={over.absent ? over.text : over.error} bad={!!over.error} />
          : (
            <View style={{ gap: 2 }}>
              {!over.rows.length ? <Empty text="No meeting has been recorded." /> : null}
              {over.rows.map((r) => (
                <Pressable key={r.id} onPress={() => setOpen(r.id)} accessibilityRole="button"
                           style={({ pressed }) => [st.row, pressed && { opacity: 0.6 }]}>
                  <T size={14}>{r.name + (r.private ? ' · private' : '')}</T>
                  <T size={11} tone={clsTone(r.cls)}>{(r.length ? r.length + ' · ' : '') + r.line}</T>
                </Pressable>
              ))}
              {(over.gone || []).map((g, i) => <T key={'g' + i} size={11} tone="mut">{g}</T>)}
              <T size={11} tone="mut" style={{ marginTop: 8 }}>
                {(over.keeps || '') + (over.compute ? '' : ' Nothing is set to write a meeting down.') +
                 (over.model ? '' : ' Nothing is set to summarize one.')}
              </T>
            </View>
          )}
      </Card>
    </>
  );
}

const st = StyleSheet.create({
  acts: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  sheet: { gap: 10, padding: 12, borderWidth: 1, borderColor: C.acc, backgroundColor: '#17141d' },
  box: { gap: 6, padding: 12, borderWidth: 1, borderColor: C.ln, backgroundColor: C.pan },
  row: { gap: 2, paddingVertical: 10, borderTopWidth: 1, borderTopColor: C.ln },
  mark: { minHeight: 40, paddingHorizontal: 16, flexDirection: 'row', alignItems: 'center', gap: 10, borderWidth: 1,
          borderColor: C.acc, backgroundColor: '#1d1220' },
  dot: { width: 10, height: 10, borderRadius: 5, backgroundColor: C.acc },
});

