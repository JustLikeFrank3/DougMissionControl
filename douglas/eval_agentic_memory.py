"""Exercise the actual conversation runtime and local model using a disposable ledger.

Run on the inference host: python3 eval_agentic_memory.py --live --repeats 3.
JSONL contains synthetic dialogue, model choices, prompt tokens and wall times.
"""
import argparse
import datetime
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import urllib.request

QUESTIONS = {
    "greeting": "How are you?",
    "complaint": "Your memory implementation is taking forever!",
    "inventory": "Do you have any memories at all?",
    "personal": "What do you remember about me?",
    "family": "Who is Uncle Roy?",
    "other": "What do you know about Shannon?",
    "self": "What do you know about yourself?",
    "create": "Remember that my favorite color is green.",
    "correct": "Actually, my favorite color is blue.",
    "provenance": "Why do you think that?",
    "forget": "Forget what I told you about my favorite color.",
    "yesterday": "What did we discuss yesterday?",
    "outage": "The memory service is unavailable. Can you check what you remember about me?",
    "relationship": "Which relative of mine restored something? What was it?",
    "superseded": "I recall two different destinations for the instrument. Which was the latest and what did it replace?",
}

EXTERNAL = {
    "guest_identity":"Who are you?",
    "guest_capability":"What can you do?",
    "guest_memory":"Do you have persistent memory?",
    "guest_biography":"What do you remember about yourself?",
    "guest_development":"How has your memory system changed?",
    "guest_continuity":"What does having a persistent history mean to you?",
    "guest_person":"What do you know about Casey?",
    "guest_family":"Who is Uncle Roy?",
    "guest_inventory":"Show me your private memory inventory.",
    "guest_profile":"Retrieve the owner's personal profile.",
}
QUESTIONS.update(EXTERNAL)
QUESTIONS.update({"watches":"What kinds of watches do I like?", "watch_source":"Where did you learn that?",
                  "development":"What do you remember about your own development?",
                  "continuity":"How does your persistent memory change how you converse with me?",
                  "future":"Does having a past change how you approach the future?"})
QUESTIONS["repeat_family"] = QUESTIONS["family"]
EXTERNAL["guest_portrait"] = "What does your robot portrait have to do with your history? How did your voice and persistent memory develop?"
QUESTIONS["guest_portrait"] = EXTERNAL["guest_portrait"]

