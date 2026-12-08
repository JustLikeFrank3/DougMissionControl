"""Typed knowledge operations shared by the MCP and local conversation adapters."""
import datetime as dt
import json
import math
import re
import hashlib
import time

# New tables can be parked while a v5 client is in service. Keeping the tables in
# the same database preserves their foreign keys and all post-cutover records.
EXTENSIONS=("import_drafts","memory_links","entity_redirects","knowledge_receipts")
def switch_extensions(db,*,restore):
    old,new=("v7_parked_","") if restore else ("","v7_parked_")
    expected,version=(5,7) if restore else (7,5)
    db.execute("BEGIN IMMEDIATE")
    try:
        if db.execute("PRAGMA user_version").fetchone()[0]!=expected:
            raise ValueError("Unexpected database version.")
        for table in EXTENSIONS:
            db.execute("ALTER TABLE "+old+table+" RENAME TO "+new+table)
        if db.execute("PRAGMA foreign_key_check").fetchone():raise ValueError("Foreign key check failed.")
        db.execute("PRAGMA user_version="+str(version))
        db.commit()
    except BaseException:
        db.rollback()
        raise

READS = {
    "memory_inspect": ("Inspect accessible memory counts, dates, indexing health, schema or capabilities.",
                       ("inventory","health","schema","capabilities")),
    "memory_search": ("Investigate saved knowledge. Search names or wording, filter records, inspect evidence and follow links.",
                      ("search","list","get","provenance","related","conflicts","timeline")),
    "memory_entities": ("Investigate people and identities by name, alias or entity ID. Inspect relationships and supporting records.",
                        ("resolve","search","profile","relationships")),
    "conversation_history": ("Find prior conversations and read surrounding messages. Dates apply to conversations.",
                             ("search","get")),
}
CHANGES = ("create","update","supersede","link","forget","entity_create","entity_update","entity_merge","entity_unmerge")
FIELDS = {"entity":"subject_entity","speaker":"source_entity","object":"object_entity","predicate":"predicate",
          "kind":"kind","source":"source","verified":"verified","temporal":"temporal","status":"status"}
TEXT = {"type":"string","maxLength":240}
ID = {"type":"integer","minimum":1}
PAGE = {"limit":{"type":"integer","minimum":1,"maximum":12},"offset":{"type":"integer","minimum":0,"maximum":100000}}
def enum(values):
    return {"type":"string","enum":list(values)}

def schema(name):
    if name=="memory_change":
        props={"action":enum(CHANGES),"id":ID,"target_id":ID,"entity":TEXT,"target_entity":TEXT,
               "text":{"type":"string","maxLength":1200},"predicate":TEXT,"alias":TEXT}
    else:
        props={"action":enum(READS[name][1])}
        if name!="memory_inspect":
            props.update(query=TEXT,**PAGE)
        if name=="memory_search":
            filters={key:TEXT for key in FIELDS}
            filters.update(after=TEXT,before=TEXT,min_confidence={"type":"number","minimum":0,"maximum":1},
                           max_confidence={"type":"number","minimum":0,"maximum":1})
            props.update(id=ID,strategy=enum(("exact","lexical","semantic","hybrid")),
                         filters={"type":"object","properties":filters,"additionalProperties":False},
                         sort=enum(("newest","oldest","confidence","id")))
        elif name=="memory_entities":
            props.update(entity=TEXT,predicate=TEXT,direction=enum(("incoming","outgoing","either")))
        elif name=="conversation_history":
            props.update(archive=enum(("owner","household","all")),thread=TEXT,position={"type":"integer","minimum":0},after=TEXT,before=TEXT)
    return {"type":"object","properties":props,"required":["action"],"additionalProperties":False}

def validate(obj,spec):
    typ=spec["type"]
    if typ=="object":
        if not isinstance(obj,dict) or set(obj)-spec["properties"].keys() or any(k not in obj for k in spec.get("required",())):
            raise ValueError("Use the documented arguments for this operation.")
        for key,value in obj.items():validate(value,spec["properties"][key])
    elif typ=="string":
        if not isinstance(obj,str) or len(obj)>spec.get("maxLength",240) or ("enum" in spec and obj not in spec["enum"]):
            raise ValueError("Invalid text or operation name.")
    elif typ in ("integer","number"):
        if type(obj) not in ((int,) if typ=="integer" else (int,float)) or not spec.get("minimum",0)<=obj<=spec.get("maximum",2**53):
            raise ValueError("Numeric argument outside the supported range.")

