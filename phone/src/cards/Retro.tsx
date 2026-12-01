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

import { useEffect, useRef, useState } from 'react';
import { createAudioPlayer } from 'expo-audio';
import type { AudioPlayer } from 'expo-audio';
import { Image as LiveImage } from 'expo-image';
import { Image, Linking, Pressable, StyleSheet, TextInput, View } from 'react-native';

import { useDeck, usePoll } from '../deck';
import { fmtAgo } from '../lib/format';
import { byConsole, capGroups, deviceLine, evalLine, evalTitle, fmtBytes, frameUrl, looksLikeRecoveryKey, machineUse, stationLine, gameLine, hitLine, imageLine, jobActions, jobLine, jobPct, matrixLine,
         NAMED_KEYS, padButtons, proofWord, RETRO_ROUTE, RETRO_TABS, screenPoint, STATE, STATE_TONE, summary, VERB } from '../lib/retro';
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

/** A running machine, live on the phone: its newest picture asked for as soon
    as the last has been shown, a controller under the thumbs, and its sound.
    A phone cannot show a picture that keeps coming, so it asks again and
    again; a button is down for as long as it is touched. */
function Live({ m, onPoint }: { m: any; onPoint: (x: number, y: number) => void }) {
  const { deck } = useDeck();
  const [n, setN] = useState(1);
  const [shown, setShown] = useState({ w: 0, h: 0 });
  const [sound, setSound] = useState(false);
  const player = useRef<AudioPlayer | null>(null);
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const auth = deck.token ? { Authorization: 'Bearer ' + deck.token } : undefined;
  // A picture that did not come is asked for again, a moment later: the machine may only just have started.
  const again = useRef<ReturnType<typeof setTimeout> | null>(null);
  const hush = () => {
    if (player.current) { try { player.current.pause(); player.current.remove(); } catch { /* it was gone already */ } }
    player.current = null;
  };
  const held = useRef<Record<string, boolean>>({});
  const press = (key: string, down: boolean) => {       // one after another, so that down and up arrive in that order
    held.current[key] = down;
    queue.current = queue.current.then(() => deck.post(RETRO_ROUTE, { op: 'press', id: m.id, key: 'pad:' + key, down }))
      .catch(() => null);
  };
  // Gone from the screen: the sound stops, no picture is asked for again, and no button is left held on the machine.
  useEffect(() => () => {
    hush();
    if (again.current) clearTimeout(again.current);
    Object.keys(held.current).forEach((k) => { if (held.current[k]) press(k, false); });
  }, []);
  const listen = () => {
    if (sound) { hush(); setSound(false); return; }
    try {
      player.current = createAudioPlayer({ uri: deck.base + RETRO_ROUTE + '/sound?wav=1&id=' + m.id, headers: auth });
      player.current.play();
      setSound(true);
    } catch { hush(); }
  };
  const w = m.width || 640, h = m.height || 480, cell = 44;
  return (
    <View>
      <Pressable accessibilityLabel={'the screen of machine ' + m.id + ', live'}
                 onLayout={(e) => setShown({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}
                 onPress={(e) => {
                   const at = screenPoint(e.nativeEvent.locationX, e.nativeEvent.locationY, shown.w, shown.h, w, h);
                   if (at && m.kind !== 'console') onPoint(at.x, at.y);
                 }}>
        <LiveImage source={{ uri: frameUrl(deck.base, m.id, n), headers: auth }} cachePolicy="none" transition={0} contentFit="fill"
                   onLoad={() => { again.current = setTimeout(() => setN((v) => v + 1), 60); }}
                   onError={() => { again.current = setTimeout(() => setN((v) => v + 1), 700); }}
                   style={{ width: '100%', aspectRatio: w / h, backgroundColor: '#000', marginTop: 6 }} />
      </Pressable>
      {m.sound ? (
        <View style={{ flexDirection: 'row', marginTop: 6 }}>
          <Chip label={sound ? 'SOUND: ON' : 'SOUND: OFF'} on={sound} onPress={listen} />
        </View>
      ) : null}
      {m.pad ? (
        <View style={{ height: cell * 4 + 12, width: cell * 7 + 24, marginTop: 8 }} accessibilityLabel="a controller">
          {padButtons(m.kind).map((b) => (
            <Pressable key={b.key} accessibilityRole="button" accessibilityLabel={b.key}
                       onPressIn={() => press(b.key, true)} onPressOut={() => press(b.key, false)}
                       style={({ pressed }) => [st.pad, { left: b.col * (cell + 4), top: b.row * (cell + 4), width: cell * (b.wide || 1) + 4 * ((b.wide || 1) - 1),
                                                           height: cell, borderRadius: b.round ? cell / 2 : 6 },
                                                pressed && { backgroundColor: C.cy }]}>
              <T size={11}>{b.label}</T>
            </Pressable>
          ))}
        </View>
      ) : null}
    </View>
  );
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
  const [evaluation, reEvaluation] = usePoll(RETRO_ROUTE + '?op=evaluation', 6000, tab === 'overview');
  const [games, reGames] = usePoll(RETRO_ROUTE + '?op=games', 30000, tab === 'games');
  const [readers] = usePoll(RETRO_ROUTE + '?op=readers', 10000, tab === 'games');
  const [emus, reEmus] = usePoll(RETRO_ROUTE + '?op=emulators', 5000, tab === 'machines');
  const running: any[] = emus && emus.ok ? emus.running || [] : [];
  // A running machine's screen, as often as the page is looked at.
  const [shot, reShot] = usePoll(RETRO_ROUTE + '?op=screenshot' + (running[0] ? '&id=' + running[0].id : ''), 2500,
                                 tab === 'machines' && running.length > 0 && !running[0].live);
  const [typed, setTyped] = useState('');
  const [lend, setLend] = useState(0);
  // What was typed to unlock one image is not left for another, nor for a tab come back to.
  useEffect(() => { setSecret(''); }, [open, tab]);              // an image whose recovered files the next machine started is lent
  const [secret, setSecret] = useState('');          // what unlocks a FileVault volume: here until it is sent, and nowhere after
  const [shown, setShown] = useState({ w: 0, h: 0 });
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
      [reStorage, reJobs, reDevices, reImages, reIncoming, reGames, reEmus].forEach((f) => f());
    });
  };
  const toJobs = (a: any) => { if (a && a.ok) setTab('jobs'); };
  // Handed to the phone's own browser, which is what keeps a file on a phone.
  const keep = (what: string, id: string | number) => {
    Linking.openURL(deck.base + RETRO_ROUTE + '/file?what=' + what + '&id=' + id + '&token=' + encodeURIComponent(deck.token)).catch(() => {});
  };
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
            <Btn label="CHECK THE BACKUP" onPress={() => change({ op: 'check_backup' })} style={st.act} />
          </View>
        </Line>
        {evaluation && evaluation.evaluation ? (
          // How his own model does with it, measured: started here, since it keeps him busy for some minutes.
          <View>
            <H>DOUGLAS, MEASURED</H>
            <Line first title={evalTitle(evaluation.evaluation)} meta={evalLine(evaluation.evaluation)}
                  text={evaluation.evaluation.verdict || undefined}>
              {evaluation.evaluation.running && evaluation.evaluation.of > 0
                ? <Bar pct={Math.min(100, Math.round((100 * evaluation.evaluation.done) / evaluation.evaluation.of))} /> : null}
              {evaluation.evaluation.installed && !evaluation.evaluation.running && !evaluation.evaluation.waiting ? (
                <>
                  <View style={st.acts}>
                    <Hold aria="hold to measure Douglas's own model with Retro Lab" style={st.act}
                          onFire={() => change({ op: 'evaluate' }, () => reEvaluation())}>
                      <T size={12} ls={0.12} tone="mut">HOLD TO MEASURE DOUGLAS</T>
                    </Hold>
                  </View>
                  <T size={11} tone="mut">Some minutes of questions put to his own model. Nothing is changed. He answers slowly meanwhile.</T>
                </>
              ) : null}
            </Line>
          </View>
        ) : null}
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

  // The machines reading a drive elsewhere, as they last said: under JOBS what they are doing, under HARDWARE what they have.
  const stations = (list: any[] | undefined, idle: boolean) => {
    const ss = (list || []).filter((s) => (idle ? s.drives : s.phase !== 'idle'));
    if (!ss.length) return null;
    return (
      <View>
        <H>{idle ? 'CONNECTED TO OTHER MACHINES' : 'ON OTHER MACHINES'}</H>
        {ss.map((s, i) => (
          <Line key={s.name} first={i === 0} tag={idle ? 'TO BE READ THERE' : String(s.phase).toUpperCase()}
                tone={s.phase === 'failed' ? 'bad' : ''} title={s.name} meta={stationLine(s, idle)}>
            {!idle && s.phase !== 'done' && s.total > 0 ? <Bar pct={Math.min(100, Math.round((100 * s.done) / s.total))} /> : null}
          </Line>
        ))}
      </View>
    );
  };

  const hardware = () => {
    const bad = unread(devices);
    if (bad) return bad;
    const ds: any[] = devices.devices || [];
    return (
      <View>
        {stations(devices.stations, true)}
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
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
          {([['pictures', 'PICTURES'], ['music', 'SOUND'], ['movies', 'FILM'], ['documents', 'DOCUMENTS']] as const).map(([k, word]) => (
            <Chip key={k} label={word} onPress={() => {
              setFile(0);
              deck.get(RETRO_ROUTE + '?op=search&limit=30&order=newest&kind=' + k).then((r) => setHits(r || { ok: false }));
            }} />
          ))}
        </View>
        {hits && (!hits.ok || !(hits.hits || []).length) ? <Empty text={hits.text || 'node1 did not answer'} /> : null}
        {hits && hits.ok && (hits.hits || []).length ? (
          <Btn label="ALL OF THESE AS ONE ZIP" small onPress={() => change({ op: 'bundle', q: q.trim() }, toJobs)} />
        ) : null}
        {hits && hits.ok ? (hits.hits || []).map((h: any, n: number) => (
          <Line key={h.id} first={n === 0} tag={'FILE ' + h.id} tone={h.state === 'damaged' ? 'warn' : ''} title={h.name}
                text={h.snippet || undefined} meta={hitLine(h)}
                onPress={() => {
                  const next = file === h.id ? 0 : h.id;
                  setFile(next);
                  setFileDetail(null);
                  if (next) deck.get(RETRO_ROUTE + '?op=file&id=' + h.id).then((d) => setFileDetail(d || { ok: false }));
                }}>
            {h.preview ? (
              <Image source={{ uri: deck.base + RETRO_ROUTE + '/file?what=preview&id=' + h.id, headers: deck.token ? { Authorization: 'Bearer ' + deck.token } : undefined }}
                     style={{ width: 96, height: 72, backgroundColor: '#000' }} resizeMode="contain" accessibilityLabel={'a small picture of ' + h.name} />
            ) : null}
            {file === h.id ? (
              <>
                <T size={11} tone="mut">{!fileDetail ? '…' : fileDetail.text || 'node1 did not answer'}</T>
                {h.state !== 'unread' ? (
                  <View style={st.acts}>
                    <Btn label="DOWNLOAD IT" tone="cy" style={st.act} onPress={() => keep('file', h.id)} />
                    {h.converted ? <Btn label="ITS PDF" tone="cy" style={st.act} onPress={() => keep('pdf', h.id)} /> : null}
                    {h.media ? <Btn label="CONVERTED" tone="cy" style={st.act} onPress={() => keep('media', h.id)} /> : null}
                  </View>
                ) : null}
              </>
            ) : null}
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
                  <Btn label={lend && lend !== i.id ? 'RUN IT, WITH THE FILES OF IMAGE ' + lend : 'RUN IT'} style={st.act}
                       onPress={() => change(lend && lend !== i.id ? { op: 'start', id: i.id, share: lend } : { op: 'start', id: i.id },
                                             (a) => { if (a && a.ok) { setTab('machines'); setLend(0); } })} />
                  <Btn label={lend === i.id ? 'NOT LENT AFTER ALL' : 'LEND ITS FILES TO THE NEXT MACHINE'} style={st.act}
                       onPress={() => setLend(lend === i.id ? 0 : i.id)} />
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
                {i.lockable ? (
                  // FileVault may have locked it: what unlocks it is typed here, sent once, and kept nowhere.
                  <>
                    <TextInput value={secret} onChangeText={setSecret} secureTextEntry autoCorrect={false} autoCapitalize="none"
                               maxLength={400} placeholder="FileVault password or recovery key"
                               placeholderTextColor={C.mut} returnKeyType="send" style={st.find}
                               accessibilityLabel={'what unlocks ' + i.label}
                               onSubmitEditing={() => {
                                 if (!secret) return;
                                 const key = looksLikeRecoveryKey(secret) ? 'recovery' : 'password';
                                 change({ op: 'unlock', id: i.id, [key]: secret }, toJobs);
                                 setSecret('');
                               }} />
                    <T size={11} tone="mut">Used for the one recovery and kept nowhere. Douglas is never told it.</T>
                  </>
                ) : null}
              </>
            ) : null}
          </Line>
        ))}
      </View>
    );
  };

  const gamesList = () => {
    const bad = unread(games);
    const rs: any[] = readers && readers.ok ? readers.readers || [] : [];
    return (
      <View>
        {rs.length ? <H>A CARTRIDGE IN A READER</H> : null}
        {rs.map((d, i) => (
          <Line key={d.name} first={i === 0} tag={String(d.name).toUpperCase()} tone={d.readable ? '' : 'warn'}
                title={[d.vendor, d.model].filter(Boolean).join(' ') || 'a small removable drive'}
                meta={fmtBytes(d.size) + (d.readable ? '' : ' · cannot be read')}>
            {d.readable ? (
              <>
                <View style={st.acts}>
                  <Btn label="READ THE CARTRIDGE" tone="acc" style={st.act} onPress={() => change({ op: 'cartridge', name: d.name }, toJobs)} />
                </View>
                <T size={11} tone="mut">
                  The game is read twice and compared; its save is kept as a new version. The cartridge is only read.
                </T>
              </>
            ) : null}
          </Line>
        ))}
        {bad || (!(games.games || []).length ? <Empty text={games.text} /> : null)}
        {!bad ? byConsole(games.games).map(([name, list]) => (
          <View key={name}>
            <H>{name.toUpperCase() + ' · ' + list.length}</H>
            {list.map((g: any, i: number) => (
              <Line key={g.id} first={i === 0} tag={'GAME ' + g.id} dim={!g.known} title={(g.favorite ? '★ ' : '') + g.title}
                    meta={gameLine(g, now)}>
                <View style={st.acts}>
                  <Btn label="PLAY IT" tone="acc" small style={st.act}
                       onPress={() => change({ op: 'play', id: g.id }, (a) => { if (a && a.ok) setTab('machines'); })} />
                  {g.saves ? <Btn label="ITS NEWEST SAVE" small style={st.act} onPress={() => keep('save', g.id)} /> : null}
                  <Btn label={g.favorite ? 'NOT A FAVOURITE' : 'FAVOURITE'} small style={st.act}
                       onPress={() => change({ op: 'favorite', id: g.id, on: !g.favorite })} />
                </View>
              </Line>
            ))}
          </View>
        )) : null}
      </View>
    );
  };

  const machines = () => {
    const bad = unread(emus);
    if (bad) return bad;
    const keys = (id: string, text: string) => deck.post(RETRO_ROUTE, { op: 'keys', id, text }).then((a) => {
      if (!a || !a.ok) setNote({ text: (a && a.text) || 'node1 did not answer', bad: true });
      reShot();
    });
    return (
      <View>
        {running.map((m) => (
          <View key={m.id}>
            <H>{'RUNNING · ' + String(m.id).toUpperCase()}</H>
            <Line first tag={String(m.kind).toUpperCase()} title={m.label}
                  meta={m.what + ' · ' + m.mb + ' MB · no network · its disk is its own, the image is not touched' + machineUse(m)}>
              {m.live ? (
                <Live m={m} onPoint={(x, y) => { deck.post(RETRO_ROUTE, { op: 'pointer', id: m.id, x, y, click: 'left' }); }} />
              ) : shot && shot.ok && shot.png ? (
                // A touch on the picture is a click where it lands on the machine's own screen.
                <Pressable accessibilityLabel={'the screen of machine ' + m.id}
                           onLayout={(e) => setShown({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}
                           onPress={(e) => {
                             const at = screenPoint(e.nativeEvent.locationX, e.nativeEvent.locationY, shown.w, shown.h, shot.width, shot.height);
                             if (at) deck.post(RETRO_ROUTE, { op: 'pointer', id: m.id, x: at.x, y: at.y, click: 'left' }).then(reShot);
                           }}>
                  <Image source={{ uri: 'data:image/png;base64,' + shot.png }} resizeMode="stretch"
                         style={{ width: '100%', aspectRatio: shot.width / shot.height, backgroundColor: '#000', marginTop: 6 }} />
                </Pressable>
              ) : <T size={11} tone="mut">{shot && !shot.ok ? shot.text || 'node1 did not answer' : 'Looking at its screen…'}</T>}
              {shot && shot.screen ? <T size={10} tone="mut">{shot.screen}</T> : null}
              <TextInput value={typed} onChangeText={setTyped} autoCorrect={false} autoCapitalize="none" maxLength={200}
                         placeholder="Type on it…" placeholderTextColor={C.mut} returnKeyType="send" style={st.find}
                         accessibilityLabel={'type on machine ' + m.id}
                         onSubmitEditing={() => { if (typed) { keys(m.id, typed); setTyped(''); } }} />
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
                {NAMED_KEYS.map((k) => <Chip key={k} label={k.toUpperCase()} onPress={() => { keys(m.id, '<' + k + '>'); }} />)}
              </View>
              <View style={st.acts}>
                {m.live ? null : <Btn label="LOOK AGAIN" style={st.act} onPress={reShot} />}
                {!m.live && !m.lent ? (
                  <>
                    <Btn label="KEEP IT AS IT STANDS" style={st.act} onPress={() => change({ op: 'snapshot', id: m.id })} />
                    <Btn label="PUT IT BACK" style={st.act} onPress={() => change({ op: 'revert', id: m.id })} />
                  </>
                ) : null}
                <Btn label="RESTART IT" style={st.act} onPress={() => change({ op: 'restart', id: m.id })} />
                <Btn label="STOP IT" tone="warn" style={st.act} onPress={() => change({ op: 'stop', id: m.id })} />
              </View>
            </Line>
          </View>
        ))}
        <H>WHAT AN IMAGE CAN BE RUN IN</H>
        {(emus.kinds || []).map((k: any, i: number) => (
          <Line key={k.kind} first={i === 0} tag={String(k.kind).toUpperCase()} dim={!!k.why_not} title={k.what}
                meta={k.why_not ? 'cannot be started: ' + k.why_not
                      : k.kind === 'console' ? 'can be started: PLAY IT on a game, under GAMES' : 'can be started: RUN IT on an image, under ARCHIVE'} />
        ))}
        <T size={11} tone="mut">Whether an old system really boots in one is not known until it is tried.</T>
      </View>
    );
  };

  const jobList = () => {
    const bad = unread(jobs);
    if (bad) return bad;
    const js: any[] = jobs.jobs || [];
    if (!js.length && (jobs.stations || []).length) return <View>{stations(jobs.stations, false)}</View>;
    if (!js.length) {
      return <Empty text={'No job has been run yet. Imaging a drive, bringing an image in and checking the archive ' +
                          'each run as one, and go on by themselves.'} />;
    }
    return (
      <View>
        {stations(jobs.stations, false)}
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
              {j.kind === 'bundle' && j.state === 'done' && j.result && j.result.bundle ? (
                <View style={st.acts}>
                  <Btn label={'DOWNLOAD THE ZIP · ' + fmtBytes(j.result.size)} tone="cy" style={st.act}
                       onPress={() => keep('bundle', j.result.bundle)} />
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
          {tab === 'overview' ? overview() : tab === 'hardware' ? hardware() : tab === 'archive' ? archive()
            : tab === 'games' ? gamesList() : tab === 'machines' ? machines() : jobList()}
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
  pad: { position: 'absolute', borderWidth: 1, borderColor: C.ln, alignItems: 'center', justifyContent: 'center' },
  find: { borderWidth: 1, borderColor: C.ln, color: C.fg, fontFamily: MONO, fontSize: 14, padding: 12, marginTop: 6 },
});
