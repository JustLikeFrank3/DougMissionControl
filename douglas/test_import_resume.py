"""Drafts persist independently of the preview, retrieval index and approval transaction."""
import importlib.util
from pathlib import Path
import tempfile

spec=importlib.util.spec_from_file_location("memory",Path(__file__).with_name("douglas-memory.py"))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
with tempfile.TemporaryDirectory() as temp:
    path=str(Path(temp)/"test.db")
    s=m.Store(path);d=m.Desk(s)
    def req(op,**kw):
        result=d.call("owner",{"op":op,**kw})
        assert result["ok"],result
        return result
    source="# Rehearsal\n## Family\n- Ari chose the scarlet trumpet for the first performance.\n- Ari chose the scarlet trumpet for the second performance."
    preview=req("import_preview",document=source)
    page=req("import_page",session=preview["session"])
    choices=[{"key":x["key"],"approve_restricted":True,"subject_entity":"ari","on_conflict":"hold"} for x in page["items"]]
    held=req("import_commit",session=preview["session"],choices=choices)
    assert held["added"]==0 and len(held["held"])==2
    s.db.close();s.rd.close()
    s=m.Store(path);d=m.Desk(s)
    restored=req("import_reviews")["reviews"]
    assert len(restored)==1 and restored[0]["total"]==2
    sid=restored[0]["session"]
    assert not req("owner_recall",text="scarlet trumpet")["memories"]
    assert not d.call("assistant",{"op":"import_reviews"})["ok"]
    assert not d.call("reader",{"op":"import_page","session":sid})["ok"]
    assert not d.call("owner",{"op":"import_commit","session":sid,"choices":[dict(choices[0],approve_restricted=False)]})["ok"]
    assert req("import_commit",session=sid,choices=[choices[0]])["added"]==1
    assert req("import_reviews")["reviews"][0]["total"]==1
    req("import_dismiss",session=sid,key=choices[1]["key"])
    assert not req("import_reviews")["reviews"] and len(req("owner_recall",text="scarlet trumpet")["memories"])==1
    reopened=req("import_preview",document=source,save_review=True)
    assert reopened["total"]==1 and req("import_page",session=sid)["items"][0]["key"]==choices[1]["key"]
print("Reviewed conflicts survive a restart, stay private, require consent and resolve independently.")