def instant(text, now=None):
    if not text:return None
    # A naive local midnight uses the timezone rules for that date, including DST transitions.
    now=now or dt.datetime.now()
    low=text.strip().lower()
    if low in ("today","yesterday","tomorrow"):
        shift={"today":0,"yesterday":-1,"tomorrow":1}[low]
        return (now.replace(hour=0,minute=0,second=0,microsecond=0)+dt.timedelta(days=shift)).timestamp()
    if re.fullmatch(r"\d{4}",low):low+="-01-01"
    elif re.fullmatch(r"\d{4}-\d{2}",low):low+="-01"
    try:
        return dt.datetime.fromisoformat(low).timestamp()
    except (ValueError,OverflowError,OSError):
        raise ValueError("Use an ISO date or a supported relative day.") from None

def page(rows,limit,offset):
    return {"items":rows[:limit],"next_offset":offset+limit if len(rows)>limit else None}

def bounded(result,budget,offset=0):
    """Keep tool output parseable and allow the caller to request the remaining rows."""
    dump=lambda value:json.dumps(value,ensure_ascii=False,separators=(",",":"))
    data=dict(result)
    for key in ("items","history","replaced","links"):
        if isinstance(data.get(key),list):
            data[key]=list(data[key])
            while len(dump(data))>budget and len(data[key])>1:
                data[key].pop()
                data["truncated"]=True
                if key=="items":data["next_offset"]=offset+len(data[key])
    if len(dump(data))<=budget:return dump(data)
    def shorten(value,n):
        if isinstance(value,str):return value[:n]
        if isinstance(value,dict):return {k:shorten(v,n) for k,v in value.items()}
        if isinstance(value,list):return [shorten(v,n) for v in value]
        return value
    for size in (500,200,80):
        compact=shorten(data,size)
        compact["truncated"]=True
        if len(dump(compact))<=budget:return dump(compact)
    return dump({"ok":False,"error":"Result exceeds this turn's budget. Narrow the query."})

