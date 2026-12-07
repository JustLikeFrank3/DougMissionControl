#!/usr/bin/env python3
"""douglas_secretary - the rules of a recorded meeting, by themselves.

Nothing here opens a file, a socket or a clock. douglas-secretary.py loads
this from beside itself and does what it says; the tests ask it directly.

A session's times are seconds from its start, by the clock on the wall: a
pause, or sound that never arrived, is a hole, and nothing after a hole is
moved up to close it. A piece of sound is 16 kHz, 16-bit, mono, and its
length is its bytes: nobody is asked how long it was.
"""
import array
import json
import re
import struct
import sys

RATE = 16000                       # samples a second, of everything kept
SESSION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{5,39}$")
SCOPES = ("phone", "house")        # whose microphone: the device that asked, or DougVoice's
LIVE = ("recording", "paused")     # a meeting is still a meeting while it is paused
JOIN_S = 0.25                      # a piece that begins this close to the last one's end follows it
SLACK_S = 3.0                      # a hole this much longer than its pause is sound that went missing


def seconds(nbytes: int, rate: int = RATE) -> float:
    return nbytes / (2 * rate)


def piece_fault(nbytes: int, most_s: float, rate: int = RATE) -> str:
    """Why a piece is not one, or ''."""
    if nbytes <= 0:
        return "empty"
    if nbytes % 2:
        return "odd"                               # half a sample: it was cut short
    if seconds(nbytes, rate) > most_s:
        return "too long"
    return ""


def place(ends, t0, elapsed: float) -> float:
    """Where on the timeline a piece begins. `ends` is where the last one
    ended (None: this is the first), `t0` what the sender says, `elapsed`
    how long the session has been going by the service's own clock. A piece
    never overlaps the one before it and never begins in the future."""
    try:
        t0 = None if t0 is None else float(t0)
    except (TypeError, ValueError):
        t0 = None
    if t0 is None or t0 != t0 or t0 < 0:           # not said, or not a number
        t0 = 0.0 if ends is None else ends
    t0 = min(t0, max(elapsed, 0.0))
    if ends is not None and t0 - ends <= JOIN_S:
        return ends
    return t0


def point(at, elapsed: float) -> float:
    """When something was pressed: as the device says, if that is a time
    the session has had, else by the service's clock."""
    try:
        at = float(at)
    except (TypeError, ValueError):
        return round(max(elapsed, 0.0), 2)
    if at != at or at < 0 or at > elapsed + 1:
        return round(max(elapsed, 0.0), 2)
    return round(at, 2)


def paused(events: list, end: float) -> list:
    """The stretches a session was paused for, as (from, to)."""
    out, since = [], None
    for e in sorted(events, key=lambda e: e["at"]):
        if e["kind"] == "pause" and since is None:
            since = e["at"]
        elif e["kind"] == "resume" and since is not None:
            out.append((since, max(since, e["at"])))
            since = None
    if since is not None:
        out.append((since, max(since, end)))
    return out


def gaps(pieces: list, events: list, end: float) -> list:
    """Sound that should be there and is not: holes between pieces that no
    pause accounts for. Before the first piece and after the last is not a
    hole: nothing is known to be missing there."""
    stretches, out, last = paused(events, end), [], None
    for p in pieces:
        if last is not None and p["t0"] - last > JOIN_S:
            a, b = last, p["t0"]
            covered = sum(max(0.0, min(b, y) - max(a, x)) for x, y in stretches)
            if b - a - covered > SLACK_S:
                out.append({"at": round(a, 2), "len": round(b - a - covered, 2)})
        last = p["t0"] + p["dur"]
    return out


def timeline(pieces: list, events: list, end: float) -> list:
    """What happened, in order: pauses with their lengths, bookmarks, gaps."""
    out = [{"at": round(a, 2), "kind": "pause", "len": round(b - a, 2)} for a, b in paused(events, end)]
    out += [{"at": round(e["at"], 2), "kind": "bookmark", "note": e.get("note") or ""}
            for e in events if e["kind"] == "bookmark"]
    out += [dict(g, kind="gap") for g in gaps(pieces, events, end)]
    return sorted(out, key=lambda e: (e["at"], e["kind"]))


