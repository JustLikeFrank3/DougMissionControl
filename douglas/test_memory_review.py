#!/usr/bin/env python3
"""Synthetic owner review through the actual role dispatcher and SQLite indexes."""
import importlib.util
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

def load(name,file):
    spec=importlib.util.spec_from_file_location(name,Path(__file__).with_name(file))
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

mem=load("memory","douglas-memory.py")
attr=load("attribution","douglas_attribution.py")
mem.log=lambda message: None
names=attr.registry("casey;alex;lou","Casey")
fixtures=[
    ("Alex here. You are a beloved patchwork robot.","douglas","alex"),
    ("This is Lou. I played drums on a ferry in winter.","lou","lou"),
    ("I'm Alex. I prefer shorter replies.","alex","alex"),
    ("Alex is Lou's mentor.","alex",None),
    ("I prefer shorter replies.",None,None),
    ("She likes that tone.",None,None),
    ("Casey likes brief replies.","casey",None)]
for utterance,subject,speaker in fixtures:
    handled,rows=attr.extract(utterance,names)
    assert handled
    if subject is None:
        assert not rows
    else:
        assert (rows[0]["subject_entity"],rows[0]["source_entity"])==(subject,speaker)
assert attr.extract(fixtures[3][0],names)[1][0]["object_entity"]=="lou"
assert attr.extract(fixtures[1][0],names)[1][0]["durable"]

for statement, previous, expected in (
    ("She toured by ferry.", "Lou worked in the theatre.", "lou"),
    ("She toured by ferry.", "Casey worked with Lou.", None),
    ("Casey told Douglas: \"You played trumpet.\"", "", "douglas"),
    ("You played trumpet if the show opened.", "", None),
):
    handled, claims = attr.extract(statement,names,previous)
    assert handled and ([x["subject_entity"] for x in claims] == ([expected] if expected else []))

