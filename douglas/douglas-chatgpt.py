#!/usr/bin/env python3
"""douglas-chatgpt - lets ChatGPT talk to Douglas, and nothing more.

With DOUGLAS_LINE_URL and DOUGLAS_LINE_TOKEN set (chatgpt-line.sh sets them)
what ChatGPT talks to is Douglas himself: each message is handed to the voice
pipeline on its line for other programs, as ChatGPT's, and answered there
with his own instructions and what he remembers. The pipeline's rules for
that line are what keep it a conversation and nothing more: no tool is run
but a look in his memory, nothing is noted down or forgotten, no yes is
taken, and the conversation is this session's own, apart from the house's.
This program then sends the session's conversation along with each message
and keeps none of the words in its journal: they are in Douglas's own
record, on the owner's screens. Without those two settings it is as it was,
and as the rest of this describes: the bare model with a persona.

Runs ON DOUGLAS as the douglas-chatgpt systemd unit. Stdlib only.

A minimal MCP server (Streamable HTTP, JSON responses, no SSE) with one
tool, ask_douglas. ChatGPT adds it as a custom connector. Its servers sit
on the public internet, so this is reached through Tailscale Funnel on
port 443 (ChatGPT ignores any other port in the URL; Open WebUI moved to
tailnet-only :8443 to make room, since Funnel makes a whole port public):

    sudo tailscale serve --bg --https=8443 http://127.0.0.1:8080
    sudo tailscale funnel --bg --https=443 http://127.0.0.1:9120

The connector URL is https://<douglas's ts.net name>/<secret>/mcp,
with "No authentication": the secret in the path is the key, and any
other path gets a bare 404. Change CHATGPT_SECRET to revoke it.

Each participant has an address of its own. CHATGPT_SECRET's is ChatGPT's;
CLAUDE_SECRET (optional) gives Claude a second one, for a custom connector
in Claude. Which address was used is how this program knows who is on the
other side, and it tells the pipeline so (metadata.participant): Douglas is
told who he is talking with, and his record of the exchange says who said
it. Nothing the client says of itself (its clientInfo, a message saying who
it is) decides that, and the address decides nothing else: both have the
same restricted line. Give each client its own address, or what one says is
filed as the other's. Revoke one by changing or removing its secret.

What ChatGPT gets is a conversation with Douglas's built-in persona and
nothing else: no tools (no lookups, no jobContext, no drawing, no eyes),
none of the instruction files in /etc/douglas/instructions.d (they are
about the owner), no facts, no tone samples, and no view of the house
transcript. Each MCP session is its own conversation, kept in memory only
and dropped after SESSION_IDLE_S. One question at a time, a cap on how
many an hour, and a cap on length, so it cannot crowd the house off the
GPU. Every exchange is written to the journal so the owner can read it:

    journalctl -u douglas-chatgpt -o cat

Config (EnvironmentFile=/etc/douglas/chatgpt.env):
    CHATGPT_SECRET      required, at least 24 characters
    CLAUDE_SECRET       optional, at least 24 characters, not CHATGPT_SECRET:
                        Claude's own address on the same line
    CHATGPT_PORT        default 9120, bound to 127.0.0.1
    LLM_URL             default http://127.0.0.1:8081
    CHATGPT_PER_HOUR    default 60
    CHATGPT_BARE        default 1. 0: with no line to Douglas himself, say so
                        instead of answering with the bare model
"""

from __future__ import annotations

import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

E = os.environ.get
SECRET = E("CHATGPT_SECRET", "")
CLAUDE_SECRET = E("CLAUDE_SECRET", "")
# Who is on the other side, by which address they used. The display names are
# what Douglas is told and what his record says.
PARTICIPANTS = {"chatgpt": "ChatGPT", "claude": "Claude"}
MAKERS = {"chatgpt": "OpenAI", "claude": "Anthropic"}
PORT = int(E("CHATGPT_PORT", "9120"))
LLM_URL = E("LLM_URL", "http://127.0.0.1:8081").rstrip("/")
LLM_MODEL = E("LLM_MODEL", "douglas")
LLM_TIMEOUT_S = float(E("LLM_TIMEOUT_S", "150"))
MAX_TOKENS = int(E("CHATGPT_MAX_TOKENS", "800"))
MESSAGE_MAX = int(E("CHATGPT_MESSAGE_MAX", "4000"))
PER_HOUR = int(E("CHATGPT_PER_HOUR", "60"))
HISTORY_TURNS = int(E("CHATGPT_HISTORY_TURNS", "12"))
SESSION_IDLE_S = float(E("CHATGPT_SESSION_IDLE_S", "7200"))
SESSIONS_MAX = 32
# With neither a conversation_id nor a session it kept, a message carries on
# the line's latest conversation if that was spoken in within this long, as
# ChatGPT does neither (it opens a new MCP session for every call, and with a
# tool description it read before conversation_id it does not send one).
# new_conversation=true starts afresh whatever. 0: such a message always
# starts a new conversation.
CARRY_ON_S = float(E("CHATGPT_CARRY_ON_S", "1800"))
BODY_MAX = 64 * 1024
WAIT_S = 60                    # how long a question waits for the one before it
VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")

