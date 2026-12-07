#!/usr/bin/env python3
"""douglas_compute - what douglas-compute decides, with nothing else in it.

Loaded from beside douglas-compute.py. No sockets, no files, no clock of its
own: every function here is given what it needs and answers, so that the
rules can be read in one place and tested without a service.

    choose()      where a waiting job goes now: the card, Douglas's own CPU,
                  nowhere yet, or nowhere at all
    settle()      what becomes of a job after one attempt at it
    CardView      what is known of the card just now, and for how long it
                  has not been usable
    Registry      the workers that have been found. One machine is one
                  worker, whichever system it is in and whichever of its
                  addresses answered
    peers()       the machines `tailscale status --json` lists
    prove()       whether an answer to /hello came from something that holds
                  the token
    wav_from()    the rest of a WAV from a point in it, for picking a job up
                  where its last attempt left off
"""
import hashlib
import hmac
import io
import ipaddress
import re
import wave

V = 1                                  # the worker contract this speaks (gpu/douglas-gpu.py)
WORKER = "douglas-gpu"
PRIORITIES = ("interactive", "background")
STATES = ("queued", "running", "done", "failed", "cancelled")
FINAL = ("done", "failed", "cancelled")
JOB_ID = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
# Kinds whose answer is pieces in order with times, and whose input is a WAV:
# an attempt that ended early is picked up from the end of its last piece.
RESUMABLE = ("transcribe",)
# What /health has to carry for it to be read here. The same under both
# systems, because it is the same program under both.
HEALTH_KEYS = ("v", "worker", "machine", "os", "boot", "card", "engines", "lane", "face", "job", "thresholds")
# Reasons the worker gives that are no fault of the job's or the card's.
ASIDE = ("hold", "face", "yield", "foreign", "shut", "listening", "preempted", "busy")


# ── proof ────────────────────────────────────────────────────────────────

def proof(token: str, nonce: str, machine: str, os_name: str, boot: str) -> str:
    msg = f"{WORKER}|{V}|{nonce}|{machine}|{os_name}|{boot}".encode()
    return hmac.new(token.encode(), msg, hashlib.sha256).hexdigest()


def prove(hello, nonce: str, tokens) -> tuple:
    """Did this answer to /hello come from a worker that holds one of our
    tokens? (which token, "") if so, ("", why not) otherwise. The token is
    never sent to find out."""
    if not isinstance(hello, dict) or hello.get("worker") != WORKER:
        return "", "not a worker"
    if hello.get("v") != V:
        return "", f"speaks version {hello.get('v')!r}, not {V}"
    machine, os_name, boot = (str(hello.get(k) or "") for k in ("machine", "os", "boot"))
    if not machine or not boot:
        return "", "did not say which machine it is"
    said = str(hello.get("proof") or "")
    for token in tokens:
        if token and hmac.compare_digest(said, proof(token, nonce, machine, os_name, boot)):
            return token, ""
    return "", "did not prove the token"


def contract(health) -> str:
    """What is wrong with a /health answer, or nothing."""
    if not isinstance(health, dict):
        return "not an answer"
    if health.get("worker") != WORKER or health.get("v") != V:
        return "another version"
    missing = [k for k in HEALTH_KEYS if k not in health]
    return ("missing " + ", ".join(missing)) if missing else ""


# ── the tailnet ──────────────────────────────────────────────────────────

TAILNET = [ipaddress.ip_network(n) for n in ("100.64.0.0/10", "fd7a:115c:a1e0::/48")]


def peers(status) -> list:
    """The other machines in `tailscale status --json` that could be the
    workstation: online, and running Windows or Linux. Each as
    {"name", "os", "addr"}, with the IPv4 address where there is one."""
    out = []
    if not isinstance(status, dict):
        return out
    for p in (status.get("Peer") or {}).values():
        if not isinstance(p, dict) or not p.get("Online"):
            continue
        os_name = str(p.get("OS") or "").lower()
        if os_name not in ("windows", "linux"):
            continue
        addrs = [a for a in (p.get("TailscaleIPs") or []) if isinstance(a, str)]
        addr = next((a for a in addrs if ":" not in a), addrs[0] if addrs else "")
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            continue
        if not any(ip.version == n.version and ip in n for n in TAILNET):
            continue
        name = str(p.get("HostName") or p.get("DNSName") or addr)[:60]
        out.append({"name": name, "os": os_name, "addr": addr})
    return sorted(out, key=lambda p: p["name"])