with tempfile.TemporaryDirectory() as root:
    store=mem.Store(str(Path(root)/"memory.db"))
    desk=mem.Desk(store)
    def call(role,op,**fields):
        return desk.call(role,dict(op=op,**fields))
    def owner(op,**fields):
        out=call("owner",op,**fields)
        assert out["ok"],out
        return out
    source="# Sample\n## Music\n- **Historical:** Casey played trumpet on a ferry. The audience sang the chorus.\n## Health\n- **Historical:** A private clinic appointment took place."
    session=owner("import_preview",document=source)["session"]
    items=owner("import_page",session=session)["items"]
    assert len(items)==3 and items[2]["restricted"]
    assert store.stats()["active"]==0
    picks=[dict(key=x["key"],subject_entity="casey") for x in items]
    assert not call("owner","import_commit",session=session,choices=picks)["ok"]
    assert store.stats()["active"]==0
    picks[2]["approve_restricted"]=True
    first=owner("import_commit",session=session,choices=picks)
    assert first["added"]==3
    assert owner("import_commit",session=session,choices=picks)["added"]==0
    for role in ("assistant","reader"):
        assert not call(role,"import_page",session=session)["ok"]
        assert call(role,"recall",text="clinic appointment",audience="owner")["memories"]==[]
        assert not call(role,"record",id=3)["ok"]
        assert call(role,"timeline",text="clinic")["memories"]==[]
        assert call(role,"tasks")["memories"]==[]
    assert not owner("get",id=1)["narrative"]
    assert "audience sang" not in owner("get",id=1)["evidence"]
    assert owner("import_rollback",batch=first["batch"])["removed"]==3
    assert not store.db.execute("SELECT 1 FROM memories_fts").fetchone()
    result=owner("import_commit",session=session,choices=picks)
    row=owner("list",q="trumpet")["memories"][0]
    mid=row["id"]
    owner("publish_memory",id=mid,revision=row["updated"],audience="household",ordinary=True)
    assert call("assistant","recall",text="trumpet ferry")["memories"][0]["id"]==mid
    assert not call("assistant","recall",text="trumpet ferry",external=True)["memories"]
    assert not call("reader","recall",text="trumpet ferry",external=False)["memories"]
    assert not call("owner","import_rollback",batch=result["batch"])["ok"]
    row=owner("get",id=mid)
    owner("publish_memory",id=mid,revision=row["updated"],audience="external",ordinary=True)
    assert call("reader","record",id=mid)["memory"]["text"]=="Casey played trumpet on a ferry."
    def check(index):
        role=("assistant","reader")[index%2]
        assert not call(role,"recall",text="clinic appointment")["memories"]
        return call(role,"recall",text="trumpet ferry")["memories"][0]["id"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert set(pool.map(check,range(48)))=={mid}
    owner("correct",id=mid,text="Casey played saxophone.")
    assert not call("reader","recall",text="saxophone")["memories"]
    conflict = owner("import_preview",document="# Tour\n- Casey joined the band in 2006.\n- Casey joined the band in 2009.")["session"]
    pair = [dict(key=i["key"],subject_entity="casey") for i in owner("import_page",session=conflict)["items"]]
    prior = store.stats()["active"]
    denied = call("owner","import_commit",session=conflict,choices=pair)
    assert not denied["ok"] and "lines 2 and 3" in denied["text"] and store.stats()["active"]==prior
    # Bulk consent retains both sides of a conflict and commits all independent choices together.
    preview = owner("import_preview",document="# Trips\n- Ari joined the band in 2006.\n- Ari joined the band in 2009.\n- Cedar ferry.\n- Cedar ferry.\n## Career\n- Mapped quarries.")["session"]
    rows = owner("import_page", session=preview)["items"]
    bulk = [dict(key=r["key"], subject_entity="ari", on_conflict="hold") for r in rows]
    assert not call("owner","import_commit",session=preview,choices=bulk)["ok"]
    assert store.stats()["active"] == prior
    bulk[-1]["approve_restricted"] = True
    result = owner("import_commit",session=preview,choices=bulk)
    assert (result["added"],result["skipped"]) == (2,1)
    assert {r["key"] for r in result["held"]} == {r["key"] for r in rows[:2]}
    assert store.stats()["active"] == prior + 2
    replay = owner("import_commit",session=preview,choices=bulk)
    assert (replay["added"],replay["skipped"],len(replay["held"])) == (0,3,2)
    assert owner("import_rollback",batch=result["batch"])["removed"] == 2
    assert store.stats()["active"] == prior
    assert store.db.execute("pragma integrity_check").fetchone()[0]=="ok"
    # A self-report never grants access. Only separate conversations corroborate a style.
    pref = attr.extract("I'm Alex. I prefer brief replies.",names)[1][0]
    one = call("assistant","remember",conversation="first",**pref)["id"]
    call("assistant","remember",conversation="first",**pref)
    assert not owner("get",id=one)["durable"]
    call("assistant","remember",conversation="second",**pref)
    assert owner("get",id=one)["durable"]
    assert not call("assistant","record",id=one)["ok"]
    other = attr.extract("I'm Alex. I prefer detailed replies.",names)[1][0]
    replacement = call("assistant","remember",conversation="third",**other)
    assert replacement["what"]=="replaced" and owner("get",id=one)["superseded_by"]==replacement["id"]
    latest = owner("get",id=replacement["id"])
    owner("publish_memory",id=latest["id"],revision=latest["updated"],audience="member",ordinary=True)
    assert not call("assistant","recall",text="What time is lunch?",speaker="alex")["memories"]
    member = owner("enroll_member",subject_entity="alex")["member_key"]
    assert owner("member_recall",text="What time is lunch?",member_key=member)["memories"][0]["id"]==latest["id"]
    other_member = owner("enroll_member",subject_entity="lou")["member_key"]
    assert not owner("member_recall",text="What time is lunch?",member_key=other_member)["memories"]
    # Legacy statements remain private and cannot be overwritten by a new anonymous capture.
    legacy = owner("add",kind="fact",subject="fixture colour",text="The fixture was blue.")
    store.db.execute("UPDATE memories SET source='said', verified='legacy-review' WHERE id=?",(legacy["id"],))
    newer = call("assistant","remember",kind="fact",subject="fixture colour",text="The fixture is green.",source="said")
    assert newer["id"] != legacy["id"] and owner("get",id=legacy["id"])["status"]=="active"
    assert not call("assistant","forget",ids=[legacy["id"]])["forgotten"]
    # A previously generated task notice contains stale text even after the wording changes.
    owner("notice_raise",key="task:"+str(mid),rule="task",subject="reviewed",severity="warning",text="Old private wording")
    assert "Old private wording" not in str(call("assistant","notices"))
    assert "Old private wording" not in str(owner("operational_notices"))
    store.rd.close(); store.db.close()
print("Attribution, owner approval, narrative consent, atomic rollback, retry, cross-door recall and revocation passed.")

# A release biography is independent from a private record about the same subject.
with tempfile.TemporaryDirectory() as root:
    path=str(Path(root)/"identity.db")
    store=mem.Store(path)
    desk=mem.Desk(store)
    hidden,_=store.add("fact","Douglas's memory development","An unshared copper keepsake.",
                       "said","fixture",subject_entity="douglas",source_entity="alex")
    assert store.install_identity(robot_avatar=True,signature_voice=True)==4 and store.install_identity()==0
    def inspect(role,tool,**args):
        return desk.call(role,dict(op="investigate",tool=tool,arguments=args))
    def bio():
        return inspect("reader","memory_entities",action="profile",entity="douglas")
    assert bio()["matching_record_count"] == 4 and "robot portrait" in str(bio()) and "British" in str(bio())
    assert inspect("owner","memory_entities",action="profile",entity="douglas")["matching_record_count"]==5
    assert inspect("reader","memory_inspect",action="inventory")["scope"]=="external"
    assert not inspect("reader","memory_search",action="get",id=hidden)["ok"]
    assert not desk.call("owner",dict(op="record",external=True,id=hidden))["ok"]
    assert not desk.call("owner",dict(op="forget",external=True,ids=[hidden]))["ok"]
    mid=bio()["items"][0]["id"]
    source=inspect("reader","memory_search",action="provenance",id=mid)
    assert source["evidence"]["source_title"] and "conversation" not in source["memory"]
    store.correct(mid,"owner",text="A private revised biography.")
    store.db.close(); store.rd.close()
    store=mem.Store(path); desk=mem.Desk(store)
    assert store.install_identity()==0 and bio()["matching_record_count"]==3
    assert not inspect("reader","memory_search",action="get",id=mid)["ok"]
    assert inspect("owner","memory_search",action="get",id=mid)["memory"]["text"]=="A private revised biography."
    assert store.withdraw_identity()==3 and store.withdraw_identity()==0 and store.install_identity()==0
    assert inspect("reader","memory_inspect",action="inventory")["inventory"]=="empty"
    assert inspect("owner","memory_search",action="get",id=hidden)["ok"]
    assert inspect("owner","memory_search",action="get",id=mid)["ok"]
    store.db.close(); store.rd.close()
