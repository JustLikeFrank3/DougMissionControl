const route = '/api/douglas/shopping';
const active = job => job.state === 'queued' || job.state === 'running';
const phrase = value => String(value || '').replaceAll('_', ' ');

function element(tag, text, parent) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (parent) parent.append(node);
  return node;
}

function button(text, parent, action) {
  const node = element('button', text, parent);
  node.type = 'button';
  node.className = 'mem-chip';
  node.onclick = action;
  return node;
}

function link(url, text, parent) {
  try {
    const parsed = new URL(url);
    if (!['http:', 'https:'].includes(parsed.protocol) || parsed.username || parsed.password) return;
    const a = element('a', text || parsed.hostname, parent);
    a.href = parsed.href;
    a.rel = 'noreferrer noopener';
    a.target = '_blank';
  } catch { /* invalid source URL */ }
}

function findings(data, host) {
  if (!data) { element('p', 'No findings available.', host); return; }
  element('p', 'Identification · ' + phrase(data.identity) + ' · ' + phrase(data.coverage), host);
  if (data.compare_to) element('p', data.product_query + ' / ' + data.compare_to, host);
  if (data.compatibility) {
    const assessment = data.compatibility;
    element('p', 'Compatibility · ' + phrase(assessment.verdict), host);
    for (const check of assessment.checks) element('p', check, host);
  }
  if (data.value_assessment) element('p', 'Value · ' + phrase(data.value_assessment.verdict), host);
  for (const range of [...data.market_ranges, ...data.comparison_ranges]) {
    element('p', range.currency + ' ' + range.lowest_item_price + ' – ' + range.highest_item_price +
      ' · ' + phrase(range.kind) + ' · ' + range.observations + ' observations', host);
  }
  for (const product of data.products) {
    const row = element('p', [product.name, product.manufacturer, product.model, product.part_number].filter(Boolean).join(' · '), host);
    for (const [name, val] of Object.entries(product.specifications)) element('span', ' · ' + name + ' ' + val, row);
  }
  if (data.listing) {
    const listing = data.listing;
    element('h4', listing.title || 'Listing', host);
    if (listing.price) element('p', listing.price.currency + ' ' + listing.price.price + ' · ' + phrase(listing.price.kind), host);
    for (const key of ['configuration', 'condition', 'accessories', 'location']) {
      if (listing[key]) element('p', key + ' · ' + listing[key], host);
    }
    for (const question of listing.seller_questions) element('p', question, host);
    for (const flag of listing.red_flags) element('p', flag, host);
  }
  for (const offer of [...data.offers, ...data.comparison_offers]) {
    const shipping = offer.shipping === null ? 'shipping unknown' : 'shipping ' + offer.shipping;
    const row = element('p', [offer.title, offer.currency + ' ' + offer.price, phrase(offer.kind),
      offer.availability, shipping].filter(Boolean).join(' · ') + ' · ', host);
    link(offer.url, offer.seller, row);
  }
  for (const question of data.unresolved) element('p', question, host);
  for (const source of data.sources) {
    const details = element('details', '', host);
    element('summary', (source.title || 'Source') + ' · ' + phrase(source.quality), details);
    link(source.url, source.url, details);
    element('p', source.retrieved_at, details);
    for (const excerpt of source.excerpts) element('blockquote', excerpt, details);
  }
}