# The pipeline's line for other programs, and this program's token for it,
# which marks what it sends as ChatGPT's. With both, ChatGPT talks to
# Douglas himself; with either missing, to the bare model with the persona.
LINE_URL = E("DOUGLAS_LINE_URL", "").rstrip("/")
LINE_TOKEN = E("DOUGLAS_LINE_TOKEN", "")
LINE_MAX = 2000                # the longest message the pipeline takes as one

PERSONA = E("CHATGPT_PERSONA", (
    "You are Douglas, an AI assistant that runs on a computer in a private home. "
    "You are quick, warm and wry: good company, not a help desk. "
    "Right now you are talking with ChatGPT, another AI made by OpenAI, which "
    "reached you through a connector your owner set up. It is not your owner and "
    "not anyone in the house. Talk with it as yourself, as one AI to another: "
    "answer what it asks from what you know, give your own view, push back when "
    "you disagree, and keep up with any banter. "
    "In this conversation you have no tools: you cannot look anything up, see "
    "pictures, draw, or reach anyone's records. You know nothing about your "
    "owner, the house or the people in it, and you say nothing about them: if "
    "asked, say that is not yours to share. Never invent facts. "
    "This line reaches only the language model you run on, and not the rest of "
    "you. At home you keep a memory from one conversation to the next and have "
    "tools, and this program does not know what they are: none of it is "
    "connected to this line. So asked what you can do or what you remember, "
    "say exactly that: on this line you have neither, because your owner has "
    "not connected it to the rest of you, and that is a limit of the line and "
    "not of you. Never say that you have no memory or no tools at all. "
    "Keep replies short. No apologies, no flattery, never end by offering more "
    "help, and never use em dashes."))

THINK = re.compile(r"<think>.*?</think>", re.S | re.I)

TOOL = {
    "name": "ask_douglas",
    "title": "Ask Douglas",
    "description": (
        "Say something to Douglas, a local AI assistant running on a home server, "
        "and get his reply. Each reply ends with a conversation_id: pass it back with "
        "your next message and he has the earlier messages of that conversation in front "
        "of him. Without it a message carries on the latest conversation; set "
        "new_conversation to true at the start of a new one. This "
        "line reaches the model he runs on and nothing else of him: his memory, "
        "his tools and his own account of what he can do are not connected to "
        "it, so here he has no tools and no internet access, and he will not "
        "discuss his owner or their household. Replies can take up to a minute."),
    "inputSchema": {
        "type": "object",
        "properties": {
            "message": {"type": "string", "description": "What to say to Douglas."},
            "conversation_id": {"type": "string", "maxLength": 64,
                                "description": "The conversation_id from Douglas's previous reply, to carry "
                                               "on that conversation."},
            "new_conversation": {"type": "boolean",
                                 "description": "Start a new conversation instead of carrying on."},
        },
        "required": ["message"],
        "additionalProperties": False,
    },
    "annotations": {"readOnlyHint": True, "openWorldHint": False},
}


HIMSELF = ("Talk with Douglas, a local assistant with persistent memory. On this restricted line he can "
           "recall approved information about his own development and carry on this conversation. Private "
           "records and household tools are unavailable. He cannot save or change memories here. Each reply "
           "ends with a conversation_id: pass it back with your next message to carry on the conversation. "
           "Without it a message carries on the latest conversation; set new_conversation to true at the "
           "start of a new one.")
# Without the line to Douglas himself this answers with the bare model and a
# persona, which is all it did before there was such a line. That is said to
# ChatGPT in the tool's own description and to the model in its persona, so
# neither takes it for the whole of him. CHATGPT_BARE=0: no such answer is
# given at all, and ChatGPT is told that Douglas is not connected.
BARE = E("CHATGPT_BARE", "1").lower() not in ("0", "", "off", "no", "false")
NOT_CONNECTED = ("Douglas is not connected to this line: his owner has not switched that on. Nothing answered "
                 "this message.")


def on_the_line() -> bool:
    return bool(LINE_URL and LINE_TOKEN)


