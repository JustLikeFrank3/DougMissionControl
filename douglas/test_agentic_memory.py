"""Typed knowledge discovery, isolated scopes, read concurrency and confirmed changes."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest

spec=importlib.util.spec_from_file_location("fixture_store",Path(__file__).with_name("douglas-memory.py"))
mem=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mem)
k=mem.knowledge

class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        os.environ.update(MEMORY_ENTITIES="alex=al;rowan=ro;douglas=doug",DOUGLAS_OWNER="Al")
        self.store=mem.Store(str(Path(self.tmp.name)/"store.db"))
        self.addCleanup(self.store.rd.close)
        self.addCleanup(self.store.db.close)
        self.desk=mem.Desk(self.store)
        self.one=self.add("violet compass","alex")
        self.two=self.add("brass compass","rowan")
    def add(self,text,entity):
        return self.store.add("fact",text,text,"said","fixture",subject_entity=entity,
                              source_entity=entity,predicate="owns",evidence=text)[0]
    def read(self,name,action,role="owner",**args):
        return self.desk.call(role,{"op":"investigate","tool":name,"arguments":{"action":action,**args}})
    def change(self,args,ticket="confirmation-11",alter=None):
        preview=self.desk.call("owner",{"op":"knowledge_preview","arguments":args})
        self.assertTrue(preview["ok"],preview)
        if alter:alter()
        request={"op":"knowledge_apply","arguments":args,"ticket":ticket,"revision":preview["revision"]}
        return self.desk.call("owner",request),request
    def test_filtered_search_pages(self):
        for i in range(18):self.add(f"compass serial{i:03} marker{i:03} owner{i:03}","rowan")
        for strategy in ("exact","lexical","hybrid"):
            pages=[]
            for offset in (0,5,10,15):
                result=self.read("memory_search","search",query="compass",strategy=strategy,filters={"entity":"rowan"},
                                 limit=5,offset=offset)
                self.assertTrue(result["ok"],result)
                pages.extend(row["id"] for row in result["items"])
            self.assertEqual(len(set(pages)),19)
            self.assertNotIn(self.one,pages)
        self.assertFalse(self.read("memory_search","search",query="compass",strategy="semantic")["ok"])
    def test_structured_and_scoped_inventory(self):
        self.assertEqual(self.read("memory_inspect","inventory")["count"],2)
        self.assertEqual(self.read("memory_inspect","inventory","reader")["count"],0)
        self.assertFalse(self.read("memory_search","provenance","assistant",id=self.one)["ok"])
        self.assertEqual(self.read("memory_entities","resolve","reader",query="al")["items"],[])
        for args in ({"filters":{"table":"entities"}},{"filters":{"min_confidence":True}},
                     {"limit":13},{"filters":{"before":"private text"}}):
            self.assertFalse(self.read("memory_search","list",**args)["ok"])
        res=self.read("memory_search","timeline",filters={"speaker":"alex","predicate":"owns","after":"yesterday"})
        self.assertEqual([i["id"] for i in res["items"]],[self.one])
    def test_data_reads_do_not_wait_on_writes(self):
        finished=threading.Event()
        def read():
            try:self.assertEqual(self.read("memory_inspect","inventory")["count"],2)
            finally:finished.set()
        with self.store.tx():
            self.store.db.execute("UPDATE memories SET text='pending' WHERE id=?",(self.one,))
            thread=threading.Thread(target=read);thread.start()
            self.assertTrue(finished.wait(1))
        thread.join()
    def test_unregistered_name_can_have_scoped_documentary_evidence(self):
        memory = self.add("Lark is Alex's aunt and gave Alex a brass telescope.", "alex")
        for action,key in (("search","query"),("resolve","query"),("profile","entity")):
            args={key:"Aunt_Lark"}
            result=self.read("memory_entities",action,**args)
            self.assertEqual(result["items"],[])
            self.assertFalse(result["directory_match"])
            self.assertEqual([r["id"] for r in result["record_mentions"]],[memory])
            self.assertEqual(self.read("memory_entities",action,"reader",**args)["record_mentions"],[])
        self.assertEqual(self.read("memory_entities","search",query="Larkspur")["record_mentions"],[])
        self.assertIsNone(self.store.db.execute("SELECT id FROM entities WHERE id='lark'").fetchone())
    def test_evidence_receipt_and_roles(self):
        args={"action":"update","id":self.one,"text":"Alex owns a purple compass."}
        self.assertFalse(self.desk.call("assistant",{"op":"knowledge_preview","arguments":args})["ok"])
        result,req=self.change(args)
        self.assertTrue(result["ok"],result)
        self.assertTrue(self.desk.call("owner",req)["already_applied"])
        result=self.read("memory_search","provenance",id=self.one)
        self.assertEqual(result["evidence"]["subject_entity"],"alex")
        self.assertEqual(result["evidence"]["evidence"],args["text"])
        self.assertTrue(any(h["action"]=="corrected" for h in result["history"]))
        stale,_=self.change({"action":"forget","id":self.one},"confirmation-12",
                            lambda:self.store.correct(self.one,"owner",text="newer evidence"))
        self.assertFalse(stale["ok"])
        self.assertTrue(self.read("memory_search","get",id=self.one)["ok"])
    def test_relations_and_protected_identities(self):
        result,_=self.change({"action":"link","id":self.one,"target_id":self.two,"predicate":"supports"})
        self.assertTrue(result["ok"],result)
        self.assertEqual(self.read("memory_search","related",id=self.one)["links"][0]["id"],self.two)
        for target in ("douglas","alex"):
            req={"op":"knowledge_preview","arguments":{"action":"entity_merge","entity":"rowan","target_entity":target}}
            self.assertFalse(self.desk.call("owner",req)["ok"])
        result,_=self.change({"action":"entity_create","entity":"river","text":"River","alias":"Riv"},"receipt-river")
        self.assertTrue(result["ok"],result)
        result,_=self.change({"action":"entity_merge","entity":"river","target_entity":"rowan"},"receipt-merge")
        self.assertTrue(result["ok"],result)
        self.assertEqual(self.read("memory_entities","profile",entity="Riv")["entity"],"rowan")
        self.assertEqual(self.read("memory_entities","profile",entity="ro",offset=1)["items"],[])
    def test_profile_offers_records_that_name_the_person(self):
        about_alex=self.store.add("summary","Rowan is a close household relationship of Alex","alex","said",
                                  "fixture",subject_entity="alex",source_entity="alex",evidence="x")[0]
        unfiled=self.store.add("project","Rowan is planning a seated conference","conference","said","fixture")[0]
        self.store.add("fact","Nothing about anyone here","misc","said","fixture")
        result=self.read("memory_entities","profile",entity="rowan")
        self.assertEqual([r["id"] for r in result["items"]],[self.two],"filed under Rowan: only what is")
        self.assertEqual({r["id"] for r in result["record_mentions"]},{about_alex,unfiled})
        self.assertIn("record_mentions",result["note"])
        self.assertNotIn("record_mentions",self.read("memory_entities","profile",entity="rowan",offset=1))
    def test_mcp_coverage_and_errors(self):
        for principal in (False,True):
            names={d["name"] for d in k.descriptors(principal)}
            self.assertEqual("memory_change" in names,principal)
            self.assertEqual("conversation_history" in names,principal)
            invalid=k.rpc({"id":2,"jsonrpc":"2.0","method":"tools/call","params":{"name":[]}},None,owner=principal)
            self.assertEqual(invalid["error"]["code"],-32602)
        payload={"items":[{"id":i,"text":"word "*300} for i in range(12)]}
        encoded=k.bounded(payload,2000,4)
        self.assertLessEqual(len(encoded),2000)
        self.assertGreater(json.loads(encoded)["next_offset"],4)

if __name__=="__main__":unittest.main()