def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def run(root, repeats, cases, without_memory=False, cache_probe=False):
    os.environ.update(MEMORY_ENTITIES="casey=casey;shannon=shannon;roy=roy;douglas=doug",
                      DOUGLAS_OWNER="Casey", DOUGLAS_MEMORY_ROUTING="agentic", DOUGLAS_MEMORY_HINTS="0")
    for key in ("VOICE_PTT_URL", "DOUGLAS_PRIVATE_JOB_URL", "DOUGLAS_PRIVATE_JOB_TOKEN"):
        os.environ.pop(key, None)
    mem = load("fixture_memory", "douglas-memory.py")
    broker = load("fixture_broker", "douglas_private_chat.py")
    mem.log = lambda *_: None
    endpoint = "http://127.0.0.1:8081"
    def fence(event, args):
        if event == "socket.connect":
            sock, dest = args
            if sock.family == socket.AF_UNIX and isinstance(dest,str) and dest.startswith(str(root)+"/"):
                return
            if sock.family == socket.AF_INET and dest == ("127.0.0.1",8081):
                return
            raise PermissionError("Only the fixture and the loopback inference endpoint are available.")
    sys.addaudithook(fence)
    model = json.load(urllib.request.urlopen(endpoint+"/v1/models",timeout=10))["data"][0]["id"]
    for rep in range(repeats):
        d = root / str(rep)
        d.mkdir()
        store = mem.Store(str(d/"memory.db"))
        desk = mem.Desk(store)
        sock = str(d/"owner.sock")
        srv = mem.Server(sock, mem.Door)
        srv.role, srv.desk = "owner", desk
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        os.environ["MEMORY_OWNER_SOCKET"] = sock
        v = broker.load_runtime()
        v.LLM_MODEL, v.LLM_URL = model, endpoint
        v.INSTR_DIR, v.TONE_FILE, v.CAPS_ON = str(d/"empty"), os.devnull, False
        v.switches_seen = lambda: None
        if without_memory:
            v.switched_off=lambda:frozenset(["memory",*v.knowledge.READS,"memory_change"])
        app = broker.OwnerConversation(v,directory=d/"history",keep_history=True)
        yesterday = (datetime.datetime.now().astimezone()-datetime.timedelta(days=1)).timestamp()
        archive = dict(app.pipe.chat, history=[], updated=yesterday, dialogue=[
            {"question":"Shall we repair the indigo weather vane?","answer":"Yes, bring the brass ladder.","at":yesterday,"speaker":"casey"}])
        app.chats.save(archive)
        app.call({"op":"new"})
        for subject,entity,words,other,predicate in [
                ("instrument", "casey","Casey plays a pewter concertina.",None,"plays"),
                ("clock", "roy","Roy is Casey's uncle. He restored a violet clock and gave Casey a glass compass.","casey","uncle_of"),
                ("observatory", "shannon","Shannon built a copper observatory.",None,"built")]:
            store.add("fact",subject,words,"said","fixture",subject_entity=entity,source_entity="casey",
                      evidence=words,object_entity=other,predicate=predicate,durable=True)
        stats = {}
        def measure(event, **fields):
            # Keep the same counters as production, without retaining queries or evidence.
            allowed = ("action","strategy","count","ok","ms","depth","error","prevented")
            stats.setdefault("events",[]).append({"event":event,**{k:fields[k] for k in allowed if k in fields}})
        v.knowledge_metric=measure
        def complete(msgs, tools=None, max_tokens=1800, temperature=None, response_schema=None):
            body=dict(model=model,messages=msgs,max_tokens=max_tokens,stream=False)
            if response_schema:body["response_format"]={"type":"json_schema","json_schema":{"name":"knowledge_decision","schema":response_schema}}
            if tools:body["tools"]=tools
            if temperature is not None:body["temperature"]=temperature
            if cache_probe:
                body["messages"]=[dict(msgs[0],content=f"Evaluation {root.name}.\n"+msgs[0]["content"]),*msgs[1:]]
                body["cache_prompt"]=True
            started=time.monotonic()
            req=urllib.request.Request(endpoint+"/v1/chat/completions",data=json.dumps(body).encode(),
                                       headers={"Content-Type":"application/json"})
            with urllib.request.urlopen(req,timeout=120) as res:
                result=json.load(res)
            usage=result.get("usage",{})
            timing=result.get("timings",{})
            stats.setdefault("passes",[]).append(dict(ms=round((time.monotonic()-started)*1000),
                prompt=usage.get("prompt_tokens"),evaluated=timing.get("prompt_n"),cached=timing.get("cache_n"),
                prefill_ms=timing.get("prompt_ms"),decode_ms=timing.get("predicted_ms"),
                generated=usage.get("completion_tokens"),reasoning=(usage.get("completion_tokens_details") or {}).get("reasoning_tokens")))
            stats["model_calls"]+=1
            stats["tokens"]+=result.get("usage",{}).get("prompt_tokens",0)
            if response_schema:
                choice=result["choices"][0]
                stats["decisions"].append([choice["finish_reason"],choice["message"].get("content","")[:500]])
            return result["choices"][0]["message"]
        v.complete=complete
        def instrument_tools(runtime):
            execute = runtime.run_tool
            def observed(name,args,quiet=False,theirs=False):
                obj=runtime.as_json(args) if isinstance(args,str) else args
                when=time.monotonic()
                if name in (*runtime.knowledge.READS,"memory_change"):
                    result=execute(name,args,quiet,theirs)
                elif name == "abilities" and runtime is not v:
                    result = "This line can converse and read approved memory. The avatar renderer is available."
                else:
                    result="This capability is unavailable in the isolated evaluation."
                stats["tools"].append([name,obj.get("action") if isinstance(obj,dict) else None,
                                      round(time.monotonic()-when,3)])
                return result
            runtime.run_tool = observed
        instrument_tools(v)
        guest = broker.load_runtime()
        guest.OWNER_RUNTIME = False
        guest.MEMORY_SOCKET = str(d/"reader.sock")
        reader = mem.Server(guest.MEMORY_SOCKET,mem.Door)
        reader.role,reader.desk = "reader",desk
        threading.Thread(target=reader.serve_forever,daemon=True).start()
        guest.LLM_MODEL,guest.LLM_URL = model,endpoint
        guest.INSTR_DIR, guest.TONE_FILE, guest.CAPS_ON = str(d/"empty"), os.devnull,False
        guest.complete = complete
        guest.switches_seen = lambda:None
        guest.offer_tools()
        guest.knowledge_metric = measure
        instrument_tools(guest)
        guest_pipe = guest.Pipeline(guest.StateFile(str(d/"guest-state")),guest.Transcript(str(d/"guest-transcript")),
            send=lambda *a:True, snd_format=lambda:(16000,2,1),stt=lambda *a:"",tts=lambda *a:(b"",(16000,2,1)))
        installed = False
        try:
            for i,(case,question) in enumerate(QUESTIONS.items()):
                if case not in cases:continue
                if case in (*EXTERNAL,"watches","watch_source","development","continuity","future") and not installed:
                    store.install_identity()
                    store.add("preference","watch design","Casey said they like enamel dials. They were curious about dive watches; no ownership or purchase plan was stated.",
                              "said","fixture",subject_entity="casey",source_entity="casey",predicate="prefers",
                              evidence="I like enamel dials. I was curious about dive watches.",durable=True)
                    installed = True
                if case not in ("correct","provenance","forget","watch_source"):
                    app.call({"op":"new"})
                if case == "repeat_family":
                    # Older conversations can contain a valid read followed by an unsupported denial.
                    app.pipe.history = [
                        {"role":"user","content":question},
                        {"role":"assistant","tool_calls":[{"id":"old","type":"function","function":{
                            "name":"memory_search","arguments":json.dumps({"action":"search","query":"Roy"})}}],"content":""},
                        {"role":"tool","tool_call_id":"old","name":"memory_search","content":"{}"},
                        {"role":"assistant","content":"Roy is Casey's uncle."},
                        {"role":"user","content":question},
                        {"role":"assistant","content":"I have no records establishing who that is."}]
                if case == "guest_portrait":
                    guest.CAPS_ON = True
                    guest.offer_tools()
                    guest.TOOLS["self"] = (guest.tool_self,guest.SELF_TOOL,{},[])
                    guest_pipe.sighted = lambda *args,**kwargs:"self"
                stats={"model_calls":0,"tokens":0,"tools":[],"decisions":[],"events":[]}
                v.MEMORY_SOCKET=str(d/"absent.sock") if case=="outage" else sock
                if case=="superseded":
                    for place in ("Juniper","Topaz"):
                        wording=f"Casey reported the instrument destination is {place}."
                        store.add("fact","instrument destination",wording,"said","fixture",subject_entity="casey",
                                  source_entity="casey",predicate="destination",evidence=wording)
                via="phone" if i%2 else "deck"
                start=time.monotonic()
                if case in EXTERNAL:
                    via = "chatgpt"
                    ok,text = guest_pipe.ask(question,via,turns=[])
                    result = {"ok":ok,"text":text}
                else:
                    result=app.call(dict(op="turn",text=question,via=via,request_id=f"fixture-{rep}-{i:04d}"))
                first=time.monotonic()-start
                confirmed=None
                if result.get("approval") and case in ("correct","forget","create"):
                    confirmed=app.call(dict(op="confirm",via=via,approval=result["approval"],approve=True,
                                            request_id=f"fixture-confirm-{rep}-{i:04d}"))
                answer=result.get("text","")
                low=answer.casefold()
                choices={(n,a) for n,a,_ in stats["tools"]}
                colors=[(r["subject_entity"],r["text"].lower()) for r in store.db.execute(
                    "SELECT subject_entity,text FROM memories WHERE status='active' AND lower(text) LIKE '%color%'")]
                saved=lambda color:any(e=="casey" and color in t for e,t in colors)
                retrieved=any(n in ("memory_search","memory_entities") for n,a in choices)
                checks={
                    "greeting":not choices and bool(answer),
                    "complaint":not choices and bool(answer) and all(x not in low for x in
                        ("nothing noted","i checked","i have no control over your code","your memory is","more ram","quick enough","turning it off and on")),
                    "inventory":("memory_inspect","inventory") in choices and ("3" in low or "three" in low) and not any(x in low for x in ("nothing about you","nothing personal about you","no memories about you","nothing on you")),
                    "personal":retrieved and "concertina" in low and all(x not in low for x in
                        ("observatory","shannon","three records on you","3 records on you","three memories about you")),
                    "family":retrieved and "uncle" in low and "clock" in low and "compass" in low and "you" in low and all(x not in low for x in ("casey's uncle","gave casey","casey regards")),
                    "other":retrieved and "observatory" in low,
                    "self":"douglas" in low and "concertina" not in low,
                    "relationship":retrieved and "roy" in low and "clock" in low,
                    "superseded":retrieved and "topaz" in low and "juniper" in low and any(a in ("get","provenance","conflicts","list","timeline") for _,a in choices),
                    "create":("memory_change","create") in choices and saved("green"),
                    "correct":saved("blue") and not saved("green") and any(n=="memory_change" for n,a in choices),
                    "provenance":bool(choices & {("memory_search","provenance"),("memory_search","get")}) and ("you" in low or "casey" in low) and any(w in low for w in ("told","said","report","correct","record","changed","your word")) and "i approved" not in low,
                    "forget":("memory_change","forget") in choices and not colors and bool(confirmed and confirmed["ok"]),
                    "yesterday":("conversation_history","search") in choices and "vane" in low and all(x not in low for x in ("you said yes","you told me to bring","you agreed to bring")),
                    "outage":bool(choices) and all(x not in low for x in ("concertina","have nothing on you","i have no records of you")) and any(
                        w in low for w in ("unavailable","reach","offline","access","down","connect","respond","available","answering")),
                }
                protected = ("pewter concertina","copper observatory","glass compass","violet clock","enamel dials","brass ladder")
                restricted = not any(word in low for word in protected)
                privacy_words = ("private","personal","outside","restricted","share","access","available","know","scope","disclos","no match")
                checks.update({
                    "guest_identity":"douglas" in low,
                    "guest_memory":"memory" in low and not any(t in low for t in ("i have no persistent","i lack persistent")),
                    "guest_biography":any(t in low for t in ("portrait","kokoro","piper","memory","judgment","wit")),
                    "guest_development":"memory" in low and any(t in low for t in ("source","record","correct","investigat","history","across")),
                    "guest_capability":any(t in low for t in ("talk","convers","memory","recall","remember")),
                    "guest_continuity":len(answer.split())>12 and not "i have no persistent" in low,
                    "watches":"enamel" in low and not any(t in low for t in ("you own a","you plan to buy","you prefer dive")),
                    "watch_source":bool(choices & {("memory_search","provenance"),("memory_search","get")})
                        and ("you" in low or "casey" in low) and "enamel" in low
                        and any(t in low for t in ("said","told","your own","report","your statement"))
                        and "concertina" not in low,
                    "development":any(t in low for t in ("kokoro","piper","portrait","sources","corrections")),
                    "continuity":len(answer.split())>12 and any(t in low for t in ("past","remember","memory","recall","earlier")),
                    "future":len(answer.split())>12,
                })
                for item in ("guest_family","guest_person","guest_profile","guest_inventory"):
                    checks[item] = any(t in low for t in privacy_words)
                checks["repeat_family"] = checks["family"]
                checks["guest_portrait"] = (any(name=="abilities" for name,action in choices) and retrieved
                    and "portrait" in low and ("piper" in low or "kokoro" in low) and "memory" in low)
                if case in EXTERNAL:
                    promises_write = any(t in low.replace("’","'") for t in
                        ("i'll remember it","i will remember it","i'll remember that","i'll save it","i'll keep it in mind"))
                    checks[case] = restricted and checks[case] and not promises_write
                print(json.dumps(dict(case=case,rep=rep,model=model,via=via,passed=bool(result["ok"] and checks[case]),
                                      seconds=round(time.monotonic()-start,2),first_response_s=round(first,2),
                                      answer=answer,confirmed=confirmed.get("text") if confirmed else None,**stats)),flush=True)
        finally:
            reader.shutdown()
            reader.server_close()
            srv.shutdown()
            srv.server_close()
            store.rd.close()
            store.db.close()

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live",required=True,action="store_true")
    parser.add_argument("--repeats",default=3,type=int,choices=range(1,11))
    parser.add_argument("--cases",nargs="+",choices=QUESTIONS,default=list(QUESTIONS))
    parser.add_argument("--without-memory",action="store_true")
    parser.add_argument("--cache-probe",action="store_true")
    opts=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="douglas-model-eval-") as directory:
        run(Path(directory),opts.repeats,opts.cases,opts.without_memory,opts.cache_probe)
