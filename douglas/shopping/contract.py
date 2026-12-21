"""The shopping request surface shared by the worker and trusted relay."""
import re
from dataclasses import dataclass
from typing import Literal, TypedDict
from urllib.parse import urlsplit

from .policy import MARKETS         # the marketplaces a listing may be on: the access policy's own list


# The kinds of work. All but the last are about a product. "study" is about a subject: what the
# approved sources (documentation, repositories, publications) say of it, and nothing of buying.
MODES = ("identify", "research", "listings", "prices", "compatibility", "listing",
         "value", "compare", "availability", "study")
CURRENCIES = ("USD", "CAD", "GBP", "EUR", "AUD", "NZD", "JPY", "CHF")
REGIONS = ("US", "CA", "GB", "DE", "FR", "IT", "AU", "NZ", "JP", "CH")
# What a request may ask for beside its kind of work: each is answered in the findings, or said
# there not to have been, and why. One request is one job, however many parts it has.
PARTS = ("shipping", "pickup", "stock", "compatibility")
# How a part stands in the findings, and why, as words from fixed lists: never a sentence.
ANSWERED = ("yes", "partly", "no")
PART_WHY = ("no_price", "one_seller", "not_given", "some", "not_said", "no_place", "store_unknown",
            "some_sellers", "no_store_source", "not_named", "mentions", "probable", "confirmed", "incompatible",
            "incomplete")
# The shops whose own APIs this worker knows how to ask, by the one word each offer of theirs carries.
PROVIDERS = {"bestbuy": "Best Buy"}
ID = r"[0-9a-f]{32}"
# One key for one request, chosen by whoever asks: sent again with the same key
# (a retry after a lost answer), the job that was queued the first time is returned.
KEY = r"[0-9a-f]{16,64}"
MAX_IMAGE = 3_500_000

# Product labels only, intentionally no free-form instructions or household context.
PRODUCT = r"^[\w][\w .+&()/’'\-]{0,119}$"
WORDS = (r"\b(?:password|passwd|credential|secret|bearer|api[ -]?key|social security|ssn|"
         r"token|home address|my|our|lives at|phone number|email|serial number)\b")
REST = (r"\b[a-z0-9]{28,}\b"
        r"|\b\d{1,6} .{1,45}\b(?:street|avenue|lane|boulevard|road|drive|court)\b")
SENSITIVE = re.compile(WORDS + r"|\b\d{3}[- .]?\d{3}[- .]?\d{4}\b|" + REST, re.I)
# In an address, ten digits in a row are a shop's product number far more often than anybody's
# telephone (lowes.com/pd/.../5001884129, target.com/p/.../A-1014797715): taken for a telephone number,
# the page was never asked for and the reason given was not the real one. There a number is a
# telephone number when it is written as one (555-123-4567, 555.1234567) or said to be one
# (/phone/5551234567, tel+15551234567). Product words keep the stricter rule, and nothing else differs.
PHONE_IN_PATH = (r"\b\d{3}(?:[-.]\d{3}[-.]?|\d{3}[-.])\d{4}\b"
                 r"|(?:tel|telephone|phone|call|mobile|cell|fax|sms|whatsapp)[^a-z0-9]{0,3}1?\d{10}(?!\d)")
SENSITIVE_PATH = re.compile(WORDS + "|" + PHONE_IN_PATH + "|" + REST, re.I)
PURCHASE = re.compile(r"\b(?:buy it|place (?:an|the) order|send (?:an|the) offer|contact (?:the )?seller)\b", re.I)
SECRET_PATH = re.compile(r"\b(?:login|oauth|account|checkout|password|token|invite|private|signin)\b", re.I)


class Budget(Exception):
    """Research time ran out."""


class Invalid(ValueError):
    """Safe error message for clients."""


def label(value: str) -> str:
    value = " ".join(value.split())
    if not re.fullmatch(PRODUCT, value) or SENSITIVE.search(value) or PURCHASE.search(value):
        raise Invalid("Use only a public product name, model, or product description.")
    return value


