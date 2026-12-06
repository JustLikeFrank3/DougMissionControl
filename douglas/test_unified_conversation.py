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
