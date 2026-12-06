// Owner review in the current tab. The server checks the credential on each request.
export function reviewPanel(post, status) {
  const root = document.createElement('details');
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
      b.disabled = true;
      try { await fn(); } catch (err) { status(err.message, true); } finally { b.disabled = false; }
    };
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
  const review = field('div', root);
  const rollback = field('div', root);
  const batch = field('input', rollback);
  batch.placeholder = 'Import batch ID';
  action(rollback, 'Roll back batch', async () => {
    if (!batch.value || !confirm('Remove the records added by this batch?')) return;
    const r = await call({op:'import_rollback', batch:batch.value.trim()});
    status('Removed ' + r.removed + ' records.');
  });
  action(root, 'Preview selected file', async () => {
    if (!file.files[0]) throw new Error('Select a Markdown file.');
    review.replaceChildren();
    const opened = await call({op:'import_preview', document:await file.files[0].text()});
    const session = opened.session;
    const controls = [];
    const groups = new Map();
    for (let offset = 0; offset < opened.total; offset += 8) {
      const page = await call({op:'import_page',session,offset});
      for (const item of page.items) {
        if (!groups.has(item.section)) {
          const group = field('details', review);
          field('summary', group, item.section);
          const members = [];
          const subjects = [];
          action(group, 'Select category', () => members.forEach(x => {x.checked = true;}));
          action(group, 'Clear category', () => members.forEach(x => {x.checked = false;}));
          const categorySubject = field('input',group);
          categorySubject.placeholder = 'Subject for selected items';
          action(group,'Apply subject to selection', () => {
            if (!categorySubject.value.trim()) throw new Error('Enter a subject entity ID.');
            subjects.filter(x=>x.selected.checked).forEach(x=>{
              x.who.value=categorySubject.value.trim(); x.who.dispatchEvent(new Event('input'));
            });
          });
          groups.set(item.section,{group,members,subjects});
        }
        const {group,members,subjects} = groups.get(item.section);
        const row = field('fieldset', group);
        field('legend',row,'Line ' + item.line + ' · ' + item.temporal + (item.restricted ? ' · restricted' : ''));
        const selectLabel = field('label',row,'Include ');
        const selected = field('input',selectLabel); selected.type = 'checkbox'; members.push(selected);
        const text = field('textarea',row); text.value = item.text; text.setAttribute('aria-label','Reviewed wording');
        const who = field('input',row); who.placeholder = 'Subject entity ID'; who.setAttribute('aria-label','Subject entity ID');
        who.value = item.suggested_entity || '';
        subjects.push({selected,who});
        const context = field('details',row); field('summary',context,'Source and narrative'); field('p',context,item.evidence);
        const conflicts = field('div',row);
        const narrativeLabel = field('label',context,'Include the full source paragraph in this memory ');
        const narrative = field('input',narrativeLabel); narrative.type = 'checkbox';
        let sensitiveApproval;
        {
          const label = field('label',row,item.restricted ? 'Approve import of this restricted information ' : 'Classify and approve as restricted ');
          sensitiveApproval = field('input',label);
          sensitiveApproval.type = 'checkbox';
        }
        if (item.narrative !== item.text) action(context,'Use full paragraph as the memory',() => {
          text.value=item.narrative; text.dispatchEvent(new Event('input')); narrative.checked=true;
        });
        const s = {selected,item,text,who,narrative,sensitiveApproval,reviewed:[]}; controls.push(s);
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
    action(review,'Approve selected memories',async () => {
      const selected = controls.filter(x=>x.selected.checked);
      if (!selected.length) throw new Error('Select at least one memory.');
      if (selected.some(x=>!x.who.value.trim())) throw new Error('Confirm a subject entity for every selected record.');
      if (selected.some(x=>x.item.restricted && !x.sensitiveApproval.checked)) {
        throw new Error('Each selected restricted memory needs explicit approval.');
      }
      const restricted = selected.filter(x=>x.item.restricted).length;
      if (!confirm('Approve ' + selected.length + ' selected memories for private owner access, including ' + restricted + ' flagged as restricted?')) return;
      const r = await call({op:'import_commit',session,choices:selected.map(x=>({
        key:x.item.key,text:x.text.value,subject_entity:x.who.value.trim(),
        restricted:true,classify_restricted:x.sensitiveApproval.checked,approve_restricted:x.sensitiveApproval.checked,include_narrative:x.narrative.checked,reviewed:x.reviewed
      }))});
      batch.value = r.batch; review.replaceChildren(); file.value = '';
      status('Added ' + r.added + ', skipped ' + r.skipped + '. Batch ' + r.batch);
    });
  });
  return root;
}
