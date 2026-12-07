import { useEffect, useRef, useState } from 'react';
import { Alert, TextInput, View } from 'react-native';
import { File } from 'expo-file-system';
import { useDeck } from '../deck';
import { MEMORY_ROUTE } from '../lib/memory';
import { Btn, T, s } from '../ui';

type Draft = {session:string; title:string; total:number};
type Item = {key:string; section:string; line:number; text:string; draft_text?:string; evidence:string;
  restricted:boolean; reason?:string; suggested_entity?:string; include_narrative?:boolean};
type Match = {id:number; text:string; revision:string};
type Row = Item & {wording:string; entity:string; picked:boolean; matches?:Match[]; reviewed?:string[]};

export function ImportReview() {
  const {deck, active} = useDeck();
  const [documents,setDocuments] = useState<Draft[]>([]);
  const [session,setSession] = useState('');
  const [rows,setRows] = useState<Row[]>([]);
  const [detail,setDetail] = useState('');
  const [subject,setSubject] = useState('');
  const [busy,setBusy] = useState(false);
  const [status,setStatus] = useState('');
  const epoch = useRef(0), working = useRef(false);

  const call = async (body:object) => {
    const result = await deck.post(MEMORY_ROUTE,body,145000);
    if (!result?.ok) throw new Error(result?.text || 'Douglas could not read the review. Try again.');
    return result;
  };
  useEffect(() => {
    const version = ++epoch.current;
    setDocuments([]); setRows([]); setSession(''); setDetail(''); setStatus(''); setSubject('');
    if (active) call({op:'import_reviews'}).then(r=>{
      if (version===epoch.current) setDocuments(r.reviews);
    }).catch(e=>{ if (version===epoch.current) setStatus(e.message); });
    return () => {epoch.current++;};
  },[active,deck]);

  const run = async (fn:(version:number)=>Promise<void>) => {
    if (working.current) return;
    const version=epoch.current;
    working.current=true; setBusy(true); setStatus('');
    try { await fn(version); }
    catch(e) { if(version===epoch.current) setStatus(e instanceof Error?e.message:'Request failed.'); }
    finally { working.current=false; setBusy(false); }
  };
  const load = async (id:string, version:number) => {
    const listing = await call({op:'import_reviews'});
    const doc:Draft|undefined = listing.reviews.find((d:Draft)=>d.session===id);
    const next:Row[]=[];
    for (let offset=0; doc && offset<doc.total; offset+=8) {
      if (version!==epoch.current) return;
      const page=await call({op:'import_page',session:id,offset});
      for (const item of page.items as Item[]) next.push({...item, wording:item.draft_text || item.text,
        entity:item.suggested_entity || '', picked:false});
    }
    if(version!==epoch.current) return;
    setDocuments(listing.reviews); setSession(doc?id:''); setRows(next); setDetail(next.length<=2?next[0]?.key || '':'');
  };
  const change = (key:string,patch:Partial<Row>) => setRows(current=>current.map(r=>r.key===key?{...r,...patch}:r));
  const commit = (selected:Row[]) => {
    if (!selected.length) return;
    if (selected.some(r=>!(r.entity || subject).trim())) {
      setStatus('Choose the subject for the selected entries first.'); return;
    }
    const count=selected.filter(r=>r.restricted).length;
    const version=epoch.current;
    Alert.alert('Approve import?', selected.length+' selected, including '+count+' restricted. These memories will be available in your owner conversations.',[
      {text:'Cancel',style:'cancel'},
      {text:count?'Approve including restricted':'Approve',onPress:()=>{
        if (version!==epoch.current) return;
        void run(async current=>{
          const result=await call({op:'import_commit',session,choices:selected.map(r=>({key:r.key,
            subject_entity:(r.entity || subject).trim(),text:r.wording, on_conflict:'hold',approve_restricted:r.restricted,
            include_narrative:r.include_narrative===true,reviewed:r.reviewed || []}))});
          await load(session,current);
          if (current===epoch.current) setStatus(result.added+' approved · '+result.skipped+' already present · '+(result.held?.length || 0)+' need comparison.');
        });
      }}
    ]);
  };
  const chosen=rows.filter(r=>r.picked);
  if (!active) return null;
  return <View style={{gap:10}}>
    <T size={16}>Import review</T>
    {documents.map(d=><Btn key={d.session} disabled={busy} label={'Resume '+d.total+' · '+d.title}
      onPress={()=>void run(v=>load(d.session,v))}/>)}
    <Btn disabled={busy} label="Choose Markdown from Files" onPress={()=>void run(async v=>{
      const pick=await File.pickFileAsync({});
      if (pick.canceled) return;
      if (pick.result.size>100000) throw new Error('Choose a Markdown document under 100 KB.');
      const r=await call({op:'import_preview',document:await pick.result.text(),save_review:true});
      await load(r.session,v);
    })}/>
    {session ? <>
      <TextInput value={subject} onChangeText={setSubject} placeholder="Subject ID for unassigned entries" autoCapitalize="none" style={s.input}/>
      <Btn disabled={busy} label={'Approve selected ('+chosen.length+')'} onPress={()=>commit(chosen)}/>
      {Array.from(new Set(rows.map(r=>r.section))).map(section=>{
        const group=rows.filter(r=>r.section===section);
        return <View key={section} style={{gap:8}}>
          <T size={15}>{section}</T>
          <Btn disabled={busy} label={'Select category ('+group.length+')'} onPress={()=>
            setRows(rows.map(r=>r.section===section?{...r,picked:!group.every(x=>x.picked)}:r))}/>
          {group.map(r=><View key={r.key} style={{gap:6}}>
            <Btn label={(r.picked?'✓ ':'')+'Line '+r.line+(r.restricted?' · restricted':'')} disabled={busy}
              onPress={()=>setDetail(detail===r.key?'':r.key)}/>
            <T>{r.wording}</T>
            {detail===r.key ? <>
              <T tone="mut">{r.evidence}</T>
              {r.reason ? <T tone="warn">{r.reason}</T> : null}
              <TextInput multiline value={r.wording} style={s.input} onChangeText={wording=>change(r.key,{wording,reviewed:[],matches:undefined})}/>
              <TextInput value={r.entity} placeholder="Subject entity ID" autoCapitalize="none" style={s.input}
                onChangeText={entity=>change(r.key,{entity,reviewed:[],matches:undefined})}/>
              <Btn disabled={busy} label="Compare with saved memories" onPress={()=>void run(async v=>{
                const found=await call({op:'import_matches',session,key:r.key,text:r.wording,subject_entity:r.entity || subject});
                if (v===epoch.current) change(r.key,{matches:found.matches,reviewed:[]});
              })}/>
              {r.matches?.map(m=><T key={m.id}>#{m.id} · {m.text}</T>)}
              {r.matches?.length===0 ? <T>No close matches.</T> : null}
              {r.matches?.length ? <Btn label={r.reviewed?.length?'Compared · keep both':'Keep as a distinct memory'}
                onPress={()=>change(r.key,{reviewed:r.matches?.map(m=>m.revision)})}/> : null}
              <Btn disabled={busy} label={r.picked?'Remove from selection':'Select this entry'} onPress={()=>change(r.key,{picked:!r.picked})}/>
              <Btn disabled={busy} label="Approve this entry" onPress={()=>commit([r])}/>
              <Btn disabled={busy} label="Skip this entry" onPress={()=>Alert.alert('Remove this draft from review?',undefined,[
                {text:'Cancel',style:'cancel'},{text:'Skip',onPress:()=>void run(async v=>{
                  await call({op:'import_dismiss',session,key:r.key});await load(session,v);
                })}])}/>
            </>:null}
          </View>)}
        </View>;
      })}
    </>:null}
    {busy || status ? <T tone="mut">{busy?'Working…':status}</T>:null}
  </View>;
}
