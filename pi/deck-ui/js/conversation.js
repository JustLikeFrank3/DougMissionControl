// The owner credential is supplied by the client and rechecked by both relays on every call.
export function ownerConversation(post, via) {
  const root = document.createElement('div');
  root.hidden = true;
  root.dataset.ownerConversation = '';
  const log = document.createElement('div');
  log.setAttribute('role', 'log');
  const buttons = document.createElement('div');
  buttons.className = 'conversation-actions';
  root.append(log, buttons);
  let thread = '', epoch = 0, version = 0, last = '', busy = false, reading = false;

  let snapshot = null, source = null;
  const observed = new Map();

  function drawTurns(reset = false) {
    const follow = reset || log.scrollHeight - log.scrollTop - log.clientHeight < 40;
    const position = log.scrollTop;
    const turns = (snapshot?.turns || []).map(t => ({...t, speaker:t.role === 'user' ? 'You' : 'Douglas'}));
    turns.push(...observed.values());
    turns.sort((a,b) => (a.at || 0) - (b.at || 0));
    const fragment = document.createDocumentFragment();
    for (const t of turns) {
      const row = document.createElement('article');
      row.className = 'dgl-turn turn ' + (t.speaker === 'Douglas' ? 'douglas' : 'user');
      const head = document.createElement('div'), name = document.createElement('b');
      head.className = 'who';
      name.textContent = t.external && t.speaker === 'Douglas' ? 'Douglas to ChatGPT' : t.speaker;
      head.append(name);
      if (t.at) {
        const when = document.createElement('time'), date = new Date(t.at * 1000);
        when.dateTime = date.toISOString(); when.title = date.toLocaleString();
        when.textContent = date.toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'});
        head.append(' · ', when);
      }
      const bubble = document.createElement('div');
      bubble.className = 'txt'; bubble.textContent = t.text;
      row.append(head,bubble); fragment.append(row);
    }
    log.replaceChildren(fragment);
    log.scrollTop = follow ? log.scrollHeight : position;
  }

  function observe(on) {
    if (!on) { source?.close(); source = null; return; }
    if (source || typeof EventSource === 'undefined') return;
    const stream = new EventSource('/api/douglas/external-events');
    source = stream;
    stream.addEventListener('locked', clear);
    stream.addEventListener('turn', e => {
      if (source !== stream || root.hidden || observed.has(e.lastEventId)) return;
      const data = JSON.parse(e.data);
      if (!Number.isFinite(data.at) || typeof data.text !== 'string') return;
      observed.set(e.lastEventId,{...data,external:true});
      if (observed.size > 100) observed.delete(observed.keys().next().value);
      drawTurns();
    });
  }
  function clear() {
    observe(false); observed.clear(); snapshot = null;
    epoch++; version++; thread=''; last=''; busy=false; root.hidden=true; log.replaceChildren(); buttons.replaceChildren();
  }

  function render(r) {
    const changedThread = thread !== r.thread;
    thread = r.thread;
    const signature = JSON.stringify([r.thread, r.turns, r.approval, r.readback, r.room?.id, r.threads]);
    if (signature === last) return;
    last = signature;
    snapshot = r;
    drawTurns(changedThread);
    buttons.replaceChildren();
    const menu = document.createElement('details'), summary = document.createElement('summary');
    summary.textContent = 'Conversations'; menu.append(summary); buttons.append(menu);
    function control(name, operation, parent = menu) {
      const b = document.createElement('button');
      b.type = 'button'; b.textContent = name; b.className = 'mem-chip';
      b.onclick = async () => {
        if (busy) return;
        const res = await operation();
        if (res && !res.ok) {
          const reason = document.createElement('p'); reason.textContent = res.text; buttons.append(reason);
        }
      };
      parent.append(b);
    }
    if (r.room) control('Answer room question here · '+r.room.text, () => call({op:'room_turn',room_id:r.room.id}),buttons);
    if (r.threads?.length) {
      const saved = document.createElement('select');
      saved.setAttribute('aria-label','Saved owner conversations');
      saved.append(new Option('Open a saved conversation',''));
      for (const item of r.threads) if (item.id !== thread) saved.append(new Option(item.title || 'Untitled conversation',item.id));
      saved.onchange = () => saved.value && call({op:'resume',thread:saved.value});
      menu.append(saved);
    }
    control('New conversation', () => call({op:'new'}));
    if (r.threads?.some(item=>item.id===thread)) control('Delete this conversation', () =>
      confirm('Delete this saved owner conversation?') && call({op:'delete',confirm:true}));
    if (r.approval) {
      const label = document.createElement('p');
      label.textContent = r.readback;
      buttons.append(label);
      for (const [name, approve] of [['Confirm change', true], ['Discard change', false]]) {
        const b = document.createElement('button');
        b.type = 'button'; b.textContent = name; b.className = 'mem-chip';
        b.onclick = async () => {
          if (busy) return;
          const result = await call({op:'confirm', approval:r.approval, approve, request_id:id()});
          if (result && !result.ok) label.textContent = result.text || 'Douglas could not confirm the change.';
        };
        buttons.append(b);
      }
    }

  }

  function id() {
    return Array.from(crypto.getRandomValues(new Uint8Array(16)), v => v.toString(16).padStart(2,'0')).join('');
  }
  async function call(body) {
    const active = epoch, order = ++version;
    if (body.op !== 'history') busy = true;
    try {
      const r = await post('/api/douglas/conversation', {...(thread && body.op !== 'history' ? {thread} : {}), ...body, via}, 160000);
      if (epoch !== active) return null;
      if (r?.ok && order === version) render(r);
      return r;
    } finally {
      if (epoch === active && body.op !== 'history') busy = false;
    }
  }
  return {root, id, observe, clear,
    send(body) { return call({...body, op:'turn', request_id:body.id || id()}); },
    refresh() { if (!busy && !reading && !root.hidden && !document.hidden) {
      reading = true; return call({op:'history'}).finally(()=>{ reading=false; });
    } },

  };
}