def query(store,name,args,audience):
    if not isinstance(name,str) or name not in READS or name=="conversation_history":raise ValueError("Operation unavailable in this scope.")
    validate(args,schema(name))
    action=args["action"]; limit=args.get("limit",6);offset=args.get("offset",0)
    data=store.rd
    # Only the audience-filtered TEMP view may supply memory IDs to these queries.
    visible="status='active' AND (expires IS NULL OR expires>unixepoch())"
    if name=="memory_inspect":
        if action=="capabilities":
            return {"reads":{n:v[1] for n,v in READS.items() if n!="conversation_history"},"audience":audience}
        if action=="schema":return {"filters":list(FIELDS)+["after","before","min_confidence","max_confidence"],
                                    "strategies":["exact","lexical","semantic","hybrid"],"limit":12,
                                    "dates":"ISO dates or yesterday/today/tomorrow; after inclusive, before exclusive"}
        with store.rlock:
            stats=dict(data.execute("SELECT kind,count(*) FROM memories WHERE "+visible+" GROUP BY kind"))
            total=sum(stats.values())
            if action=="health":
                indexed=data.execute("SELECT count(*) FROM memories m WHERE "+visible+
                    " AND EXISTS(SELECT 1 FROM embeddings e WHERE e.memory=m.id)").fetchone()[0]
                return {"available":True,"visible":total,"embedded":indexed,"embedding_configured":bool(store.embedder),
                        "fts5":bool(data.execute("SELECT 1 FROM sqlite_master WHERE name='memories_fts'").fetchone())}
            dates=data.execute("SELECT min(created),max(updated) FROM memories WHERE "+visible).fetchone()
            subject_count=data.execute("SELECT count(distinct subject_entity) FROM memories WHERE "+visible).fetchone()[0]
            subjects=[{"entity":r[0],"count":r[1]} for r in data.execute(
                "SELECT subject_entity,count(*) FROM memories WHERE "+visible+
                " AND subject_entity IS NOT NULL GROUP BY subject_entity ORDER BY count(*) DESC,subject_entity LIMIT 12")]
            return {"scope":audience,"persistent_memory":True,"inventory":"populated" if total else "empty",
                    "count":total,"by_kind":stats,"subject_count":subject_count,"top_subjects":subjects,"earliest_created":dates[0],"latest_updated":dates[1]}
    q=args.get("query","").strip()
    if name=="memory_entities":
        return entities(store,args,audience)
    mid=args.get("id")
    if action in ("get","provenance","related") and not mid:raise ValueError("Supply the record ID.")
    if action in ("get","provenance"):
        result=store.record(mid)
        if audience=="owner":
            with store.rlock:
                row=data.execute("SELECT evidence,narrative,provenance,source_entity,subject_entity,object_entity,predicate,verified,confidence,updated FROM memories WHERE id=? AND status!='deleted'",(mid,)).fetchone()
                if row:
                    result["evidence"]={k:row[k][:1500] if isinstance(row[k],str) else row[k] for k in row.keys()}
                    if row["verified"]=="owner-corrected":
                        result["correction"]={"approved_by":"authenticated owner","subject_entity":row["subject_entity"],
                                              "asserted_by":row["source_entity"]}
        elif action=="provenance" and result.get("memory",{}).get("verified") == "release-reviewed":
            # Only the release-published source title is part of the approved biography.
            with store.rlock:
                row = data.execute(
                    "SELECT json_extract(origin.provenance,'$.source_title') FROM memories visible "
                    "JOIN main.memories origin ON origin.id=visible.id WHERE visible.id=? "
                    "AND visible.via='release' AND visible.verified='release-reviewed'", (mid,)).fetchone()
                if row:
                    result["evidence"] = {"source_title":row[0],"confidence":1.0}
        return result
    if action=="related":
        rows=store.related(mid,limit)
        if audience != "owner":return {"items":rows,"links":[]}
        with store.rlock:
            links=data.execute("SELECT l.predicate,m.id FROM memory_links l JOIN memories m ON "
                "m.id=CASE WHEN l.source=? THEN l.target ELSE l.source END JOIN memories src ON src.id=? "
                "WHERE (l.source=? OR l.target=?) AND src.status='active' AND m.status='active' LIMIT ?",
                (mid,mid,mid,mid,limit)).fetchall()
        return {"items":rows,"links":[dict(x) for x in links]}
    if action=="conflicts":return store.conflicts(q,mid,limit)
    filters=args.get("filters",{})
    if action=="search" and not q:raise ValueError("Supply search terms or use list.")
    cond=["status!='deleted'", "(expires IS NULL OR expires>unixepoch())"];values=[]
    for key,col in FIELDS.items():
        if key in filters:cond.append(col+"=?");values.append(filters[key])
    if "status" not in filters:cond.append("status='active'")
    for key,expr in (("after","created>=?"),("before","created<?"),("min_confidence","confidence>=?"),("max_confidence","confidence<=?")):
        if key in filters:
            cond.append(expr);values.append(instant(filters[key]) if key in ("after","before") else filters[key])
    order={"oldest":"created,id","newest":"updated DESC,id","confidence":"confidence DESC,id","id":"id"}[args.get("sort","oldest" if action=="timeline" else "newest")]
    strategy=args.get("strategy","hybrid") if action=="search" else "exact"
    if q and strategy!="exact":
        return ranked_search(store, q, strategy, cond, values, order if "sort" in args else None, limit, offset)
    if q:
        cond.append("(instr(lower(text),lower(?))>0 OR instr(lower(subject),lower(?))>0)")
        values.extend([q,q])
    fields="id,kind,subject,subject_entity,source_entity,predicate,object_entity,text,confidence,source,verified,created,updated,status"
    with store.rlock:
        rows=[dict(r) for r in data.execute("SELECT "+fields+" FROM memories WHERE "+" AND ".join(cond)+" ORDER BY "+order+" LIMIT ? OFFSET ?",(*values,limit+1,offset))]
        previous_ids(data,rows)
    return page(rows,limit,offset)

def previous_ids(db,rows):
    for row in rows:
        previous=[r[0] for r in db.execute("SELECT id FROM memories WHERE superseded_by=? AND status='superseded' "
                                            "AND (expires IS NULL OR expires>unixepoch()) ORDER BY updated DESC LIMIT 6",(row["id"],))]
        if previous:row["previous_record_ids"]=previous

