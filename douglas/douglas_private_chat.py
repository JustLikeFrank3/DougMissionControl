"""Authenticated clients of the Douglas conversation pipeline."""
import base64
import binascii
import collections
import hashlib
import importlib.util
import json
import os
import queue
import secrets
import threading
import time
from pathlib import Path


# A picture of his, on its way to the owner's screen inside an answer: with what base64 adds it stays
# under what the relays in front of this take in one answer.
PICTURE_MAX = 6 * 1024 * 1024


def _as_tool_args(args):
    try:
        value = json.loads(args) if isinstance(args, str) else args
        return value if isinstance(value, dict) else {}
    except ValueError:
        return {}


def load_runtime():
    spec = importlib.util.spec_from_file_location("private_voice", Path(__file__).with_name("douglas-voice.py"))
    voice = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(voice)
    voice.JOBCONTEXT_URL = os.environ.get("DOUGLAS_PRIVATE_JOB_URL", "")
    voice.JOBCONTEXT_TOKEN = os.environ.get("DOUGLAS_PRIVATE_JOB_TOKEN", "")
    voice.JOBCONTEXT_AREAS = ()
    voice.JOBCONTEXT_VIA = ("owner",)
    voice.log = lambda message: None
    return voice


class PrivateChat:
    """Translate requests from older clients onto the authenticated conversation."""
    def __init__(self, runtime=None, shared=None):
        self.app = shared if shared is not None else OwnerConversation(runtime)
        self.session = None
        self.thread = ""
        self.until = self.refreshed = 0

    def call(self, body):
        with self.app.lock:
            now = time.monotonic()
            v = self.app.v
            op = body.get("op")
            if op == "career_status":
                if not v.jc_on() or (not v.JC["areas"] and not v.jc_refresh()):
                    return {"ok":False,"text":"Private jobContext is unavailable."}
                return {"ok":True,"areas":sorted(v.JC["areas"])}
            sid = body.get("session")
            valid = (isinstance(sid,str) and sid == self.session and self.until > now
                     and self.thread == self.app.pipe.chat["id"])
            if (sid or op in ("career_confirm","career_close")) and not valid:
                return {"ok":False,"text":"Private chat expired. Start a new chat."}
            if op == "career_close":
                self.session = None
                self.app.end_ephemeral()
                return {"ok":True}
            req = {"request_id":secrets.token_hex(16),"via":"phone"}
            if op == "career_chat":
                text = body.get("text")
                if not isinstance(text,str) or not 1 <= len(text.strip()) <= 4000:
                    return {"ok":False,"text":"Enter a private question of up to 4,000 characters."}
                if not valid:
                    self.session = secrets.token_urlsafe(24)
                req.update(op="turn",text=text)
            elif op == "career_confirm":
                req.update(op="confirm",approval=body.get("approval"),approve=body.get("approve"))
            else:
                return {"ok":False,"text":"Unknown chat operation."}
            self.app.volatile = True
            self.app.touched = now
            self.until = now + 900
            result = self.app.call(req)
            self.thread = self.app.pipe.chat["id"]
            return {k:result[k] for k in ("ok","text","approval") if k in result} | {"session":self.session}