def runs(pieces: list, rate: int = RATE) -> list:
    """Pieces that follow one another without a hole, as one stretch each:
    where it begins on the timeline, its first piece, how many, how long."""
    out = []
    for p in pieces:
        if out and abs(p["t0"] - (out[-1]["t0"] + out[-1]["samples"] / rate)) <= JOIN_S:
            out[-1]["pieces"] += 1
            out[-1]["samples"] += p["bytes"] // 2
        else:
            out.append({"t0": p["t0"], "first": p["n"], "pieces": 1, "samples": p["bytes"] // 2})
    return out


def quietest(pcm: bytes, rate: int = RATE, win_s: float = 0.3, hop_s: float = 0.02) -> int:
    """The sample, in this stretch, at the middle of its quietest third of a
    second: where to cut so that no word is cut. By energy and nothing
    cleverer. Of two as quiet, the later, so that what is cut off is as long
    as it may be."""
    a = array.array("h")
    a.frombytes(pcm[:len(pcm) & ~1])
    if sys.byteorder == "big":
        a.byteswap()
    hop = max(1, int(hop_s * rate))
    n, w = len(a) // hop, max(1, round(win_s / hop_s))
    if n <= w:
        return len(a)
    energy = [sum(x * x for x in a[i * hop:(i + 1) * hop]) for i in range(n)]
    run = sum(energy[:w])
    best, at = run, 0
    for i in range(1, n - w + 1):
        run += energy[i + w - 1] - energy[i - 1]
        if run <= best:
            best, at = run, i
    return at * hop + (w * hop) // 2


def spans(total: int, most_s: float, look_s: float, quiet, rate: int = RATE) -> list:
    """A stretch of `total` samples as spans of at most `most_s`, each cut
    where `quiet(lo, hi)` says the quietest sample between two is. Looked
    for in the last `look_s` of what a span may hold."""
    most = max(rate, int(most_s * rate))
    look = min(max(1, int(look_s * rate)), most - 1)
    out, at = [], 0
    while total - at > most:
        hi = at + most
        cut = min(max(int(quiet(hi - look, hi)), hi - look + 1), hi)
        out.append((at, cut))
        at = cut
    if total > at:
        out.append((at, total))
    return out


def wav(pcm: bytes, rate: int = RATE) -> bytes:
    """Mono 16-bit PCM with the header a recogniser wants in front of it."""
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt "
            + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) + b"data" + struct.pack("<I", len(pcm)) + pcm)


def lifted(seg: dict, base: float) -> dict:
    """A segment as the recogniser gave it, timed from the start of its
    span, put where it belongs on the session's timeline."""
    out = {"t0": round(float(seg.get("start") or 0) + base, 2), "t1": round(float(seg.get("end") or 0) + base, 2),
           "text": str(seg.get("text") or "").strip(), "words": []}
    for w in seg.get("words") or []:
        try:
            out["words"].append({"s": round(float(w["s"]) + base, 2), "e": round(float(w["e"]) + base, 2),
                                 "w": str(w["w"])})
        except (KeyError, TypeError, ValueError):
            pass
    return out


def stamp(t: float) -> str:
    """12:07, or 1:02:07 past the hour."""
    t = int(max(0, t))
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60:02d}:{t % 60:02d}"


def settled(s: dict, now: float, settle_s: float, await_s: float) -> bool:
    """Is all of a stopped session's sound here? Yes when the device said
    how many pieces there were and they have come. If it said and they
    have not, they are on a device that cannot reach the house, and are
    waited for for `await_s` since the last one. If it never said, for
    `settle_s`: nothing is known to be missing."""
    if s["state"] != "stopped":
        return False
    quiet = now - max(s["last"] or 0, s["stopped"] or 0)
    if s["expects"] is None:
        return quiet >= settle_s
    return s["next"] >= s["expects"] or quiet >= await_s