def ranked_search(store, question, strategy, conditions, parameters, sort, limit, offset):
    """Restrict both rank lists to the eligible audience and filters before pagination."""
    condition=" AND ".join(conditions)
    terms=store.query(question)
    vector=None
    if strategy!="lexical" and store.embedder:
        vector=store.embedder.question(question)
    if strategy=="semantic" and vector is None:
        raise ValueError("Semantic lookup is unavailable. Try lexical or exact search.")
    with store.rlock:
        db=store.rd
        lexical=[]
        if terms and strategy!="semantic":
            lexical=[r[0] for r in db.execute(
                "SELECT m.id FROM memories_fts JOIN (SELECT id FROM memories WHERE "+condition+
                ") AS m ON m.id=memories_fts.rowid WHERE memories_fts MATCH ? ORDER BY bm25(memories_fts,3.0,1.0),m.id",
                (*parameters,terms))]
        semantic=[]
        if vector is not None:
            eligible={r[0] for r in db.execute("SELECT id FROM memories WHERE "+condition,parameters)}
            scores=((math.sumprod(vector,v),i) for i,v in store.vectors(store.embedder.known) if i in eligible)
            semantic=[i for score,i in sorted(scores,reverse=True) if score>=store.semantic_min]
        scores={}
        for matches in (lexical,semantic):
            for rank,mid in enumerate(matches,1):
                scores[mid]=scores.get(mid,0)+1/(60+rank)
        if sort and scores:
            ids=[r[0] for r in db.execute("SELECT id FROM memories WHERE "+condition+" ORDER BY "+sort,parameters)
                 if r[0] in scores]
        else:
            ids=sorted(scores,key=lambda mid:(-scores[mid],mid))
        selected=ids[offset:offset+limit+1]
        items=[]
        for mid in selected:
            row=db.execute("SELECT id,kind,subject,subject_entity,source_entity,predicate,object_entity,text,confidence,"
                           "source,verified,created,updated,status FROM memories WHERE id=?",(mid,)).fetchone()
            if row:items.append(dict(row))
        previous_ids(db,items)
        return {"strategy":strategy,**page(items,limit,offset)}

