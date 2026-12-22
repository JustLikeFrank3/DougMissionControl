"""Bounded research using trusted query templates and evidence from actual retrievals."""
import re
import resource
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

from .contract import CURRENCIES, MARKETS, PARTS, Attempt, Budget, Evidence, Invalid, domain_in, public_url
from .policy import API, COMMERCIAL, HOUSE, MAKERS, PAGES, UNREVIEWED, excluded
from .sources import ISO_PRICE, SPECS, Excluded, Failure, clean, product_nodes

# The makers whose own pages are ranked first, where they may be read at all: the access policy's
# list (a maker's site is a commercial source, and is read only once its terms have been).
MANUFACTURERS = {"apple.com", *MAKERS}
TOWER_DOCUMENTS = {
    "power_mac_g5": "https://support.apple.com/en-us/112316",
    "mac_pro_2019": "https://support.apple.com/en-us/118461",
    "mac_pro_2006_2012": "https://support.apple.com/en-us/112578",
}
TOWERS = {
    "power_mac_g5": "Apple Power Mac G5",
    "mac_pro_2006_2012": "Apple Mac Pro 2006 2012 tower",
    "mac_pro_2019": "Apple Mac Pro 2019",
}
ALIASES = (
    (r"\bAGV\s+KS6\s*S\b", "AGV K6 S"),
    (r"\bphotochromatic\b", "photochromic"),
)
TASKS = {
    "identify": ("exact model part number", "manufacturer specifications"),
    "research": ("manufacturer specifications", "retailer price availability"),
    "listings": ("retailer product price", "used marketplace listing"),
    "prices": ("buy retailer price", "completed sales"),
    "compatibility": ("manufacturer compatibility", "fitment dimensions manual", "replacement part specifications"),
    "listing": ("manufacturer specifications", "used completed sales", "retailer price"),
    "value": ("used completed sales", "retailer price", "review alternatives"),
    "compare": ("manufacturer specifications", "retailer price"),
    "availability": ("retailer in stock price", "buy part number"),
    # A subject, not a product: what is written about it, and nothing of who sells anything.
    "study": ("documentation", "reference"),
}
# A study asks each approved source whose own interface has a search, and reads this many of what
# each finds; and it keeps more of what a page says, since what the pages say is all it is for.
STUDY_SOURCES, STUDY_READ, STUDY_EXCERPTS, STUDY_ENOUGH = 4, 2, 5, 3
# The kinds of work that are about what a thing costs and where: a shop's own API is asked for these,
# and a result of these is a comparison only when more than one seller's price is in it.
PRICED = ("prices", "listings", "availability")
# A search made to find sellers, and the kinds of work in which an address the owner gives is a
# seller's: a page read for these is asked of its source as of a commercial one, whoever it is.
# Every phrase in TASKS is one or the other, and a test holds each to what it is.
FOR_SELLERS = re.compile(r"\b(?:retailer|price|buy|sales|marketplace|listing|stock)\b")
LISTED = PRICED + ("listing", "value")
# What the findings say that rests on the offers: made again whenever the offers change (conclude).
OFFER_LINES = ("No matching completed-sale price was verified. Asking prices alone do not establish sale value.",
               "No matching asking price or availability was verified.",
               "Only one seller's price was verified: this is not a comparison across sellers.")
KEPT = 24                   # how many matching offers a job's findings hold
# How a shop answered when it would not let a program read: it is not asked again in the same job.
# (Not a page that was missing or slow, which says nothing of the shop's other pages.)
TURNED_AWAY = ("authorization_failure", "unsupported_interaction")
PROFILES = (
    (r"CUDA|workstation|GPU|graphics card|RTX|Quadro|Precision|ThinkStation|Z[248] G", ("CPU architecture and exact workstation configuration",
         "PCIe generation, lanes and usable slots", "GPU length, thickness and clearance",
         "PSU capacity, auxiliary connectors and power budget", "Cooling under sustained load",
         "Linux distribution, NVIDIA driver and CUDA support")),
    (r"bracelet|end links?|lug width", ("Exact watch case reference", "Lug width and spring-bar placement",
         "Straight ends or case-specific fitted end links", "Case clearance and clasp dimensions")),
    (r"visor|face shield|photochrom", ("Exact helmet and generation", "Visor part number and mounting system",
         "Photochromic specification and regional variant")),
    (r"motorcycle|motorbike", ("Exact motorcycle model, year and trim", "Mounting points and clearance")),
    (r"audio|guitar|microphone|midi", ("Connectors, signal levels and power", "Required driver or protocol")),
)
SOLD = re.compile(r"(?:^|[.!] )(?:(?:this item |this listing )?sold for|completed sale:|winning bid:)\s*"
                  r"(?:(?:USD|CAD|GBP|EUR|AUD|NZD|JPY|CHF|US\$|C\$|[£€$])\s*)?([\d,]+(?:\.\d{1,2})?)",
                  re.I)
ACCESS = re.compile(r"captcha|access denied|just a moment|verify (?:that )?you are human|^log in to |^sign in to ", re.I)
ISO_COUNTRY = {"US": "USD", "CA": "CAD", "GB": "GBP", "AU": "AUD", "NZ": "NZD", "JP": "JPY", "CH": "CHF",
               "FR": "EUR", "DE": "EUR", "IT": "EUR"}


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


PUBLIC_MODELS = tuple(re.compile(pattern, re.I) for pattern in (
    r"\bAGV K[136](?: S)?\b", r"\bPower Mac G5\b",
    r"\bMac Pro (?:2006|2007|2008|2009|2010|2012|2019)\b",
    r"\bDell Precision (?:[357][0-9]{3}|T[357][0-9]{3})\b",
    r"\bHP Z[248](?:[0-9]{2})?(?: G[4-9])?\b",
    r"\bLenovo ThinkStation P[0-9]{3}\b", r"\b(?:NVIDIA )?RTX [2345][0-9]{3}(?: Ti| SUPER)?\b",
    r"\b(?:Seiko )?(?:SRPE|SRPD|SKX|SARB|SBDC)[0-9]{2,3}[A-Z]?[0-9]?\b",
))


