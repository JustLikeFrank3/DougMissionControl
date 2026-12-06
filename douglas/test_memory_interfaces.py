#!/usr/bin/env python3
"""Production HTTP handlers, real Unix sockets, synthetic conversations and a disposable ledger."""
import hashlib
import hmac
import importlib.util
import json
import os
import socket
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

root = Path(__file__).resolve().parent
def module(file, name):
    spec = importlib.util.spec_from_file_location(name,file)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

def start(server):
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return server

def http(port, route, body=None, token=""):
    headers={"Content-Type":"application/json"}
    if token:
        headers["Authorization"]="Bearer "+token
    req=urllib.request.Request(f"http://127.0.0.1:{port}"+route, headers=headers,
                               data=None if body is None else json.dumps(body).encode())
    try:
        with urllib.request.urlopen(req,timeout=8) as res:
            return res.status,json.load(res)
    except urllib.error.HTTPError as err:
        return err.code,json.load(err)

with tempfile.TemporaryDirectory() as d:
    mem=module(root/"douglas-memory.py","memory")
    mem.log=lambda msg:None
    store=mem.Store(str(Path(d)/"memory.db"))
    desk=mem.Desk(store)
    sockets=[]
    for role in ("assistant","owner","reader"):
        server=mem.Server(str(Path(d)/(role+".sock")),mem.Door)
        server.role,server.desk=role,desk
        sockets.append(start(server))
    agent=module(root/"douglas-agent.py","agent")
    deck=module(root.parent/"pi/deck-api/deck_api.py","deck")
    agent.TOKEN=deck.DOUGLAS_AGENT_TOKEN="synthetic-agent"
    deck.DECK_TOKEN="synthetic-owner"
    os.environ["DOUGLAS_OWNER_MEMORY_RELAY"]=hmac.digest(deck.DECK_TOKEN.encode(),b"douglas-owner-memory-v1","sha256").hex()
    agent.MEMORY_OWNER_SOCKET=str(Path(d)/"owner.sock")
    a=start(ThreadingHTTPServer(("127.0.0.1",0),agent.Handler))
    deck.DOUGLAS_HOST="127.0.0.1"; deck.DOUGLAS_AGENT_PORT=a.server_port
    web=start(ThreadingHTTPServer(("127.0.0.1",0),deck.Handler))
    route="/api/douglas/memory"
    def owner(op,**kw):
        code,out=http(web.server_port,route,dict(op=op,**kw),deck.DECK_TOKEN)
        assert code==200 and out["ok"], (code,out)
        return out
    assert http(web.server_port,route+"?op=list")[0]==403
    assert http(a.server_port,"/memory?token=synthetic-agent&op=list")[0]==403
    session=owner("import_preview",document="# Memo\n## Music\n- **Historical:** Casey toured by ferry with a trumpet.")["session"]
    item=owner("import_page",session=session)["items"][0]
    owner("import_commit",session=session,choices=[{"key":item["key"],"subject_entity":"casey"}])
    row=owner("owner_recall",text="trumpet on ferry")["memories"][0]
    def read(role,op,**kw):
        with socket.socket(socket.AF_UNIX) as sock:
            sock.connect(str(Path(d)/(role+".sock")))
            sock.sendall(json.dumps(dict(op=op,**kw)).encode()+b"\n")
            return json.loads(sock.makefile("rb").readline())
    assert not read("reader","recall",text="trumpet")["memories"]
    assert not read("assistant","recall",text="trumpet")["memories"]
    owner("publish_memory",id=row["id"],revision=row["updated"],audience="household",ordinary=True)
    voice=module(root/"douglas-voice.py","voice")
    voice.MEMORY_SOCKET=str(Path(d)/"assistant.sock")
    voice.switched_off=lambda:()
    for via in ("voice","phone","deck","webui","chatgpt"):
        voice.CONVO["recalled"]=set()
        note=voice.recalled("Who played trumpet on the ferry?",via)
        assert ("Casey toured" in note)==(via!="chatgpt"),via
    code,bad=http(web.server_port,"/api/douglas/member-recall",{"text":"ferry"},"x"*43)
    assert not bad["ok"]
    user=owner("enroll_member",subject_entity="casey")["member_key"]
    code,allowed=http(web.server_port,"/api/douglas/member-recall",{"text":"ferry"},user)
    assert code==200 and allowed["memories"][0]["id"]==row["id"]
    owner("revoke_member",subject_entity="casey")
    assert http(web.server_port,"/api/douglas/member-recall",{"text":"ferry"},user)[0]==403
    assert owner("entities")["entities"]
    export = owner("export_archive")
    line = json.loads((Path(d)/"backups"/export["filename"]).read_text())
    assert line["text"] == row["text"] and line["history"] and export["count"]==1
    backup = owner("backup_memory")["filename"]
    assert (Path(d)/"backups"/backup).stat().st_mode & 0o777 == 0o600
    current = read("owner","get",id=row["id"])
    owner("delete_selected",choices=[{"id":row["id"],"revision":current["updated"]}])
    assert not read("assistant","recall",text="trumpet")["memories"]
    os.environ["MEMORY_ENTITIES"] = "casey;alex"
    style = voice.attributed("I'm Casey. I prefer replies in bullet lists.")[1][0]
    pref_id = read("assistant", "remember", conversation="style", **style)["id"]
    latest = read("owner", "get", id=pref_id)
    owner("publish_memory", id=pref_id, revision=latest["updated"], audience="household", ordinary=True)
    for line, via, expected in (("I'm Casey. Name three fruits.", "webui", True),
                                ("I'm Alex. Name three fruits.", "webui", False),
                                ("Name three fruits.", "phone", False),
                                ("I'm Casey. Name three fruits.", "chatgpt", False)):
        voice.CONVO["recalled"] = set()
        rendered = voice.recalled(line, via)
        assert ("present speaker's reviewed style preference" in rendered) == expected
    for srv in [web,a,*sockets]:
        srv.shutdown();srv.server_close()
    store.db.close();store.rd.close()
print("Owner review and publication, member enrollment and revocation, voice, web, phone and external projections passed.")