def public_url(value: str) -> str:
    """Canonical public document URL. Parameters, fragments and credentials never travel."""
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").rstrip(".").lower()
        if (parsed.scheme not in ("http", "https") or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,63}", host)
                or parsed.username is not None or parsed.password is not None
                or parsed.port not in (None, 443 if parsed.scheme == "https" else 80)
                or not re.fullmatch(r"/[a-zA-Z0-9_/.,+~!()\-]*", parsed.path or "/")
                or SECRET_PATH.search(parsed.path) or SENSITIVE_PATH.search(parsed.path)):
            raise ValueError()
    except (ValueError, UnicodeError):
        raise Invalid("Expected an ordinary public product or listing URL.") from None
    return f"{parsed.scheme}://{host}{parsed.path or '/'}"


def domain_in(host: str, domains: tuple[str, ...] | set[str]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def string(maximum, **extra):
    return {"type": "string", "maxLength": maximum, **extra}


LABEL = string(120, pattern=PRODUCT, description="Public product words only; for a study, the subject")
URL = string(700, description="Public product, manual, retailer or listing URL")
IDENT = string(32, pattern=f"^{ID}$")
REGION = string(2, enum=list(REGIONS))
CURRENCY = string(3, enum=list(CURRENCIES))
REQUEST = {
    "mode": string(20, enum=list(MODES)), "product": LABEL,
    "compare_to": LABEL, "url": URL, "region": REGION,
    "currency": CURRENCY, "image": string(MAX_IMAGE, description="Base64 PNG, JPEG or WebP"),
    "visual_hint": string(40, enum=["power_mac_g5", "mac_pro_2006_2012", "mac_pro_2019", "unknown"]),
    "request_key": string(64, pattern=f"^{KEY}$", description="Idempotency key for this one request"),
    "parts": string(60, pattern="^(?:{0})(?:,(?:{0}))*$".format("|".join(PARTS)),
                    description="What else was asked, comma-separated: " + ", ".join(PARTS)),
}
WATCH = {"product": LABEL, "region": REGION, "currency": CURRENCY,
         "target": {"type": "number", "minimum": 0.01, "maximum": 1_000_000},
         "interval_hours": {"type": "integer", "minimum": 6, "maximum": 168}}


def schema(properties, required=()):
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


TOOLS = {
    "shopping_research": ("Queue product identification, research, listings, price, compatibility, value, "
                          "availability or comparisons. Provide only authorized public product context.",
                          schema(REQUEST)),
    "shopping_research_status": ("Return job status, findings, or a recent overview.", schema({"id": IDENT})),
    "shopping_cancel_research": ("Cancel a queued or running research job.", schema({"id": IDENT}, ("id",))),
    "shopping_create_watch": ("Watch public asking prices for an exact product in one region and currency.",
                             schema(WATCH, ("product", "region", "currency", "target"))),
    "shopping_list_watches": ("List active and recently cancelled watches.", schema({})),
    "shopping_cancel_watch": ("Stop future checks on a watch.", schema({"id": IDENT}, ("id",))),
    "shopping_worker": ("Say which machine this worker is, what it is set up to do and whether it can "
                        "take a job now.", schema({})),
}


FINDINGS_SCHEMA = {
    "type": ["object", "null"],
    "properties": {
        "coverage": {"enum": ["incomplete", "no_matches", "evidence_found"]},
        "identity": {"enum": ["verified", "probable", "insufficient_evidence"]},
        "confidence": {"enum": ["high", "medium", "low"]},
        "sources": {"type": "array", "items": {"type": "object"}},
        "offers": {"type": "array", "items": {"type": "object"}},
        "compatibility": {"type": ["object", "null"]},
        "unresolved": {"type": "array", "items": {"type": "string"}},
        "parts": {"type": "array", "items": {"type": "object", "required": ["part", "answered", "why"],
                  "properties": {"part": {"type": "string"}, "answered": {"enum": list(ANSWERED)},
                                 "why": {"enum": ["", *PART_WHY]}, "have": {"type": "integer"},
                                 "of": {"type": "integer"}, "mentions": {"type": "array"}}}},
        "sellers": {"type": "array", "items": {"type": "string"}},
        "basis": {"type": "object"},
        "skipped": {"type": "array", "items": {"type": "object", "required": ["site", "access", "why", "addresses"],
                    "properties": {"source": {"type": "string"}, "site": {"type": "string"},
                                   "access": {"enum": ["permitted", "api_only", "prohibited", "unreviewed"]},
                                   "why": {"type": "string"}, "addresses": {"type": "integer"}}}},
        "providers": {"type": "array", "items": {"type": "object", "required": ["provider", "retrieved_at", "kept_until"],
                      "properties": {"provider": {"enum": list(PROVIDERS)}, "retrieved_at": {"type": "string"},
                                     "kept_until": {"type": "string"}, "offers": {"type": "integer"},
                                     "removed": {"type": "boolean"}}}},
        "metrics": {"type": "object"},
    },
}
STATES = ("queued", "running", "completed", "cancelled", "failed", "incomplete", "interrupted")
# Which machine did the work, said by that machine: a job's findings are its own, whoever passes them on.
WORKER_SCHEMA = {
    "type": "object", "required": ["node", "service"],
    "properties": {"node": {"type": "string"}, "service": {"type": "string"}, "version": {"type": "string"},
                   "modes": {"type": "array", "items": {"type": "string"}},
                   "parts": {"type": "array", "items": {"type": "string"}},
                   "apis": {"type": "array", "items": {"type": "string"}}, "place": {"type": "boolean"},
                   "held": {"type": "array", "items": {"type": "string"}}, "unreviewed": {"enum": ["robots", "never"]},
                   "approved": {"type": "object"}, "waiting": {"type": "array", "items": {"type": "string"}},
                   "archives": {"type": "integer"},
                   "tools": {"type": "array", "items": {"type": "string"}},
                   "search": {"type": "boolean"}, "vision": {"type": "boolean"},
                   "running": {"type": "integer"}, "queued": {"type": "integer"},
                   "capacity": {"type": "integer"}, "deadline_s": {"type": "integer"},
                   "accepting": {"type": "boolean"}, "started": {"type": "number"}},
}
JOB_SCHEMA = {
    "type": "object", "required": ["id", "state", "stage", "elapsed_ms"],
    "properties": {"id": IDENT, "state": {"enum": list(STATES)},
                   "stage": {"type": "string"}, "elapsed_ms": {"type": "integer"},
                   "worker": {"type": "string"}, "resumed": {"type": "boolean"},
                   "result": FINDINGS_SCHEMA, "attempts": {"type": "array", "items": {"type": "object"}}},
}
OUTPUT_SCHEMA = {
    "type": "object", "required": ["ok"],
    "properties": {"ok": {"type": "boolean"}, "error": {"type": "string"}, "id": IDENT,
                   "duplicate": {"type": "boolean"}, "worker": WORKER_SCHEMA,
                   "job": JOB_SCHEMA, "jobs": {"type": "array", "items": JOB_SCHEMA},
                   "watches": {"type": "array", "items": {"type": "object",
                                "properties": WATCH | {"id": IDENT, "state": {"enum": ["active", "cancelled"]}}}}},
}


def validate(value, spec):
    if not isinstance(value, dict) or value.keys() - spec["properties"].keys() or set(spec["required"]) - value.keys():
        raise Invalid("Unknown or missing shopping request fields.")
    for key, item in value.items():
        field = spec["properties"][key]
        kind = field["type"]
        if kind == "string":
            valid = (isinstance(item, str) and 0 < len(item) <= field["maxLength"]
                     and ("enum" not in field or item in field["enum"])
                     and ("pattern" not in field or re.fullmatch(field["pattern"], item)))
        else:
            valid = (type(item) in ((int,) if kind == "integer" else (int, float))
                     and field["minimum"] <= item <= field["maximum"])
        if not valid:
            raise Invalid(f"Invalid {key}.")
    return value


@dataclass(frozen=True)
class Request:
    mode: str = "research"
    product: str = ""
    compare_to: str = ""
    url: str = ""
    region: str = ""
    currency: str = ""
    visual_hint: str = ""
    parts: str = ""


class Attempt(TypedDict):
    action: Literal["search", "retrieve", "vision", "api"]
    status: str
    ms: int
    url: str


class Evidence(TypedDict):
    url: str
    retrieved_at: str
    quality: str
    title: str
    excerpts: list[str]