def catalog_seed(text):
    """Only recognizable public model forms can seed a job from external text or vision."""
    matches = {match[0].upper() for pattern in PUBLIC_MODELS for match in pattern.finditer(text)}
    return next(iter(matches)) if len(matches) == 1 else ""


def normal(product):
    for pattern, standard in ALIASES:
        product = re.sub(pattern, standard, product, flags=re.I)
    return product


def terms(text):
    return set(re.findall(r"[^\W_]+", text.casefold()))


SMALL = {"for", "and", "with", "the", "used", "new", "a"}


def related(product, words):
    product = re.sub(r"\bface shield\b", "visor", normal(product), flags=re.I)
    words = re.sub(r"\bface shield\b", "visor", normal(words), flags=re.I)
    wanted = terms(product) - SMALL
    return bool(wanted) and wanted <= terms(words)


def ranked_excerpts(page, product, limit=3, longest=500):
    wanted = terms(product)
    desc = page.meta.get("og:description") or page.meta.get("description", "")
    rows = dict.fromkeys([desc, *page.blocks])
    scored = sorted((row for row in rows if 8 < len(row) <= longest and (SPECS.search(row) or terms(row) & wanted)),
                    key=lambda row: (len(wanted & terms(row)), bool(SPECS.search(row))), reverse=True)
    return [row[:360] for row in scored[:limit]]


# Words of a question that say nothing of its subject: a line is not about the subject for having one.
FILLER = {"about", "an", "are", "as", "at", "be", "between", "by", "can", "do", "does", "from", "how", "in", "into",
          "is", "it", "its", "of", "on", "or", "that", "this", "to", "use", "using", "what", "when", "which", "why"}


def study_excerpts(page, subject, limit):
    """What a source says of a subject: the lines that say most about it, in the order they stand.
    A line counts for each word of the subject it has, and a word counts for more the fewer lines
    of this page have it: on a page about SQLite every line says SQLite, and the lines wanted are
    the ones that say the rest. A heading says nothing by itself and is passed over."""
    wanted = (terms(subject) - SMALL - FILLER) or terms(subject)
    desc = page.meta.get("og:description") or page.meta.get("description", "")
    rows = [row for row in dict.fromkeys([desc, *page.blocks]) if 40 <= len(row) <= 1500 and not row.startswith("#")]
    has = [wanted & terms(row) for row in rows]
    lines = {word: sum(word in found for found in has) for word in wanted}
    # A line of code or a name by itself says less of a subject than a sentence does.
    said = lambda row: 1 if len(re.findall(r"[^\W\d_]{2,}", row)) >= 6 else 0.5
    weight = lambda index: said(rows[index]) * sum(1 / lines[word] for word in has[index])
    best = sorted((index for index, found in enumerate(has) if found), key=weight, reverse=True)[:limit]
    return [rows[index][:360] for index in sorted(best)]


def dollars(price):
    if isinstance(price, bool) or not isinstance(price, (float, int, str)):
        return None
    try:
        amount = Decimal(str(price).replace(",", ""))
        if amount.is_finite() and 0 < amount <= 1_000_000:
            return float(amount)
    except InvalidOperation:
        pass
    return None


def exact_offer(offer, page, source, node):
    if not isinstance(offer, dict) or str(offer.get("@type", "")).endswith("AggregateOffer"):
        return None
    # JSON-LD offers at a different URL cannot be attributed to the retrieved listing.
    if offer.get("url") and isinstance(offer["url"], str) and offer["url"].startswith("http"):
        try:
            if public_url(offer["url"]).rstrip("/") != source["url"].rstrip("/"):
                return None
        except Invalid:
            return None
    price = dollars(offer.get("price"))
    currency = clean(offer.get("priceCurrency"), 3).upper()
    if not price or currency not in CURRENCIES:
        return None
    availability = clean(offer.get("availability"), 120).rsplit("/", 1)[-1]
    sold_amounts = [dollars(match[1]) for row in source["excerpts"] for match in SOLD.finditer(row)]
    kind = "completed_sale" if source["quality"] == "marketplace" and price in sold_amounts else "asking"
    shipping = offer.get("shippingDetails")
    rate = shipping.get("shippingRate") if isinstance(shipping, dict) else None
    amount = None
    # Destination/eligibility details mean the rate cannot be generalized to the buyer.
    if (isinstance(rate, dict) and not shipping.get("shippingDestination")
            and rate.get("currency") == currency):
        amount = 0.0 if str(rate.get("value")) in ("0", "0.0", "0.00") else dollars(rate.get("value"))
    seller = offer.get("seller")
    public_seller = clean(seller.get("name")) if isinstance(seller, dict) and seller.get("@type") == "Organization" else ""
    methods = offer.get("availableDeliveryMethod")
    collected = (any(str(m).rsplit("/", 1)[-1] == "OnSitePickup" for m in (methods if isinstance(methods, list) else [methods]))
                 or bool(offer.get("availableAtOrFrom")))
    return {"price": price, "currency": currency, "kind": kind, "shipping": amount,
            "pickup": True if collected else None, "origin": "page",
            "availability": "Sold" if kind == "completed_sale" else availability or None,
            "seller": public_seller or urlsplit(source["url"]).hostname,
            "url": source["url"], "retrieved_at": source["retrieved_at"],
            "title": clean(node.get("name"), 150) or source["title"],
            "model": clean(node.get("mpn") or node.get("model"), 90) or None,
            "condition": (clean(offer.get("itemCondition"), 100).rsplit("/", 1)[-1]
                          or clean(page.meta.get("product:condition"), 100) or None),
            "quality": source["quality"]}