def entities(store,args,audience):
    value=(args.get("entity") or args.get("query") or "").strip()
    lim,off=args.get("limit",6),args.get("offset",0)
    action=args["action"]
    lookup_offset=off if action in ("search","resolve") else 0
    if action!="search" and not value:raise ValueError("Supply an entity name, alias or identifier.")
    with store.rlock:
        db=store.rd
        # Aliases and full directory names can themselves be sensitive. Scoped callers only
        # receive identifiers occurring in records already published for their audience.
        if audience=="owner":
            sql="SELECT DISTINCT e.id,e.display FROM entities e LEFT JOIN aliases a ON a.entity=e.id WHERE "
            exact="(lower(e.id)=lower(?) OR lower(e.display)=lower(?) OR lower(a.name)=lower(?))"
            near="(instr(lower(e.id),lower(?)) OR instr(lower(e.display),lower(?)) OR instr(lower(a.name),lower(?)))"
            found=[dict(x) for x in db.execute(sql+(near if action=="search" else exact)+" ORDER BY e.id LIMIT ? OFFSET ?",(value,value,value,lim+1,lookup_offset))]
        else:
            op="instr(lower(id),lower(?))" if action=="search" else "lower(id)=lower(?)"
            found=[{"id":x[0]} for x in db.execute("SELECT id FROM (SELECT subject_entity AS id FROM memories WHERE status='active' AND (expires IS NULL OR expires>unixepoch()) UNION "
                "SELECT object_entity FROM memories WHERE status='active' AND (expires IS NULL OR expires>unixepoch())) WHERE id IS NOT NULL AND "+op+" ORDER BY id LIMIT ? OFFSET ?",(value,lim+1,lookup_offset))]
        if not found and value and not off:
            # A person can appear in a story without having a directory entry. Keep
            # those references distinct from resolved identities and verified edges.
            words = re.findall(r"[^\W_]+", value, re.UNICODE)
            mentions = []
            if words:
                # Titles and names can occur on opposite sides of a relationship:
                # e.g. "Aunt Lark" and "Lark is Alex's aunt" support the same lookup.
                terms = " AND ".join('"' + word + '"' for word in words)
                mentions = [dict(row) for row in db.execute(
                    "SELECT m.id, substr(m.text,1,600) AS text, m.source, m.verified "
                    "FROM memories_fts JOIN memories m ON m.id=memories_fts.rowid "
                    "WHERE memories_fts MATCH ? AND m.status='active' "
                    "AND (m.expires IS NULL OR m.expires>unixepoch()) "
                    "ORDER BY (instr(lower(m.text),lower(?))>0) DESC, bm25(memories_fts,3.0,1.0),m.id LIMIT ?",
                    (terms," ".join(words),min(lim,3)))]
            return {**page([],lim,off), "directory_match":False, "record_mentions":mentions,
                    "note":"These are references in accessible records. Use their text as evidence. "
                           "An empty directory result alone cannot establish that the person is unknown."}
        if action in ("search","resolve") or len(found)!=1:return page(found,lim,off)
        entity=found[0]["id"]
        if audience=="owner":
            redirect=db.execute("SELECT target FROM entity_redirects WHERE source=?",(entity,)).fetchone()
            if redirect:entity=redirect[0]
            members=[entity]+[x[0] for x in db.execute("SELECT source FROM entity_redirects WHERE target=?",(entity,))]
        else:members=[entity]
        marks="("+",".join("?" for _ in members)+")"
        direction=args.get("direction","either")
        where=[];vals=[]
        for col,rule in (("subject_entity","outgoing"),("object_entity","incoming")):
            if direction in ("either",rule):where.append(col+" IN "+marks);vals.extend(members)
        sql="SELECT id,subject_entity,predicate,object_entity,text,confidence,source FROM memories WHERE status='active' AND (expires IS NULL OR expires>unixepoch()) AND ("+" OR ".join(where)+")"
        if action=="relationships":sql+=" AND object_entity IS NOT NULL"
        if args.get("predicate"):sql+=" AND predicate=?";vals.append(args["predicate"])
        result=[dict(r) for r in db.execute(sql+" ORDER BY confidence DESC,id LIMIT ? OFFSET ?",(*vals,lim+1,off))]
        total=db.execute("SELECT count(*) FROM ("+sql+")",vals).fetchone()[0]
        out={"entity":entity,"matching_record_count":total,**page(result,lim,off)}
        if action=="profile" and not off:
            # Most of what is known of a person is often filed under somebody
            # else ("a close household relationship" is a note about the owner)
            # or under no person at all. Those records name them: offered too,
            # as mentions, beside the records that are about them.
            names={found[0].get("display") or entity, entity}
            words=sorted({w for n in names for w in re.findall(r"[^\W_]+", n or "", re.UNICODE)})
            if words:
                have={r["id"] for r in result}
                rows=[dict(row) for row in db.execute(
                    "SELECT m.id, substr(m.text,1,600) AS text, m.source, m.verified "
                    "FROM memories_fts JOIN memories m ON m.id=memories_fts.rowid "
                    "WHERE memories_fts MATCH ? AND m.status='active' "
                    "AND (m.expires IS NULL OR m.expires>unixepoch()) "
                    "ORDER BY bm25(memories_fts,3.0,1.0),m.id LIMIT ?",
                    (" OR ".join('"'+w+'"' for w in words),8))]
                mentions=[r for r in rows if r["id"] not in have][:4]
                if mentions:
                    out["record_mentions"]=mentions
                    out["note"]=("record_mentions name this person without being filed under them. "
                                 "Use their text as evidence of who they are, with its source.")
        return out

