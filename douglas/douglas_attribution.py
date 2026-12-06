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


def extract(turn, names):
    """Return (handled, records). An empty handled result requires clarification.
    Preserve a multi-sentence story and its evidence intact. A claim of identity
    applies only to the present utterance."""
    original = turn.strip()
    raw = re.sub(r"^(?:please\s+)?(?:remember(?:\s+that)?|note down)\b[,: ]*", "", original, flags=re.I)
    alias = "|".join(re.escape(a) for a in sorted(names,key=len,reverse=True)) or "Douglas"
    speaker = None
    intro = re.match(rf"^(?:(?:this is|it['’]s|i am|i['’]m)\s+({alias})|({alias})\s+here)\s*[.!,:;–—-]+\s*", raw, re.I)
    if intro:
        speaker = names[(intro[1] or intro[2]).casefold()]
        raw = raw[intro.end():]
    raw = re.sub(r"^(?:please\s+)?remember(?:\s+that)?\s+", "", raw, flags=re.I)
    raw = re.sub(r"^(?:douglas|doug),\s*", "", raw, flags=re.I)
    direct = re.match(rf"^({alias}|I|my|you|your)\b",raw,re.I)
    if not direct:
        return (bool(REFERENCE.search(raw) or intro or re.search(rf"\b(?:{alias})\b",raw,re.I)), [])
    word = direct[1].casefold()
    subject = speaker if word in ("i","my") else "douglas" if word in ("you","your") else names[word]
    if not subject or raw.endswith("?") or re.match(r"^(if|maybe|perhaps)\b",raw,re.I):
        return True,[]
    # Third-person pronouns stay within the original account. Do not generate
    # new assertions about ambiguous people mentioned inside a narrative.
    rel = RELATION.fullmatch(raw.rstrip(".!"))
    obj = None
    if rel and names.get(rel[2].casefold()):
        predicate, obj = rel[3].casefold()+"_of", names[rel[2].casefold()]
    elif PREF.search(raw):
        predicate = "conversation_style" if STYLE.search(raw) else "prefers"
    elif DURABLE.search(raw):
        predicate = "recounted"
    else:
        predicate = "described_as" if subject == "douglas" else "reported"
    kind = {"conversation_style":"lesson","prefers":"preference","recounted":"summary"}.get(predicate,"fact")
    prefix = (speaker or "An unidentified speaker") + " said about " + subject + ": "
    if len(prefix+raw) > 1200:
        return True, []
    phrase = hashlib.sha256(raw.casefold().encode()).hexdigest()[:12]
    return True,[dict(kind=kind,subject=f"{subject} {predicate} {phrase}",text=prefix+raw,
                 subject_entity=subject,source_entity=speaker,object_entity=obj,predicate=predicate,
                 evidence=original,source="said",durable=kind in ("lesson","summary"))]