def due(s: dict, now: float, cfg: dict) -> str:
    """What of a session has had its time: 'all', 'audio' or ''. `cfg`:
    keep_d (the session, from when it stopped), keep_audio_d (its sound,
    from when the transcript was made), drop_audio (its sound goes as soon
    as the whole of it is transcribed). 0 days is for ever. A private
    session goes at the shorter of the two. Sound of which some could not
    be transcribed is not dropped early: it is what trying again needs."""
    if s["state"] in LIVE or s["stopped"] is None:
        return ""
    keep = cfg["keep_d"]
    if s["private"] and cfg["keep_audio_d"] > 0:
        keep = min(keep, cfg["keep_audio_d"]) if keep > 0 else cfg["keep_audio_d"]
    if keep > 0 and now - s["stopped"] >= keep * 86400:
        return "all"
    if s["audio_gone"] or not s["transcribed"]:
        return ""
    if cfg["drop_audio"] and not s["holes"]:
        return "audio"
    if cfg["keep_audio_d"] > 0 and now - s["transcribed"] >= cfg["keep_audio_d"] * 86400:
        return "audio"
    return ""


# ── the summary, and what is checked of it ───────────────────────────────
#
# The model reads the transcript in parts and proposes notes. Nothing it
# proposes is kept on its word: every note has to name the lines it rests
# on, those lines have to be there, and the telling words of the note have
# to be in them. Who is to do a thing is kept only if a line says who, and
# by when only if a line says when. The check is this program's, not the
# model's, and what it drops is counted and shown.

SECTIONS = {"point": "Key discussion topics", "discovery": "Technical discoveries",
            "decision": "Decisions in chronological order", "action": "Assigned action items",
            "followup": "Suggested follow-up", "risk": "Risks and blockers", "hypothesis": "Unresolved hypotheses",
            "question": "Open questions", "recommendation": "Recommendations", "implication": "Implications"}
KINDS = tuple(SECTIONS)
GROUNDED = 0.6                     # the share of a note's telling words that its lines must have
THINK = re.compile(r"<think>.*?</think>", re.S | re.I)
FILLER = frozenset("""the and for that this with from have has had are was were will would should could about
what when which who why how you your their there where while still just only also than then into onto over
they them our out not but can may its his her him she all any some one two get got put let make made take
took been being does did doing need needs want wants going next last time meeting said says say asked""".split())
NEGATION = re.compile(r"\b(not|no|never|none|nothing|nobody|nowhere|neither|nor|without|cannot)\b|n['’]t\b")
HEDGE = re.compile(r"\b(should probably|probably should|maybe|perhaps|might|not sure|could|possibly|what if|"
                   r"how about|i think we should|think about|consider)\b")
SETTLED = re.compile(r"\b(agreed|decided|settled|confirmed|will|going to|go with|going with)\b|['’]ll\b")
SUBSTANTIVE = re.compile(r"\b(we (?:have )?(?:decided|agreed|approved|reversed)|assigned to|"
                         r"hypothesis|root cause|rollout blocker|demonstration confirmed)\b", re.I)
WHEN_FILLER = frozenset("the next this by on at end of in a an before after until".split())


def unthought(text: str) -> str:
    """What a model wrote, without its reasoning."""
    text = THINK.sub("", str(text or ""))
    return re.sub(r"<think>.*", "", re.split(r"</think>", text, flags=re.I)[-1], flags=re.S | re.I)


def as_json(text: str):
    """The JSON object in what a model wrote, or None."""
    text = unthought(text)
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        got = json.loads(text[a:b + 1])
    except ValueError:
        return None
    return got if isinstance(got, dict) else None


def grounded(text: str, evidence: str) -> float:
    """How far a note is made of what was said: the share of its telling
    words that are in the lines it cites, and nothing at all if it has a
    number in it that they do not, or says "not" where they did not."""
    if NEGATION.search(str(text).lower()) and not NEGATION.search(str(evidence).lower()):
        return 0.0
    low, src = (re.sub(r"['’]s\b|['’]", "", str(t).lower()) for t in (text, evidence))
    said = set(re.findall(r"\d+", src))
    if any(n not in said for n in re.findall(r"\d+", low)):
        return 0.0
    have = {w[:5] for w in re.findall(r"[a-z0-9]{3,}", src)}
    want = [w for w in re.findall(r"[a-z]{3,}", low) if w not in FILLER]
    return sum(1 for w in want if w[:5] in have) / len(want) if want else 0.0


def one_line(text, most: int) -> str:
    return " ".join("".join(c if c.isprintable() else " " for c in str(text or "")).split())[:most]