def url_for(addr: str, port: int) -> str:
    return f"http://[{addr}]:{port}" if ":" in addr else f"http://{addr}:{port}"


# ── the workers ──────────────────────────────────────────────────────────

class Registry:
    """The workers that have been found, by machine. A machine has one row
    whichever system it is in: its addresses are all kept, and the one that
    answered last is the one that is asked."""

    def __init__(self):
        self.workers = {}                          # machine -> row

    def heard(self, url: str, hello: dict, token: str, now: float) -> list:
        """A proven answer to /hello from this address. Returns what
        happened, for the history: ("found" | "os_change" | "restart" |
        "moved", detail)."""
        machine = str(hello["machine"])
        os_name, boot, name = str(hello.get("os") or ""), str(hello["boot"]), str(hello.get("name") or "")[:60]
        w, events = self.workers.get(machine), []
        if w is None:
            w = self.workers[machine] = {
                "machine": machine, "name": name, "os": os_name, "boot": boot, "url": url, "token": token,
                "urls": {url: os_name}, "first_seen": now, "last_seen": now, "present": True,
                "away_since": None, "changes": 0, "last_change": None, "names": {os_name: name}}
            events.append(("found", f"{name or machine} ({os_name})"))
            return events
        was_os, was_boot, was_url = w["os"], w["boot"], w["url"]
        if os_name != was_os:
            w["changes"] += 1
            w["last_change"] = {"at": now, "from": was_os, "to": os_name,
                                "away_s": round(now - w["away_since"], 1) if w["away_since"] else 0.0}
            events.append(("os_change", f"{was_os} to {os_name}"))
        elif boot != was_boot:
            events.append(("restart", os_name))
        elif url != was_url and w["present"]:
            events.append(("moved", "another address answers as the same machine"))
        w.update({"os": os_name, "boot": boot, "url": url, "token": token, "name": name or w["name"],
                  "last_seen": now, "present": True, "away_since": None})
        w["urls"][url] = os_name
        w["names"][os_name] = name or w["names"].get(os_name, "")
        return events

    def lost(self, machine: str, now: float) -> bool:
        """It did not answer. True the first time."""
        w = self.workers.get(machine)
        if w is None or not w["present"]:
            return False
        w["present"], w["away_since"] = False, now
        return True

    def one(self):
        """The worker to use: the one that is there, the one seen last if
        there is more than one; or the one seen last if none is there."""
        rows = sorted(self.workers.values(), key=lambda w: (w["present"], w["last_seen"]), reverse=True)
        return rows[0] if rows else None

    def known_urls(self) -> list:
        return [u for w in self.workers.values() for u in w["urls"]]


class CardView:
    """What is known of the card for each kind of work, and for how long it
    has not been usable: the clock a waiting job is given up to the CPU by.

    Two things stop that clock being at nought. What the worker says of
    itself (away, or the kind not available), which is over as soon as it
    says otherwise. And what it did with our work (refused it, or took it
    and gave it back with nothing done), which is over only when a job gets
    somewhere: a worker that says yes and then no, over and over, is not
    usable however it describes itself."""

    def __init__(self, now: float):
        self.present = False
        self.kinds = {}                            # kind -> the worker's last word on it
        self.known = set()                         # kinds the card has ever offered
        self.bad_since = {}                        # kind -> since when it says it is not usable
        self.why = {}
        self.turned = {}                           # kind -> (since when our work is turned away, why, last time)
        self.began = now
        self.busy = ""                             # the rank of our job on it, if there is one

    def feed(self, now: float, present: bool, capabilities=None) -> None:
        """What the worker last said of itself, or that it did not answer."""
        self.present = present
        kinds = (capabilities or {}).get("kinds") if present else None
        self.kinds = kinds if isinstance(kinds, dict) else {}
        self.known |= set(self.kinds)
        for kind in self.known | set(self.bad_since):
            c = self.kinds.get(kind) or {}
            why = "" if c.get("available") else ("away" if not present else str(c.get("why") or "not offered"))
            if why:
                self.bad_since.setdefault(kind, now)
                self.why[kind] = why
            else:
                self.bad_since.pop(kind, None)
                self.why.pop(kind, None)

    def away(self, now: float) -> None:
        self.feed(now, False)

    def turned_away(self, kind: str, now: float, why: str, gap_s: float = 60.0) -> None:
        """Our work was refused, or taken and given back with nothing done.
        One after another they are one stretch, counted from the first; one
        long after the last begins a new stretch."""
        first, _, last = self.turned.get(kind, (now, "", now))
        if now - last > gap_s:
            first = now
        self.turned[kind] = (first, why, now)

    def got_somewhere(self, kind: str) -> None:
        """A piece of an answer came back: the card is doing our work."""
        self.turned.pop(kind, None)

    def usable(self, kind: str, priority: str) -> tuple:
        """(may a job of this kind and rank be sent now, why not)."""
        if not self.present:
            return False, "away"
        why = self.why.get(kind, "" if kind in self.kinds else "no engine")
        if why == "listening" and priority == "interactive":
            why = ""                               # the pause after a job keeps background work out, not this
        if not why and self.busy == "interactive":
            why = "busy"
        if not why and self.busy == "background" and priority == "background":
            why = "busy"
        return not why, why

    def reason(self, kind: str) -> str:
        """Why the card is not doing this kind, in the worker's word."""
        if not self.present:
            return "away"
        return self.why.get(kind) or (self.turned.get(kind) or ("", ""))[1] or (
            "" if kind in self.kinds else "no engine")

    def bad_for(self, kind: str, now: float) -> float:
        """Seconds since the card could last have been given this kind. A
        card that has never been seen has been away since this began."""
        since = []
        if kind in self.bad_since:
            since.append(self.bad_since[kind])
        elif not self.present or kind not in self.kinds:
            since.append(self.began)
        if kind in self.turned:
            since.append(self.turned[kind][0])
        return now - min(since) if since else 0.0