def api_offer(row, api, at):
    """An offer as a shop's own API gave it, in the shape a page's offer has. It is marked for what
    it is (an API's answer, not a page that was read) and by which API; it vouches for that shop's
    own addresses and no other; and it is matched to the product on its own name and model, as an
    offer on a page with several products is."""
    if not isinstance(row, dict):
        return None
    try:
        url = public_url(row.get("url") or "")
    except (Invalid, TypeError):
        return None
    price, currency = dollars(row.get("price")), clean(row.get("currency"), 3).upper()
    if not price or currency not in CURRENCIES or not domain_in(urlsplit(url).hostname, api.domains):
        return None
    shipping = 0.0 if str(row.get("shipping")) in ("0", "0.0", "0.00") else dollars(row.get("shipping"))
    return {"price": price, "currency": currency, "kind": "asking", "shipping": shipping,
            "pickup": True if row.get("pickup") is True else None, "origin": "api", "via": api.name,
            "availability": clean(row.get("availability"), 40) or None, "ref": clean(row.get("ref"), 24),
            "seller": clean(row.get("seller"), 80) or api.seller, "url": url, "retrieved_at": at,
            "title": clean(row.get("title"), 150), "model": clean(row.get("model"), 90) or None,
            "condition": clean(row.get("condition"), 40) or None, "quality": api.quality}


def answered(mode, parts, matched, assessment, other, sources, coverage, turned_away, place=False, left_out=0):
    """Each part of what was asked, and whether the findings answer it: yes, partly or no, and why
    as one word from a fixed list, with the counts it rests on. The kind of work is the first part.
    A part that was asked and not answered is said to be that: never left out."""
    asking = [o for o in matched if o["kind"] == "asking"]
    of, sellers = len(asking), len({o["seller"] for o in asking})
    rows = []

    def row(part, state, why="", **more):
        rows.append({"part": part, "answered": state, "why": why, **more})

    def counted(part, have, none):
        if not of:
            row(part, "no", "no_price")
        elif have == of:
            row(part, "yes", have=have, of=of)
        elif have:
            row(part, "partly", "some", have=have, of=of)
        else:
            row(part, "no", none, have=0, of=of)

    if mode in PRICED:
        # Two different things, counted apart: shops that were asked and refused, and sources that
        # the access policy left out, of which nothing was asked.
        if not of:
            row(mode, "no", "no_price", turned_away=turned_away, left_out=left_out)
        elif mode == "prices" and sellers == 1:
            row(mode, "partly", "one_seller", have=1, turned_away=turned_away, left_out=left_out)   # one price is not a comparison
        else:
            row(mode, "yes", have=sellers)
    else:
        row(mode, "yes" if coverage == "evidence_found" else "partly" if sources else "no",
            "" if coverage == "evidence_found" else "incomplete")
    for part in parts:
        if part == "shipping":
            counted(part, sum(o["shipping"] is not None for o in asking), "not_given")
        elif part == "stock":
            counted(part, sum(bool(o["availability"]) for o in asking), "not_said")
        elif part == "pickup":
            # Which shops offer collection is on their pages. Whether a store nearby has it needs a
            # place, and no place is sent to this worker: that half is never answered here.
            have = len({o["seller"] for o in asking if o.get("pickup")})
            asked = {o["seller"] for o in asking if o.get("stores") is not None}
            if asked:
                # A shop's API was asked about its stores near the ZIP code this worker was given.
                near = len({o["seller"] for o in asking if o.get("stores")})
                whole = len(asked) == sellers
                row(part, "yes" if whole else "partly", "" if whole else "some_sellers",
                    have=near, asked=len(asked), of=sellers)
            elif place:
                # A place is set, and no shop that answered can be asked about its stores.
                row(part, "partly" if have else "no", "no_store_source", have=have, of=sellers)
            else:
                row(part, "partly" if have else "no", "store_unknown" if have else "no_place", have=have, of=sellers)
        elif part == "compatibility":
            verdict = (assessment or {}).get("verdict")
            if not other:
                row(part, "no", "not_named")
            elif verdict in ("confirmed", "incompatible"):
                row(part, "yes", verdict)
            elif verdict == "probable":
                row(part, "partly", "probable")
            else:
                # No page says so outright. What the pages do say of it is passed on as it stands, each
                # line with its address: for the reader to weigh, not a verdict.
                said = [{"url": s["url"], "quality": s["quality"], "claim": line}
                        for s in sources for line in s["excerpts"] if related(other, line)][:3]
                row(part, "partly" if said else "no", "mentions" if said else "not_said",
                    **({"have": len(said), "mentions": said} if said else {}))
    return rows


def conclude(found, offers=(), compared=()):
    """What a job's findings say that rests on its offers, made from the offers its pages gave and
    whatever shops' API answers are handed in with them. The two are kept apart: the findings a job
    keeps are concluded from the pages alone, an API's answer is held separately for as long as its
    terms allow, and they are put together each time the job is read. When an answer has gone, the
    job reads as the pages left it. Any API offers already in `found` are taken out first."""
    got = dict(found)
    basis, mode, currency = got["basis"], got["mode"], got["currency"]
    fits = lambda rows: [o for o in rows if not currency or o["currency"] == currency]
    matched = [o for o in got["offers"] if o.get("origin") != "api"] + fits(offers)
    beside = [o for o in got["comparison_offers"] if o.get("origin") != "api"] + fits(compared)
    unresolved = [line for line in got["unresolved"] if line not in OFFER_LINES]
    if mode in ("listing", "prices", "value") and not any(o["kind"] == "completed_sale" for o in matched):
        unresolved.append(OFFER_LINES[0])
    if mode in ("listings", "prices", "availability", "value") and not matched:
        unresolved.append(OFFER_LINES[1])
    sellers = list(dict.fromkeys(o["seller"] for o in matched if o["kind"] == "asking"))
    if mode == "prices" and len(sellers) == 1:
        unresolved.append(OFFER_LINES[2])
    # An address the policy left out is not something that went wrong.
    problem = got["timed_out"] or any(a["status"] not in ("ok", "no_matches", "skipped_by_policy") for a in got["attempts"])
    coverage = ("incomplete" if problem or unresolved and got["sources"] else
                "evidence_found" if got["sources"] else basis["bare"])
    # No cut here: the pages' offers were cut when the job was run, and an API's answer is short. Cut
    # again, it would be the API's offers, last in the list, that fell off.
    got.update(offers=matched, comparison_offers=beside, market_ranges=market_ranges(matched),
               comparison_ranges=market_ranges(beside), unresolved=unresolved, sellers=sellers[:8], coverage=coverage,
               parts=answered(mode, basis["parts"], matched, got["compatibility"], got["compare_to"], got["sources"],
                              coverage, basis["turned_away"], basis["place"], basis.get("left_out", 0)))
    return got