def shown(lines: list, a: int, b: int) -> str:
    """Lines a to b as the model is shown them: number, time, who, words."""
    return "\n".join(f"[{n}] {stamp(ln['t0'])} " + (f"{ln['speaker']}: " if ln.get("speaker") else "") + ln["text"]
                     for n, ln in enumerate(lines[a:b], a))


def parts(lines: list, most_chars: int) -> list:
    """The transcript as stretches of lines, each short enough to be read
    in one go: (from, to)."""
    out, a, size = [], 0, 0
    for n, ln in enumerate(lines):
        cost = len(ln["text"].encode()) + len((ln.get("speaker") or "").encode()) + 16
        if n > a and (size + cost > min(most_chars, 3200) or n-a >= 32
                      or ln.get("t0", 0) - lines[a].get("t0", 0) >= 180):
            out.append((a, n))
            a, size = n, 0
        size += cost
    if len(lines) > a:
        out.append((a, len(lines)))
    return out


def _cited(it: dict, lines: list, a: int, b: int):
    """(the line numbers a note rests on, why it has none)."""
    ns = it.get("lines")
    if not isinstance(ns, list) or not ns:
        return None, "names no line"
    if not all(isinstance(n, int) and not isinstance(n, bool) for n in ns):
        return None, "names no line"
    if not all(a <= n < b for n in ns):
        return None, "names a line that is not there"
    if len(set(ns)) > 12:
        return None, "names too many lines"
    return sorted(set(ns)), ""


def _who(owner: str, evidence: str, speakers: set) -> str:
    owner = one_line(owner, 40)
    if not owner:
        return ""
    if owner in speakers:
        return owner
    words = re.findall(r"[a-z0-9]+", owner.lower())
    have = set(re.findall(r"[a-z0-9]+", evidence.lower()))
    return owner if words and all(w in have for w in words) else ""


def _by_when(due: str, evidence: str) -> str:
    due = one_line(due, 40)
    low, src = due.lower(), evidence.lower()
    said = set(re.findall(r"\d+", src))
    if not due or any(n not in said for n in re.findall(r"\d+", low)):
        return ""
    words = [w for w in re.findall(r"[a-z]{3,}", low) if w not in WHEN_FILLER]
    have = set(re.findall(r"[a-z]{3,}", src))
    if words and not all(w in have for w in words):
        return ""
    return due if words or re.search(r"\d", low) else ""


# Explicit speech acts take precedence over a model's broad label. Keep the
# original sentence, including qualifiers, in every section.
SPEECH_ACTS = (
    ("hypothesis", r"\b(?:(?:untested|unconfirmed|unresolved|unverified|working) hypothesis|we (?:suspect|hypothesize) that)\b"),
    ("decision", r"\bwe (?:have )?(?:decided|agreed|approved|reversed|rescinded)\b"),
    ("recommendation", r"\b(?:we recommend|my recommendation is|the recommendation is)\b"),
    ("followup", r"\b(?:we could|we might|one suggestion is|a possible next step is)\b"),
    ("risk", r"\b(?:blocks (?:the|our) (?:rollout|release|deployment)|the blocker is|the risk is)\b"),
    ("discovery", r"\b(?:the |our )?(?:trace|measurements?|tests?|demonstration|experiment|benchmark|logs?) "
                  r"(?:showed|demonstrated|confirmed|revealed|established) (?:that |how )?"),
    ("implication", r"\b(?:the implication is|this implies that)\b"),
    ("point", r"\b(?:the discussion (?:focused on|covered)|the topic was)\b"),
)
ASSIGNED = re.compile(r"^(?P<owner>[A-Z][a-z]+(?: [A-Z][a-z]+){0,2}) (?:will|agreed to|committed to)\b")
DEADLINE = re.compile(r"\b(?:by|on) ((?:next |this )?(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|tomorrow|today)"
                      r"|\d{4}-\d{2}-\d{2})\b", re.I)


def explicit_kind(kind, evidence):
    for category, cue in SPEECH_ACTS:
        if re.search(cue, evidence, re.I):
            return category
    return kind