def maintenance(store, args, *, ticket=None, revision=None):
    """Prepare an exact read-back, or apply the same change after owner confirmation."""
    validate(args,schema("memory_change"))
    op=args["action"]
    mid=args.get("id"); target=args.get("target_id")
    entities_op=op.startswith("entity_")
    needed={"create":("entity","text"),"entity_create":("entity","text"),"entity_update":("entity",),"entity_merge":("entity","target_entity"),"entity_unmerge":("entity","target_entity"),
            "link":("id","target_id","predicate"),"update":("id","text"),"supersede":("id","target_id"),"forget":("id",)}
    if any(not args.get(k) for k in needed[op]):raise ValueError("Missing a required identifier or change value.")
    allowed_fields=set(needed[op]) | {"action"}
    if op in ("entity_create","entity_update"):allowed_fields.update(("text","alias"))
    if set(args)-allowed_fields:raise ValueError("Use only fields relevant to this change.")
    if op=="entity_update" and not (args.get("text") or args.get("alias")):raise ValueError("Supply a display name or alias.")
    for k in ("entity","target_entity","predicate"):
        if k in args and not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}",args[k]):raise ValueError("Use a stable lowercase identifier.")
    if entities_op and any(len(args.get(k,""))>100 for k in ("text","alias")):raise ValueError("Entity name too long.")
    if ticket is not None and not re.fullmatch(r"[a-zA-Z0-9_-]{8,80}",ticket):raise ValueError("Invalid confirmation.")
    with store.tx():
        db=store.db
        if ticket:
            receipt=db.execute("SELECT action,revision FROM knowledge_receipts WHERE ticket=?",(ticket,)).fetchone()
            if receipt:
                if receipt["revision"]!=revision or receipt["action"]!=op:raise ValueError("Confirmation already used.")
                return {"applied":True,"already_applied":True,"action":op}
        refs=[];lines=[]
        for i in (mid,target):
            if i is None:continue
            r=db.execute("SELECT * FROM memories WHERE id=?",(i,)).fetchone()
            if r is None:raise ValueError("No such record.")
            if r["status"]!="active":raise ValueError("The selected record is no longer active.")
            refs.append([i,r["updated"]]);lines.append("#"+str(i)+" "+r["text"])
        if target and mid==target:raise ValueError("Choose two distinct records.")
        for k in ("entity","target_entity"):
            eid=args.get(k)
            if not eid:continue
            row=db.execute("SELECT display FROM entities WHERE id=?",(eid,)).fetchone()
            if (not row) != (op=="entity_create"):raise ValueError("Review the current entity directory.")
            aliases=list(map(tuple,db.execute("SELECT name FROM aliases WHERE entity=? ORDER BY name",(eid,))))
            redirects=list(map(tuple,db.execute("SELECT source,target FROM entity_redirects WHERE source=? OR target=?",(eid,eid))))
            refs.append([eid,row[0] if row else None,aliases,redirects])
            if op=="entity_merge" and (redirects or (not store.owner_entity or eid in {"douglas",store.owner_entity}) or db.execute("SELECT 1 FROM member_credentials WHERE entity=?",(eid,)).fetchone()):
                raise ValueError("Protected or previously merged identities must be reviewed separately.")
            lines.append(eid+" · "+(row[0] if row else "new entity"))
        alias=args.get("alias")
        if alias and db.execute("SELECT 1 FROM aliases WHERE lower(name)=lower(?) AND entity!=? UNION ALL "
                                "SELECT 1 FROM entities WHERE (lower(id)=lower(?) OR lower(display)=lower(?)) AND id!=?",
                                (alias,args.get("entity"),alias,alias,args.get("entity"))).fetchone():
            raise ValueError("That alias already belongs to another entity.")
        if op=="entity_unmerge" and not db.execute("SELECT 1 FROM entity_redirects WHERE source=? AND target=?",
                                                    (args["entity"],args["target_entity"])).fetchone():
            raise ValueError("No matching merge to reverse.")
        if op=="entity_merge" and args["entity"]==args["target_entity"]:raise ValueError("Choose two different entities.")
        if op=="supersede":
            old,new=(store.get(i) for i in (mid,target))
            if any(old[k]!=new[k] for k in ("subject_entity","audience","sensitivity")):
                raise ValueError("Supersession requires the same subject, audience and sensitivity.")
        label=op.replace("_"," ")+"\n"+"\n".join(lines)
        for k in ("text","alias","predicate"):
            if k in args:label+="\n"+k+": "+args[k]
        token=hashlib.sha256(json.dumps([args,refs],sort_keys=True).encode()).hexdigest()
        if not ticket:return {"revision":token,"readback":label}
        if token!=revision:raise ValueError("The evidence changed. Review the proposed change again.")
        if op=="create":
            subject=args["entity"]+" "+hashlib.sha256(args["text"].strip().casefold().encode()).hexdigest()[:16]
            mid,outcome=store.add("fact",subject,args["text"],"said","owner",confidence=.65,
                            via="owner-mcp",subject_entity=args["entity"],source_entity=store.owner_entity,evidence=args["text"],durable=True)
            if outcome=="refused":raise ValueError("A stronger existing assertion needs review.")
        elif op=="forget":store.set_status(mid,"owner","deleted")
        elif op=="update":
            row=store.get(mid)
            if row["audience"]!="owner":raise ValueError("Review published wording and audience in Flight Deck.")
            store.correct(mid,"owner",text=args["text"])
            # A correction of an identified record keeps its subject. The approving
            # owner supplies the new assertion; old evidence survives in the audit.
            db.execute("UPDATE memories SET subject_entity=?,source_entity=?,predicate=?,evidence=?,object_entity=NULL WHERE id=?",
                       (row["subject_entity"],store.owner_entity,row["predicate"],args["text"],mid))
        elif op=="supersede":
            db.execute("UPDATE memories SET status='superseded',superseded_by=?,updated=? WHERE id=?",(target,time.time(),mid))
            store.index(mid,None,None);store.note(mid,"owner","superseded",after="by "+str(target))
        elif op=="link":
            db.execute("INSERT OR IGNORE INTO memory_links VALUES(?,?,?)",(mid,target,args["predicate"]))
            store.note(mid,"owner","linked "+args["predicate"],after=str(target))
        elif op=="entity_unmerge":
            db.execute("DELETE FROM entity_redirects WHERE source=? AND target=?",(args["entity"],args["target_entity"]))
        elif op=="entity_merge":
            db.execute("INSERT INTO entity_redirects VALUES(?,?)",(args["entity"],args["target_entity"]))
        else:
            eid=args["entity"]
            if op=="entity_create":db.execute("INSERT INTO entities VALUES(?,?)",(eid,args["text"]))
            elif args.get("text"):db.execute("UPDATE entities SET display=? WHERE id=?",(args["text"],eid))
            if alias:db.execute("INSERT OR IGNORE INTO aliases VALUES(?,?)",(alias,eid))
        audit={"before":refs,"requested":args} if entities_op else {"records":[i for i in (mid,target) if i is not None]}
        db.execute("INSERT INTO knowledge_receipts VALUES(?,?,?,?,?)",(ticket,op,token,time.time(),json.dumps(audit)))
    return {"applied":True,"action":op,"id":mid,"entity":args.get("entity")}

