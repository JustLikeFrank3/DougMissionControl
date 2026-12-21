"""Which sources this worker may ask, and how: one place.

Every page request is decided here before it is sent: the first address, each address a site sends
the reader on to, an address the owner supplied himself, and the site's robots.txt. So is every
question to a shop's own API. Nothing else in the worker decides it.

A source stands in one of four ways:

  permitted    Its terms were read and do not forbid reading its pages with a program, or it gave
               its permission. Its pages are read where its robots.txt allows.
  api_only     Its terms forbid reading its pages with a program, and it publishes an API. Its pages
               are never asked for. Its API is asked only through an adapter written for it, set up
               by the owner, with nothing still held against it.
  prohibited   Its terms forbid reading its pages with a program, and it has no API this house may
               use. Nothing is asked of it.
  unreviewed   Nobody here has read its terms. Whatever is not in the table is this. Its pages are
               read only where its robots.txt allows, and the findings say its terms were not
               reviewed; or never, when the worker is set that way (DOUG_SHOPPING_UNREVIEWED=never).

robots.txt is respected for every page that is read (RFC 9309). It can only take away: a robots.txt
that allows an address opens nothing that the terms close, and for a source that is not read its
robots.txt is not even asked for.

The table is a record of what was read, by whom and when. A source moves out of "unreviewed" when
somebody has read its terms and written down here where they are and on what day."""
import re
import threading
import time
from dataclasses import dataclass, replace
from urllib.parse import urlsplit

PERMITTED, API_ONLY, PROHIBITED, UNREVIEWED = "permitted", "api_only", "prohibited", "unreviewed"
ACCESS = (PERMITTED, API_ONLY, PROHIBITED, UNREVIEWED)
# Why a source was left out, in one word. The program that speaks for the worker has a sentence of
# its own for each: nothing here is shown to anybody as it stands.
WHY = ("terms", "api_not_built", "api_held", "api_not_set_up", "unreviewed", "robots")
# What has to be handled before an API's answer may be let out of the worker at all: where a price
# from it could come to rest outside the worker's own ledger.
SURFACES = ("conversations", "notifications", "logs", "backups")
AGENT = "DougShopping"          # the name this program goes by, in its User-Agent and in a robots.txt
ROBOTS_KEPT = 6 * 3600          # a robots.txt is asked for again after this long (RFC 9309: a day at most)
ROBOTS_RETRY = 600              # and one that could not be had, after this long
ROBOTS_HELD = 256               # how many sites' robots.txt are remembered at once


@dataclass(frozen=True)
class Rule:
    key: str                # one word for the source, as it travels in findings
    name: str               # as it is said
    domains: tuple          # the source's own domains: these and everything under them
    access: str
    why: str = ""           # for a source whose pages are not read: the word for why
    reviewed: str = ""      # the day its terms were read
    basis: str = ""         # where they were read
    api: str = ""           # the adapter written for its API, if one is
    held: tuple = ()        # what is still to be handled before that adapter may be asked anything


