// Owner review in the current tab. The server checks the credential on each request.
export function reviewPanel(post, status) {
  const root = document.createElement('details');
  root.className = 'import-review';
  function field(tag, parent, value) {
    const node = document.createElement(tag);
    if (value !== undefined) node.textContent = value;
    parent.append(node);
    return node;
  }
  function action(parent, text, fn) {
    const b = field('button', parent, text);
    b.type = 'button';
    b.onclick = async () => {
      if (b.disabled) return;
      b.disabled = true;
      try { await fn(); } catch (err) { message(err.message, true); } finally { b.disabled = false; }
    };
    return b;
  }
  async function call(body) {
    const r = await post('/api/douglas/memory', body);
    if (!r || !r.ok) throw new Error(r?.text || 'Owner authentication required.');
    return r;
  }
  field('summary', root, 'Review Markdown import');
  const management = field('details',root);
  field('summary',management,'Household members and corrections');
  const member = field('input',management); member.placeholder='Member entity ID';
  const credential = field('input',management); credential.type='password'; credential.readOnly=true;
  credential.setAttribute('aria-label','New member credential'); credential.autocomplete='off';
  action(management,'Issue member credential', async () => {
    if (!confirm('Issue a credential for this member and revoke any previous one?')) return;
    const r=await call({op:'enroll_member',subject_entity:member.value.trim()});
    credential.value=r.member_key;
    status('Credential issued. Copy it to the member through a private channel.');
  });
  action(management,'Revoke credential',async () => {
    if(confirm('Revoke this member credential?')) {
      await call({op:'revoke_member',subject_entity:member.value.trim()});
      credential.value=''; status('Member access revoked.');
    }
  });
  const corrections=field('div',management);
  action(management,'Review conversational corrections',async () => {
    const r=await call({op:'pending_corrections'});
    corrections.replaceChildren();
    for (const item of r.items) {
      const row=field('fieldset',corrections);
      field('legend',row,'Memory '+item.memory+' · '+item.reason+' '+item.entity);
      const text=field('textarea',row); text.value=item.text; text.setAttribute('aria-label','Corrected wording');
      action(row,'Apply correction',async () => {
        if (item.reason==='outdated' && !confirm('Retire this outdated memory?')) return;
        await call({op:'resolve_correction',id:item.id,text:text.value,approve:true}); row.remove();
      });
      action(row,'Dismiss',async () => {await call({op:'resolve_correction',id:item.id,approve:false}); row.remove();});
    }
    if (!r.items.length) field('span',corrections,'No pending corrections.');
  });
  const file = field('input', root);
  file.type = 'file'; file.accept = '.md,.markdown,text/markdown,text/plain';
  file.setAttribute('aria-label', 'Markdown file');
  const previewButton = action(root, 'Preview selected file', () => preview());
  const drafts = field('div',root);
  async function listDrafts() {
    const {reviews} = await call({op:'import_reviews'});
    drafts.replaceChildren();
    for (const entry of reviews || []) action(drafts, 'Resume '+entry.total+' · '+entry.title, () => preview(entry));
  }
  root.addEventListener('toggle', () => {
    if (root.open) listDrafts().catch(e=>message(e.message,true));
  });
  const review = field('div', root);
  const feedback = field('p', root);
  feedback.className = 'import-feedback';
  feedback.setAttribute('role','status');
  function message(text, bad = false) {
    feedback.textContent = text;
    feedback.classList.toggle('bad', bad);
    status(text, bad);
  }
  const rollback = field('details', root);
  field('summary', rollback, 'Roll back an import');
  const batch = field('input', rollback);
  batch.placeholder = 'Import batch ID';
  action(rollback, 'Roll back batch', async () => {
    if (!batch.value || !confirm('Remove the records added by this batch?')) return;
    const r = await call({op:'import_rollback', batch:batch.value.trim()});
    message('Removed ' + r.removed + ' records.');
  });

  async function preview(saved, reloading=false) {
    if (!saved && !file.files[0]) throw new Error('Select a Markdown file.');
    if (!reloading && review.childElementCount && !confirm('Replace this preview and its selections?')) return;
    const opened = saved || await call({op:'import_preview', save_review:true, document:await file.files[0].text()});
    const entities = await call({op:'entities'});
    const session = opened.session;
    const controls = [];
    const groups = new Map();
    const staged = document.createElement('div');
    const bar = field('div', staged);
    bar.className = 'import-toolbar';
    const count = field('span', bar);
    count.setAttribute('role', 'status');
    const approve = action(bar, 'Approve batch', commit);
    approve.className = 'import-primary';
    const bulk = field('div', staged);
    bulk.className = 'import-bulk';
    action(bulk, 'Select all', () => select(controls, true));
    action(bulk, 'Select unrestricted only', () => {
      for (const x of controls) x.selected.checked = !x.item.restricted && !x.sensitiveApproval.checked;
      update();
    });
    action(bulk, 'Clear selection', () => select(controls, false));
    const subjectLabel = field('label', bulk, 'Subject for unassigned memories');
    const subject = field('select', subjectLabel);
    field('option',subject,'Choose a person or entity').value = '';
    for (const entity of entities.entities) {
      field('option', subject, entity.display || entity.id).value = entity.id;
    }
    action(bulk, 'Apply to unassigned', () => {
      if (!subject.value) throw new Error('Choose a subject first.');
      const selected = controls.filter(x => x.selected.checked && !x.who.value.trim());
      if (!selected.length) throw new Error('Select memories with an unassigned subject first.');
      for (const x of selected) {
        x.who.value = subject.value;
        x.who.dispatchEvent(new Event('input'));
      }
      update();
    });
    function select(rows, enabled) {
      for (const x of rows) if (!x.row.disabled) x.selected.checked = enabled;
      update();
    }
    function update() {
      const chosen = controls.filter(x => x.selected.checked);
      const missing = chosen.filter(x => !x.who.value.trim()).length;
      const restricted = chosen.filter(x => x.item.restricted || x.sensitiveApproval.checked).length;
      count.textContent = chosen.length + ' / ' + controls.length + ' selected · ' + restricted + ' restricted' +
        (missing ? ' · ' + missing + ' need a subject' : '');
      for (const g of groups.values()) {
        const n = g.rows.filter(x => x.selected.checked).length;
        g.counter.textContent = n + ' / ' + g.rows.length;
      }
    }
    const list = field('div', staged);
    list.className = 'import-groups';
    previewButton.textContent = 'Loading preview…';
    try {
      for (let offset = 0; offset < opened.total; offset += 8) {
        previewButton.textContent = 'Loading ' + offset + ' / ' + opened.total;
        const page = await call({op:'import_page',session,offset});
        for (const item of page.items) {
          if (!groups.has(item.section)) {
            const section = field('section', list);
            const top = field('div', section);
            top.className = 'import-category';
            const heading = field('h3', top, item.section);
            const counter = field('small', heading);
            const group = field('details', section);
            field('summary', group, 'Review entries');
            const rows = [];
            action(top, 'Select category', () => select(rows, true));
            action(top, 'Clear category', () => select(rows, false));
            const subjects = [];
            const categorySubject = field('input',group);
            categorySubject.placeholder = 'Subject for selected items';
            action(group,'Apply subject to selection', () => {
              if (!categorySubject.value.trim()) throw new Error('Enter a subject entity ID.');
              subjects.filter(x=>x.selected.checked && !x.selected.closest('fieldset').disabled).forEach(x=>{
                x.who.value=categorySubject.value.trim(); x.who.dispatchEvent(new Event('input'));
              });
              update();
            });
            groups.set(item.section,{group,rows,subjects,counter});
          }
          const {group,rows,subjects} = groups.get(item.section);
          const row = field('fieldset', group);
          field('legend',row,'Line ' + item.line + ' · ' + item.temporal + (item.restricted ? ' · restricted' : ''));
          if (item.reason) field('p',row,item.reason);
          if (saved && opened.total < 9) group.open=true;
          const selectLabel = field('label',row,'Include ');
          const selected = field('input',selectLabel); selected.type = 'checkbox';
          const text = field('textarea',row); text.value = item.draft_text || item.text; text.setAttribute('aria-label','Reviewed wording');
          const who = field('input',row); who.placeholder = 'Subject entity ID'; who.setAttribute('aria-label','Subject entity ID');
          who.value = item.suggested_entity || '';
          subjects.push({selected,who});
          const context = field('details',row); field('summary',context,'Source and narrative'); field('p',context,item.evidence);
          const conflicts = field('div',row);
          const narrativeLabel = field('label',context,'Include the full source paragraph in this memory ');
          const narrative = field('input',narrativeLabel); narrative.type = 'checkbox';
          narrative.checked = item.include_narrative === true;
          let sensitiveApproval;
          {
            const label = field('label',row,item.restricted ? 'Approve import of this restricted information ' : 'Classify and approve as restricted ');
            sensitiveApproval = field('input',label);
            sensitiveApproval.type = 'checkbox';
          }
          if (item.narrative !== item.text) action(context,'Use full paragraph as the memory',() => {
            text.value=item.narrative; text.dispatchEvent(new Event('input')); narrative.checked=true;
          });
          const s = {selected,item,text,who,narrative,sensitiveApproval,row,reviewed:[]};
          controls.push(s); rows.push(s);
          if (session.startsWith('saved/')) action(row,'Skip this entry',async () => {
            if (!confirm('Remove this entry from review?')) return;
            await call({op:'import_dismiss',session,key:item.key});
            await listDrafts();
            const remaining=await call({op:'import_page',session,offset:0});
            if (remaining.total) await preview({session,total:remaining.total}, true);
            else { review.replaceChildren(); message('Review complete.'); }
          });
          action(row,'Compare with memory',async () => {
            const r = await call({op:'import_matches',session,key:item.key,text:text.value,subject_entity:who.value});
            conflicts.replaceChildren();
            if (!r.matches.length) field('span',conflicts,'No close matches.');
            r.matches.forEach(m => field('p',conflicts,'#' + m.id + ' ' + m.text));
            s.reviewed = [];
            if (r.matches.length) action(conflicts,'Keep as a distinct account',() => {
              s.reviewed = r.matches.map(m => m.revision);
              field('span',conflicts,'Reviewed.');
            });
          });
          text.oninput = who.oninput = () => { s.reviewed = []; conflicts.replaceChildren(); };
        }
      }
    } finally {
      previewButton.textContent = 'Preview selected file';
    }
    staged.addEventListener('change', update);
    review.replaceChildren(staged);
    message('');
    bar.append(feedback);
    update();
    bar.scrollIntoView({block:'nearest'});
    function confirmBatch(total, restricted, needConsent) {
      const dialog = field('dialog', root);
      dialog.className = 'import-confirm';
      dialog.setAttribute('aria-label', 'Confirm private import');
      field('h3', dialog, 'Confirm private import');
      field('p', dialog, total + ' selected · ' + restricted + ' restricted');
      field('p', dialog, 'Ready memories will be saved for the owner. Conflicting entries will stay in review.');
      let consent;
      if (needConsent) {
        const label = field('label', dialog);
        consent = field('input', label);
        consent.type = 'checkbox';
        field('span', label, 'I approve the ' + needConsent + ' flagged restricted ' +
          (needConsent === 1 ? 'memory' : 'memories') + ' in this selection.');
      }
      const actions = field('div', dialog);
      actions.className = 'import-dialog-actions';
      const cancel = field('button', actions, 'Cancel');
      const accept = field('button', actions, 'Confirm batch');
      cancel.type = accept.type = 'button';
      accept.className = 'import-primary';
      if (consent) {
        accept.disabled = true;
        consent.onchange = () => { accept.disabled = !consent.checked; };
      }
      cancel.onclick = () => dialog.close('cancel');
      accept.onclick = () => dialog.close('approved');
      return new Promise(resolve => {
        dialog.onclose = () => {
          const approved = dialog.returnValue === 'approved' && (!consent || consent.checked);
          dialog.remove();
          resolve(approved);
        };
        dialog.showModal();
        cancel.focus();
      });
    }
    async function commit() {
      const selected = controls.filter(x => x.selected.checked);
      if (!selected.length) throw new Error('Select a category or tap Select all first.');
      if (selected.some(x => !x.who.value.trim())) {
        throw new Error('Choose a subject and tap Apply to unassigned, or clear those selections.');
      }
      const flagged = selected.filter(x => x.item.restricted || x.sensitiveApproval.checked);
      const unapproved = flagged.filter(x => !x.sensitiveApproval.checked);
      if (!await confirmBatch(selected.length, flagged.length, unapproved.length)) return;
      const choices = selected.map(x => ({
        key:x.item.key, subject_entity:x.who.value.trim(), on_conflict:'hold',
        ...(x.text.value !== x.item.text && {text:x.text.value}),
        ...(x.sensitiveApproval.checked && {classify_restricted:true}),
        ...((x.item.restricted || x.sensitiveApproval.checked) && {approve_restricted:true}),
        ...(x.narrative.checked && {include_narrative:true}),
        ...(x.reviewed.length && {reviewed:x.reviewed})
      }));
      let r;
      staged.inert = true;
      previewButton.disabled = true;
      approve.textContent = 'Importing…';
      try {
        r = await call({op:'import_commit',session,choices});
      } finally {
        staged.inert = false;
        previewButton.disabled = false;
        approve.textContent = 'Approve batch';
      }
      const held = new Map((r.held || []).map(h => [h.key, h.reason]));
      const sent = new Set(selected);
      for (const x of controls) {
        if (!sent.has(x)) continue;
        if (held.has(x.item.key)) {
          x.row.querySelector('.import-held')?.remove();
          field('p',x.row,held.get(x.item.key)).className = 'import-held';
          continue;
        }
        x.selected.checked = false;
        x.row.disabled = true;
        x.row.hidden = true;
      }
      for (const g of groups.values()) {
        g.rows = g.rows.filter(x => !x.row.disabled);
        if (!g.rows.length) g.group.parentElement.hidden = true;
      }
      for (let i=controls.length-1; i>=0; i--) if (controls[i].row.disabled) controls.splice(i,1);
      if (r.added) batch.value = r.batch;
      await listDrafts();
      update();
      if (!controls.length) {
        root.insertBefore(feedback, rollback);
        review.replaceChildren();
        file.value = '';
      }
      message('Added ' + r.added + ', skipped ' + r.skipped + ', held for review ' + held.size +
        (r.added ? '. Batch ' + r.batch : '') + '.');
    }
  }
  return root;
}