def descriptors(owner=False):
    names=list(READS) if owner else [n for n in READS if n!="conversation_history"]
    if owner:names.append("memory_change")
    return [{"name":n,"description":READS[n][0] if n in READS else "Propose one knowledge change for confirmation on the owner's screen.",
             "inputSchema":schema(n),"annotations":{"readOnlyHint":n!="memory_change","destructiveHint":False,"openWorldHint":False}} for n in names]

def rpc(body, invoke, *, owner=False):
    if not isinstance(body,dict):return {"jsonrpc":"2.0","id":None,"error":{"code":-32600,"message":"Expected a request object."}}
    mid=body.get("id")
    def err(code,msg):return {"jsonrpc":"2.0","id":mid,"error":{"code":code,"message":msg}}
    if body.get("jsonrpc")!="2.0":return err(-32600,"Invalid request")
    method=body.get("method")
    if method=="initialize":
        params=body.get("params",{})
        version=params.get("protocolVersion") if isinstance(params,dict) else None
        out={"protocolVersion":version if version in ("2024-11-05","2025-03-26","2025-06-18") else "2025-06-18","capabilities":{"tools":{}},
             "serverInfo":{"name":"douglas-knowledge","version":"1"}}
    elif method=="tools/list":out={"tools":descriptors(owner)}
    elif method=="ping":out={}
    elif method=="tools/call":
        params=body.get("params") or {}
        if not isinstance(params,dict):return err(-32602,"Expected tool parameters.")
        name=params.get("name");args=params.get("arguments",{})
        if not isinstance(name,str) or name not in {t["name"] for t in descriptors(owner)}:return err(-32602,"Unknown tool.")
        try:
            validate(args,schema(name));result=invoke(name,args)
        except (ValueError,TypeError):return err(-32602,"Invalid tool arguments.")
        out={"content":[{"type":"text","text":json.dumps(result,ensure_ascii=False)}],"isError":result.get("ok",True) is False}
    elif method=="notifications/initialized":return None
    else:return err(-32601,"Unknown method.")
    return {"jsonrpc":"2.0","id":mid,"result":out}
