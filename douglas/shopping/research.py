"""Bounded research using trusted query templates and evidence from actual retrievals."""
import re
import resource
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

from .contract import CURRENCIES, MARKETS, Attempt, Budget, Evidence, Invalid, domain_in, public_url
from .sources import ISO_PRICE, SPECS, Failure, clean, product_nodes

MANUFACTURERS = {
    "agv.com", "apple.com", "dell.com", "hp.com", "lenovo.com", "nvidia.com", "amd.com",
    "intel.com", "seikowatches.com", "citizenwatch.com", "casio.com", "garmin.com", "asus.com",
    "corsair.com", "seasonic.com", "fractal-design.com", "yamaha.com", "shure.com",
}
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
}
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


def ranked_excerpts(page, product, limit=3):
    wanted = terms(product)
    desc = page.meta.get("og:description") or page.meta.get("description", "")
    rows = dict.fromkeys([desc, *page.blocks])
    scored = sorted((row for row in rows if 8 < len(row) <= 500 and (SPECS.search(row) or terms(row) & wanted)),
                    key=lambda row: (len(wanted & terms(row)), bool(SPECS.search(row))), reverse=True)
    return [row[:360] for row in scored[:limit]]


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
    return {"price": price, "currency": currency, "kind": kind, "shipping": amount,
            "availability": "Sold" if kind == "completed_sale" else availability or None,
            "seller": public_seller or urlsplit(source["url"]).hostname,
            "url": source["url"], "retrieved_at": source["retrieved_at"],
            "title": clean(node.get("name"), 150) or source["title"],
            "model": clean(node.get("mpn") or node.get("model"), 90) or None,
            "condition": (clean(offer.get("itemCondition"), 100).rsplit("/", 1)[-1]
                          or clean(page.meta.get("product:condition"), 100) or None),
            "quality": source["quality"]}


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
    def __init__(self, search, fetch, vision, manufacturer_domains=()):
        self.search, self.fetch, self.vision = search, fetch, vision
        self.manufacturers = set(manufacturer_domains) | MANUFACTURERS

    def run(self, request, image, progress, checkpoint):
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

        def inspect(url, target, listing=False):
            nonlocal direct_page
            try:
                url = public_url(url)
            except Invalid:
                return None
            key = urlsplit(url).netloc + urlsplit(url).path.rstrip("/")
            if key in seen or len(seen) >= 12:
                return None
            seen.add(key)
            def fetch_page():
                landed, page = self.fetch(url, checkpoint)
                title = page.meta.get("og:title") or page.title
                if ACCESS.search(title) or (not list(product_nodes(page)) and
                                            any(ACCESS.search(row) for row in page.blocks[:4])):
                    raise Failure("unsupported_interaction")
                return landed, page, title
            resolved = observe("retrieve", fetch_page, url)
            if not resolved:
                return None
            landed, page, title = resolved
            if listing:
                direct_page = page
            wanted = terms(target or product) - SMALL
            if (not listing and wanted and not list(product_nodes(page)) and not wanted & terms(title)
                    and not any(wanted & terms(row) for row in page.blocks[:40])):
                # A page that came back and says nothing of the product (a shop's "are you a person"
                # page under an ordinary title): it was not read, and it is not a source.
                attempts[-1]["status"] = "unsupported_interaction"
                return None
            seen.add(urlsplit(landed).netloc + urlsplit(landed).path.rstrip("/"))
            if any(s["url"].rstrip("/") == landed.rstrip("/") for s in sources):
                return None
            host = urlsplit(landed).hostname
            quality = ("manufacturer" if domain_in(host, self.manufacturers) else
                       "marketplace" if domain_in(host, MARKETS) else "retailer_or_reference")
            source = {"url": landed, "retrieved_at": utc(), "quality": quality,
                      "title": clean(title, 150), "excerpts": ranked_excerpts(page, target or product)}
            sources.append(source)
            identities, prices = unpack(page, source)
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
                direct = inspect(request.url, product, listing=True)
                if direct and not product:
                    product = catalog_seed(direct["title"])
            documentation = tower or next((name for name, model in TOWERS.items()
                                             if related(model, product)), "")
            if documentation in TOWER_DOCUMENTS:
                tower_source = inspect(TOWER_DOCUMENTS[documentation], product)

            def search(target, suffix):
                query = " ".join((target, suffix)).strip()
                if not target or query in seen_queries:
                    return
                seen_queries.add(query)
                hits = observe("search", lambda: self.search(query, request.region))
                if hits is None:
                    return
                ordered = sorted(hits, key=lambda hit: (related(target, hit[0]),
                                 domain_in(urlsplit_safe(hit[1]), self.manufacturers)), reverse=True)
                inspected = tried = 0
                for _, url in ordered:
                    before = len(seen)
                    read = inspect(url, target)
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
            for suffix in TASKS[request.mode]:
                search(combined, suffix)
            # An empty result or rejection still gets a shorter variant and a distinct search path.
            if seed and (not sources or not any(related(seed, s["title"]) for s in sources)):
                shorter = re.sub(r"\b(?:used|new|genuine|replacement|original|aftermarket|compatible)\b", "", seed, flags=re.I)
                search(" ".join(shorter.split()) or seed, "")
            alternate = re.sub(r"\bvisor\b", "face shield", combined, flags=re.I)
            if alternate != combined:
                search(alternate, "manufacturer part number")
            if request.mode in ("compatibility", "compare", "listing", "value") and other:
                search(other, "manufacturer specifications")
                search(other if request.mode == "compare" else seed, "part number manual")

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
        assessment = comparison(product, other, sources) if request.mode in ("compatibility", "listing", "value") else None
        if assessment and re.search(r"Power Mac G5", product, re.I) and re.search(r"CUDA", product + " " + other, re.I):
            assessment["checks"].append("PowerPC architecture requires explicit OS, driver and CUDA evidence.")
            proof = next((s for s in sources if s["quality"] == "manufacturer" and
                          any(re.search(r"PowerPC", row, re.I) for row in s["excerpts"])), None)
            if proof and re.search(r"modern|current|linux|RTX", other, re.I):
                assessment["verdict"] = "incompatible"
                assessment["evidence"].append({"url": proof["url"], "quality": "manufacturer",
                                               "claim": "The cited specifications identify a PowerPC system."})
        unresolved = []
        if not product:
            unresolved.append("Identify the public product name or exact model to search comparable offers.")
        if len(model_ids) > 1:
            unresolved.append("Multiple manufacturer part numbers matched. Determine the variant before buying.")
        elif identity_status != "verified":
            unresolved.append("An exact manufacturer model or part number remains unverified.")
        if assessment and assessment["verdict"] in ("insufficient_evidence", "probable"):
            unresolved.append("Verify each relevant installation constraint before treating the products as compatible.")
        if request.mode in ("listing", "prices", "value") and not any(o["kind"] == "completed_sale" for o in matched):
            unresolved.append("No matching completed-sale price was verified. Asking prices alone do not establish sale value.")
        if request.mode in ("listings", "prices", "availability", "value") and not matched:
            unresolved.append("No matching asking price or availability was verified.")
        if visual:
            unresolved.append("Image observations are provisional. Confirm labels and seller claims with documentation.")
        problem = timed_out or any(a["status"] not in ("ok", "no_matches") for a in attempts)
        coverage = ("incomplete" if problem or unresolved and sources else "evidence_found" if sources else
                    "incomplete" if not attempts or image or request.url else "no_matches")
        peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform == "darwin":
            peak_rss //= 1024  # Darwin reports bytes and Linux reports KiB.
        return {"coverage": coverage, "timed_out": timed_out, "mode": request.mode, "product_query": product, "compare_to": other,
                "region": request.region, "currency": currency, "identity": identity_status,
                "confidence": "high" if identity_status == "verified" else "medium" if identity_status == "probable" else "low",
                "products": (exact_products + [p for p in products if p not in exact_products])[:6],
                "visual": visual or None, "compatibility": assessment,
                "listing": listing_details(direct, [o for o in offers if direct and o["url"] == direct["url"]], visual, direct_page)
                if request.mode in ("listing", "value") else None,
                "offers": matched[:8], "comparison_offers": compared[:8], "market_ranges": market_ranges(matched),
                "comparison_ranges": market_ranges(compared), "sources": sources,
                "product_comparison": [{"product": candidate,
                    "products": [p for p in products if related(candidate, p["name"] + " " + p["part_number"])][:3],
                    "evidence": [s["url"] for s in sources if related(candidate, s["title"])][:4]}
                    for candidate in (product, other)] if request.mode == "compare" else None,
                "value_assessment": value_comparison(direct, offers, matched)
                if request.mode in ("listing", "value") else None,
                "unresolved": unresolved, "attempts": attempts,
                "metrics": {"workflow_ms": round((time.monotonic() - begin)*1000),
                            "calls": len(attempts), "search_ms": sum(a["ms"] for a in attempts if a["action"] == "search"),
                            "retrieval_ms": sum(a["ms"] for a in attempts if a["action"] == "retrieve"),
                            "vision_ms": sum(a["ms"] for a in attempts if a["action"] == "vision"),
                            "worker_text_model_calls": 0, "worker_cpu_ms": round((time.thread_time() - cpu)*1000),
                            "worker_peak_rss_kib": peak_rss}}


def urlsplit_safe(url):
    try:
        return urlsplit(public_url(url)).hostname or ""
    except Invalid:
        return ""