# Read on the days given, in each site's own terms. "Forbids" is the site's own statement about
# scraping, robots, spiders or automated means; none of the four makes an exception for a
# robots.txt. docs/acquisitions/shopping.md has the table with what each says.
RULES = (
    Rule("target", "Target", ("target.com",), PROHIBITED, "terms", "2026-12-21",
         "https://www.target.com/c/terms-conditions/-/N-4sr7l"),
    # Apple's site terms cover its support pages, three of which this worker has built in as
    # references for the towers it knows (research.TOWER_DOCUMENTS). They are left out like any other.
    Rule("apple", "Apple", ("apple.com",), PROHIBITED, "terms", "2026-12-21",
         "https://www.apple.com/legal/internet-services/terms/site.html"),
    # The maker's own shop. Its API is for its lamps, not for its prices.
    Rule("lifx", "LIFX", ("lifx.com",), PROHIBITED, "terms", "2026-12-21",
         "https://www.lifx.com/pages/terms-of-service"),
    # Its adapter is written (shopping/bestbuy.py) and is not to be asked anything until what it
    # answers is credited and removed in time everywhere it could be kept, not only in this
    # worker's ledger. The owner's key and his word do not lift this: it is lifted here.
    Rule("bestbuy", "Best Buy", ("bestbuy.com",), API_ONLY, "api_held", "2026-12-21",
         "https://www.bestbuy.com/site/help-topics/terms-and-conditions/pcmcat204400050067.c",
         api="bestbuy", held=SURFACES),
    Rule("ebay", "eBay", ("ebay.com",), API_ONLY, "api_not_built", "2026-12-21",
         "https://www.ebay.com/help/policies/member-behaviour-policies/user-agreement"),
    # Named, and not reviewed: on 2026-12-21 each one's terms page would not answer a program (403,
    # 503, or a "robot or human?" page), so nobody here has read them. They are here to be said by
    # name, and as a list of what the owner would have to read in a browser.
    Rule("amazon", "Amazon", ("amazon.com",), UNREVIEWED),
    Rule("walmart", "Walmart", ("walmart.com",), UNREVIEWED),
    Rule("homedepot", "Home Depot", ("homedepot.com",), UNREVIEWED),
    Rule("lowes", "Lowe's", ("lowes.com",), UNREVIEWED),
    Rule("acehardware", "Ace Hardware", ("acehardware.com",), UNREVIEWED),
    Rule("crutchfield", "Crutchfield", ("crutchfield.com",), UNREVIEWED),
)
NAMES = {rule.key: rule.name for rule in RULES}


@dataclass(frozen=True)
class Standing:
    """How one host stands: whether its pages may be asked for at all, and if not, why."""
    host: str
    access: str
    pages: bool
    why: str = ""
    key: str = ""           # the rule's word, where a rule names the source
    site: str = ""          # the source's own domain, or the host where no rule names it
    api: str = ""           # the adapter that may ask it instead, where one may


def robots_rules(text, agent=AGENT):
    """The lines of a robots.txt that hold for this program: those of the group that names it, or
    else of the group for everybody. Each is (allow, path pattern)."""
    groups, names, rules, naming = [], [], [], False
    for line in str(text).splitlines():
        field, colon, value = line.split("#", 1)[0].partition(":")
        field, value = field.strip().lower(), value.strip()
        if not colon:
            continue
        if field == "user-agent":
            if not naming:              # a new group begins where a name follows rules
                names, rules = [], []
                groups.append((names, rules))
            names.append(value.lower())
            naming = True
        elif field in ("allow", "disallow"):
            naming = False
            if groups:
                rules.append((field == "allow", value))
    mine = [rule for names, rules in groups if agent.lower() in names for rule in rules]
    named = any(agent.lower() in names for names, _ in groups)
    return tuple(mine if named else [rule for names, rules in groups if "*" in names for rule in rules])


UNRESERVED = re.compile(r"[A-Za-z0-9._~-]")


def plain(path):
    """A path as it is compared: an escaped letter is the letter, and an escape is in capitals."""
    def one(match):
        char = chr(int(match[0][1:], 16))
        return char if UNRESERVED.fullmatch(char) else match[0].upper()
    return re.sub(r"%[0-9A-Fa-f]{2}", one, path)


def robots_allows(rules, path):
    """Whether these lines let the path be read. The longest line that matches decides, and of two
    as long the one that allows. `*` is any run of characters; `$` at the end is the path's end."""
    path, best = plain(path or "/"), None
    for allow, pattern in rules:
        if not pattern:
            continue                # "Disallow:" with nothing after it closes nothing
        pattern = plain(pattern)
        ending = pattern.endswith("$")
        shape = ".*".join(re.escape(piece) for piece in pattern[:len(pattern) - ending].split("*"))
        if re.match(shape + ("$" if ending else ""), path, re.S):
            if best is None or len(pattern) > best[0] or len(pattern) == best[0] and allow:
                best = (len(pattern), allow)
    return best is None or best[1]


