/* Retro.tsx — Retro Lab: the archive of old drives, floppies and cartridges
   that douglas-retro keeps on Douglas, each read once into an image that is
   never changed afterwards. The same four things as the phone page
   (pi/deck-ui/js/retro.js): how it stands and what it can do, the drives
   connected to Douglas, the images, the jobs.

   Imaging a drive only reads it, so it takes a touch. Removing a master and
   keeping an acquisition that has holes in it cannot be taken back, so each
   takes a hold. Douglas can do neither: both go through a door he has no
   key to.

   An image file is not sent from the app yet: that is done from the phone
   page, or by copying it into the incoming directory on Douglas. */

import { useState } from 'react';
import { StyleSheet, TextInput, View } from 'react-native';

import { useDeck, usePoll } from '../deck';
import { fmtAgo } from '../lib/format';
import { capGroups, deviceLine, fmtBytes, hitLine, imageLine, jobActions, jobLine, jobPct, matrixLine, proofWord,
         RETRO_ROUTE, RETRO_TABS, STATE, STATE_TONE, summary, VERB } from '../lib/retro';
import { Btn, C, Card, Chip, Empty, Head, Hold, MONO, Note, T, Tone } from '../ui';

function Line({ tone, dim, tag, title, text, meta, first, children, onPress }:
  { tone?: Tone; dim?: boolean; tag?: string; title: string; text?: string; meta?: string; first?: boolean;
    children?: React.ReactNode; onPress?: () => void }) {
  const edge = tone === 'bad' ? C.rd : tone === 'warn' ? C.am : C.ln;
  return (
    <View style={[st.line, { borderLeftColor: edge }, first && { borderTopWidth: 0 }, dim && { opacity: 0.55 }]}>
      {tag ? <T size={10} ls={0.14} tone={tone || 'mut'}>{tag}</T> : null}
      <T onPress={onPress}>{title}</T>
      {text ? <T size={11} tone="mut">{text}</T> : null}
      {meta ? <T size={11} tone="mut">{meta}</T> : null}
      {children}
    </View>
  );
}

function Bar({ pct, warn }: { pct: number; warn?: boolean }) {
  return (
    <View style={st.bar}>
      <View style={{ height: '100%', width: `${pct}%`, backgroundColor: warn ? C.am : C.cy }} />
    </View>
  );
}

function H({ children }: { children: string }) {
  return <T size={10} ls={0.16} tone="mut" style={{ marginTop: 8 }}>{children}</T>;
}