def unpack(page, source):
    identities, offers = [], []
    for node in list(product_nodes(page))[:8]:
        manufacturer = node.get("brand") or node.get("manufacturer")
        if isinstance(manufacturer, dict):
            manufacturer = manufacturer.get("name")
        product = {"name": clean(node.get("name"), 150), "manufacturer": clean(manufacturer, 90),
                   "model": clean(node.get("model"), 90), "part_number": clean(node.get("mpn"), 90),
                   "source": source["url"], "quality": source["quality"], "specifications": {}}
        properties = node.get("additionalProperty")
        if isinstance(properties, list):
            product["specifications"] = {clean(p.get("name"), 70): clean(p.get("value"), 120)
                                         for p in properties[:10] if isinstance(p, dict) and p.get("name") and p.get("value")}
        if product["name"]:
            identities.append(product)
        rows = node.get("offers")
        for offer in (rows if isinstance(rows, list) else [rows])[:6]:
            item = exact_offer(offer, page, source, node)
            if item and item not in offers:
                offers.append(item)
    if not identities and source["quality"] == "manufacturer":
        explicit = re.compile(r"\b(?:model|part) (?:number|no\.)\s*[:#]?\s*([A-Z][A-Z0-9\-/]{2,18}|[0-9][A-Z0-9\-/]{3,18})\b", re.I)
        mark = next((match for row in source["excerpts"] if (match := explicit.search(row))), None)
        if mark and source["title"] and any(char.isdigit() for char in mark[1]):
            identities.append({"name": source["title"], "manufacturer": urlsplit(source["url"]).hostname,
                               "model": mark[1] if mark[0].lower().startswith("model") else "",
                               "part_number": mark[1] if mark[0].lower().startswith("part") else "",
                               "source": source["url"], "quality": source["quality"], "specifications": {}})
    if not offers:
        meta = page.meta
        row = exact_offer({"price": meta.get("product:price:amount") or meta.get("price"),
                           "priceCurrency": meta.get("product:price:currency") or meta.get("pricecurrency"),
                           "availability": meta.get("product:availability")}, page, source, {})
        if row:
            offers.append(row)
    if not offers and source["quality"] == "marketplace":
        for excerpt in source["excerpts"]:
            match = ISO_PRICE.search(excerpt)
            if match and re.search(r"asking price|price:|sold for|winning bid", excerpt, re.I):
                item = exact_offer({"price": match[2], "priceCurrency": match[1]}, page, source, {})
                if item:
                    offers.append(item)
                    break
    return identities, offers


def comparison(product, other, sources):
    """Confidence requires exact, adjacent fit evidence. Names alone never confirm."""
    criteria = next((checks for pattern, checks in PROFILES if re.search(pattern, product + " " + other, re.I)), ())
    if not product or not other:
        return {"verdict": "insufficient_evidence", "evidence": [], "checks": list(criteria)}
    matches = []
    end_links = set()
    for source in sources:
        if source["quality"] == "manufacturer" and related(other, source["title"]):
            for line in source["excerpts"]:
                if re.search(r"straight[- ]ends?|straight end links?", line, re.I):
                    end_links.add("straight")
                if re.search(r"fitted end links?|curved end links?", line, re.I):
                    end_links.add("fitted")
        for excerpt in source["excerpts"]:
            if not related(product, excerpt) or not related(other, excerpt):
                continue
            if re.search(r"not (?:compatible|supported)|does not fit|incompatible|will not fit", excerpt, re.I):
                matches.append(("incompatible", source, excerpt))
            elif ("?" not in excerpt and not re.search(r"may fit|might fit|unconfirmed|cannot confirm", excerpt, re.I)
                  and re.search(r"\b(?:fits|compatible with|designed for|supported on|approved for)\b", excerpt, re.I)):
                matches.append(("compatible", source, excerpt))
    directions = {direction for direction, _, _ in matches}
    evidence = [{"url": s["url"], "claim": e, "quality": s["quality"]} for _, s, e in matches][:4]
    verdict = "insufficient_evidence"
    tested = []
    for target, pattern, required in [
        ("GPU length", r"(?:GPU|graphics card).{0,36}?(?:clearance|maximum length)\s*[:=]?\s*(\d{2,4})\s*mm",
         r"(?:(?:length|dimensions?)\s*[:=]?\s*|\b)(\d{2,4})\s*mm\s*(?:long|length)"),
        ("Lug width", r"lug width\s*[:=]?\s*(\d{2})\s*mm",
         r"(?:end link width|bracelet width at lugs)\s*[:=]?\s*(\d{2})\s*mm"),
    ]:
        pair = []
        for model, expression in ((product, pattern), (other, required)):
            found = []
            for src in sources:
                if src["quality"] != "manufacturer" or not related(model, src["title"]):
                    continue
                found.extend((int(match[1]), src["url"], line) for line in src["excerpts"]
                             if (match := re.search(expression, line, re.I)))
            pair.append(found)
        if all(vals and len({v[0] for v in vals}) == 1 for vals in pair):
            (limit, url1, line1), (actual, url2, line2) = (entries[0] for entries in pair)
            fits = actual <= limit if target == "GPU length" else actual == limit
            tested.append({"check": target, "verdict": "within_limit" if fits else "mismatch",
                           "limit_mm": limit, "part_mm": actual, "sources": [url1, url2]})
            if not fits:
                evidence.extend({"url": url, "claim": line, "quality": "manufacturer"}
                                for url, line in ((url1, line1), (url2, line2)))
    mismatch = any(row["verdict"] == "mismatch" for row in tested)
    if directions == {"compatible"}:
        authoritative = any(s["quality"] == "manufacturer" for _, s, _ in matches)
        # A general statement of fit cannot verify a custom build or fitted case geometry.
        if authoritative and not re.search(r"CUDA|GPU|workstation", product + " " + other, re.I):
            verdict = "confirmed"
        elif any(s["quality"] in ("manufacturer", "retailer_or_reference") for _, s, _ in matches):
            verdict = "probable"
    elif directions == {"incompatible"} and any(s["quality"] == "manufacturer" for _, s, _ in matches):
        verdict = "incompatible"
    if mismatch:
        verdict = "insufficient_evidence" if verdict == "confirmed" else "incompatible"
    if verdict == "insufficient_evidence" and not matches and not mismatch and end_links == {"straight"}:
        if any(row["check"] == "Lug width" and row["verdict"] == "within_limit" for row in tested):
            verdict = "probable"
    return {"verdict": verdict, "evidence": evidence, "checks": list(criteria), "dimensions": tested,
            "end_links": next(iter(end_links)) if len(end_links) == 1 else None}