# ── where a job goes ─────────────────────────────────────────────────────

def choose(job: dict, card: CardView, now: float, cfg: dict) -> tuple:
    """Where a waiting job goes now: ("gpu", ""), ("cpu", why the card is
    not doing it), ("wait", why) or ("fail", why).

    A private job never leaves this machine. Work someone is waiting for is
    never kept waiting for the card: it is sent there if the card will have
    it this moment, and done here otherwise. Background work waits for the
    card for as long as the card has been unusable for less than wait_s."""
    kind, rank = job["kind"], job["priority"]
    on_cpu = kind in cfg["cpu_kinds"] and job["cpu_tries"] < cfg["cpu_tries"]
    card_kind = kind in card.known or kind in cfg.get("gpu_kinds", ())
    if job["local_only"]:
        return ("cpu", "private") if on_cpu else ("fail", _spent(job, cfg, "private, and no engine for it here"))
    if not cfg["card_on"]:
        on_gpu, never = False, "the card is switched off here"
    elif job["gpu_tries"] >= cfg["gpu_tries"]:
        on_gpu, never = False, f"the card failed it {job['gpu_tries']} times"
    elif not card_kind and card.present:
        on_gpu, never = False, "no engine on the card"
    else:
        on_gpu, never = True, ""
    if not on_gpu:
        return ("cpu", never) if on_cpu else ("fail", _spent(job, cfg, never))
    ok, why = card.usable(kind, rank)
    turned = card.turned.get(kind)
    if ok and turned and now - turned[2] < cfg["probe_s"]:
        # It says yes and has just said no to our work: not asked again yet.
        if on_cpu and (rank == "interactive" or card.bad_for(kind, now) >= cfg["wait_s"]):
            return "cpu", turned[1]
        if rank == "background" or not on_cpu:
            return "wait", turned[1]
    if ok:
        return "gpu", ""
    if why == "busy" and rank == "background":
        return "wait", "behind another job"        # our own work on the card: not a reason to leave it
    if rank == "interactive":
        if on_cpu:
            return "cpu", why
    elif on_cpu and card.bad_for(kind, now) >= cfg["wait_s"]:
        return "cpu", why
    if not on_cpu and now - job["submitted"] >= cfg["give_up_s"]:
        return "fail", f"the card would not have it ({why}) and it cannot be done here"
    return "wait", why


def _spent(job: dict, cfg: dict, why: str) -> str:
    if job["kind"] not in cfg["cpu_kinds"]:
        return why + "; no engine for it here"
    return why + f"; failed here {job['cpu_tries']} times"


