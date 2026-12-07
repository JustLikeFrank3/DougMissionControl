"""Authenticated turns from different clients use the normal pipeline and the same filtered ledger."""
import importlib.util
import json
import os
from pathlib import Path
import socket
import tempfile
import threading

ROOT = Path(__file__).parent
def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT/file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

mem = load("test_unified_memory", "douglas-memory.py")
broker = load("test_unified_owner", "douglas_private_chat.py")
with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    store = mem.Store(str(root/"fixture.db"))
    desk = mem.Desk(store)
    servers = []
    for role in ("owner", "assistant", "reader"):
        srv = mem.Server(str(root/(role+".sock")), mem.Door)
        srv.desk = desk
        srv.role = role
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
    os.environ["MEMORY_OWNER_SOCKET"] = str(root/"owner.sock")
    def session():
        v = broker.load_runtime()
        v.MEMORY_ROUTING = "legacy"
        v.MEMORY_HINTS = True  # exercise optional bounded injection
        v.JOBCONTEXT_URL = v.JOBCONTEXT_TOKEN = ""
        v.TONE_FILE = "/dev/null"
        v.INSTR_DIR = str(root/"empty")
        v.CAPS_ON = False
        v.switches_seen = lambda:None
        app = broker.OwnerConversation(v,directory=root/"owner",keep_history=True)
        return app, v
    app, v = session()
    def ask(text, via, ident, **kwargs):
        r=app.call(dict(op="turn",text=text,via=via,request_id=ident,**kwargs))
        assert r["ok"],r
        return r
    mid = desk.call("owner",dict(op="add",kind="fact",subject="Ari",text="Ari tuned the amber trumpet."))["id"]
    requests=[]
    def model(messages):
        requests.append(messages)
        return "Ari tuned the amber trumpet." if "amber trumpet" in str(messages) else "We chose Beechwood."
    app.pipe.llm = model
    try:
        one = ask("Who tuned the amber trumpet?","deck","fixture-00001")
        assert "amber trumpet" in one["text"] and str(mid) in str(v.CONVO["recalled"])
        archive = v.Chats(str(root/"dated"))
        archive.save({"id":"00000000000a","history":[],"via":"deck","dialogue":[
            {"question":"Which instrument?","answer":"An amber trumpet.","at":v.time.time(),"speaker":"casey"}]})
        miss = archive.investigate({"action":"search","after":"today","before":"tomorrow","query":"ultramarinequartz"})
        assert not miss["items"] and "amber trumpet" in miss["date_range_examples"][0]["answer"]
        assert miss["date_range_examples"][0]["authors"]["answer"] == "Douglas"
        assert not archive.investigate({"action":"search","after":"yesterday","before":"today","query":"ultramarinequartz"})["date_range_examples"]
        two = ask("Which instrument was that?","phone","fixture-00002",thread=one["thread"])
        assert two["thread"]==one["thread"] and "amber trumpet" in two["text"]
        assert ask("Which instrument was that?","phone","fixture-00002",thread=one["thread"])==two
        assert not app.call(dict(op="turn",via="phone",text="changed",request_id="fixture-00002"))["ok"]
        ask("We chose Beechwood as the name of our rehearsal project.","deck","fixture-00003")
        app.call({"op":"new"})
        app,v=session()
        app.pipe.llm=model
        ask("What did we decide about the Beechwood rehearsal project?","phone","fixture-00004")
        assert "Earlier conversation excerpts." in str(requests[-1])
        assert not app.call(dict(op="resume",thread="../../elsewhere"))["ok"]
        app.v.complete=lambda *args,**kw:{"content":"Ari tuned the amber trumpet."}
        room={"id":"synthetic-room-one","text":"Who tuned the amber trumpet?"}
        app.deliver_room_memory(room)
        assert app.delivered==room["id"] and app.history()[-1]["text"]=="Ari tuned the amber trumpet."
        count=len(app.history())
        app.deliver_room_memory(room)
        assert len(app.history())==count
        # The same microphone can serve a trusted press without ever handing its audio to the shared pipeline.
        shared=app.pipe
        shared.linked=lambda:True
        shared.stt=lambda audio,fmt:"Synthetic panel question"
        ticket="a"*32
        assert shared.panel_capture("start",ticket)["ok"]
        shared._audio=bytearray(64000);shared._fmt=(16000,2,1)
        assert not shared.panel_capture("stop","b"*32)["ok"]
        assert shared.panel_capture("stop",ticket)["text"]=="Synthetic panel question"
        assert not shared.panel_capture("stop",ticket)["ok"] and len(app.history())==count
        assert shared.panel_capture("start",ticket)["ok"]
        shared._audio=bytearray(64000)
        assert shared.ptt("stop")[1]=="private press ended"
        assert len(app.history())==count
        # Deleting another saved chat during a career exchange must not persist the active tail.
        earlier=app.chats.listed()[-1]["id"]
        assert earlier!=app.pipe.chat["id"]
        app.volatile=True
        ask("Temporary synthetic career detail","phone","fixture-00005")
        assert app.call({"op":"delete","thread":earlier,"confirm":True})["ok"] and app.volatile
        ask("Follow up on temporary material","phone","fixture-00006")
        assert all(b"temporary" not in f.read_bytes().lower() for f in (root/"owner"/"chats").glob("*.json"))
        app.end_ephemeral()
        assert "Temporary synthetic" not in str(app.view()) and not app.results
        # Older replies and records can both describe the current listener in third person.
        replies=iter(["Ari gave Casey a glass compass.","Ari gave you a glass compass."])
        phases=[]
        def review(messages, tools, *_):
            phases.append(v.TURN.phase)
            assert tools is None
            return {"content":next(replies)}
        body={"speaker":"casey","question":"What did Ari give me?","evidence":[]}
        assert v.memory_answer(body,"",review)=="Ari gave you a glass compass."
        assert phases==["memory_answer","perspective_review"]
        def unknown(messages, tools, *_):
            assert v.TURN.phase=="memory_answer"
            return {"content":"Ari gave Casey a glass compass."}
        assert v.memory_answer(dict(body,speaker=None),"",unknown)=="Ari gave Casey a glass compass."
        # An old answer is a hint. Re-read only a search still permitted for this scope.
        question = {"role":"user","content":"Who is Ari?"}
        lookup = {"name":"memory_search","arguments":'{"action":"search","query":"Ari"}'}
        mutation = {"name":"memory_change","arguments":'{"action":"forget","id":1}'}
        old = [question,{"role":"assistant","tool_calls":[{"function":lookup},{"function":mutation}]},
               {"role":"assistant","content":"Earlier answer"},question]
        assert v.previous_memory_read(old,"Who is Ari?",{"memory_search":["search"]}) == (
            "memory_search","search",{"action":"search","query":"Ari"})
        assert v.previous_memory_read(old,"Who is Ari?",{"memory_change":["forget"]}) is None
        assert v.previous_memory_read(old,"Who is somebody else?",{"memory_search":["search"]}) is None
        # A passive memory write may be slow. The owner can read the answer and send another turn meanwhile.
        entered, release = threading.Event(), threading.Event()
        slow = broker.load_runtime()
        def blocked_write(op, **fields):
            if op=="conversation_memory" and fields.get("action")=="remember":
                entered.set()
                assert release.wait(4)
            return {"ok":True}
        slow.memory = blocked_write
        passive = broker.OwnerConversation(slow)
        passive.pipe.ask = lambda *args: (True,"Understood.")
        slow.attributed = lambda *args: ("speaker",[{"source_entity":"casey","predicate":"prefers","text":"synthetic"}])
        try:
            assert passive.call(dict(op="turn",text="Please use shorter replies.",via="phone",request_id="passive-slow-01"))["ok"]
            assert entered.wait(1)
            assert passive.call(dict(op="turn",text="Ready?",via="deck",request_id="passive-slow-02"))["ok"]
        finally:
            release.set()
            passive.passive.join()
        for role in ("assistant","reader"):
            with socket.socket(socket.AF_UNIX) as sock:
                sock.connect(str(root/(role+".sock")))
                sock.sendall(b'{"op":"recall","text":"amber trumpet"}\n')
                assert not json.loads(sock.makefile("rb").readline())["memories"]
        assert not desk.call("assistant",dict(op="conversation_memory",action="recall",text="amber trumpet"))["ok"]
        assert not desk.call("owner",dict(op="conversation_memory",action="export_archive"))["ok"]
    finally:
        for server in servers:
            server.shutdown(); server.server_close()
print("Unified conversation memory, cross-client continuity, request replay, historical context and audience isolation passed.")