def listing_details(source, offers, visual, page=None):
    if not source and not visual:
        return None
    excerpts = source["excerpts"] if source else []
    claims = list(dict.fromkeys([*excerpts, *(page.blocks if page else [])]))
    fields = {key: next((line[:240] for line in claims if pattern.search(line)), None) for key, pattern in {
        "configuration": re.compile(r"configuration:|\b(?:RAM|SSD|storage|processor)\b", re.I),
        "condition": re.compile(r"condition:|\b(?:used|refurbished|open box)\b", re.I),
        "accessories": re.compile(r"\bincludes?\b|accessories:|included", re.I),
        "location": re.compile(r"location:|ships from|item location", re.I),
    }.items()}
    fields.update({key: visual[key] for key in fields if visual.get(key) and not fields[key]})
    if offers and offers[0]["condition"]:
        fields["condition"] = offers[0]["condition"]
    price = offers[0] if offers else None
    if price is None and visual.get("asking_price") and visual.get("currency") in CURRENCIES:
        amount = dollars(visual["asking_price"])
        if amount:
            price = {"price": amount, "currency": visual["currency"], "kind": "asking", "quality": "image_observation"}
    return {**fields, "title": source["title"] if source else visual.get("product"),
            "url": source["url"] if source else None, "price": price,
            "seller_claims": excerpts or visual.get("seller_claims"),
            "missing": [key for key, value in (fields | {"price": price}).items() if not value],
            "red_flags": [row[:240] for row in claims if re.search(
                r"as.is|untested|parts only|no returns|wire transfer|deposit required|no power", row, re.I)][:6],
            "seller_questions": ["What are the exact model, revision and included parts?", "Can you show it working?",
                                 "What are the total delivered cost and return terms?"]}


def market_ranges(offers):
    rows = {}
    for item in offers:
        key = (item["currency"], item["kind"])
        rows.setdefault(key, []).append(item["price"])
    return [{"currency": currency, "kind": kind, "lowest_item_price": min(values),
             "highest_item_price": max(values), "observations": len(values)}
            for (currency, kind), values in sorted(rows.items())]


def value_comparison(direct, offers, matched):
    listing = next((offer for offer in offers if direct and offer["url"] == direct["url"]
                    and offer["kind"] == "asking"), None)
    if not listing:
        return {"verdict": "insufficient_evidence"}
    sales = [offer for offer in matched if offer["kind"] == "completed_sale"
             and offer["currency"] == listing["currency"]
             and listing["condition"] and offer["condition"] == listing["condition"]
             and listing["model"] and offer["model"] == listing["model"]]
    if len(sales) < 2:
        return {"verdict": "insufficient_comparable_sales", "comparable_sales": len(sales)}
    low, high = min(offer["price"] for offer in sales), max(offer["price"] for offer in sales)
    verdict = ("above_observed_sales" if listing["price"] > high else
               "below_observed_sales" if listing["price"] < low else "within_observed_sales")
    return {"verdict": verdict, "comparable_sales": len(sales), "basis": "item_price",
            "currency": listing["currency"], "observed_low": low, "observed_high": high,
            "sources": [offer["url"] for offer in sales]}