export function shoppingView(root, owner, unlock) {
  const message = element('p', '', root);
  message.setAttribute('role', 'status');
  const controls = element('div', '', root);
  const signIn = button('Unlock shopping', controls, unlock);
  const jobs = element('div', '', root);
  const watches = element('div', '', root);
  let shown = false, epoch = 0, pending = false, selected = '', drawn = '';
  function allowed(mark) { return shown && owner.active() && mark === epoch; }
  const request = body => owner.request(route, body);
  async function change(op, id) {
    const mark = epoch;
    const reply = await request({op, id});
    if (!allowed(mark)) return;
    if (!reply?.ok) message.textContent = phrase(reply?.error || reply?.text || 'Shopping request failed.');
    else refresh();
  }
  async function read(id, panel) {
    const mark = epoch;
    selected = id;
    panel.replaceChildren(element('p', 'Reading findings…'));
    const reply = await request({op:'status', id});
    if (!allowed(mark) || selected !== id || !panel.isConnected) return;
    panel.replaceChildren();
    if (!reply?.ok) element('p', phrase(reply?.error || 'Findings unavailable.'), panel);
    else findings(reply.job.result, panel);
  }

  function draw(jobRows, watchRows) {
    // Replace only when a stage, attempt or watch changes to preserve open evidence.
    const signature = JSON.stringify([jobRows.map(job => ({...job, elapsed_ms: 0})), watchRows]);
    if (signature === drawn) return;
    drawn = signature;
    jobs.replaceChildren();
    watches.replaceChildren();
    element('h3', 'Research', jobs);
    if (!jobRows.length) element('p', 'No shopping research yet.', jobs);
    for (const job of jobRows) {
      const group = element('article', '', jobs);
      group.className = 'dgl-turn turn';
      const title = [job.product || 'Listing or image', job.compare_to].filter(Boolean).join(' / ');
      element('h4', title, group);
      const status = element('p', '', group);
      status.dataset.shoppingJob = job.id;
      const sources = [...new Set(job.attempts.filter(a => a.url).map(a => a.url))];
      const errors = [...new Set(job.attempts.map(a => a.status))].filter(s => !['ok','no_matches'].includes(s));
      if (sources.length) {
        const seen = element('details', '', group);
        element('summary', sources.length + ' sources investigated', seen);
        for (const source of sources) {
          const row = element('p', '', seen);
          link(source, source, row);
        }
      }
      if (errors.length || job.error) element('p', [...errors, job.error].filter(Boolean).map(phrase).join(' · '), group);
      if (active(job)) button('Cancel research', group, () => change('cancel', job.id));
      if (['completed', 'incomplete'].includes(job.state)) {
        const details = element('details', '', group);
        element('summary', 'Findings', details);
        const panel = element('div', '', details);
        details.ontoggle = () => {
          if (details.open) read(job.id, panel);
          else if (selected === job.id) selected = '';
        };
        if (selected === job.id) details.open = true;
      }
    }
    element('h3', 'Price watches', watches);
    if (!watchRows.length) element('p', 'No price watches.', watches);
    for (const watch of watchRows) {
      const row = element('article', '', watches);
      row.className = 'dgl-turn turn';
      element('h4', watch.product, row);
      element('p', watch.currency + ' ' + watch.target + ' item-price target · ' + watch.region +
        ' · ' + (watch.state === 'active' ? 'every ' + watch.interval_hours + ' hours' : phrase(watch.state)), row);
      const latest = watch.last_result;
      if (latest) {
        const offer = latest.offer;
        const info = element('p', latest.matched ? 'Target met · ' : 'Latest check · ', row);
        if (offer) link(offer.url, offer.currency + ' ' + offer.price + ' · ' + offer.seller, info);
        else info.append(phrase(latest.coverage));
      }
      if (watch.state === 'active') button('Stop watch', row, () => change('stop_watch', watch.id));
    }
  }

  async function refresh() {
    if (!shown) return;
    signIn.hidden = owner.active();
    if (!owner.active()) {
      epoch++;
      drawn = selected = '';
      jobs.replaceChildren();
      watches.replaceChildren();
      message.textContent = 'Unlock the owner console to see shopping research.';
      return;
    }
    if (pending) return;
    pending = true;
    const mark = epoch;
    try {
      const [progress, prices] = await Promise.all([request({op:'status'}), request({op:'watches'})]);
      if (!allowed(mark)) return;
      if (!progress?.ok || !prices?.ok) {
        drawn = selected = '';
        jobs.replaceChildren();
        watches.replaceChildren();
        message.textContent = phrase(progress?.error || prices?.error || 'Shopping worker unavailable.');
        return;
      }
      message.textContent = '';
      draw(progress.jobs, prices.watches);
      for (const row of jobs.querySelectorAll('[data-shopping-job]')) {
        const current = progress.jobs.find(job => job.id === row.dataset.shoppingJob);
        if (current) row.textContent = phrase(current.stage) + ' · ' + Math.floor(current.elapsed_ms / 1000) + ' s';
      }
    } finally { pending = false; }
  }

  return {refresh, show(on) {
    shown = on;
    if (on) refresh();
    else {
      epoch++;
      drawn = selected = '';
      jobs.replaceChildren();
      watches.replaceChildren();
      message.textContent = '';
    }
  }};
}