class Policy:
    def __init__(self, rules=RULES, unreviewed="robots", agent=AGENT, clock=time.monotonic):
        if unreviewed not in ("robots", "never"):
            raise ValueError("Unreviewed sources are read where robots.txt allows (robots), or never.")
        for rule in rules:
            if rule.access not in ACCESS or rule.held and not rule.api:
                raise ValueError("A source stands in one of four ways, and only an adapter can be held.")
        self.rules, self.unreviewed, self.agent, self.clock = tuple(rules), unreviewed, agent, clock
        self.kept, self.guard = {}, threading.Lock()

    def rule(self, host):
        """The rule for a host: the one whose domain is the host's own or above it, the closest first.
        target.com.elsewhere.example is not Target's, and neither is nottarget.com."""
        host = str(host or "").lower().rstrip(".")
        fits = [(len(domain), rule) for rule in self.rules for domain in rule.domains
                if host == domain or host.endswith("." + domain)]
        return max(fits, key=lambda fit: fit[0])[1] if fits else None

    def standing(self, host):
        """How a host stands, from the table alone: nothing is asked of anybody to know it."""
        rule = self.rule(host)
        host = str(host or "").lower().rstrip(".")
        named = dict(key=rule.key, site=rule.domains[0]) if rule else dict(site=host)
        if rule is None or rule.access == UNREVIEWED:
            read = self.unreviewed == "robots"
            return Standing(host, UNREVIEWED, read, "" if read else "unreviewed", **named)
        if rule.access == PERMITTED:
            return Standing(host, PERMITTED, True, **named)
        if rule.access == PROHIBITED:
            return Standing(host, PROHIBITED, False, rule.why or "terms", **named)
        open_api = rule.api if rule.api and not rule.held else ""
        return Standing(host, API_ONLY, False, "api_held" if rule.held else "api_not_set_up" if rule.api
                        else rule.why or "api_not_built", api=open_api, **named)

    def api(self, name):
        """The rule that lets an adapter ask a shop's API, or None: the shop must be in the table,
        the adapter must be the one written for it, and nothing may still be held against it."""
        return next((rule for rule in self.rules if name and rule.api == name and not rule.held
                     and rule.access in (API_ONLY, PERMITTED)), None)

    def held(self):
        """The adapters that are written and may not be asked anything yet, and what each waits for."""
        return {rule.api: list(rule.held) for rule in self.rules if rule.api and rule.held}

    def robots(self, url, fetch):
        """What a site's robots.txt says of one address: "allowed", "disallowed", or that it could
        not be had: "refused" (the site would not give it to a program) or "unreachable" (no answer:
        then nothing is read, as the standard asks). `fetch(address)` brings the file: ("found", text),
        ("none", ""), ("refused", "") or ("unreachable", ""). One file is asked for once in a while,
        not for every page."""
        parsed = urlsplit(url)
        origin = f"{parsed.scheme}://{parsed.netloc}".lower()
        with self.guard:
            kept = self.kept.get(origin)
        if not kept or kept[0] <= self.clock():
            state, text = fetch(origin + "/robots.txt")
            lines = robots_rules(text, self.agent) if state == "found" else ()
            kept = (self.clock() + (ROBOTS_KEPT if state in ("found", "none") else ROBOTS_RETRY), state, lines)
            with self.guard:
                while len(self.kept) >= ROBOTS_HELD:
                    self.kept.pop(next(iter(self.kept)))
                self.kept[origin] = kept
        _, state, lines = kept
        if state in ("refused", "unreachable"):
            return state
        path = (parsed.path or "/") + ("?" + parsed.query if parsed.query else "")
        return "allowed" if state == "none" or robots_allows(lines, path) else "disallowed"


def excluded(standing, why):
    """The same host, left out for a reason found on the way (its robots.txt)."""
    return replace(standing, pages=False, why=why)


HOUSE = Policy()