class Research:
    def __init__(self, search, fetch, vision, manufacturer_domains=(), apis=(), policy=None, find=None, finders=None):
        self.search, self.fetch, self.vision = search, fetch, vision
        # The approved sources' own searches, where their interfaces have one (sources.Reader.find):
        # asked for a study, each through the access method the policy names for it.
        self.find, self.finders = find, finders
        # Shops' own APIs, each asked with a key its owner signed up for: sources of offers beside
        # the pages that are read. None is set up unless the worker's settings name one.
        # The access policy: asked before a page is asked for, and before an API is. `fetch` asks it
        # again at every address it is sent on to (sources.Reader).
        self.policy = policy or HOUSE
        # A shop's API is asked only where the policy names that adapter for that shop and holds
        # nothing against it, and only when it says how long its answers may be kept.
        self.apis = tuple(api for api in apis if api.keep_s > 0 and self.policy.api(api.name))
        self.manufacturers = set(manufacturer_domains) | MANUFACTURERS

    def run(self, request, image, progress, checkpoint, providers=True):
        attempts: list[Attempt] = []
        sources: list[Evidence] = []
        products, offers = [], []
        seen, seen_queries = set(), set()
        about = {}                  # a page that is about one product: what its title and address say of it
        begin = time.monotonic()
        cpu = time.thread_time()
        product, other = normal(request.product), normal(request.compare_to)
        visual, direct, direct_page = {}, None, None
        currency = request.currency or ISO_COUNTRY.get(request.region)
        parts = tuple(part for part in PARTS if part in request.parts.split(",") and part != request.mode)
        pages = 12 + 6 * ("compatibility" in parts)         # a part with searches of its own has pages of its own
        shut = set()                # shops that turned a request away in this job: not asked again in it
        given = {}                  # what each shop's API answered: kept apart from what the pages gave
        skipped = {}                # sources the access policy left out: nothing was asked of them
        standings = {}              # how each host that was read stands (permitted, or not reviewed)
        asking = {api.name for api in self.apis}

        def leave_out(standing, address):
            if standing.api and standing.api in asking:
                return              # its pages are not read, and it is not left out: its API is asked
            why = "api_not_set_up" if standing.api else standing.why
            row = skipped.setdefault((standing.site, why), {"source": standing.key, "site": standing.site,
                                                            "access": standing.access, "why": why, "addresses": set()})
            row["addresses"].add(address)

        def observe(action, fn, url=""):
            checkpoint()
            progress(action, attempts)
            started = time.monotonic()
            try:
                result = fn()
                status = "ok" if result else "no_matches"
            except Failure as exc:
                result, status = None, str(exc)
            except Budget:
                attempts.append({"action": action, "status": "time_budget_exhausted",
                                 "ms": round((time.monotonic() - started)*1000), "url": url})
                raise
            attempts.append({"action": action, "status": status, "ms": round((time.monotonic() - started)*1000),
                             "url": url})
            progress(action, attempts)
            return result

        def inspect(url, target, listing=False, selling=False):
            nonlocal direct_page
            try:
                url = public_url(url)
            except Invalid:
                return None
            key = urlsplit(url).netloc + urlsplit(url).path.rstrip("/")
            if key in seen or urlsplit(url).hostname in shut:
                return None
            standing = self.policy.standing(urlsplit(url).hostname, selling)
            if not standing.open:
                # Decided before anything is sent, and it takes none of the job's pages: an address
                # found by search and one the owner gave himself are treated alike.
                leave_out(standing, key)
                return None
            if len(seen) >= pages:
                return None
            seen.add(key)
            def fetch_page():
                try:
                    landed, page = self.fetch(url, checkpoint, selling)
                except Excluded as exc:
                    # Found on the way: its robots.txt, or an address it was sent on to.
                    leave_out(exc.standing, key)
                    raise
                title = page.meta.get("og:title") or page.title
                if ACCESS.search(title) or (not list(product_nodes(page)) and
                                            any(ACCESS.search(row) for row in page.blocks[:4])):
                    raise Failure("unsupported_interaction")
                return landed, page, title
            resolved = observe("retrieve", fetch_page, url)
            if not resolved:
                if attempts[-1]["status"] in TURNED_AWAY:
                    shut.add(urlsplit(url).hostname)        # one refusal is the shop's answer for this job
                return None
            landed, page, title = resolved
            if listing:
                direct_page = page
            wanted = terms(target or product) - SMALL
            # A product is named near the top of its page; a subject may come up anywhere in a document.
            near = page.blocks[:400 if request.mode == "study" else 40]
            if (not listing and wanted and not list(product_nodes(page)) and not wanted & terms(title)
                    and not any(wanted & terms(row) for row in near)):
                if standing.reads:
                    # What its own interface gave is the document, and the document says nothing of
                    # the subject: nothing was refused, and the next thing it found is still read.
                    attempts[-1]["status"] = "no_matches"
                    return None
                # A page that came back and says nothing of the product (a shop's "are you a person"
                # page under an ordinary title): it was not read, and it is not a source.
                attempts[-1]["status"] = "unsupported_interaction"
                shut.add(urlsplit(url).hostname)
                return None
            seen.add(urlsplit(landed).netloc + urlsplit(landed).path.rstrip("/"))
            if any(s["url"].rstrip("/") == landed.rstrip("/") for s in sources):
                return None
            host = urlsplit(landed).hostname
            stands = self.policy.standing(host)
            quality = ("manufacturer" if domain_in(host, self.manufacturers) else
                       "marketplace" if domain_in(host, MARKETS) else
                       stands.kind if stands.open and stands.kind and stands.kind != COMMERCIAL else "retailer_or_reference")
            # Whether anybody has read this source's terms: a page read on its robots.txt alone says so.
            # And how it was read: its page, or its own published interface in place of the page.
            source = {"url": landed, "retrieved_at": utc(), "quality": quality, "access": stands.access,
                      "method": API if stands.reads else PAGES, "title": clean(title, 150),
                      # A study keeps more of what a source says, and of its longer paragraphs the start.
                      "excerpts": (study_excerpts(page, target or product, STUDY_EXCERPTS)
                                   if request.mode == "study" else ranked_excerpts(page, target or product))}
            if stands.credit:
                source["credit"] = stands.credit        # what its terms ask to be said with what came from it
            identities, prices = unpack(page, source)
            if prices and source["access"] == UNREVIEWED:
                # It offers the thing for sale, so it is a seller's page, and nobody has read this
                # seller's terms: it was asked as some other kind of source and is not one. Nothing of
                # the page is kept, and the source is not read again.
                self.policy.found_selling(host)
                leave_out(excluded(self.policy.standing(host), "found_selling"), key)
                attempts[-1]["status"] = "skipped_by_policy"
                if listing:
                    direct_page = None      # and nothing of it is read for the listing's details either
                return None
            sources.append(source)
            products.extend(identities)
            offers.extend(prices)
            if len({row["name"].casefold() for row in identities}) <= 1:
                # A shop names one product several ways: "SuperColor Smart Light 1-Pack" on the price,
                # "Color Smart Bulb 800lm" in the page's title, "color-800-e26" in its address, "E26" among
                # its specifications. On a page that sells one product they are all that product. A page
                # with several products vouches for none of them: each is matched on its own name.
                about[landed] = " ".join([source["title"], re.sub(r"[^a-z0-9]+", " ", urlsplit(landed).path.lower()),
                                          *(str(value) for row in identities[:1] for value in row["specifications"].values())])
            return source

        tower = request.visual_hint
        tower_source = None
        timed_out = False
        try:
            if image:
                result = observe("vision", lambda: self.vision(image))
                if isinstance(result, dict):
                    visual = {key: clean(result.get(key), 180) for key in
                              ("product", "model", "manufacturer", "configuration", "asking_price", "currency",
                               "condition", "accessories", "location", "seller_claims", "tower")}
            tower = visual.get("tower") or request.visual_hint
            # An uploaded image and its model transcript never seed arbitrary external queries.
            product = product or TOWERS.get(tower, "") or catalog_seed(" ".join(
                visual.get(key, "") for key in ("manufacturer","product","model")))
            if request.url:
                direct = inspect(request.url, product, listing=True, selling=request.mode in LISTED)
                if direct and not product:
                    product = catalog_seed(direct["title"])
            documentation = tower or next((name for name, model in TOWERS.items()
                                             if related(model, product)), "")
            if documentation in TOWER_DOCUMENTS:
                tower_source = inspect(TOWER_DOCUMENTS[documentation], product)

            def search(target, suffix, selling=None):
                # What the search is for decides how its results are asked: one for sellers, or any
                # search of a job that is about prices, finds pages that are wanted as sellers' pages.
                if selling is None:
                    selling = request.mode in PRICED or bool(FOR_SELLERS.search(suffix))
                query = " ".join((target, suffix)).strip()
                if not target or query in seen_queries:
                    return
                seen_queries.add(query)
                hits = observe("search", lambda: self.search(query, request.region))
                if hits is None:
                    return
                # Of results as near the product: a source from the approved registry first.
                approved = lambda host: (lambda stands: stands.open and stands.access != UNREVIEWED)(self.policy.standing(host))
                ordered = sorted(hits, key=lambda hit: (related(target, hit[0]), approved(urlsplit_safe(hit[1])),
                                 domain_in(urlsplit_safe(hit[1]), self.manufacturers)), reverse=True)
                inspected = tried = 0
                for _, url in ordered:
                    before = len(seen)
                    read = inspect(url, target, selling=selling)
                    if len(seen) == before:
                        continue                    # seen already
                    # Two pages read for each search. A shop that turns the request away has not been
                    # read, and the next result is tried in its place: a few of them, not all.
                    tried += 1
                    inspected += int(read is not None)
                    if inspected >= 2 or tried >= 5:
                        break

            seed = product if product else other
            combined = " ".join(dict.fromkeys(filter(None, [product, other]))) if request.mode == "compatibility" else seed
            if request.mode == "study" and seed and self.find:
                # First the approved sources themselves, each asked through its own interface for
                # what it has on the subject: a few sources, and a few of what each finds.
                def asked_of(name):
                    try:
                        return self.find(name, seed, checkpoint)
                    except Excluded:
                        return None             # not to be asked after all: as if it had no search
                for name in list(self.finders() if self.finders else ())[:STUDY_SOURCES]:
                    rule = self.policy.reader(name)
                    hits = observe("search", lambda: asked_of(name), f"https://{rule.domains[0]}/" if rule else "")
                    read = 0
                    for _, url in (hits or [])[:STUDY_READ + 2]:
                        read += int(inspect(url, seed, selling=False) is not None)
                        if read >= STUDY_READ:
                            break
            # A study turns to the open web only where the approved sources gave it little: what a
            # web search finds is mostly sources nobody here has reviewed.
            enough = request.mode == "study" and sum(s["access"] != UNREVIEWED for s in sources) >= STUDY_ENOUGH
            if not enough:
                for suffix in TASKS[request.mode]:
                    search(combined, suffix)
            # An empty result or rejection still gets a shorter variant and a distinct search path.
            if seed and not enough and (not sources or not any(related(seed, s["title"]) for s in sources)):
                shorter = re.sub(r"\b(?:used|new|genuine|replacement|original|aftermarket|compatible)\b", "", seed, flags=re.I)
                search(" ".join(shorter.split()) or seed, "")
            alternate = re.sub(r"\bvisor\b", "face shield", combined, flags=re.I)
            if alternate != combined:
                search(alternate, "manufacturer part number")
            if request.mode in ("compatibility", "compare", "listing", "value") and other:
                search(other, "manufacturer specifications")
                search(other if request.mode == "compare" else seed, "part number manual")
            if "compatibility" in parts and product and other:
                # Asked beside the prices: whether it works with something. Two searches of its own.
                both = " ".join(dict.fromkeys([product, other]))
                for suffix in ("manufacturer compatibility", "specifications"):
                    search(both, suffix, selling=False)     # what it works with, not what it costs
            if request.mode in PRICED and product:
                # Not for a price watch (providers False): what an API gives is not kept to be tracked.
                for api in (self.apis if providers else ()):
                    rows = observe("api", lambda: api.offers(product, request.region), api.address)
                    if rows is None:
                        continue
                    at = utc()
                    # The API's answer is a source of its own kind: the address is the API's, and
                    # nothing of a page is quoted from it.
                    sources.append({"url": api.address, "retrieved_at": at, "quality": api.quality,
                                    "access": "api_only", "title": clean(api.title, 150), "excerpts": []})
                    kept = [o for row in (rows if isinstance(rows, list) else [])[:20] if (o := api_offer(row, api, at))]
                    named = lambda o: o["title"] + " " + (o["model"] or "")
                    mine = [o for o in kept if related(product, named(o))]
                    if "pickup" in parts and api.place:
                        # Which of its stores near the ZIP code have it: asked only when collection was
                        # asked about, only where a ZIP was set for this worker, and of a few offers.
                        for o in [o for o in mine if o["pickup"] and o["ref"]][:3]:
                            near = observe("api", lambda: api.stores(o["ref"]), api.address)
                            if near is not None:
                                o["stores"] = [{"name": clean(s.get("name"), 60), "city": clean(s.get("city"), 40),
                                                "state": clean(s.get("state"), 20), "miles": dollars(s.get("miles"))}
                                               for s in near if isinstance(s, dict)][:3]
                    for o in kept:
                        o.pop("ref")
                    given[api.name] = {"retrieved_at": at, "offers": mine[:12],
                                       "compared": [o for o in kept if other and related(other, named(o))][:12]}

        except Budget:
            timed_out = True

        if tower in TOWERS:
            visual["tower_candidate"] = TOWERS[tower]
            if tower_source:
                visual["reference_url"] = tower_source["url"]
        exact_products = [row for row in products if not product or related(product, row["name"] + " " + row["part_number"])]
        model_ids = {(p["part_number"] or p["model"]).casefold() for p in exact_products
                     if p["quality"] == "manufacturer" and (p["model"] or p["part_number"])}
        identity_status = ("verified" if len(model_ids) == 1
                           else "probable" if exact_products or tower in TOWERS or visual.get("model")
                           else "insufficient_evidence")
        # Keep results from different products out of the same price range.
        said = lambda o: " ".join([o["title"], o["model"] or "", about.get(o["url"], "")])
        matched = [o for o in offers if (not currency or o["currency"] == currency)
                   and ((product and related(product, said(o))) or
                        (not request.product and direct and o["url"] == direct["url"]))]
        compared = [o for o in offers if other and related(other, said(o))
                    and (not currency or o["currency"] == currency)]
        assessment = (comparison(product, other, sources)
                      if request.mode in ("compatibility", "listing", "value") or "compatibility" in parts and other
                      else None)
        if assessment and re.search(r"Power Mac G5", product, re.I) and re.search(r"CUDA", product + " " + other, re.I):
            assessment["checks"].append("PowerPC architecture requires explicit OS, driver and CUDA evidence.")
            proof = next((s for s in sources if s["quality"] == "manufacturer" and
                          any(re.search(r"PowerPC", row, re.I) for row in s["excerpts"])), None)
            if proof and re.search(r"modern|current|linux|RTX", other, re.I):
                assessment["verdict"] = "incompatible"
                assessment["evidence"].append({"url": proof["url"], "quality": "manufacturer",
                                               "claim": "The cited specifications identify a PowerPC system."})
        unresolved = []
        if request.mode == "study":
            # A subject has no model to verify. What is short is said of the sources instead.
            if not product:
                unresolved.append("Name the subject to look up.")
            elif not sources:
                unresolved.append("No source that could be read says anything of the subject.")
            elif not any(s["access"] != UNREVIEWED for s in sources):
                unresolved.append("Nothing from the approved registry was read: every source is one whose terms "
                                  "nobody has read.")
        else:
            if not product:
                unresolved.append("Identify the public product name or exact model to search comparable offers.")
            if len(model_ids) > 1:
                unresolved.append("Multiple manufacturer part numbers matched. Determine the variant before buying.")
            elif identity_status != "verified":
                unresolved.append("An exact manufacturer model or part number remains unverified.")
        if assessment and assessment["verdict"] in ("insufficient_evidence", "probable"):
            unresolved.append("Verify each relevant installation constraint before treating the products as compatible.")
        if visual:
            unresolved.append("Image observations are provisional. Confirm labels and seller claims with documentation.")
        peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform == "darwin":
            peak_rss //= 1024  # Darwin reports bytes and Linux reports KiB.
        found = {"coverage": "", "timed_out": timed_out, "mode": request.mode, "product_query": product, "compare_to": other,
                "region": request.region, "currency": currency, "identity": identity_status,
                "confidence": "high" if identity_status == "verified" else "medium" if identity_status == "probable" else "low",
                "products": (exact_products + [p for p in products if p not in exact_products])[:6],
                "visual": visual or None, "compatibility": assessment,
                "listing": listing_details(direct, [o for o in offers if direct and o["url"] == direct["url"]], visual, direct_page)
                if request.mode in ("listing", "value") else None,
                "offers": matched[:KEPT], "comparison_offers": compared[:KEPT], "sources": sources,
                "product_comparison": [{"product": candidate,
                    "products": [p for p in products if related(candidate, p["name"] + " " + p["part_number"])][:3],
                    "evidence": [s["url"] for s in sources if related(candidate, s["title"])][:4]}
                    for candidate in (product, other)] if request.mode == "compare" else None,
                "value_assessment": value_comparison(direct, offers, matched)
                if request.mode in ("listing", "value") else None,
                "unresolved": unresolved, "attempts": attempts,
                # What the conclusions rest on beside the offers: kept, so that they can be made again.
                # Left out by the access policy, apart from what was asked and refused (attempts).
                "skipped": [{**row, "addresses": len(row["addresses"])} for row in skipped.values()][:12],
                "basis": {"parts": list(parts), "turned_away": len(shut), "left_out": len(skipped),
                          "place": any(api.place for api in self.apis),
                          "bare": "incomplete" if not attempts or image or request.url else "no_matches"},
                "metrics": {"workflow_ms": round((time.monotonic() - begin)*1000),
                            "calls": len(attempts), "search_ms": sum(a["ms"] for a in attempts if a["action"] == "search"),
                            "retrieval_ms": sum(a["ms"] for a in attempts if a["action"] == "retrieve"),
                            "api_ms": sum(a["ms"] for a in attempts if a["action"] == "api"),
                            "vision_ms": sum(a["ms"] for a in attempts if a["action"] == "vision"),
                            "worker_text_model_calls": 0, "worker_cpu_ms": round((time.thread_time() - cpu)*1000),
                            "worker_peak_rss_kib": peak_rss}}
        result = conclude(found, [o for data in given.values() for o in data["offers"]],
                          [o for data in given.values() for o in data["compared"]])
        if given:
            # Handed back beside the findings, not in them: whoever keeps the job keeps this apart.
            result["provider_data"] = given
        return result


def urlsplit_safe(url):
    try:
        return urlsplit(public_url(url)).hostname or ""
    except Invalid:
        return ""
