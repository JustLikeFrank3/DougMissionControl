// The owner credential is supplied by the client and rechecked by both relays on every call.
export function ownerConversation(post, via) {
  const root = document.createElement('div');
  root.hidden = true;
  root.dataset.ownerConversation = '';
  const log = document.createElement('div');
  log.setAttribute('role', 'log');
  const buttons = document.createElement('div');
  buttons.className = 'conversation-actions';
  const papers = papersPanel(post, via);
  root.append(log, buttons, papers.root);
  let thread = '', epoch = 0, version = 0, last = '', busy = false, reading = false;

  let snapshot = null, source = null;
  const observed = new Map();

  // A picture Douglas drew in this conversation comes as an id on his turn. It is the owner's: it is asked
  // for through the owner's own channel, not by the address the house's screens fetch pictures from, and
  // it lives in this page until the conversation is put away. The log is drawn again on every change, so
  // the element is kept and moved into the new log, not made and fetched again. One that did not load is
  // tried again after a quarter of a minute. A tap fills the screen with it; another puts it back.
  const pictures = new Map();
  // Whether the reader is at the newest line: a picture that arrives a moment after its turn keeps that
  // line in view only then.
  let atEnd = true;
  log.addEventListener('scroll', () => { atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 40; });
  function picture(id) {
    let p = pictures.get(id);
    if (p && (!p.failed || Date.now() - p.failed < 15000)) return p.el;
    if (p?.url) URL.revokeObjectURL(p.url);
    const img = document.createElement('img'), asked = epoch;
    p = {el:img, url:'', failed:0};
    pictures.set(id, p);
    img.className = 'pic dgl-pic';               // the phone page's name for it, and the panel's
    img.alt = 'a picture Douglas drew';
    img.onload = () => { if (atEnd) log.scrollTop = log.scrollHeight; };
    img.onclick = () => img.classList.toggle('big');
    const failed = () => { p.failed = Date.now(); img.alt = 'his picture did not load'; };
    img.onerror = failed;
    post('/api/douglas/conversation', {op:'picture', id, via}, 60000).then(r => {
      if (asked !== epoch || pictures.get(id) !== p) return;
      if (!r?.ok || r.id !== id || !/^image\/(jpeg|png)$/.test(r.kind) || typeof r.picture !== 'string') return failed();
      const raw = atob(r.picture), bytes = new Uint8Array(raw.length);
      for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
      p.url = URL.createObjectURL(new Blob([bytes], {type:r.kind}));
      img.src = p.url;
    }).catch(failed);
    return img;
  }
  function forget(keep) {
    for (const [id, p] of pictures) {
      if (keep?.has(id)) continue;
      if (p.url) URL.revokeObjectURL(p.url);
      pictures.delete(id);
    }
  }

  function drawTurns(reset = false) {
    const follow = reset || log.scrollHeight - log.scrollTop - log.clientHeight < 40;
    const position = log.scrollTop;
    const turns = (snapshot?.turns || []).map(t => ({...t, speaker:t.role === 'user' ? 'You' : 'Douglas'}));
    turns.push(...observed.values());
    turns.sort((a,b) => (a.at || 0) - (b.at || 0));
    const fragment = document.createDocumentFragment(), drawn = new Set();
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
      row.append(head,bubble);
      if (t.speaker === 'Douglas' && !t.external && typeof t.image === 'string' && /^p-[0-9a-f]{12}$/.test(t.image)) {
        drawn.add(t.image);
        row.append(picture(t.image));
      }
      fragment.append(row);
    }
    log.replaceChildren(fragment);
    forget(drawn);                               // pictures no longer in the log are let go of
    log.scrollTop = follow ? log.scrollHeight : position;
    atEnd = follow;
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
    observe(false); observed.clear(); snapshot = null; forget();
    epoch++; version++; thread=''; last=''; busy=false; root.hidden=true; log.replaceChildren(); buttons.replaceChildren();
    papers.clear();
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

// The Douglas Papers: his journal about ChatGPT, read and taken back by the
// owner, and the whole record downloaded. Owner-only like the rest of this
// pane: every call goes through the owner's conversation, rechecked by both relays.
function papersPanel(post, via) {
  const root = document.createElement('details');
  root.className = 'conversation-actions papers';
  const summary = document.createElement('summary');
  summary.textContent = 'Douglas Papers';
  const bar = document.createElement('div');
  bar.className = 'papers-bar';
  const status = document.createElement('p');
  status.className = 'papers-status';
  status.setAttribute('role', 'status');
  const list = document.createElement('div');
  list.className = 'papers-list';
  const exporter = document.createElement('button');
  exporter.type = 'button'; exporter.className = 'mem-chip'; exporter.textContent = 'Export transcript';
  // The transcript into the Downloads folder of whichever system the
  // workstation is running; "Download here" keeps it in this browser.
  const saver = document.createElement('button');
  saver.type = 'button'; saver.className = 'mem-chip'; saver.textContent = 'Save to workstation';
  exporter.textContent = 'Download here';
  bar.append(saver, exporter);
  root.append(summary, bar, status, list);
  let epoch = 0;
  const ask = (body) => post('/api/douglas/conversation', {...body, via}, 60000);

  async function load() {
    const mine = ++epoch;
    status.textContent = 'Reading his journal…';
    let r;
    try { r = await ask({op:'papers_journal'}); } catch { r = null; }
    if (mine !== epoch) return;
    if (!r?.ok) { status.textContent = r?.text || 'Douglas did not answer.'; list.replaceChildren(); return; }
    status.textContent = `${r.exchanges} exchanges in ${r.conversations} conversations · ` +
      (r.entries.length ? `${r.entries.length} journal entries` : 'no journal entries yet');
    list.replaceChildren(...r.entries.map(entry));
  }
  function entry(e) {
    const row = document.createElement('article');
    row.className = 'dgl-turn turn douglas papers-entry';
    const head = document.createElement('div'), when = document.createElement('time');
    head.className = 'who';
    const date = new Date(e.at * 1000);
    when.dateTime = date.toISOString();
    when.textContent = date.toLocaleString([], {dateStyle:'medium', timeStyle:'short'});
    head.append(when);
    const text = document.createElement('div');
    text.className = 'txt'; text.textContent = e.text;
    const del = document.createElement('button');
    del.type = 'button'; del.className = 'mem-chip'; del.textContent = 'Delete entry';
    del.onclick = async () => {
      if (!confirm('Delete this journal entry? Douglas will not see it again.')) return;
      del.disabled = true;
      let r;
      try { r = await ask({op:'papers_journal_delete', id:e.id}); } catch { r = null; }
      if (r?.ok) row.remove(); else { del.disabled = false; status.textContent = r?.text || 'Not deleted.'; }
    };
    row.append(head, text, del);
    return row;
  }
  exporter.onclick = async () => {
    exporter.disabled = true;
    status.textContent = 'Preparing the transcript…';
    let r;
    try { r = await ask({op:'papers_export'}); } catch { r = null; }
    exporter.disabled = false;
    if (!r?.ok || typeof r.markdown !== 'string') { status.textContent = r?.text || 'Douglas did not answer.'; return; }
    const url = URL.createObjectURL(new Blob([r.markdown], {type:'text/markdown'}));
    const a = document.createElement('a');
    a.href = url; a.download = r.filename || 'douglas-papers.md';
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    status.textContent = 'Transcript downloaded.';
  };
  saver.onclick = async () => {
    saver.disabled = true;
    status.textContent = 'Sending the transcript to the workstation…';
    let r;
    try { r = await ask({op:'papers_save'}); } catch { r = null; }
    saver.disabled = false;
    status.textContent = r?.text || 'Douglas did not answer.';
  };
  root.addEventListener('toggle', () => { if (root.open) load(); });
  return {root, clear() { epoch++; root.open = false; list.replaceChildren(); status.textContent = ''; }};
}
