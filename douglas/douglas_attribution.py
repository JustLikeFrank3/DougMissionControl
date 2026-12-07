"""Extract attributable claims from user-authored turns. Identity here is evidence only."""
import hashlib
import re

REFERENCE = re.compile(r"\b(?:i|me|my|mine|you|your|he|him|his|she|her|they|their|our|we)\b", re.I)
DURABLE = re.compile(r"\b(toured|performed|played|worked|studied|graduated|grew up|remember when|built|used to|married|recorded|learned|backpacked)\b", re.I)
PREF = re.compile(r"\b(prefer(?:s)?|like(?:s)?|dislike(?:s)?|do(?:es)?n['’]t like|would like)\b", re.I)
STYLE = re.compile(r"\b(answer|respond|reply|replies|tone|concise|jokes|humou?r|conversation|verbosity|direct|paragraphs)\b", re.I)
RELATION = re.compile(r"([\w'-]+) (?:is|was) ([\w'-]+)['’]s (friend|mentor|parent|partner|colleague|sibling|teacher|brother|sister|father|mother)\b", re.I)


def registry(setting, owner):
    names = {"doug":"douglas","douglas":"douglas"}
    for group in setting.split(";"):
        entity, _, aliases = group.partition("=")
        entity = entity.strip().casefold()
        if re.fullmatch("[a-z][a-z0-9_-]{0,63}",entity):
            for alias in [entity,*aliases.split(",")]:
                if alias.strip():
                    names[alias.strip().casefold()] = entity
    if re.fullmatch(r"[A-Za-z][A-Za-z'-]{1,62}",owner):
        names.setdefault(owner.casefold(), owner.casefold())
    return names


def antecedent(turn, names):
    """One named referent from the preceding utterance. Two names are ambiguous."""
    mentioned = {entity for alias, entity in names.items()
                 if re.search(r"(?<![\w'-])" + re.escape(alias) + r"(?![\w'-])", turn, re.I)}
    return next(iter(mentioned)) if len(mentioned) == 1 else None


def style_slot(text):
    axes = (("length", r"brief|short|concise|verbose|verbosity|detail|longer|length"),
            ("humor", r"jokes?|humou?r|sarcas"),
            ("format", r"bullets?|paragraphs?|lists?"),
            ("tone", r"tone|direct|formal|gentle"))
    return next((key for key, pattern in axes if re.search(pattern, text, re.I)), None)


def introduction(text, names):
    aliases = "|".join(re.escape(a) for a in sorted(names,key=len,reverse=True)) or "Douglas"
    match = re.match(rf"^(?:(?:this is|my name is|it['’]s|i am|i['’]m)\s+({aliases})|({aliases})\s+here)\s*(?:[.!,:;–—-]+\s*|$)", text, re.I)
    if not match:
        return None, text
    return names[(match[1] or match[2]).casefold()], text[match.end():]


def extract(turn, names, previous="", speaker_hint=None):
    """Return (handled, records). An empty handled result requires clarification.
    Preserve a multi-sentence story and its evidence intact. A claim of identity
    applies only to the present utterance."""
    original = turn.strip()
    raw = re.sub(r"^(?:please\s+)?(?:remember(?:\s+that)?|note down)\b[,: ]*", "", original, flags=re.I)
    alias = "|".join(re.escape(a) for a in sorted(names,key=len,reverse=True)) or "Douglas"
    speaker, raw = introduction(raw, names)
    speaker = speaker or speaker_hint
    raw = re.sub(r"^(?:please\s+)?remember(?:\s+that)?\s+", "", raw, flags=re.I)
    raw = re.sub(r"^(?:douglas|doug),\s*", "", raw, flags=re.I)
    if re.search(r"\b(?:if|unless|perhaps|hypothetically)\b",raw,re.I) or raw.endswith("?"):
        return True,[]
    # A reported direct quotation has a different speaker and addressee.
    quoted = re.fullmatch(rf"""({alias}) (?:told|said to) ({alias})[:,]?\s*["“](.+?)["”][.!]?""",raw,re.I)
    if quoted:
        speaker = names[quoted[1].casefold()]
        target = names[quoted[2].casefold()]
        raw = quoted[3]
    else:
        target = "douglas"
    direct = re.match(rf"^({alias}|I|my|you|your|she|he|they|her|his|their)\b",raw,re.I)
    if not direct:
        return (bool(REFERENCE.search(raw) or speaker or re.search(rf"\b(?:{alias})\b",raw,re.I)), [])
    word = direct[1].casefold()
    if word in ("he","she","they","his","her","their"):
        subject = antecedent(previous, names)
    elif word in ("i","my"):
        subject = speaker
    elif word in ("you","your"):
        subject = target
    else:
        subject = names[word]
    if not subject or raw.endswith("?") or re.match(r"^(if|maybe|perhaps)\b",raw,re.I):
        return True,[]
    # Third-person pronouns stay within the original account. Do not generate
    # new assertions about ambiguous people mentioned inside a narrative.
    rel = RELATION.fullmatch(raw.rstrip(".!"))
    obj = None
    if rel and names.get(rel[2].casefold()):
        predicate, obj = rel[3].casefold()+"_of", names[rel[2].casefold()]
    elif PREF.search(raw) or (speaker and re.search(r"\b(?:please|stop|keep|avoid)\b",raw,re.I) and STYLE.search(raw)):
        predicate = "conversation_style" if STYLE.search(raw) else "prefers"
    elif DURABLE.search(raw):
        predicate = "recounted"
    else:
        predicate = "described_as" if subject == "douglas" else "reported"
    kind = {"conversation_style":"lesson","prefers":"preference","recounted":"summary"}.get(predicate,"fact")
    prefix = (speaker or "An unidentified speaker") + " said about " + subject + ": "
    if len(prefix+raw) > 1200 and kind != "summary":
        return True, []
    statement = raw
    if len(prefix+raw) > 1200:
        first = re.split(r"(?<=[.!?])\s+", raw, maxsplit=1)[0]
        statement = first if len(first) < 1100 else raw[:1090].rsplit(" ",1)[0] + "…"
    phrase = hashlib.sha256(raw.casefold().encode()).hexdigest()[:12]
    if predicate == "conversation_style":
        slot = style_slot(raw)
        if not slot or re.search(r"\b(?:this|that) way\b", raw, re.I):
            return True,[]
        phrase = slot
    return True,[dict(kind=kind,subject=f"{subject} {predicate} {phrase}",text=prefix+statement,
                 subject_entity=subject,source_entity=speaker,object_entity=obj,predicate=predicate,
                 evidence=original,source="said",durable=kind == "summary")]