def settle(job: dict, lane: str, outcome: dict, now: float, cfg: dict) -> dict:
    """What an attempt changes: the fields of the job to set. `outcome` is
    the last word of the attempt: {"t": done | failed | gave_up | cancelled
    | refused | lost, "why": .., "retry": bool}. A job that goes back to
    waiting keeps what it has done; choose() decides where it goes next and
    whether it has anywhere left to go."""
    t, why = outcome.get("t"), str(outcome.get("why") or "")[:200]
    if t == "done":
        return {"state": "done", "finished": now, "why": ""}
    if job.get("cancel"):
        return {"state": "cancelled", "finished": now, "why": "cancelled"}
    back = {"state": "queued", "why": why}
    if lane == "gpu":
        soon = now if job["priority"] == "interactive" else None   # someone is waiting: looked at again at once
        if t == "refused":
            back["not_before"] = soon or now + min(10.0, max(1.0, float(outcome.get("retry_after") or 2.0)))
        elif t == "gave_up" or (t == "cancelled" and why in ASIDE):
            back.update(not_before=soon or now + 2.0, handbacks=job["handbacks"] + 1)
        elif t == "failed" and not outcome.get("retry"):
            # The engine said no to the work itself. Not tried there again;
            # tried here once, in case it was the card's doing.
            back.update(gpu_tries=max(cfg["gpu_tries"], job["gpu_tries"] + 1), not_before=now)
        else:                                      # lost, an engine that died, cancelled under us
            back.update(gpu_tries=job["gpu_tries"] + 1, not_before=now + cfg.get("retry_s", 5.0),
                        why=why or "the worker went away")
    else:
        if t == "gave_up":
            back.update(not_before=now + 1.0, handbacks=job["handbacks"] + 1)
        elif t == "failed" and not outcome.get("retry"):
            # The engine here said no to the work itself: asking again changes nothing.
            back.update(cpu_tries=max(cfg["cpu_tries"], job["cpu_tries"] + 1), not_before=now)
        else:
            back.update(cpu_tries=job["cpu_tries"] + 1, not_before=now + cfg.get("retry_s", 5.0),
                        why=why or "the engine here ended")
    return back


def order(jobs: list) -> list:
    """Waiting jobs in the order they are looked at: work someone is waiting
    for first, then the oldest."""
    return sorted(jobs, key=lambda j: (j["priority"] != "interactive", j["submitted"], j["id"]))


# ── sound ────────────────────────────────────────────────────────────────

def wav_info(data: bytes) -> tuple:
    """(seconds, rate) of a WAV, or ValueError."""
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            rate, n = w.getframerate(), w.getnframes()
            if w.getsampwidth() != 2 or w.getnchannels() not in (1, 2) or not 8000 <= rate <= 48000 or n == 0:
                raise ValueError("16-bit PCM, mono or stereo, 8-48 kHz, and not empty")
    except (wave.Error, EOFError) as e:
        raise ValueError(f"not a WAV ({e})") from None
    return n / rate, rate


def wav_from(data: bytes, start_s: float) -> tuple:
    """The WAV from start_s on, as a WAV of its own, and the second it
    really starts at (a whole frame). What is left may be nothing: then
    (b"", start)."""
    with wave.open(io.BytesIO(data), "rb") as w:
        rate, n = w.getframerate(), w.getnframes()
        first = max(0, min(n, int(round(start_s * rate))))
        if first == 0:
            return data, 0.0
        if first >= n:
            return b"", n / rate
        w.setpos(first)
        frames = w.readframes(n - first)
        out = io.BytesIO()
        with wave.open(out, "wb") as o:
            o.setnchannels(w.getnchannels())
            o.setsampwidth(w.getsampwidth())
            o.setframerate(rate)
            o.writeframes(frames)
    return out.getvalue(), first / rate


def shifted(seg: dict, offset: float) -> dict:
    """A piece of an answer with its times moved to where they are in the
    whole input, the attempt having been given only the rest of it."""
    if not offset:
        return seg
    out = dict(seg)
    for k in ("start", "end"):
        if isinstance(out.get(k), (int, float)):
            out[k] = round(out[k] + offset, 3)
    if isinstance(out.get("words"), list):
        out["words"] = [dict(w, **{k: round(w[k] + offset, 3) for k in ("s", "e")
                                   if isinstance(w.get(k), (int, float))}) for w in out["words"]
                        if isinstance(w, dict)]
    return out


def progress(job: dict):
    """How far through it is, 0 to 1, where that can be said."""
    total = job.get("audio_s")
    if job.get("state") == "done":
        return 1.0
    if not total:
        return None
    return round(max(0.0, min(1.0, (job.get("done_s") or 0.0) / total)), 3)