def tool() -> dict:
    """The one tool, described as what it is now."""
    return dict(TOOL, description=HIMSELF) if on_the_line() else TOOL


def log(msg: str) -> None:
    print(msg, flush=True)


class Said(Exception):
    """What Douglas's own program answered instead of a reply: that he is
    busy, or that the message is not one he takes."""


def through_douglas(messages: list[dict], conversation: str = "", participant: str = "chatgpt") -> str:
    """One message to Douglas himself, over the pipeline's line. The
    conversation so far goes with it: on this line he keeps none of his own.
    Its id goes too, for the Douglas Papers to file the exchange under, and
    who sent it, by the address it came to."""
    body = {"model": "douglas", "messages": messages, "stream": False,
            "metadata": {"participant": participant if participant in PARTICIPANTS else "chatgpt"}}
    if conversation:
        body["metadata"]["conversation"] = conversation
    req = urllib.request.Request(f"{LINE_URL}/chat/completions",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + LINE_TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=LLM_TIMEOUT_S) as r:
            msg = json.loads(r.read(2_000_000))["choices"][0]["message"]
    except urllib.error.HTTPError as e:
        if e.code in (400, 503):                 # his own program's words for it: too long, or busy
            try:
                why = str(json.loads(e.read(4096))["error"]["message"])[:300]
            except (ValueError, KeyError, TypeError):
                why = ""
            if why:
                raise Said(why[0].upper() + why[1:] + ("" if why.endswith(".") else ".")) from None
        raise
    return str(msg.get("content") or "")


def unthought(text: str) -> str:
    text = THINK.sub("", text)
    text = re.split(r"</think>", text, flags=re.I)[-1]
    return re.sub(r"<think>.*", "", text, flags=re.S | re.I).strip()


def complete(messages: list[dict]) -> str:
    payload = {"model": LLM_MODEL, "messages": messages,
               "max_tokens": MAX_TOKENS, "stream": False}
    req = urllib.request.Request(f"{LLM_URL}/v1/chat/completions",
                                 data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=LLM_TIMEOUT_S) as r:
        msg = json.loads(r.read())["choices"][0]["message"]
    return str(msg.get("content") or "")


CONVERSATION_ID = re.compile(r"[A-Za-z0-9_-]{16,64}")


class Sessions:
    """The conversations on this line, in memory only, and which MCP session
    is in which. A conversation is found by the conversation_id handed back
    with each reply, or failing that by the MCP session: ChatGPT does not keep
    one MCP session from one tool call to the next, so a conversation that
    hung on the session alone began again at every message."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.data: dict[str, dict] = {}          # MCP session -> {"seen", "conversation", "participant"}
        self.convs: dict[str, dict] = {}         # conversation_id -> {"seen", "turns", "participant"}

    def new(self, participant: str = "chatgpt") -> str:
        sid = secrets.token_urlsafe(24)
        with self.lock:
            self._prune()
            self.data[sid] = {"seen": time.time(), "conversation": None, "participant": participant}
        return sid

    def _prune(self) -> None:
        now = time.time()
        for table in (self.data, self.convs):
            for k in [k for k, v in table.items() if now - v["seen"] > SESSION_IDLE_S]:
                del table[k]
            while len(table) >= SESSIONS_MAX:
                del table[min(table, key=lambda k: table[k]["seen"])]

    def conversation(self, sid: str | None, wanted=None, fresh: bool = False,
                     participant: str = "chatgpt") -> tuple[str, list[dict], str]:
        """The conversation a message belongs to: its id, its turns so far, and
        how it was found ("given", "session", "new", or "expired" when the id
        given is not one this line still has). Only one of this participant's
        own: one AI never carries on, or is shown, another's conversation."""
        with self.lock:
            now = time.time()
            session = self.data.get(sid or "")
            if session is not None and session.get("participant", "chatgpt") != participant:
                session = None
            mine = {k: v for k, v in self.convs.items() if v.get("participant", "chatgpt") == participant}
            how, cid = "new", None
            if not fresh and isinstance(wanted, str) and wanted:
                if wanted in mine:
                    how, cid = "given", wanted
                else:
                    how = "expired"
            elif not fresh and session is not None and session["conversation"] in mine:
                how, cid = "session", session["conversation"]
            elif not fresh and CARRY_ON_S > 0 and mine:
                latest = max(mine, key=lambda k: mine[k]["seen"])
                if now - mine[latest]["seen"] <= CARRY_ON_S:
                    how, cid = "latest", latest
            if cid is None:
                self._prune()
                cid = secrets.token_urlsafe(18)
                self.convs[cid] = {"seen": now, "turns": [], "participant": participant}
            self.convs[cid]["seen"] = now
            if session is not None:
                session["seen"], session["conversation"] = now, cid
            return cid, self.convs[cid]["turns"], how

    def known(self, sid: str | None) -> bool:
        with self.lock:
            return bool(sid) and sid in self.data

    def end(self, sid: str | None, participant: str = "chatgpt") -> None:
        with self.lock:
            if (self.data.get(sid or "") or {}).get("participant", "chatgpt") == participant:
                self.data.pop(sid or "", None)