export function RetroCard() {
  const { deck } = useDeck();
  const [tab, setTab] = useState('overview');
  const [open, setOpen] = useState(0);
  const [detail, setDetail] = useState<any>(null);
  const [note, setNote] = useState<{ text: string; bad: boolean }>({ text: '', bad: false });
  // How it stands, always; the rest only for the tab that is up. A drive
  // being read is worth watching, so the jobs are asked for often.
  const [storage, reStorage] = usePoll(RETRO_ROUTE + '?op=storage', 15000);
  const [jobs, reJobs] = usePoll(RETRO_ROUTE + '?op=jobs', tab === 'jobs' ? 3000 : 15000);
  const [caps] = usePoll(RETRO_ROUTE + '?op=capabilities', 60000, tab === 'overview');
  const [history] = usePoll(RETRO_ROUTE + '?op=history&limit=8', 30000, tab === 'overview');
  const [matrix] = usePoll(RETRO_ROUTE + '?op=compatibility', 120000, tab === 'overview');
  const [q, setQ] = useState('');
  const [hits, setHits] = useState<any>(null);
  const [file, setFile] = useState(0);
  const [fileDetail, setFileDetail] = useState<any>(null);
  const search = () => {
    const words = q.trim();
    setFile(0);
    if (!words) { setHits(null); return; }
    deck.get(RETRO_ROUTE + '?op=search&limit=20&q=' + encodeURIComponent(words)).then((r) => setHits(r || { ok: false }));
  };
  const [devices, reDevices] = usePoll(RETRO_ROUTE + '?op=devices', 8000, tab === 'hardware');
  const [images, reImages] = usePoll(RETRO_ROUTE + '?op=images', 20000, tab === 'archive');
  const [incoming, reIncoming] = usePoll(RETRO_ROUTE + '?op=incoming', 20000, tab === 'archive');
  const now = Date.now() / 1000;
  const sum = summary(storage, jobs);

  const change = (body: object, then?: (a: any) => void) => {
    setNote({ text: '…', bad: false });
    deck.post(RETRO_ROUTE, body).then((a) => {
      setNote(!a || !a.ok ? { text: (a && a.text) || 'node1 did not answer', bad: true } : { text: a.text || '', bad: false });
      if (then) then(a);
      [reStorage, reJobs, reDevices, reImages, reIncoming].forEach((f) => f());
    });
  };
  const toJobs = (a: any) => { if (a && a.ok) setTab('jobs'); };
  /** What could not be read, said: never an empty list in its place. */
  const unread = (got: any) => (got === undefined ? <View /> : !got || !got.ok
    ? <Empty text={(got && got.text) || 'node1 did not answer'} /> : null);

  const overview = () => {
    const bad = unread(storage);
    if (bad) return bad;
    const s = storage.storage || {};
    const used = s.total ? Math.round((100 * (s.total - s.free)) / s.total) : null;
    return (
      <View>
        <H>THE ARCHIVE</H>
        <Line first tone={s.unsound ? 'bad' : s.low ? 'warn' : ''}
              title={(s.images || 0) + (s.images === 1 ? ' image' : ' images') + ' · ' + fmtBytes(s.held)}
              text={storage.text}
              meta={'room for ' + fmtBytes(s.left) + ' more' + (used != null ? ' · its disk is ' + used + '% full' : '')}>
          {used != null ? <Bar pct={used} warn={!!s.low} /> : null}
          <View style={st.acts}>
            <Btn label="CHECK THE ARCHIVE" onPress={() => change({ op: 'verify' })} style={st.act} />
            <Btn label="BACK IT UP" onPress={() => change({ op: 'backup' })} style={st.act} />
          </View>
        </Line>
        {caps && caps.ok ? capGroups(caps.capabilities).map(([head, rows]) => (
          <View key={head}>
            <H>{head}</H>
            {rows.map((c: any, i: number) => (
              <Line key={c.id} first={i === 0} tone={c.state === 'ready' || c.state === 'not_built' ? '' : 'warn'}
                    dim={c.state === 'not_built'} title={c.what}
                    meta={c.state === 'ready' ? proofWord(c.proof) || undefined : c.why + (c.installed && c.installed.length
                      ? ' · already installed: ' + c.installed.join(', ') : '')} />
            ))}
          </View>
        )) : null}
        {matrix && matrix.ok ? (
          <View>
            <H>FILESYSTEMS</H>
            {matrix.matrix.map((m: any, i: number) => (
              <Line key={m.fs} first={i === 0} dim={m.extract !== 'ready'} title={m.fs}
                    meta={matrixLine(m) + ' · ' + proofWord(m.proof)} />
            ))}
          </View>
        ) : null}
        {history && history.ok && (history.events || []).length ? (
          <View>
            <H>LATELY</H>
            {history.events.slice(0, 8).map((e: any, i: number) => (
              <Line key={i} first={i === 0} tone={e.ok ? '' : 'bad'} dim={!!e.ok} title={e.what}
                    meta={fmtAgo(e.ts, now) + ' ago' + (e.ok ? '' : ' · failed' + (e.detail ? ': ' + e.detail : ''))} />
            ))}
          </View>
        ) : null}
      </View>
    );
  };

  const hardware = () => {
    const bad = unread(devices);
    if (bad) return bad;
    const ds: any[] = devices.devices || [];
    return (
      <View>
        {!ds.some((d) => !d.system) ? (
          <Empty text={'No drive is connected to Douglas besides his own. Connect one by USB, or through an IDE, ' +
                       'SATA or SCSI adapter, and it appears here.'} />
        ) : null}
        {ds.map((d, i) => (
          <Line key={d.name} first={i === 0} tag={String(d.name).toUpperCase()} dim={!!d.system}
                tone={d.system || d.can_image ? '' : 'warn'}
                title={[d.vendor, d.model].filter(Boolean).join(' ') || 'a drive that gives no name'} meta={deviceLine(d)}>
            {d.can_image ? (
              <>
                <View style={st.acts}>
                  <Btn label="IMAGE THIS DRIVE" tone="acc" style={st.act}
                       onPress={() => change({ op: 'acquire', name: d.name }, toJobs)} />
                </View>
                <T size={11} tone="mut">
                  The drive is only read. The image goes into the archive; it can be stopped and gone on with.
                </T>
              </>
            ) : null}
          </Line>
        ))}
      </View>
    );
  };

  const archive = () => {
    const waiting: any[] = incoming && incoming.ok ? incoming.incoming || [] : [];
    const imgs: any[] = images && images.ok ? images.images || [] : [];
    return (
      <View>
        <H>FIND A RECOVERED FILE</H>
        <TextInput value={q} onChangeText={setQ} onSubmitEditing={search} returnKeyType="search" autoCorrect={false}
                   placeholder="Words in it, or in its name…" placeholderTextColor={C.mut} maxLength={120}
                   accessibilityLabel="search the recovered files" style={st.find} />
        {hits && (!hits.ok || !(hits.hits || []).length) ? <Empty text={hits.text || 'node1 did not answer'} /> : null}
        {hits && hits.ok ? (hits.hits || []).map((h: any, n: number) => (
          <Line key={h.id} first={n === 0} tag={'FILE ' + h.id} tone={h.state === 'damaged' ? 'warn' : ''} title={h.name}
                text={h.snippet || undefined} meta={hitLine(h)}
                onPress={() => {
                  const next = file === h.id ? 0 : h.id;
                  setFile(next);
                  setFileDetail(null);
                  if (next) deck.get(RETRO_ROUTE + '?op=file&id=' + h.id).then((d) => setFileDetail(d || { ok: false }));
                }}>
            {file === h.id ? <T size={11} tone="mut">{!fileDetail ? '…' : fileDetail.text || 'node1 did not answer'}</T> : null}
          </Line>
        )) : null}
        {waiting.length ? (
          <View>
            <H>WAITING IN INCOMING</H>
            {waiting.map((f, i) => (
              <Line key={f.name} first={i === 0} dim={!!f.image} title={f.name}
                    meta={fmtBytes(f.size) + ' · put there ' + fmtAgo(f.modified, now) + ' ago' +
                          (f.image ? ' · already in the archive as #' + f.image + ': the file can be deleted' : '')}>
                {!f.image ? (
                  <View style={st.acts}>
                    <Btn label="BRING IT IN" tone="acc" style={st.act}
                         onPress={() => change({ op: 'import', name: f.name }, toJobs)} />
                  </View>
                ) : null}
              </Line>
            ))}
          </View>
        ) : null}
        <H>IN THE ARCHIVE</H>
        {unread(images) || (!imgs.length ? (
          <Empty text={'Nothing kept yet. An image arrives by imaging a drive under HARDWARE, by a file copied into ' +
                       'the incoming directory on Douglas, or by choosing one on the phone page.'} />
        ) : null)}
        {imgs.map((i, n) => (
          <Line key={i.id} first={n === 0} tag={'#' + i.id} tone={i.sound === false ? 'bad' : i.complete ? '' : 'warn'}
                title={i.label} meta={imageLine(i, now)}
                onPress={() => {
                  const next = open === i.id ? 0 : i.id;
                  setOpen(next);
                  setDetail(null);
                  if (next) deck.get(RETRO_ROUTE + '?op=image&id=' + i.id).then((d) => setDetail(d || { ok: false }));
                }}>
            {open === i.id ? (
              <>
                <T size={11} tone="mut">{!detail ? '…' : detail.text || 'node1 did not answer'}</T>
                <View style={st.acts}>
                  <Btn label="CHECK IT" style={st.act} onPress={() => change({ op: 'verify', id: i.id })} />
                  <Btn label="LOOK AGAIN" style={st.act}
                       onPress={() => change({ op: 'inspect', id: i.id }, (a) => { if (a && a.ok) setDetail(a); })} />
                  <Btn label="RECOVER ITS FILES" tone="acc" style={st.act}
                       onPress={() => change({ op: 'recover', id: i.id }, toJobs)} />
                  <Btn label="CONVERT ITS DOCUMENTS" style={st.act}
                       onPress={() => change({ op: 'convert', id: i.id }, toJobs)} />
                  <Btn label="EXPORT" style={st.act} onPress={() => change({ op: 'export', id: i.id }, toJobs)} />
                  <Hold tone="bad" aria={'hold to remove ' + i.label + ' from the archive for good'}
                        style={[st.act, { borderColor: C.rd }]}
                        onFire={() => change({ op: 'remove', id: i.id, sure: true }, () => setOpen(0))}>
                    <T size={12} ls={0.12} tone="bad">HOLD TO REMOVE</T>
                  </Hold>
                </View>
              </>
            ) : null}
          </Line>
        ))}
      </View>
    );
  };

  const jobList = () => {
    const bad = unread(jobs);
    if (bad) return bad;
    const js: any[] = jobs.jobs || [];
    if (!js.length) {
      return <Empty text={'No job has been run yet. Imaging a drive, bringing an image in and checking the archive ' +
                          'each run as one, and go on by themselves.'} />;
    }
    return (
      <View>
        {js.slice(0, 30).map((j, n) => {
          const pct = jobPct(j);
          return (
            <Line key={j.id} first={n === 0} tag={STATE[j.state] || j.state} tone={(STATE_TONE[j.state] || '') as Tone}
                  dim={j.state === 'done' || j.state === 'cancelled'} title={(VERB[j.kind] || j.kind) + ' ' + j.what}
                  meta={jobLine(j, now)}>
              {j.state === 'running' && pct != null ? <Bar pct={pct} /> : null}
              {jobActions(j).length ? (
                <View style={st.acts}>
                  {jobActions(j).map(([op, words, how]) => (how === 'hold' ? (
                    <Hold key={op} tone="warn" aria={'hold to keep what was read of ' + j.what + ' as it is'}
                          style={[st.act, { borderColor: C.am }]} onFire={() => change({ op, id: j.id })}>
                      <T size={12} ls={0.12} tone="warn">{words}</T>
                    </Hold>
                  ) : <Btn key={op} label={words} style={st.act} onPress={() => change({ op, id: j.id })} />))}
                </View>
              ) : null}
              {j.state === 'partial' ? (
                <T size={11} tone="mut">
                  Trying again reads only what is missing. Kept as it is, the unread parts are zeros in the image, and
                  it is marked as not whole.
                </T>
              ) : null}
            </Line>
          );
        })}
      </View>
    );
  };

  return (
    <Card>
      <Head title="RETRO LAB" pill={sum.text} tone={sum.cls} />
      {storage && storage.absent ? (
        <Empty text="Retro Lab is not installed on Douglas yet. On Douglas, from a checkout: sudo ./douglas/retro-setup.sh" />
      ) : (
        <>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
            {RETRO_TABS.map(([id, word]) => <Chip key={id} label={word} on={tab === id} onPress={() => setTab(id)} />)}
          </View>
          {tab === 'overview' ? overview() : tab === 'hardware' ? hardware() : tab === 'archive' ? archive() : jobList()}
        </>
      )}
      <Note text={note.text} bad={note.bad} />
    </Card>
  );
}

const st = StyleSheet.create({
  line: { gap: 3, paddingVertical: 10, paddingLeft: 10, borderTopWidth: 1, borderTopColor: C.ln, borderLeftWidth: 2 },
  bar: { height: 4, backgroundColor: C.ln, borderRadius: 2, overflow: 'hidden', marginTop: 3 },
  acts: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 6 },
  act: { flexGrow: 1, flexBasis: 130, minHeight: 44 },
  find: { borderWidth: 1, borderColor: C.ln, color: C.fg, fontFamily: MONO, fontSize: 14, padding: 12, marginTop: 6 },
});
