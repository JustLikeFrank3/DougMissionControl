import { useEffect, useRef, useState } from 'react';
import { AppState, TextInput, View } from 'react-native';
import { useDeck } from '../deck';
import { Btn, C, T, s } from '../ui';

export function PrivateCareer() {
  const { deck } = useDeck();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState('');
  const [lines, setLines] = useState<string[]>([]);
  const [approval, setApproval] = useState('');
  const [busy, setBusy] = useState(false);
  const session = useRef('');
  const epoch = useRef(0);
  const route = '/api/douglas/jobcontext';
  function clear() {
    epoch.current++;
    const old = session.current;
    session.current = '';
    if (old) void deck.post(route, { op: 'career_close', session: old });
    setText(''); setLines([]); setApproval(''); setBusy(false); setOpen(false);
  }
  useEffect(() => {
    const sub = AppState.addEventListener('change', state => { if (state !== 'active') clear(); });
    return () => { sub.remove(); epoch.current++; };
  }, [deck]);
  async function submit(confirm?: boolean) {
    if (busy || (confirm === undefined && !text.trim())) return;
    const current = epoch.current;
    const message = text.trim();
    const body = confirm === undefined ? { op: 'career_chat', text: message } :
      { op: 'career_confirm', approval, approve: confirm };
    if (confirm === undefined) { setLines(xs => [...xs, 'You · ' + message]); setText(''); }
    setBusy(true);
    try {
      const r = await deck.post(route, { ...body, session: session.current }, 160000);
      if (current !== epoch.current) return;
      session.current = r?.session || session.current;
      setApproval(r?.approval || '');
      setLines(xs => [...xs, 'Douglas · ' + (r?.text || 'Private request did not return. Check before retrying a change.')]);
    } finally { if (current === epoch.current) setBusy(false); }
  }
  return <View>
    <Btn label={open ? 'CLOSE PRIVATE CHAT' : 'PRIVATE JOBCONTEXT CHAT'} onPress={() => open ? clear() : setOpen(true)} />
    {open && <View>
      {lines.map((line, index) => <T key={index}>{line}</T>)}
      <TextInput value={text} onChangeText={setText} maxLength={4000} editable={!busy}
        style={s.input} placeholderTextColor={C.mut} placeholder="Private message to Douglas" autoComplete="off" />
      <Btn label="SEND PRIVATELY" disabled={busy} onPress={() => void submit()} />
      {!!approval && <><Btn label="CONFIRM CHANGE" disabled={busy} onPress={() => void submit(true)} />
        <Btn label="DISCARD CHANGE" disabled={busy} onPress={() => void submit(false)} /></>}
    </View>}
  </View>;
}
