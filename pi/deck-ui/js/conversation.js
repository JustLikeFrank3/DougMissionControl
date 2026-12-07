// The owner credential is supplied by the client and rechecked by both relays on every call.
export function ownerConversation(post, via) {
  const root = document.createElement('div');
  root.hidden = true;
  const log = document.createElement('div');
  log.setAttribute('role', 'log');
  const buttons = document.createElement('div');
  root.append(log, buttons);
  let thread = '', epoch = 0, version = 0, last = '', busy = false, reading = false;

  function render(r) {
    thread = r.thread;
    const signature = JSON.stringify([r.thread, r.turns, r.approval, r.readback, r.room?.id, r.threads]);
    if (signature === last) return;
    last = signature;
    log.replaceChildren();
    for (const turn of r.turns || []) {
      const row = document.createElement('p');
      row.textContent = (turn.role === 'user' ? 'You' : 'Douglas') + ' · ' + turn.text;
      log.append(row);
    }
    buttons.replaceChildren();
    function control(name, operation) {
      const b = document.createElement('button');
      b.type = 'button'; b.textContent = name; b.className = 'mem-chip';
      b.onclick = async () => {
        if (busy) return;
        const res = await operation();
        if (res && !res.ok) {
          const reason = document.createElement('p'); reason.textContent = res.text; buttons.append(reason);
        }
      };
      buttons.append(b);
    }
    if (r.room) control('Answer room question here · '+r.room.text, () => call({op:'room_turn',room_id:r.room.id}));
    if (r.threads?.length) {
      const saved = document.createElement('select');
      saved.setAttribute('aria-label','Saved owner conversations');
      saved.append(new Option('Open a saved conversation',''));
      for (const item of r.threads) if (item.id !== thread) saved.append(new Option(item.title || 'Untitled conversation',item.id));
      saved.onchange = () => saved.value && call({op:'resume',thread:saved.value});
      buttons.append(saved);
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
    log.lastElementChild?.scrollIntoView({block:'nearest'});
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
  return {root, id,
    send(body) { return call({...body, op:'turn', request_id:body.id || id()}); },
    refresh() { if (!busy && !reading && !root.hidden && !document.hidden) {
      reading = true; return call({op:'history'}).finally(()=>{ reading=false; });
    } },
    clear() { epoch++; version++; thread=''; last=''; busy=false; root.hidden=true; log.replaceChildren(); buttons.replaceChildren(); }
  };
}
