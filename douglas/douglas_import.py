"""Owner-only Markdown drafts and transactional reviewed imports."""
from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
import time
from threading import RLock

SENSITIVE = re.compile(r"\b(health|sensitive|financ(?:e|es|ial)|confidential|family|relationships?|employment|career|private|compensation|treatments?|medications?|diagnos(?:is|ed)|diagnostic|medical|prescription|therapy|surgery|oncologist|disability|salar(?:y|ies)|bank(?:ing)?|debt|mortgage|insurance|divorc(?:e|ed)|spouse|dating|employer|client|nda)\b", re.I)
SKIP = re.compile(r"^(?:\d+\.\s*)?(?:how to read|guidance\b|sources, scope|what .everything known)", re.I)
LABEL = re.compile(r"^\*\*([^*]{1,100}?)\s*:?\*\*\s*:?\s*")
SENTENCE = re.compile(r'(?<=[.!?])\s+(?=[A-Z“"])')
class ReviewError(ValueError):
    """A safe, owner-facing review error without source contents."""


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def temporal(label):
    label = label.lower()
    for name, pattern in (("uncertain", "uncertain|unverified"), ("intention", "plan|intention"),
                          ("historical", "historical|history|timeline"), ("inference", "inference|observation"),
                          ("preference", "preference"), ("reported", "reported|stated")):
        if re.search(pattern, label):
            return name
    return "unspecified"


def parse_markdown(document):
    if not isinstance(document, str) or not 1 <= len(document.encode()) <= 100_000:
        raise ReviewError("Choose a Markdown document of at most 100 KB.")
    section = subsection = ""
    headings = {}
    skip = False
    title = ""
    date = re.search(r"(?im)^\*?\*?snapshot:\*?\*?\s*([^\n]{1,100})", document)
    snapshot = date[1].strip() if date else ""
    doc_id = digest(document)
    items = []
    header = None
    block = []
    def emit(raw, line, is_table=False):
        label = LABEL.match(raw)
        content = raw[label.end():].strip() if label else raw
        status = temporal((label[1] if label else "") + " " + section)
        restricted = bool(SENSITIVE.search(" ".join([*headings.values(), raw])))
        if not content:
            return
        for pos, fact in enumerate([content] if is_table else SENTENCE.split(content)):
            if not fact.strip():
                continue
            items.append(dict(key=digest(f"{doc_id}/{line}/{pos}"), section=section or title or "Document",
                              heading=subsection, line=line, text=fact.strip(), evidence=raw,
                              temporal=status, narrative=content, restricted=restricted,
                              snapshot=snapshot, document=doc_id, source_title=title))
    def flush():
        if block:
            emit(" ".join(x[1] for x in block), block[0][0])
            block.clear()
    for number, raw in enumerate(document.splitlines(), 1):
        line = raw.strip()
        if line.startswith("#") and re.match(r"^#{1,6}\s", line):
            flush()
            depth = len(line) - len(line.lstrip("#"))
            heading = line[depth:].strip()
            headings = {level:name for level,name in headings.items() if level < depth}
            headings[depth] = heading
            if depth == 1:
                title = heading
            if depth <= 2:
                section, subsection = (heading if depth == 2 else ""), ""
                skip = bool(SKIP.match(heading))
            else:
                subsection = heading
            header = None
            continue
        if skip or not line or line == "---":
            flush()
            header = None
            continue
        if line.startswith("|"):
            flush()
            values = [x.strip() for x in line.strip("|").split("|")]
            if all(re.fullmatch(r":?-+:?", v) for v in values):
                continue
            if header is None:
                header = values
            else:
                emit(" · ".join(f"{k}: {v}" for k,v in zip(header, values)), number, True)
            continue
        header = None
        if line.startswith(("- ", "* ")):
            flush()
            line = line[2:].strip()
        elif re.match(r"^\*\*(?:Snapshot|Purpose|Classification):", line, re.I):
            continue
        block.append((number,line))
    flush()
    if len(items) > 1500:
        raise ReviewError("Review this document in smaller sections.")
    return items


