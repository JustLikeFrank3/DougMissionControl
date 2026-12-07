"""Only the physically enrolled browser may carry the kiosk credential."""
import importlib.util
import json
import threading
import tempfile
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

spec = importlib.util.spec_from_file_location("deck", Path(__file__).with_name("deck_api.py"))
deck = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deck)
with tempfile.TemporaryDirectory() as tmp:
    deck.PANEL_DEVICE, deck.PANEL_GRANT = (Path(tmp)/x for x in ("device","grant"))
    deck.DECK_TOKEN = "synthetic-owner"
    web = ThreadingHTTPServer(("127.0.0.1",0),deck.Handler)
    threading.Thread(target=web.serve_forever,daemon=True).start()
    addr = f"127.0.0.1:{web.server_port}"
    def req(body=None, path="/api/douglas/panel-device", **headers):
        conn = HTTPConnection(addr)
        try:
            conn.request("POST" if body else "GET",path,body,headers)
            res=conn.getresponse()
            return res.status,res.getheader("Set-Cookie"),json.loads(res.read())
        finally: conn.close()
    origin={"Origin":"http://"+addr}
    try:
        assert not req()[2]["trusted"]
        assert req('{"op":"trust"}',**origin)[0]==403
        auth={"Authorization":"Bearer "+deck.DECK_TOKEN}
        assert req('{"op":"trust"}',Origin="https://unrelated.invalid",**auth)[0]==403
        assert req('{"op":"trust"}',**origin,**auth,**{"X-Forwarded-For":"127.0.0.1"})[0]==403
        code,cookie,_=req('{"op":"trust"}',**origin,**auth)
        assert code==200 and "HttpOnly" in cookie and "SameSite=Strict" in cookie
        cred={"Cookie":cookie.split(";")[0]}
        paired = cred.copy()
        assert req(**cred)[2]["paired"] and not req(**cred)[2]["trusted"]
        setup=json.dumps({"op":"set_pin","pin":"731429"})
        unlock=json.dumps({"op":"unlock","pin":"731429"})
        assert req(setup,**origin)[0]==403
        code,session,_=req(setup,**cred,**origin)
        assert code==200 and "HttpOnly" in session
        assert "731429" not in deck.PANEL_DEVICE.read_text()
        assert req(setup,**cred,**origin)[0]==409
        cred={"Cookie":paired["Cookie"]+"; "+session.split(";")[0]}
        assert req(**cred)[2]["trusted"] and not req()[2]["trusted"]
        assert not req(**cred,**{"Sec-Fetch-Site":"cross-site"})[2]["trusted"]
        assert not req(**cred,**{"X-Forwarded-Proto":"https"})[2]["trusted"]
        assert not req(**cred,Host="localhost.invalid")[2]["trusted"]
        observe="/api/douglas/external-events"
        assert req(path=observe)[0]==403 and req(path=observe,**paired)[0]==403
        deck._ws_json=lambda *args,**kw:{"events":[
            {"at":20.1,"speaker":"ChatGPT","phase":"received","text":"Public question"},
            {"at":21.2,"speaker":"Douglas","phase":"completed","text":"Public reply"}]}
        def stream(headers):
            client=HTTPConnection(addr,timeout=5)
            client.request("GET",observe,headers=headers)
            result=client.getresponse()
            assert result.status==200 and result.getheader("Content-Type")=="text/event-stream"
            return client,result
        client,events=stream(cred)
        def frame(events):
            lines=[]
            while True:
                line=events.readline()
                if line in (b"\n",b""):return b"".join(lines)
                lines.append(line)
        incoming,complete=frame(events),frame(events)
        assert b'ChatGPT' in incoming and b'completed' in complete
        cursor=complete.splitlines()[0][4:].decode()
        events.close();client.close()
        client,events=stream(dict(cred,**{"Last-Event-ID":cursor}))
        assert frame(events)==b": heartbeat\n"
        assert req('{"op":"lock"}',**cred,**origin)[0]==200 and not req(**cred)[2]["trusted"]
        assert b'locked' in frame(events)
        events.close();client.close()
        assert req(path=observe,**cred)[0]==403
        assert req(**paired)[2]["pin_set"]
        assert req(unlock,**paired,Origin="https://unrelated.invalid")[0]==403
        for fail in range(5):
            assert req('{"op":"unlock","pin":"101010"}',**paired,**origin)[0]==(429 if fail==4 else 403)
        assert req(unlock,**paired,**origin)[0]==429
        state=json.loads(deck.PANEL_DEVICE.read_text())
        state["retry_at"]=0
        deck.write_private(deck.PANEL_DEVICE,json.dumps(state))
        code,session,_=req(unlock,**paired,**origin)
        assert code==200
        unlocked={"Cookie":paired["Cookie"]+"; "+session.split(";")[0]}
        assert req(**unlocked)[2]["trusted"] and not req(**cred)[2]["trusted"]
        grant=deck.secrets.token_urlsafe(32)
        deck.write_private(deck.PANEL_GRANT,deck.panel_digest(grant))
        form={"Origin":"null","Content-Type":"application/x-www-form-urlencoded"}
        code,cookie,_=req("grant="+grant,**form)
        assert code==303 and req(Cookie=cookie.split(";")[0])[2]["paired"] and not req(**unlocked)[2]["trusted"]
        assert req("grant="+grant,**form)[0]==403
        route="/api/douglas/v1/chat/completions"
        wire=json.dumps({"messages":[{"role":"user","content":"fixture"}]})
        for ephemeral in (False,True):
            deck.relay_owner_chat=lambda body:(200,{"ok":True,"ephemeral":ephemeral,"text":"Synthetic career detail"})
            code,_,response=req(wire,path=route,**auth)
            assert code==200
            assert ("Synthetic career detail" in response["choices"][0]["message"]["content"]) is not ephemeral
        deck.DECK_TOKEN = "rotated-fixture"
        assert not req(Cookie=cookie.split(";")[0])[2]["trusted"]
    finally: web.shutdown(); web.server_close()
print("Physical enrollment, browser persistence, proxy isolation, revocation and credential rotation passed.")