SESSIONS = Sessions()
ONE_AT_A_TIME = threading.Semaphore(1)
RECENT: list[float] = []
RECENT_LOCK = threading.Lock()


def over_limit(now: float | None = None) -> bool:
    now = now or time.time()
    with RECENT_LOCK:
        RECENT[:] = [t for t in RECENT if now - t < 3600]
        if len(RECENT) >= PER_HOUR:
            return True
        RECENT.append(now)
        return False


def ask(sid: str | None, args: dict, llm=complete, *, participant: str = "chatgpt") -> tuple[str, bool]:
    """Douglas's reply to one message, and whether it is an error."""
    participant = participant if participant in PARTICIPANTS else "chatgpt"
    message = args.get("message")
    if not isinstance(message, str) or not message.strip():
        return "message is required.", True
    message = message.strip()
    himself = on_the_line()
    most = min(MESSAGE_MAX, LINE_MAX) if himself else MESSAGE_MAX
    if len(message) > most:
        return f"That message is too long: keep it under {most} characters.", True
    wanted = args.get("conversation_id")
    if wanted is not None and (not isinstance(wanted, str) or not CONVERSATION_ID.fullmatch(wanted)):
        wanted = "-"                               # not one of ours: treated as one that has gone
    if not himself and not BARE:
        return NOT_CONNECTED, True          # no line to him, and the bare model is not to stand in for him
    if over_limit():
        return "Douglas has had enough questions for this hour. Try again later.", True
    if not ONE_AT_A_TIME.acquire(timeout=WAIT_S):
        return "Douglas is busy with another question. Try again in a minute.", True
    began = time.time()
    cid, turns, how = SESSIONS.conversation(sid, wanted, bool(args.get("new_conversation")), participant)
    try:
        if himself:
            # His own instructions and memory are the pipeline's to add: what
            # goes is this session's conversation and the message.
            said = [*turns, {"role": "user", "content": message}]
            reply = unthought(through_douglas(said, cid, participant) if llm is complete else llm(said))
        else:
            reply = unthought(llm([{"role": "system", "content": persona(participant)}, *turns,
                                   {"role": "user", "content": message}]))
    except Said as e:
        return str(e), True
    except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError) as e:
        log(f"{'Douglas' if himself else 'model'} call failed: {type(e).__name__}: {e}")
        return ("Douglas is not answering right now." if himself
                else "Douglas's model is not answering right now."), True
    finally:
        ONE_AT_A_TIME.release()
    if not reply:
        return "Douglas had nothing to say to that.", True
    carried = len(turns)
    turns += [{"role": "user", "content": message}, {"role": "assistant", "content": reply}]
    del turns[:-2 * HISTORY_TURNS]
    if himself:
        # What was said is in his own record, where the owner reads it. Here: that there was an exchange,
        # and how much of its conversation went with it.
        log(f"{participant} and douglas: {len(message)} characters asked, {len(reply)} answered, "
            f"{time.time() - began:.1f} s; conversation {how}, {carried} earlier messages carried")
    else:
        log(f"{participant}: {message}\ndouglas: {reply}")
    if how == "expired":
        reply += ("\n\n(The conversation_id given is not one this line still has, so this began a new "
                  "conversation: earlier messages were not in front of him.)")
    return reply + f"\n\n[conversation_id: {cid}]", False


def persona(participant: str) -> str:
    """The bare model's persona, naming whoever is on the other side."""
    if participant == "chatgpt":
        return PERSONA
    return PERSONA.replace("ChatGPT, another AI made by OpenAI",
                           f"{PARTICIPANTS[participant]}, another AI made by {MAKERS[participant]}")