class Review:
    def __init__(self):
        self.lock = RLock()
        self.sessions = {}

    def start(self, text, aliases=None, *, store=None):
        items = parse_markdown(text)
        if aliases:
            pattern = re.compile(r"^(" + "|".join(re.escape(a) for a in sorted(aliases,key=len,reverse=True)) + r")\b",re.I)
            for item in items:
                first = pattern.match(item["text"])
                if first:
                    item["suggested_entity"] = aliases.get(first[1].casefold())
        if store is not None and items:
            document = items[0]["document"]
            with store.tx():
                for item in items:
                    store.db.execute("INSERT OR IGNORE INTO import_drafts SELECT ?,?,?,? "
                                     "WHERE NOT EXISTS (SELECT 1 FROM import_items WHERE item_key=?)",
                                     (item["key"], document, item["line"], json.dumps(item), item["key"]))
                total = store.db.execute("SELECT count(*) FROM import_drafts WHERE document=?", (document,)).fetchone()[0]
            return {"session":"saved/"+document,"total":total}
        with self.lock:
            now = time.monotonic()
            self.sessions = {k:v for k,v in self.sessions.items() if v[0] > now}
            if len(self.sessions) >= 4:
                del self.sessions[next(iter(self.sessions))]
            key = secrets.token_hex(16)
            self.sessions[key] = (now + 1800, items)
        return {"session":key, "total":len(items)}

    def items(self, key, store=None):
        if store is not None and isinstance(key,str) and key.startswith("saved/"):
            with store.lock:
                return [json.loads(row[0]) for row in store.db.execute(
                    "SELECT payload FROM import_drafts WHERE document=? ORDER BY line,rowid", (key[6:],))]
        with self.lock:
            found = self.sessions.get(key)
            if not found or found[0] <= time.monotonic():
                self.sessions.pop(key, None)
                raise ReviewError("Preview expired. Open the source again.")
            return found[1]

    def page(self, req, store=None):
        items = self.items(req.get("session"),store)
        offset = max(0, int(req.get("offset",0)))
        return {"items":items[offset:offset+8], "total":len(items)}

    def commit(self, store, req):
        items = {i["key"]:i for i in self.items(req.get("session"),store)}
        choices = req.get("choices")
        if not isinstance(choices, list) or not 0 < len(choices) <= 1500:
            raise ReviewError("Select records to approve.")
        batch = secrets.token_hex(12)
        added = skipped = 0
        vectors = {}
        for choice in choices:
            if isinstance(choice, dict) and choice.get("key") in items and store.embedder:
                text = str(choice.get("text", items[choice["key"]]["text"]))
                vectors[choice["key"]] = store.embedder.question(text[:2000])
        # A batch can explicitly ask to leave ambiguous statements in its preview.
        # Older clients retain the all-or-nothing conflict response.
        hold_conflicts = all(isinstance(c, dict) and c.get("on_conflict") == "hold" for c in choices)
        held = {}
        pending = []
        by_entity = {}
        seen_keys = set()
        with store.tx():
            for choice in choices:
                if not isinstance(choice, dict) or choice.get("key") not in items:
                    raise ReviewError("Invalid review selection.")
                item = items[choice["key"]]
                if req["session"].startswith("saved/") and not store.db.execute(
                        "SELECT 1 FROM import_drafts WHERE item_key=?", (item["key"],)).fetchone():
                    raise ReviewError("This review changed on another device. Open the remaining entries.")
                if choice["key"] in seen_keys or store.db.execute("SELECT 1 FROM import_items WHERE item_key=?", (item["key"],)).fetchone():
                    skipped += 1
                    continue
                seen_keys.add(choice["key"])
                if (item["restricted"] or choice.get("classify_restricted") is True or SENSITIVE.search(str(choice.get("text","")))) and choice.get("approve_restricted") is not True:
                    raise ReviewError("Explicit approval required for restricted material.")
                text = choice.get("text", item["text"])
                entity = str(choice.get("subject_entity") or "").strip().lower()
                if not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}",entity):
                    raise ReviewError("Confirm the subject for each selected memory.")
                if not isinstance(text,str) or not 3 <= len(text) <= 1200:
                    raise ReviewError("Edit this memory to between 3 and 1200 characters.")
                matches = store.review_matches(text, entity, vectors.get(item["key"]), batch=batch)
                if any(m["exact"] for m in matches):
                    skipped += 1
                    continue
                # Review the exact versions of potential conflicts. A changed
                # or newly added record invalidates the previous decision.
                if matches and choice.get("reviewed") != [m["revision"] for m in matches]:
                    reason = f"Compare source line {item['line']} with the current similar memories."
                    if not hold_conflicts:
                        raise ReviewError(reason)
                    held[item["key"]] = reason
                terms = set(re.findall(r"\w+",text.casefold())) - {"a","an","the","is","was","of","to","in","and"}
                vector = vectors.get(item["key"])
                normalized = " ".join(text.casefold().split()).strip(".!")
                previous = by_entity.setdefault(entity, [])
                for other, other_text, other_terms, other_vector in previous:
                    if normalized == other_text:
                        continue
                    union = terms | other_terms
                    overlap = len(terms & other_terms) / len(union) if union else 0.0
                    semantic = (math.sumprod(vector,other_vector)
                                if vector is not None and other_vector is not None else 0.0)
                    if overlap >= 0.55 or semantic >= 0.90:
                        reason = f"Selected source lines {other['line']} and {item['line']} may overlap."
                        if not hold_conflicts:
                            raise ReviewError(reason + " Keep one, or approve one first and compare the other.")
                        # Neither version wins because of its position in the document.
                        held.setdefault(other["key"], reason)
                        held.setdefault(item["key"], reason)
                previous.append((item, normalized, terms, vector))
                pending.append((item, choice, text, entity, normalized))

            inserted = set()
            for item, choice, text, entity, normalized in pending:
                if item["key"] in held:
                    continue
                if (entity, normalized) in inserted:
                    skipped += 1
                    continue
                store.import_reviewed(item, choice, text, entity, batch)
                inserted.add((entity, normalized))
                added += 1
            for key in seen_keys:
                if key not in held:
                    store.db.execute("DELETE FROM import_drafts WHERE item_key=?", (key,))
            for item, choice, text, entity, _ in pending:
                if item["key"] in held:
                    draft = dict(item, draft_text=text, suggested_entity=entity, reason=held[item["key"]],
                                 restricted=item["restricted"] or choice.get("classify_restricted") is True
                                            or bool(SENSITIVE.search(text)),
                                 include_narrative=choice.get("include_narrative") is True)
                    store.db.execute("INSERT INTO import_drafts VALUES(?,?,?,?) ON CONFLICT(item_key) "
                                     "DO UPDATE SET payload=excluded.payload",
                                     (item["key"],item["document"],item["line"],json.dumps(draft)))
        result = {"batch":batch, "added":added, "skipped":skipped}
        if hold_conflicts:
            result["held"] = [{"key":key, "reason":reason} for key,reason in held.items()]
        return result