def checked(reply: dict, lines: list, a: int, b: int, private: bool = False, extractive: bool = False) -> dict:
    """What the model proposed for lines a to b, held against those lines.
    Returns the notes that stand, the things proposed for his memory, and a
    count of everything that was done to them."""
    counts = {"proposed": 0, "kept": 0, "dropped": {}, "demoted": 0, "owners_removed": 0, "dues_removed": 0}

    def drop(why: str) -> None:
        counts["dropped"][why] = counts["dropped"].get(why, 0) + 1

    def base(it, kinds):
        """A proposed thing as (kind, text, lines, evidence), or None."""
        counts["proposed"] += 1
        if not isinstance(it, dict):
            return drop("not a note")
        kind, text = str(it.get("kind") or kinds[0]).strip().lower(), one_line(it.get("text"), 240)
        if kind not in kinds:
            return drop("of no kind there is")
        if not text and not (extractive and kinds == KINDS):
            return drop("says nothing")
        ns, why = _cited(it, lines, a, b)
        if ns is None:
            return drop(why)
        evidence = " ".join(lines[n]["text"] for n in ns)
        if extractive and kinds == KINDS:
            # The model selects source lines. It cannot compose or splice a new claim.
            if text and grounded(text, evidence) < GROUNDED:
                return drop("is not in the lines it names")
            text = evidence.strip()
        elif grounded(text, evidence) < GROUNDED:
            return drop("is not in the lines it names")
        return kind, text, ns, evidence

    items, candidates = [], []
    for it in (reply.get("items") if isinstance(reply.get("items"), list) else []):
        got = base(it, KINDS)
        if got is None:
            continue
        kind, text, ns, evidence = got
        if extractive:
            kind = explicit_kind(kind, evidence)
        if kind in ("decision", "action") and HEDGE.search(evidence.lower()) and not SETTLED.search(evidence.lower()):
            kind = "point"                         # floated, not settled
            counts["demoted"] += 1
        if extractive and kind in ("decision", "action"):
            decisive = SETTLED.search(evidence.lower()) or re.search(
                r"\b(approved|adopted|assigned|committed|reversed|rescinded|superseded|must|owns)\b", evidence, re.I)
            if (not decisive or re.search(r"\b(maybe|might|could|hypothetical|if|proposed)\b|"
                                          r"\bnot (?:yet )?(?:decided|agreed|assigned)\b", evidence, re.I)):
                kind = "followup" if kind == "action" else "point"
                counts["demoted"] += 1
        out = {"kind": kind, "text": text, "lines": ns, "at": lines[ns[0]]["t0"],
               "times": [lines[n]["t0"] for n in ns], "owner": "", "due": ""}
        if kind == "action":
            claimed_owner = it.get("owner")
            claimed_due = it.get("due")
            if extractive:
                subject = ASSIGNED.match(evidence)
                if subject and subject["owner"].casefold() not in {"we", "they", "it", "he", "she", "someone", "somebody", "the"}:
                    claimed_owner = claimed_owner or subject["owner"]
                dates = DEADLINE.findall(evidence)
                if len(dates) == 1:
                    claimed_due = claimed_due or dates[0]
            out["owner"] = _who(claimed_owner, evidence, {lines[n].get("speaker") or "" for n in ns} - {""})
            if extractive and out["owner"]:
                named = re.escape(out["owner"])
                assigned = re.search(rf"\b{named}\b\s+(?:will|shall|must|agreed|committed|owns|to)\b"
                                     rf"|\b(?:assigned to|owned by)\s+{named}\b", evidence, re.I)
                attributed = any(lines[n].get("speaker") == out["owner"] and
                                 re.search(r"\bI(?: will|'ll|’ll| agreed| commit)", lines[n]["text"], re.I) for n in ns)
                if not assigned and not attributed:
                    out["owner"] = ""
            out["due"] = _by_when(claimed_due, evidence)
            if extractive and out["due"]:
                phrase = re.escape(out["due"])
                if not re.search(rf"\b(?:by|on|before|at|no later than)\s+{phrase}\b|"
                                 rf"\b{phrase}\s+(?:is the deadline|at the latest)\b", evidence, re.I):
                    if out["due"].casefold() not in {"today", "tomorrow", "tonight"}:
                        out["due"] = ""
            counts["owners_removed"] += bool(one_line(it.get("owner"), 40)) and not out["owner"]
            counts["dues_removed"] += bool(one_line(it.get("due"), 40)) and not out["due"]
        items.append(out)
        counts["kept"] += 1
    for kind, key in (("memory", "memories"), ("reminder", "reminders")):
        for it in (reply.get(key) if isinstance(reply.get(key), list) else []):
            if private:
                continue                           # nothing is proposed from a private session
            got = base(dict(it, kind=kind) if isinstance(it, dict) else it, (kind,))
            if got is None:
                continue
            _k, text, ns, evidence = got
            due = _by_when(it.get("due"), evidence) if kind == "reminder" else ""
            counts["dues_removed"] += kind == "reminder" and bool(one_line(it.get("due"), 40)) and not due
            candidates.append({"kind": kind, "text": text, "lines": ns, "at": lines[ns[0]]["t0"], "due": due})
            counts["kept"] += 1
    return {"items": items, "candidates": candidates, "counts": counts}