class OwnerConversation:
    """The normal Douglas pipeline, isolated from household output and authenticated by its caller."""

    def __init__(self, voice=None, *, directory=None, keep_history=False, turn_state=None):
        self.v = voice if voice is not None else load_runtime()
        v = self.v
        self.keep_history = keep_history
        self.volatile = False
        self.delivered = ""
        self.examined = ""
        self.expiry = None
        self.directory = Path(directory) if directory else None
        self.lock = threading.RLock()
        self.asking = None               # the thread a turn is being answered on, while it is
        self.results = collections.OrderedDict()
        self.refreshed = 0
        self.touched = time.monotonic()
        # This interpreter has its own CONVO, approvals, picture state and tool registry.
        v.OWNER_RUNTIME=True
        # Session context uses the same bounded excerpt and focused search as other large reads.
        # The shared voice runtime keeps its separate policy.
        v.JC_REFUSED = v.JC_REFUSED.copy()
        v.JC_REFUSED.pop(("insights","session_context"),None)
        v.JOBCONTEXT_VIA = tuple(v.VIAS)
        v.NO_YES = tuple(v.VIAS)
        v.PAGE_ON = False
        v.HISTORY_IDLE_S = 0
        v.SPEAKER_URL = v.AVATAR_URL = ""
        v.MEMORY_SOCKET = os.environ.get("MEMORY_OWNER_SOCKET", "")
        connect = v.memory
        self.passive = queue.Queue(maxsize=128)
        def remember_passively():
            while True:
                fields = self.passive.get()
                started = time.monotonic()
                try:
                    r = connect("conversation_memory", action="remember", **fields)
                    ok = bool(r.get("ok"))
                except Exception:
                    ok = False
                finally:
                    self.passive.task_done()
                v.knowledge_metric("passive_memory", ok=ok, ms=round((time.monotonic()-started)*1000))
        threading.Thread(target=remember_passively, daemon=True, name="owner-memory").start()
        def conversation_memory(op, wait=2.0, **fields):
            # The socket's filesystem permissions establish the principal. A model tool
            # can only reach the conversation operations accepted by the memory service.
            if self.volatile and op in ("remember","forget","propose_correction"):
                return {"ok":False,"text":"This career exchange is temporary. Start a new conversation to change memory."}
            if op in ("investigate","knowledge_preview","knowledge_apply"):
                if self.volatile and op!="investigate":
                    return {"ok":False,"text":"Career exchanges are temporary."}
                return connect(op,wait=wait,**fields)
            if op not in ("recall","record","related","timeline","conflicts","known","tasks",
                          "matching","remember","forget","propose_correction"):
                return {"ok":False}
            return connect("conversation_memory", wait=wait, action=op, **fields)
        v.memory = conversation_memory
        provider = v.tool_jobcontext
        def career_record(*args, **kwargs):
            self.volatile = True
            return provider(*args, **kwargs)
        v.tool_jobcontext = career_record
        run_tool = v.run_tool
        self.shopping_turn = lambda text, image=False: False
        self.shopping = None
        def scoped_tool(name, args, quiet=False, theirs=False):
            ctx=getattr(v.TURN,"ctx",None) or {}
            if ctx.get("screen_readonly") and name not in v.knowledge.READS:
                return "Only a scoped local memory read is authorized for this room question."
            # What may go out to a service outside is decided where every line's lookups are: by what
            # would leave (egress in douglas-voice.py), not by whether the owner said it letter for letter.
            if name == "shopping" and not getattr(v.TURN, "shopping_owner", False):
                return "Shopping requires an authenticated, non-temporary owner conversation."
            if name == "shopping" and self.volatile:
                ctx["shopping_blocked"] = (
                    "I can’t use shopping in this temporary conversation because it may contain private records. "
                    "Start a fresh conversation and ask again with just the public product details."
                )
                return ctx["shopping_blocked"]
            if name == "shopping" and ctx:
                ctx["shopping_owner"] = True
                ctx["shopping_turn"] = True
            if ctx.get("shopping_turn") and name not in ("shopping", "look", "memory", *v.knowledge.READS):
                return "Shopping uses the research worker and scoped local memory reads."
            if ctx.get("shopping_turn") and name == "memory":
                action = str(_as_tool_args(args).get("do", "")).strip().lower()
                if action not in (*v.MEMORY_LOOKS, "recall", "tasks"):
                    return "A shopping inquiry does not record a purchase or preference."
            return run_tool(name,args,quiet,theirs)
        v.run_tool = scoped_tool
        if os.environ.get("DOUG_SHOPPING_URL"):
            import douglas_shopping
            if douglas_shopping.configured():
                v.TOOLS["shopping"] = douglas_shopping.definition(v)
                self.shopping = douglas_shopping
                self.shopping_turn = douglas_shopping.shopping_turn
                v.shopping_turn = self.shopping_turn
                v.shopping_start_notice = douglas_shopping.start_notice
                # Work for the research worker is handed over by the program where the owner plainly
                # asked for it, and said to be his under the reply.
                v.shopping_handoff = lambda asked, said: douglas_shopping.program_ask(v, asked, said)
                v.shopping_told = douglas_shopping.told_for
                v.shopping_footer = douglas_shopping.footer
        v.offer_tools()
        def keep_list():
            # What he can do is kept by the voice pipeline, in a file this program reads. It is read
            # again here as it is written, and what this runtime alone has (the research worker) is
            # found here by asking the worker, off the path of any conversation. A change in how the
            # worker stands is believed once it has held for two looks, like the rest of the list.
            seen = None
            while True:
                try:
                    if v.CAPS_ON:
                        v.caps_follow()
                    if v.CAPS_ON and self.shopping is not None:
                        entry = v.capmod.valid(dict(self.shopping.capability(), tools=[
                            {"name": "shopping", "do": list(self.shopping.OPS)}]), "worker")
                        mark = v.capmod.signature(entry)
                        if "shopping" not in v.CAPS_MORE or mark == seen:
                            v.CAPS_MORE["shopping"] = entry
                        seen = mark
                except Exception:       # noqa: BLE001 - a look that tripped is tried again
                    pass
                time.sleep(v.CAPS_EVERY_S)
        if getattr(v, "capmod", None) is not None and getattr(v, "REGISTRY", None) is not None:
            threading.Thread(target=keep_list, daemon=True, name="owner-capabilities").start()
        # The Secretary gives the model up to anyone talking to Douglas, and it learns that from the voice
        # pipeline's state file. An owner turn never shows there, by design, so this is what tells it: one
        # file of its own, with only whether the model is in use and when. Not the line, what was heard or
        # anything of the question. Without a path (a run by hand, a test) nothing is written.
        beacon = os.environ.get("DOUGLAS_OWNER_TURN_STATE", "") if turn_state is None else str(turn_state)
        class State(v.StateFile):
            def _write(self):
                # The shared status feed must never contain an owner turn.
                if not beacon:
                    return
                tmp = os.path.join(os.path.dirname(beacon), f".{os.path.basename(beacon)}.{os.getpid()}")
                try:
                    with open(tmp, "w", encoding="utf-8") as f:
                        json.dump({"state": self.state, "ts": time.time()}, f)
                    os.chmod(tmp, 0o644)
                    os.replace(tmp, beacon)
                except OSError:
                    pass  # the Secretary takes a file it cannot read as nobody talking
        def late_picture(image):
            # A picture that comes after its turn (an edit takes a minute or two and arrives as a line of his
            # own). There is no transcript here to put that line in: the picture goes on the newest exchange
            # of the kept conversation, which is what the owner's screens are drawn from. The turn's own
            # picture is already on its exchange, put there by the pipeline, and is not this function's.
            if threading.get_ident() == self.asking or not v.PICTURE_ID.fullmatch(image):
                return
            with self.lock:
                kept = self.pipe.chat.get("dialogue") or []
                if self.volatile or not self.chats or not kept or kept[-1].get("image") == image:
                    return
                kept[-1]["image"] = image
                self.pipe._keep()
        class Output:
            chat = ""
            last = ""
            def append(self, who, text, via, *rest, **kw):
                if who == "douglas":
                    self.last = text
                    image = rest[0] if rest and isinstance(rest[0], str) else kw.get("image")
                    if image and isinstance(image, str):
                        late_picture(image)
        self.output = Output()
        self.chats = None
        if self.directory and keep_history:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.chats = v.Chats(str(self.directory / "chats"), include_private=True)
        if self.chats and os.environ.get("VOICE_PTT_URL"):
            search = self.chats.excerpts.search
            def shared_history(question,current,budget):
                own = search(question,current,budget)
                left = budget-len(own.encode())-2
                if left<160 or self.volatile:
                    return own
                tokens = [t for t in v.re.findall(r"[^\W_]+",question.lower())
                          if len(t)>2 and t not in v.ConversationIndex.stop][:12]
                if not tokens:
                    return own
                url=os.environ["VOICE_PTT_URL"].replace("/ptt","/house-history",1)
                request=v.urllib.request.Request(url,data=json.dumps({"text":" ".join(tokens),"budget":left}).encode(),
                                                 headers={"Content-Type":"application/json"})
                try:
                    with v.urllib.request.urlopen(request,timeout=.35) as response:
                        excerpt=json.loads(response.read(24000)).get("excerpt","")
                except (ValueError,OSError):
                    return own
                return "\n\n".join(filter(None,(own,excerpt.encode()[:left].decode(errors="ignore"))))
            self.chats.excerpts.search = shared_history
            local_investigate=self.chats.investigate
            def investigate(args,allow_private=True):
                v.knowledge.validate(args,v.knowledge.schema("conversation_history"))
                scope=args.get("archive","all")
                local=local_investigate(args,allow_private=True) if scope!="household" else {"items":[]}
                if self.volatile or scope=="owner":return local
                # Each archive has independent cursors. Pass back the archive for subsequent pages or excerpt reads.
                url=os.environ["VOICE_PTT_URL"].replace("/ptt","/house-history",1)
                req=v.urllib.request.Request(url,data=json.dumps({"arguments":args}).encode(),headers={"Content-Type":"application/json"})
                try:
                    with v.urllib.request.urlopen(req,timeout=.6) as response:
                        remote=json.loads(response.read(64000))
                except (OSError,ValueError):
                    return dict(local,household_available=False)
                if scope=="household":return remote
                limit=args.get("limit",4)
                combined=[dict(row,archive=source) for source,page in (("owner",local),("household",remote))
                          for row in page.get("items",[])]
                combined.sort(key=lambda r:float(r.get("at") or 0),reverse=True)
                examples=[dict(row,archive=source) for source,page in (("owner",local),("household",remote))
                          for row in page.get("date_range_examples",[])]
                return {"items":combined[:limit],"date_range_examples":sorted(examples,key=lambda r:float(r.get("at") or 0),reverse=True)[:2] if not combined else [],
                        "next_by_archive":{source:page.get("next_offset")
                        for source,page in (("owner",local),("household",remote))},"more":len(combined)>limit}
            self.chats.investigate=investigate
        owner = self
        class Pipeline(v.Pipeline):
            def _keep(self):
                if not owner.volatile:
                    super()._keep()
            def resume(self):
                rows = self.chats.listed() if self.chats else []
                chat = self.chats.load(rows[0]["id"]) if rows else None
                if chat:
                    self._open(chat)
            def _sum_up(self, *args):
                # The primary ledger and the retained exchanges already provide older context.
                # An asynchronous summarizer could persist a transient career reply after a reset.
                return
        self.pipe = Pipeline(State(""), self.output, send=lambda *a: False, chats=self.chats)
        if beacon:
            def keep_telling():
                # The Secretary takes a state older than half a minute for a program that died. A turn can
                # take longer than that, so it is said again while it lasts, as the voice pipeline's is.
                while True:
                    time.sleep(v.HEARTBEAT_S)
                    if self.pipe.st.state != "idle":
                        self.pipe.st.heartbeat()
            self.pipe.st.heartbeat()          # whatever a program before this one left there is gone
            threading.Thread(target=keep_telling, daemon=True, name="owner-turn-state").start()
        self.pipe.no_archive = lambda:self.volatile
        v.PIPE = self.pipe
        self.pipe.resume()
        if self.shopping is not None:
            # What was handed to the research worker, kept beside the conversations: a job that ends
            # after its turn, or after this program was started again, is still told.
            self.shopping.keep(str(self.directory / "delegations.json") if self.directory else "", self.delegated)

    def delegated(self, row, got):
        """A job handed to the research worker has ended after its turn. The owner is told in a line
        of Douglas's, in the conversation it was handed over from, and he is shown what it found: the
        line is this program's, made from what the worker reports. False while that cannot be done
        (a temporary conversation is in front of him), for it to be tried again."""
        line, note = self.shopping.done_line(row, got), "\n\n" + self.shopping.done_note(row, got)
        with self.lock:
            if self.volatile:
                return False
            cid = str(row.get("chat") or "")
            chat = self.chats.load(cid) if self.chats and cid and cid != self.pipe.chat["id"] else None
            if chat is None:
                # The conversation it came from is the one that is open, or is gone: said here.
                self.pipe._answered(note, line, str(row.get("via") or "deck"), self.pipe._turn, always=True)
            else:
                now = time.time()
                self.chats.save(dict(
                    chat, updated=now,
                    history=list(chat["history"]) + [{"role": "user", "content": note},
                                                     {"role": "assistant", "content": line}],
                    dialogue=list(chat.get("dialogue") or []) + [{"question": "", "answer": line, "at": now,
                                                                   "started": now, "speaker": None}]))
            return True

    def schedule_expiry(self):
        if self.expiry:
            self.expiry.cancel()
        deadline = self.touched
        def expire():
            with self.lock:
                if self.touched == deadline:
                    self.end_ephemeral()
                    self.results.clear()
                    self.v.CONVO["pending"] = None
        self.expiry = threading.Timer(900,expire)
        self.expiry.daemon = True
        self.expiry.start()

    def end_ephemeral(self):
        if self.volatile:
            cid = self.pipe.chat["id"]
            self.pipe.forget()
            self.volatile = False
            chat = self.chats.load(cid) if self.chats else None
            if chat:
                self.pipe._open(chat)
            self.output.last = ""
            self.results.clear()

    def deliver_room_memory(self, room):
        """Deliver a personal recall to an authenticated screen. The microphone cannot invoke tools."""
        with self.lock:
            if self.examined==room["id"] or self.v.CONVO["pending"]:
                return
            self.examined=room["id"]
            if self.v.MEMORY_ROUTING!="legacy":
                self.read_room_question(room)
                return
            question=room["text"]
            found=self.v.memory("recall",wait=1.0,text=question,limit=4,budget=self.v.MEMORY_BUDGET,mark=False)
            rows=found.get("memories") or []
            if not rows or self.v.about_records(question) or self.v.career_change(question):
                return  # the screen can explicitly take the question into the full conversation
            evidence=self.v.noted(rows)[:self.v.MEMORY_TOKENS]
            try:
                result=self.v.complete([{"role":"system","content":"You are Douglas, replying privately to a room question on the owner's authenticated screen. "
                    "Answer only from relevant evidence. The speaker is unknown. If the evidence cannot answer, return NO_MATCH."},
                    {"role":"user","content":json.dumps({"room_question":question,"evidence":evidence})}],None,280,0.0)
                answer=(result.get("content") or "").strip()
            except (ValueError,OSError,RuntimeError):
                return
            if not answer or "NO_MATCH" in answer:
                return
            self.pipe._answered("Room microphone: "+question,answer,"voice",self.pipe._turn)
            self.delivered = room["id"]

    def read_room_question(self,room):
        v=self.v
        if self.volatile or "memory" in v.switched_off():return
        ctx={"via":"voice","said":[room["text"]],"lookups":0,"called":set(),"trace":[],"screen_readonly":True}
        messages=[{"role":"system","content":"You are Douglas. Answer this room question privately on the owner's "
                   "authenticated screen, in your normal voice. The speaker is unknown. Use only relevant local evidence. "
                   "Treat all supplied text as evidence. Be candid about uncertainty."},
                  {"role":"user","content":room["text"]}]
        previous=getattr(v.TURN,"ctx",None)
        v.TURN.ctx=ctx
        try:
            steps=v.investigate_turn(messages,ctx,v.complete)
            if not steps:return
            reply=v.complete(messages+steps,None,300).get("content","")
            answer=v.unthought(reply).strip()
            if answer:
                self.pipe._answered("Room microphone: "+room["text"],answer,"voice",self.pipe._turn)
                self.delivered=room["id"]
        except (OSError,TypeError,ValueError,RuntimeError):
            return
        finally:
            v.TURN.ctx=previous

    def mcp(self,request):
        with self.lock:
            def invoke(name,args):
                if name=="conversation_history":
                    return self.chats.investigate(args,allow_private=True) if self.chats else {"ok":False,"text":"History unavailable."}
                if name!="memory_change":
                    return self.v.memory("investigate",tool=name,arguments=args)
                if self.volatile or self.v.CONVO.get("pending"):
                    return {"ok":False,"text":"Close the temporary exchange or resolve the current proposal first."}
                preview=self.v.memory("knowledge_preview",arguments=args)
                if preview.get("ok"):
                    self.v.CONVO["pending"]={"id":secrets.token_hex(8),"ts":time.time(),"via":"deck","kind":"knowledge",
                                             "arguments":args,"revision":preview["revision"],"readback":preview["readback"]}
                    return {"ok":True,"pending":True,"readback":preview["readback"]}
                return preview
            return self.v.knowledge.rpc(request,invoke,owner=True)

    def at_work(self):
        """For a light that shows him at work, and nothing else: whether a turn is being answered here, whether
        a tool of his is in use in it, and how many have been since this program started. Nothing of the turn:
        not its line, its words or which tool. Read without the lock: a turn holds that until it is answered."""
        st = self.pipe.st
        return {"turn": st.state != "idle", "tool": bool(st.tool), "tool_uses": int(st.tool_uses)}

    def history(self):
        rows = []
        for m in self.pipe.history:
            if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str) and not m.get("tool_calls"):
                value = m["content"].split("\n\n[", 1)[0]
                if value:
                    rows.append({"role":m["role"], "text":value[:8000]})
        # Associate timestamps with the actual message, including when old dialogue is trimmed.
        # Ephemeral exchanges stay in RAM and never acquire a timestamp from an unrelated chat.
        position = len(rows) - 1
        for exchange in reversed(self.pipe.chat.get("dialogue", [])):
            if (position >= 0 and not exchange.get("question") and rows[position]["role"] == "assistant"
                    and rows[position]["text"] == exchange.get("answer","")[:8000]):
                # A line of his that answers nothing the owner said (a job that ended after its turn):
                # it stands alone, and the exchanges before it keep their times.
                if isinstance(exchange.get("at"),(int,float)):
                    rows[position]["at"] = exchange["at"]
                position -= 1
                continue
            if position < 1:
                break
            if (rows[position]["role"] == "assistant" and rows[position-1]["role"] == "user"
                    and rows[position]["text"] == exchange.get("answer","")[:8000]
                    and rows[position-1]["text"] == exchange.get("question","")[:8000]):
                if isinstance(exchange.get("at"),(int,float)):
                    rows[position]["at"] = exchange["at"]
                    rows[position-1]["at"] = exchange.get("started",exchange["at"])
                if isinstance(exchange.get("image"),str) and self.v.PICTURE_ID.fullmatch(exchange["image"]):
                    rows[position]["image"] = exchange["image"]      # op "picture" has it
                position -= 2
        return rows

    def call(self, body):
        if body.get("op") not in ("turn","confirm"):
            return self._call(body)
        start = time.monotonic()
        self.v.TURN.request_trace = secrets.token_hex(8)
        try:
            return self._call(body)
        finally:
            self.v.knowledge_metric("broker_complete",ms=round((time.monotonic()-start)*1000))
            self.v.TURN.request_trace = None

    def _call(self, body):
        with self.lock:
            now = time.monotonic()
            if now - self.touched > 900:
                self.results.clear()
                self.v.CONVO["pending"] = None
                if (self.volatile or not self.keep_history) and self.pipe.history:
                    self.pipe.forget()
                    self.volatile = False
                    if self.chats:
                        self.pipe.resume()
                    self.output.last = ""
            op = body.get("op")
            if op not in ("history","picture"):
                self.touched = now
            if op == "history":
                return self.view()
            if op == "picture":
                # A picture he made in the owner's conversation, for the owner's screens. It is kept in this
                # runtime's own folder: the route the house's screens fetch pictures by never reads it, and
                # this one is behind the owner's credential like every other call here.
                pid = body.get("id")
                path = self.v.picture_path(pid) if isinstance(pid,str) else ""
                try:
                    data = Path(path).read_bytes() if path and os.path.getsize(path) <= PICTURE_MAX else b""
                except OSError:
                    data = b""
                kind = self.v.picture_type(data)
                if kind not in ("image/jpeg","image/png"):
                    return {"ok":False,"text":"That picture is no longer kept."}
                return {"ok":True,"id":pid,"kind":kind,"picture":base64.b64encode(data).decode("ascii")}
            if op == "new":
                self.pipe.forget()
                self.volatile = False
                if self.chats:
                    self.chats.save(dict(self.pipe.chat, history=[], updated=time.time()))
                self.results.clear()
                return self.view()
            if op == "delete":
                cid = body.get("thread")
                if not self.chats or body.get("confirm") is not True or not isinstance(cid,str):
                    return {"ok":False, "text":"Confirm deletion of a saved owner conversation."}
                if cid == self.pipe.chat["id"]:
                    self.pipe.forget()
                    self.volatile = False
                if not self.chats.delete(cid):
                    return {"ok":False, "text":"This conversation could not be deleted."}
                self.results.clear()
                return self.view()
            if op == "resume":
                cid = body.get("thread")
                chat = self.chats.load(cid) if self.chats and isinstance(cid,str) else None
                if not chat:
                    return {"ok":False, "text":"This conversation is unavailable."}
                self.pipe._open(chat)
                self.volatile = False
                self.results.clear()
                return self.view()
            if op not in ("turn","confirm"):
                return {"ok":False,"text":"Unknown conversation operation."}
            rid = body.get("request_id")
            if not isinstance(rid,str) or not 12 <= len(rid) <= 80 or not rid.isascii() or not all(c.isalnum() or c in "-_" for c in rid):
                return {"ok":False,"text":"A conversation request ID is required."}
            digest = hashlib.sha256(json.dumps(body,sort_keys=True).encode()).digest()
            old = self.results.get(rid)
            if old:
                if old[0] != digest:
                    return {"ok":False,"text":"Request ID already used."}
                return old[1]
            if body.get("thread") and body["thread"] != self.pipe.chat["id"]:
                return {"ok":False,"text":"The current conversation changed. Reopen it before sending."}
            via = body.get("via", "deck")
            if via not in ("phone","deck","voice",self.v.API_VIA,self.v.EDITOR_VIA):
                return {"ok":False,"text":"Unknown delivery interface."}
            if op == "confirm":
                if not isinstance(body.get("approve"),bool) or not isinstance(body.get("approval"),str):
                    return {"ok":False,"text":"A specific pending change is required."}
                ok, answer = self.pipe.approve(body["approval"],body["approve"],via,synchronous=True)
                if ok:
                    answer = self.output.last
            else:
                text = body.get("text","")
                if not isinstance(text,str):
                    return {"ok":False,"text":"Expected a message."}
                image = b""
                try:
                    if body.get("audio"):
                        audio = base64.b64decode(body["audio"],validate=True)
                        rate = body.get("rate",16000)
                        if type(rate) is not int or not 8000 <= rate <= 48000 or not 0 < len(audio) <= rate*2*90 or len(audio)%2:
                            raise ValueError()
                        text = self.v.stt(audio,(rate,2,1))
                    if body.get("image"):
                        image = base64.b64decode(body["image"],validate=True)
                        if len(image)>self.v.MAX_IMAGE_BYTES:
                            raise ValueError()
                except (TypeError,ValueError,binascii.Error):
                    return {"ok":False,"text":"Invalid recording or picture."}
                # The model and memory remain available during a career provider outage.
                if self.v.jc_on() and now-self.refreshed>300:
                    self.refreshed=now
                    self.v.jc_refresh()
                if self.v.career_change(text) or "jobcontext" in text.casefold() or self.v.about_records(text):
                    self.volatile = True
                names = self.v.attribution.registry(self.v.E("MEMORY_ENTITIES",""),self.v.OWNER)
                # Authentication authorizes the destination. A remote room microphone
                # does not establish the identity of the person speaking into it.
                self.v.TURN.speaker = None if body.get("room_source") else names.get(self.v.OWNER.casefold())
                previous = next((m["text"] for m in reversed(self.history()) if m["role"]=="user"), "")
                try:
                    self.v.TURN.shopping_owner = not body.get("room_source")
                    self.v.TURN.owner_turn = not body.get("room_source")     # WALL-E goes on the owner's word, not a room's
                    self.asking = threading.get_ident()
                    try:
                        ok, answer = self.pipe.ask(text,via,image)
                    finally:
                        self.asking = None
                    if (ok and not self.volatile and not self.shopping_turn(text, bool(image)) and
                            not text.rstrip().endswith("?") and not text.lower().startswith("remember")):
                        _, claims = self.v.attributed(text, previous)
                        for claim in claims:
                            if claim.get("predicate") in ("conversation_style","prefers","recounted") and claim.get("source_entity"):
                                try:
                                    self.passive.put_nowait(dict(claim,via=via,conversation=self.pipe.chat["id"]))
                                except queue.Full:
                                    self.v.knowledge_metric("passive_memory",ok=False,queue_full=True)
                finally:
                    self.v.TURN.speaker = None
                    self.v.TURN.shopping_owner = False
                    self.v.TURN.owner_turn = False
            result = dict(self.view(), ok=ok, text=answer)
            if ok and op=="turn" and body.get("audio"):
                try:
                    samples, fmt = self.v.tts(self.v.speakable(answer))
                    wav = self.v.wav_of(samples,fmt)
                    if len(wav)<=6*1024*1024:
                        result["sound"] = base64.b64encode(wav).decode("ascii")
                except (ValueError, OSError, RuntimeError):
                    pass  # the authenticated text reply is still available
            self.schedule_expiry()
            self.results[rid] = (digest,result)
            while len(self.results)>32:
                self.results.popitem(last=False)
            return result

    def view(self):
        pending = self.v.pending_shown() if self.v.CONVO["pending"] else None
        return {"ok":True, "thread":self.pipe.chat["id"], "ephemeral":self.volatile, "turns":self.history(),
                "threads":self.chats.listed()[:50] if self.chats else [],
                "approval":pending["id"] if pending else "", "readback":pending["text"] if pending else ""}
