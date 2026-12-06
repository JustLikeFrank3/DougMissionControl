// Private replies exist only in this view. The shared chat log is a different endpoint.
export function privateCareer(post) {
  const root = document.createElement('details');
  function add(tag, text) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    root.appendChild(node);
    return node;
  }
  add('summary', 'Private jobContext chat');
  const log = add('div');
  log.setAttribute('role', 'log');
  log.style.whiteSpace = 'pre-wrap';
  const input = add('textarea');
  input.placeholder = 'Ask Douglas about your records or request a change';
  input.autocomplete = 'off';
  input.setAttribute('aria-label', 'Private message');
  input.maxLength = 4000;
  const send = add('button', 'Send privately');
  const yes = add('button', 'Confirm change');
  const no = add('button', 'Discard change');
  const buttons = [send, yes, no];
  for (const b of buttons) b.type = 'button';
  let session = '', approval = '', epoch = 0;
  function controls(busy) {
    yes.hidden = no.hidden = !approval;
    for (const b of buttons) b.disabled = busy;
  }
  function line(who, text) {
    const row = document.createElement('p');
    row.textContent = who + ' · ' + text;
    log.appendChild(row);
  }
  async function call(body) {
    const current = epoch;
    controls(true);
    try {
      const r = await post('/api/douglas/jobcontext', {...body, session}, 160000);
      if (current !== epoch) return;
      approval = r?.approval || '';
      session = r?.session || session;
      line('Douglas', r?.text || 'Private request did not return. Check before retrying a change.');
    } catch {
      if (current === epoch) line('Douglas', 'Private chat is unavailable.');
    } finally {
      if (current === epoch) controls(false);
    }
  }
  function close() {
    const old = session;
    epoch++; session = ''; approval = ''; input.value = ''; log.replaceChildren();
    controls(false);
    if (old) Promise.resolve(post('/api/douglas/jobcontext', {op:'career_close',session:old})).catch(() => {});
  }
  root.ontoggle = () => { if (!root.open) close(); };
  document.addEventListener('visibilitychange', () => { if (document.hidden) { root.open = false; close(); } });
  send.onclick = () => {
    const text = input.value.trim();
    if (text) { line('You', text); input.value = ''; call({op:'career_chat', text}); }
  };
  yes.onclick = () => call({op:'career_confirm', approval, approve:true});
  no.onclick = () => call({op:'career_confirm', approval, approve:false});
  controls(false);
  return root;
}