def merged(found: list) -> dict:
    """Several parts' notes as one meeting's: in the order they were said,
    the same note from two parts once, the counts added up."""
    counts = {"proposed": 0, "kept": 0, "dropped": {}, "demoted": 0, "owners_removed": 0, "dues_removed": 0}
    out = {"items": [], "candidates": [], "counts": counts}
    seen = {}
    counts["duplicates"] = 0
    for f in found:
        for k in ("proposed", "demoted", "owners_removed", "dues_removed"):
            counts[k] += int(f["counts"].get(k, 0))
        for why, n in f["counts"].get("dropped", {}).items():
            counts["dropped"][why] = counts["dropped"].get(why, 0) + n
        for group in ("items", "candidates"):
            for it in f[group]:
                wording = it["text"].casefold()
                if it["kind"] in ("point", "discovery"):
                    # Strip reporting clauses only; retain subject, verb, polarity, units and word order.
                    wording = re.sub(r"^(?:the )?(?:tests?|demonstration|trace) (?:showed|confirmed) that ", "", wording)
                    wording = re.sub(r", as (?:the )?(?:tests?|demonstration|trace) (?:showed|confirmed)[.!]?$", "", wording)
                # A general discussion label and a technical observation can describe the very same fact.
                category = "observation" if it["kind"] in ("point", "discovery") else it["kind"]
                key = (group, category, re.sub(r"\s+", " ", wording).strip().rstrip(".!?"))
                # Identical source text can be proposed twice, once with a missing assignment.
                if group == "candidates":
                    key += (it.get("due", ""),)
                if key in seen:
                    counts["duplicates"] += 1
                    previous = seen[key]
                    if group == "items":
                        if it["kind"] == "discovery":
                            previous["kind"] = "discovery"
                        for field in ("owner", "due"):
                            if not previous.get(field):
                                previous[field] = it.get(field, "")
                        sources = dict(zip(previous["lines"], previous["times"]))
                        sources.update(zip(it["lines"], it["times"]))
                        previous["lines"] = sorted(sources)
                        previous["times"] = [sources[i] for i in previous["lines"]]
                else:
                    seen[key] = dict(it)
                    out[group].append(seen[key])
    for group in ("items", "candidates"):
        out[group].sort(key=lambda it: it["at"])
    counts["kept"] = len(out["items"]) + len(out["candidates"])
    return out


def decision_history(items: list) -> None:
    """Link an explicit reversal to an unambiguous earlier decision about the named subject."""
    previous = []
    generic = set("we the our a an of to for use using decision decided agreed confirmed pilot instead".split())
    for item in items:
        if item["kind"] != "decision":
            continue
        change = re.search(r"\b(?:reversed|rescinded|superseded|replaced|cancelled|canceled)\s+(?:our |the )?"
                           r"(.+?)(?:\s+decision\b|\s+with\b|\s+and\b|[.;]|$)", item["text"], re.I)
        if change:
            subject = set(re.findall(r"[\w-]+", change[1].casefold())) - generic
            matches = [old for old in previous if subject and "superseded_at" not in old and
                       subject.issubset(set(re.findall(r"[\w-]+", old["text"].casefold())))]
            if len(matches) == 1:
                matches[0]["superseded_at"] = item["at"]
        previous.append(item)