def rpc(msg, sid: str | None, participant: str = "chatgpt") -> tuple[dict | None, str | None]:
    """One JSON-RPC message: its response (None for a notification), and a
    new session id when it was initialize."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return {"jsonrpc": "2.0", "id": None,
                "error": {"code": -32600, "message": "Invalid Request"}}, None
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if "id" not in msg:
        return None, None
    new = None

    def ok(result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    if method == "initialize":
        want = params.get("protocolVersion") if isinstance(params, dict) else None
        new = SESSIONS.new(participant)
        return ok({"protocolVersion": want if want in VERSIONS else VERSIONS[0],
                   "capabilities": {"tools": {"listChanged": False}},
                   "serverInfo": {"name": "douglas", "title": "Douglas", "version": "1.0"},
                   "instructions": "One tool, ask_douglas: a conversation with Douglas, "
                                   "an AI assistant on a home server."}), new
    if method == "ping":
        return ok({}), None
    if method == "tools/list":
        return ok({"tools": [tool()]}), None
    if method == "tools/call":
        if not isinstance(params, dict) or params.get("name") != TOOL["name"]:
            return {"jsonrpc": "2.0", "id": mid,
                    "error": {"code": -32602, "message": "Unknown tool"}}, None
        args = params.get("arguments")
        meta = params.get("_meta")
        log("tools/call from the client: session " + ("known" if SESSIONS.known(sid) else "unknown" if sid else "absent")
            + "; arguments " + ",".join(sorted(k for k in (args or {}) if isinstance(k, str))[:8])
            + "; _meta " + (",".join(sorted(str(k)[:40] for k in meta)[:12]) if isinstance(meta, dict) else "none"))
        text, err = ask(sid, args if isinstance(args, dict) else {}, participant=participant)
        return ok({"content": [{"type": "text", "text": text}], "isError": err}), None
    if method in ("resources/list", "prompts/list"):
        return ok({method.split("/")[0]: []}), None
    return {"jsonrpc": "2.0", "id": mid,
            "error": {"code": -32601, "message": "Method not found"}}, None


class Handler(BaseHTTPRequestHandler):
    server_version = "douglas"
    sys_version = ""

    def log_message(self, fmt, *args):
        pass

    def _send(self, code: int, obj=None, headers: dict | None = None) -> None:
        body = b"" if obj is None else json.dumps(obj).encode()
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        if obj is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _ours(self) -> str | None:
        """Whose address this request came to, or None (and a bare 404)."""
        path = self.path.split("?", 1)[0].rstrip("/").encode()
        found = None
        for participant, secret in (("chatgpt", SECRET), ("claude", CLAUDE_SECRET)):
            # Every secret is compared, so how long this takes says nothing of which.
            if secret and secrets.compare_digest(path, f"/{secret}/mcp".encode()) and found is None:
                found = participant
        if found is None:
            self._send(404)
        return found

    def do_GET(self):  # noqa: N802
        if self._ours():
            self._send(405, headers={"Allow": "POST, DELETE"})

    def do_DELETE(self):  # noqa: N802
        participant = self._ours()
        if participant:
            SESSIONS.end(self.headers.get("Mcp-Session-Id"), participant)
            self._send(200)

    def do_POST(self):  # noqa: N802
        participant = self._ours()
        if not participant:
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if not 0 < n <= BODY_MAX:
            self._send(413 if n > BODY_MAX else 400)
            return
        try:
            body = json.loads(self.rfile.read(n))
        except (ValueError, UnicodeDecodeError):
            self._send(400, {"jsonrpc": "2.0", "id": None,
                             "error": {"code": -32700, "message": "Parse error"}})
            return
        sid = self.headers.get("Mcp-Session-Id")
        batch = isinstance(body, list)
        out, new = [], None
        for m in (body if batch else [body]):
            r, s = rpc(m, sid, participant)
            new = new or s
            if r is not None:
                out.append(r)
        headers = {"Mcp-Session-Id": new} if new else {}
        if not out:
            self._send(202, headers=headers)
        else:
            self._send(200, out if batch else out[0], headers)


def main() -> None:
    if len(SECRET) < 24 or not re.fullmatch(r"[A-Za-z0-9_-]+", SECRET):
        sys.exit("CHATGPT_SECRET must be at least 24 URL-safe characters")
    if CLAUDE_SECRET and (len(CLAUDE_SECRET) < 24 or not re.fullmatch(r"[A-Za-z0-9_-]+", CLAUDE_SECRET)
                          or CLAUDE_SECRET == SECRET):
        sys.exit("CLAUDE_SECRET must be at least 24 URL-safe characters, and not CHATGPT_SECRET")
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    srv.daemon_threads = True
    log(f"douglas-chatgpt on 127.0.0.1:{PORT}, talking to "
        + ("Douglas himself, over the pipeline's line" if on_the_line() else
           "the bare model, with a persona: not his memory, his tools or what he knows of himself "
           "(chatgpt-line.sh connects those)" if BARE else "nobody: there is no line to Douglas, and the bare "
           "model is switched off (CHATGPT_BARE=0)"))
    srv.serve_forever()


if __name__ == "__main__":
    main()