def executive(items: list) -> str:
    """Use complete verified source sentences from across the meeting as the executive summary."""
    current = [item for item in items if "superseded_at" not in item]
    if not current:
        return "No substantive findings were retained."
    priority = ["decision", "discovery", "risk", "action", "hypothesis", "question",
                "recommendation", "implication", "followup", "point"]
    count = min(4, len(current))
    chosen = []
    for i in range(count):
        period = current[i*len(current)//count:(i+1)*len(current)//count]
        chosen.append(min(period, key=lambda it: priority.index(it["kind"])))
    return " ".join(f"[{stamp(it['at'])}] {it['text']}" for it in chosen)


def notes_shown(items: list) -> str:
    """The notes as the model is shown them, to write the summary from."""
    return "\n".join(f"- {it['kind']} ({stamp(it['at'])}): {it['text']}"
                     + (f" Who: {it['owner']}." if it.get("owner") else "")
                     + (f" By: {it['due']}." if it.get("due") else "") for it in items)


def summary_ok(text: str, items: list) -> bool:
    """Is a summary made of the notes it was written from? No number, and
    no "not", that they do not have; most of its telling words theirs."""
    text = one_line(unthought(text), 2000)
    evidence = " ".join(f"{it['text']} {it.get('owner') or ''} {it.get('due') or ''}" for it in items)
    return bool(text) and len(text) <= 1500 and grounded(text, evidence) >= 0.7


def plain_summary(items: list) -> str:
    """A summary nobody wrote: the notes counted and the first of each
    kind set down. What is used when the model's own does not stand."""
    names = (("decision", "decision", "Decided"), ("action", "action item", "To do"),
             ("question", "open question", "Open"), ("point", "point discussed", "Discussed"))
    if not items:
        return "Nothing was found in it to note: no decision, nothing taken on, no question left open."
    by = {k: [it for it in items if it["kind"] == k] for k, _n, _h in names}
    head = ", ".join(f"{len(by[k])} {n}{'' if len(by[k]) == 1 else 's'}" for k, n, _h in names if by[k])
    body = []
    for k, _n, h in names:
        for it in by[k][:3]:
            tail = ", ".join(x for x in (it.get("owner"), it.get("due")) if x)
            body.append(f"{h}: {it['text'].rstrip('.')}" + (f" ({tail})" if tail else "") + ".")
    return (head[:1].upper() + head[1:] + ". " + " ".join(body))[:1200]


# -- a meeting as a document ---------------------------------------------------

EXPORTS = ("all", "notes", "transcript")
KIND_SAID = {"decision": "Decision", "action": "To do", "question": "Open question", "point": "Discussed"}


def length_said(s: float) -> str:
    """"48 s", "12 minutes", "1 h 05 min"."""
    s = int(max(0, s))
    if s < 90:
        return f"{s} s"
    if s < 3600:
        return f"{round(s / 60)} minutes"
    return f"{s // 3600} h {s % 3600 // 60:02d} min"


def export_name(title: str, day: str) -> str:
    """What the file is called: the day, and the title in plain letters."""
    words = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-")[:40].strip("-")
    return f"meeting-{day}" + (f"-{words}" if words else "") + ".pdf"


def compose(doc, m: dict, what: str = "all") -> None:
    """A meeting set down in a document (douglas_pdf.Doc, or anything with
    its heading, para, row, rule and space): what it was, the summary and
    the notes with their times, the places marked, and what was said.
    `what` is "all", "notes" (everything but what was said) or "transcript"
    (only that). Nothing is put in that the meeting's own page does not
    show, and what a machine wrote is said to be a machine's."""
    s = m["session"]
    doc.heading(s.get("title") or f"Meeting of {m['day']}", size=18, before=0)
    facts = [f"Recorded {m['day']}, from {m['from']}" + (f" to {m['to']}" if m.get("to") else "")
             + f" - {length_said(s.get('recorded_s') or 0)} of sound, "
             + ("with the house's microphones" if s.get("scope") == "house" else "on a phone")]
    c = m.get("consent") or {}
    if c.get("confirmed"):
        facts.append("Those present agreed to it: confirmed on the " + (c.get("by") or "screen that began it")
                     + (f" at {m['agreed']}" if m.get("agreed") else "") + ".")
    if m.get("gaps"):
        facts.append(f"{m['gaps']} gap{'' if m['gaps'] == 1 else 's'} in the sound, "
                     f"{length_said(m.get('gaps_s') or 0)} in all.")
    if s.get("private"):
        facts.append("Marked private.")
    for f in facts:
        doc.para(f, size=9, grey=0.4, after=1)
    doc.rule()

    if what != "transcript":
        sm = m.get("summary")
        report = m.get("report")
        if report and sm and sm.get("state") in ("done","partial"):
            if sm.get("why"):
                doc.para(sm["why"], size=9)
            if not any(g["kind"]=="executive" for g in report["sections"]):
                doc.heading("Executive summary")
                doc.para(sm["text"])
            for group in report["sections"]:
                doc.heading(group["title"])
                for claim in group["claims"]:
                    extra = "".join(" - " + value for value in (
                        claim.get("owner"), "by " + claim["due"] if claim.get("due") else "") if value)
                    if claim["text"] and claim["times"]:
                        citations = ", ".join(dict.fromkeys(stamp(t) for t in claim["times"]))
                        doc.para(claim["text"] + extra, after=1)
                        doc.para("Source  " + citations, size=8, grey=0.38, after=6)
        elif sm and sm.get("state") in ("done", "partial"):
            doc.heading("Executive summary" if sm.get("by") == "extractive" else "Summary")
            if sm.get("why"):
                doc.para(sm["why"])
            doc.para(sm.get("text") or "")
            counts = sm.get("counts") or {}
            dropped = sum(v for v in (counts.get("dropped") or {}).values() if isinstance(v, int))
            kept = counts.get("kept") or 0
            if sm.get("by") == "extractive":
                n = counts.get("findings_retained", len(m.get("items") or []))
                doc.para(f"{n} verified findings from {sm['parts_done']} of {sm['parts']} transcript sections. "
                         f"{dropped} proposals failed evidence checks.", size=8, grey=0.4)
            else:
                doc.para(f"Written by the model on Douglas from {kept} note{'' if kept == 1 else 's'}, each checked "
                         "against the lines it names" + (f"; {dropped} it proposed did not hold up and were left out"
                                                         if dropped else "") + ".", size=8, grey=0.4)
        elif sm:
            doc.heading("Summary")
            doc.para("Not summarized" + (f": {sm['why']}" if sm.get("why") else "") + "."
                     if sm.get("state") == "none" else "Still being summarized when this was made.", grey=0.4)
        if not report and m.get("items"):
            doc.heading("Notes")
            structured = sm and sm.get("by") == "extractive"
            groups = ([([it for it in m["items"] if it["kind"] == kind], title)
                       for kind, title in SECTIONS.items()] if structured else [(m["items"], "")])
            for group, title in groups:
                if group and title:
                    doc.heading(title)
                for it in group:
                    tail = "".join(f" - {x}" for x in (it.get("owner"), f"by {it['due']}" if it.get("due") else "") if x)
                    if "superseded_at" in it:
                        tail += " (superseded at " + stamp(it["superseded_at"]) + ")"
                    label = "" if structured else KIND_SAID.get(it.get("kind"), "Note") + ": "
                    times = ", ".join(stamp(t) for t in it.get("times", [])) or it.get("stamp", "")
                    doc.row(times, label + (it.get("text") or "") + tail)
        if m.get("marks"):
            doc.heading("Places marked")
            for k in m["marks"]:
                doc.row(stamp(k.get("at") or 0), k.get("note") or "marked")

    if what != "notes":
        if what == "all" and m.get("report"):
            doc.page_break()
        doc.heading("Appendix - Full timestamped transcript" if m.get("report") else "What was said")
        for g in m.get("missing") or []:
            doc.para(f"From {stamp(g['t0'])} for {length_said(g['len'])}: could not be written down"
                     + (f" ({g['why']})" if g.get("why") else "") + ".", size=9, grey=0.4)
        if not m.get("lines"):
            doc.para("Nothing has been written down." if s.get("stage") in ("ready", "failed")
                     else "It had not been written down when this was made.", grey=0.4)
        for line in m.get("lines") or []:
            who = f"{line['speaker']}: " if line.get("speaker") else ""
            doc.row(stamp(line.get("t0") or 0), who + (line.get("text") or ""))

    doc.space(10)
    doc.rule()
    doc.para("Written down by a machine on Douglas and not checked by a person: names and figures may be wrong. "
             "Times are from the start of the recording.", size=8, grey=0.4)
