"""Which sources this worker may ask, and how: one place.

Every page request is decided here before it is sent: the first address, each address a site sends
the reader on to, an address the owner supplied himself, and the site's robots.txt. So is every
question to a shop's own API. Nothing else in the worker decides it.

A source stands in one of four ways:

  permitted    Its terms were read and do not forbid reading its pages with a program, or it gave
               its permission. Its pages are read where its robots.txt allows.
  api_only     Its pages are not read by a program: its terms forbid that, or do not plainly allow
               it, and it publishes an interface for programs. Its pages are never asked for. That
               interface is asked only through an adapter written for it, with nothing still held
               against it; where it needs a key, one the owner signed up for.
  prohibited   Its terms forbid reading its pages with a program, and it has no API this house may
               use. Nothing is asked of it.
  unreviewed   Nobody here has read its terms. Whatever is not in the table is this. A commercial
               one is never read. Any other is read only where its robots.txt allows, and the
               findings say its terms were not reviewed; or never, when the worker is set that way
               (DOUG_SHOPPING_UNREVIEWED=never).

A source is of a kind as well: commercial (a seller, a marketplace, a maker's own site), or one of
the four the approved registry is kept for: technical documentation, open-source repositories,
research publications, local archives. The registry is the rows of the table that have an approved
method: the source's webpages (a permitted source), or its own published interface, asked through
an access method written for it (shopping/methods.py). Each row records the method, what the
source's terms and documentation ask of a program that uses it, where that was read and on what day.

Which sources are commercial is known in three ways, none of which asks anybody anything: the table
and the lists below name it; or the page is being asked for to find a seller, a price or a listing
(the caller says so); or a page of it that was read turned out to offer the thing for sale, in which
case nothing of that page is kept and the source is closed from then on.

robots.txt is respected for every page that is read (RFC 9309). It can only take away: a robots.txt
that allows an address opens nothing that the terms close, and for a source that is not read its
robots.txt is not even asked for.

The table is a record of what was read, by whom and when. A source moves out of "unreviewed" when
somebody has read its terms and written down here where they are and on what day."""
import os
import re
import threading
import time
from dataclasses import dataclass, replace
from urllib.parse import urlsplit

PERMITTED, API_ONLY, PROHIBITED, UNREVIEWED = "permitted", "api_only", "prohibited", "unreviewed"
ACCESS = (PERMITTED, API_ONLY, PROHIBITED, UNREVIEWED)
# Why a source was left out, in one word. The program that speaks for the worker has a sentence of
# its own for each: nothing here is shown to anybody as it stands.
WHY = ("terms", "api_not_built", "api_held", "api_not_set_up", "unreviewed", "robots", "commercial", "found_selling",
       "conditions", "not_covered")
# How an approved source is read: its webpages, or its own published interface.
# What an approved source can still be waiting for, as the registry says it.
WAITS = {"contact": "a contact the owner sets", "mailbox": "a contact that is a mailbox",
         "owner": "the owner's own reading of its terms", "ai_input": "its robots.txt to stop asking that nothing "
         "of it is given to an AI model"}
PAGES, API = "pages", "api"
METHODS = (PAGES, API)
# What kind of source it is. The first is the one whose unreviewed sources are never read; the other
# four are what the approved registry is kept for.
COMMERCIAL, DOCUMENTATION, REPOSITORY, PUBLICATION, ARCHIVE = ("commercial", "documentation", "repository",
                                                               "publication", "archive")
KINDS = (COMMERCIAL, DOCUMENTATION, REPOSITORY, PUBLICATION, ARCHIVE)
# What has to be handled before an API's answer may be let out of the worker at all: where a price
# from it could come to rest outside the worker's own ledger.
SURFACES = ("conversations", "notifications", "logs", "backups")
AGENT = "DougShopping"          # the name this program goes by, in its User-Agent and in a robots.txt
ROBOTS_KEPT = 6 * 3600          # a robots.txt is asked for again after this long (RFC 9309: a day at most)
ROBOTS_RETRY = 600              # and one that could not be had, after this long
ROBOTS_HELD = 256               # how many sites' robots.txt are remembered at once
SELLERS_HELD = 512              # how many sources found to be sellers are remembered at once
PACE_MOST = 30.0                # the longest a job waits for a source's turn; one that asks for more is left out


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
    kind: str = COMMERCIAL  # what kind of source it is (KINDS)
    restrictions: str = ""  # for an approved source: what its terms and documentation ask of a
                            # program that reads it by its approved method
    pace: float = 0.0       # and how long, in seconds, is left between two requests to it
    contact: str = ""       # it asks a program to say how its owner can be reached: "any" (the address
                            # of a page or of a mailbox) or "mailbox". It is read only when the owner
                            # has set such a contact for this worker, and is sent it
    reads: str = ""         # the access method written for its own published interface
                            # (shopping/methods.py): an address of it is answered by asking that
                            # interface, and its page is never asked for
    how: str = ""           # the approved method, in words: which interface, and at which address
    credit: str = ""        # what is said with anything that came from it, where its terms ask for that

    @property
    def method(self):
        """How the source is read, where it is approved: its webpages, or its own interface."""
        return PAGES if self.access == PERMITTED else API if self.reads else ""

    @property
    def approach(self):
        """The approved method as the registry says it."""
        return self.how or ("its webpages, where its robots.txt allows" if self.access == PERMITTED else "")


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

# The approved registry, and what else was found on the way to it. Each source's own terms and
# policies were read on the day given, twice and independently for every row that is permitted;
# `basis` is where, `restrictions` what they ask of a program that reads it, and `how` the method
# where it is not the webpages. A row covers the hosts it
# names and nothing else of the same organisation. "Silent" is said where terms were read and say
# nothing of programs; a source with no terms that could be found is not here at all.
# docs/acquisitions/sources.md has each row with what was read and what was doubtful.
READ = "2026-12-21"
# Four of these were first approved for their webpages on a reading of their terms. Each is now
# approved by the access its own documentation gives programs instead, and its pages are not read.
REGISTRY = (
    # Technical documentation and reference.
    Rule("python", "Python documentation", ("docs.python.org",), PERMITTED, reviewed=READ, kind=DOCUMENTATION,
         basis="https://www.python.org/about/legal/", restrictions="nothing: its legal statements have no terms of use"),
    Rule("mdn", "MDN Web Docs", ("developer.mozilla.org",), PERMITTED, reviewed=READ, kind=DOCUMENTATION,
         basis="https://www.mozilla.org/en-US/about/legal/terms/mozilla/",
         restrictions="not to disrupt the service, and not to gather anything about persons"),
    Rule("debian", "Debian", ("www.debian.org", "manpages.debian.org", "packages.debian.org"), PERMITTED,
         reviewed=READ, kind=DOCUMENTATION, basis="https://www.debian.org/license",
         restrictions="nothing: the site has a licence for its pages and no terms of use"),
    Rule("ubuntu", "Ubuntu", ("ubuntu.com",), PERMITTED, reviewed=READ, kind=DOCUMENTATION,
         basis="https://canonical.com/legal/terms", restrictions="personal, educational, non-commercial use, with its notices kept"),
    Rule("ietf", "RFC Editor and IETF Datatracker", ("www.rfc-editor.org", "datatracker.ietf.org"), PERMITTED,
         reviewed=READ, kind=DOCUMENTATION, basis="https://www.rfc-editor.org/retrieve/bulk/",
         restrictions="nothing: both publish ways for programs to fetch what they hold"),
    Rule("w3c", "W3C", ("www.w3.org",), PERMITTED, reviewed=READ, kind=DOCUMENTATION,
         basis="https://www.w3.org/help/", restrictions="to slow down when it answers 429"),
    Rule("readthedocs", "Read the Docs", ("readthedocs.io",), PERMITTED, reviewed=READ, kind=DOCUMENTATION,
         basis="https://about.readthedocs.com/terms-of-service/",
         restrictions="nothing of a reader; each project there has its own robots.txt and licence"),
    # Read through its MCP server and never as a page. Microsoft offers that server to AI agents,
    # without signing in, under the Learn terms of use; its page on it says so. What those terms say of
    # keeping its documents is kept to by keeping short excerpts with their address, and no page.
    Rule("mslearn", "Microsoft Learn", ("learn.microsoft.com",), API_ONLY, reviewed=READ, kind=DOCUMENTATION,
         reads="learn", basis="https://learn.microsoft.com/en-us/training/support/mcp", pace=1.0,
         how="the Microsoft Learn MCP Server (learn.microsoft.com/api/mcp), without signing in: a "
             "documentation page as text, and a search of the documentation",
         restrictions="the Learn terms of use: personal, non-commercial use, no load on its servers, its documents "
                      "not copied on, its copyright notice kept; its tools are listed before one is called; its "
                      "rate limits are not published, so one request at a time",
         credit="Microsoft Learn, © Microsoft"),
    Rule("sqlite", "SQLite", ("sqlite.org",), PERMITTED, reviewed=READ, kind=DOCUMENTATION,
         basis="https://www.sqlite.org/copyright.html", restrictions="nothing: code and documentation are in the public domain"),
    Rule("rust", "Rust documentation", ("doc.rust-lang.org", "docs.rs"), PERMITTED, reviewed=READ, kind=DOCUMENTATION,
         basis="https://www.rust-lang.org/policies", restrictions="nothing: its policies have no terms of use"),
    Rule("postgresql", "PostgreSQL", ("www.postgresql.org",), PERMITTED, reviewed=READ, kind=DOCUMENTATION,
         basis="https://www.postgresql.org/about/policies/", restrictions="nothing: its policies have no terms of use"),
    # A general reference, filed with documentation. Read through the MediaWiki REST API on the wiki
    # and never as a page: the Foundation's API usage guidelines say that use which follows its
    # policies needs no permission beforehand. Its User-Agent policy asks a program to say how its
    # owner can be reached, so nothing is asked until the owner has set a contact for this worker.
    # (Its robots.txt closes /w/ to crawlers and its API pages provide for programs that call the
    # API; no page that was read reconciles the two.)
    Rule("wikipedia", "Wikipedia", ("wikipedia.org",), API_ONLY, reviewed=READ, kind=DOCUMENTATION,
         reads="wikipedia", contact="any", pace=1.0,
         basis="https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_API_Usage_Guidelines",
         how="the MediaWiki REST API on the wiki itself (/w/rest.php/v1): an article's text, and a search for articles",
         restrictions="a User-Agent that names the program and says how its owner can be reached; requests one "
                      "after another; compressed answers; a wait when it answers 429 or 503; its text is under "
                      "CC BY-SA 4.0 and is credited with the article's address",
         credit="Wikipedia, under CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/)"),
    Rule("raspberrypi", "Raspberry Pi", ("raspberrypi.com",), PROHIBITED, "terms", READ,
         "https://www.raspberrypi.com/terms-and-conditions/", kind=DOCUMENTATION),
    # A maker. Its documentation's robots.txt allows programs and its terms forbid them: the terms decide.
    Rule("nvidia", "NVIDIA", ("nvidia.com",), PROHIBITED, "terms", READ,
         "https://www.nvidia.com/en-us/about-nvidia/terms-of-service/"),

    # Open-source repositories and package indexes.
    # Read through its REST API and never as a page. Its acceptable use policies say that what is had
    # through the API is not scraping and is under the API terms (terms of service, section H).
    # Everything under github.com stands with it: what the API has nothing for is not read at all.
    Rule("github", "GitHub", ("github.com",), API_ONLY, reviewed=READ, kind=REPOSITORY, reads="github", pace=1.0,
         basis="https://docs.github.com/en/rest/using-the-rest-api/getting-started-with-the-rest-api",
         how="its REST API (api.github.com), without signing in: a public repository's README, a file in "
             "it, its latest release, and a search for repositories",
         restrictions="60 requests an hour and ten searches a minute from one address; a User-Agent that names "
                      "the program; when it answers 403 or 429, nothing more until the time it gives; nothing "
                      "about persons gathered, sold or used to solicit"),
    Rule("pypi", "PyPI", ("pypi.org",), PERMITTED, reviewed=READ, kind=REPOSITORY,
         basis="https://policies.python.org/pypi.org/Acceptable-Use-Policy/",
         restrictions="no excessive use, and nothing about persons sold or used to solicit"),
    Rule("sourceforge", "SourceForge", ("sourceforge.net",), PERMITTED, reviewed=READ, kind=REPOSITORY,
         basis="https://slashdotmedia.com/terms-of-use/",
         restrictions="that its pages' own text is not reproduced without its licence (open-source code excepted)"),
    # Its policy allows scripts on the website. Its robots.txt asks that nothing of it is given to
    # an AI model, and that is respected where it is read: so, while it says so, nothing is.
    Rule("launchpad", "Launchpad", ("launchpad.net",), PERMITTED, reviewed=READ, kind=REPOSITORY,
         basis="https://launchpad.net/legal", restrictions="that a program names itself in its User-Agent"),
    # Its terms allow a program that names itself and its operator, for indexing, open-access
    # research or archiving, and never for profit or to train a model. Whether a household's
    # research worker is one of those is the owner's to read: held until he has.
    Rule("sourcehut", "SourceHut", ("sr.ht",), PERMITTED, reviewed=READ, kind=REPOSITORY, contact="any",
         held=("owner",), basis="https://man.sr.ht/terms.md",
         restrictions="a User-Agent naming the program and its operator; indexing, open-access research or archiving only"),
    Rule("bitbucket", "Bitbucket", ("bitbucket.org",), API_ONLY, "api_not_built", READ,
         "https://www.atlassian.com/legal/acceptable-use-policy", kind=REPOSITORY),
    Rule("npm", "npm", ("npmjs.com",), API_ONLY, "api_not_built", READ,
         "https://docs.npmjs.com/policies/open-source-terms", kind=REPOSITORY),
    Rule("dockerhub", "Docker Hub", ("hub.docker.com",), API_ONLY, "api_not_built", READ,
         "https://www.docker.com/legal/docker-terms-service/", kind=REPOSITORY),

    # Research publications.
    Rule("arxiv", "arXiv", ("arxiv.org",), PERMITTED, reviewed=READ, kind=PUBLICATION,
         basis="https://info.arxiv.org/help/robots.html",
         restrictions="no indiscriminate downloading; the time its robots.txt asks between requests; to stop at a 403"),
    # Read through NCBI's E-utilities and never as a page: its policies send programs there, and ask
    # for the owner's mailbox with each request, so nothing is asked until he has set one. (The
    # E-utilities' own help pages showed a program a CAPTCHA and were not read: this row rests on
    # NCBI's policies page and the National Library of Medicine's guide to them.)
    Rule("pubmed", "PubMed", ("pubmed.ncbi.nlm.nih.gov",), API_ONLY, reviewed=READ, kind=PUBLICATION,
         reads="pubmed", contact="mailbox", pace=1.0, basis="https://www.ncbi.nlm.nih.gov/home/about/policies/",
         how="NCBI's E-utilities (eutils.ncbi.nlm.nih.gov): one record's citation and abstract, and a search",
         restrictions="no more than three requests a second; the program's name and its owner's mailbox with "
                      "each request; large jobs at night or at weekends; the National Library of Medicine "
                      "credited; an abstract may be under its publisher's copyright, so short excerpts only",
         credit="PubMed, courtesy of the U.S. National Library of Medicine"),
    Rule("doaj", "DOAJ", ("doaj.org",), PERMITTED, reviewed=READ, kind=PUBLICATION,
         basis="https://doaj.org/terms/", restrictions="that its site's own text is not reproduced; its records are free"),
    Rule("zenodo", "Zenodo", ("zenodo.org",), PERMITTED, reviewed=READ, kind=PUBLICATION,
         basis="https://about.zenodo.org/terms/", restrictions="a User-Agent that names the program; no military use"),
    # Its articles may be fetched by a program only through its own services for that, even the open ones.
    Rule("pmc", "PubMed Central", ("pmc.ncbi.nlm.nih.gov",), API_ONLY, "api_not_built", READ,
         "https://pmc.ncbi.nlm.nih.gov/about/copyright/", kind=PUBLICATION),
    Rule("semanticscholar", "Semantic Scholar", ("semanticscholar.org",), API_ONLY, "api_not_built", READ,
         "https://www.semanticscholar.org/product/api/license", kind=PUBLICATION),
    Rule("ads", "NASA ADS", ("adsabs.harvard.edu",), API_ONLY, "api_not_built", READ,
         "https://ui.adsabs.harvard.edu/help/terms/", kind=PUBLICATION),
    Rule("openlibrary", "Open Library", ("openlibrary.org",), API_ONLY, "api_not_built", READ,
         "https://openlibrary.org/developers/api", kind=PUBLICATION),
    Rule("elsevier", "Elsevier", ("sciencedirect.com", "elsevier.com"), API_ONLY, "api_not_built", READ,
         "https://www.elsevier.com/legal/elsevier-website-terms-and-conditions", kind=PUBLICATION),
    Rule("springer", "Springer", ("link.springer.com",), API_ONLY, "api_not_built", READ,
         "https://link.springer.com/termsandconditions", kind=PUBLICATION),
    Rule("scholar", "Google Scholar", ("scholar.google.com",), PROHIBITED, "terms", READ,
         "https://policies.google.com/terms", kind=PUBLICATION),
)
RULES += REGISTRY
NAMES = {rule.key: rule.name for rule in RULES}

# Commercial sources known for what they are, whose terms nobody here has read: they are never read,
# whatever the page is wanted for. By their domains, and said by them.
# The makers whose pages the research ranks first when it may read them (research.MANUFACTURERS):
MAKERS = ("agv.com", "dell.com", "hp.com", "lenovo.com", "nvidia.com", "amd.com", "intel.com", "seikowatches.com",
          "citizenwatch.com", "casio.com", "garmin.com", "asus.com", "corsair.com", "seasonic.com",
          "fractal-design.com", "yamaha.com", "shure.com")
# The marketplaces a listing may be on (contract.MARKETS):
MARKETS = ("facebook.com", "ebay.com", "ebay.co.uk", "ebay.ca", "ebay.de", "craigslist.org", "mercari.com",
           "gumtree.com", "offerup.com")
# And other sellers a search for a product commonly finds:
SELLERS = ("newegg.com", "bhphotovideo.com", "microcenter.com", "costco.com", "samsclub.com", "etsy.com",
           "aliexpress.com", "alibaba.com", "temu.com", "wayfair.com", "kohls.com", "macys.com", "staples.com",
           "officedepot.com", "adorama.com", "monoprice.com", "revzilla.com", "cyclegear.com", "menards.com",
           "overstock.com", "rakuten.com", "shein.com", "kroger.com", "ikea.com")
# Publishers that sell what they publish, whose terms would not answer a program on 2026-12-21:
PUBLISHERS = ("onlinelibrary.wiley.com", "ieeexplore.ieee.org", "dl.acm.org", "ssrn.com", "researchgate.net",
              "nature.com")
COMMERCIAL_DOMAINS = MAKERS + MARKETS + SELLERS + PUBLISHERS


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
    kind: str = ""          # what kind of source it is, where that is known
    reads: str = ""         # the access method that answers for its addresses, where one may: the
                            # source's own published interface is asked, and its pages are not
    pace: float = 0.0       # how long is left between two requests to it, where its terms ask for that
    contact: str = ""       # how the owner can be reached, for a source whose terms ask to be told
    credit: str = ""        # what is said with anything that came from it, where its terms ask for that

    @property
    def open(self):
        """Whether anything of the source may be asked for: its pages, or its own interface."""
        return self.pages or bool(self.reads)


def robots_group(text, agent=AGENT):
    """The lines of a robots.txt that hold for this program: those of the group that names it, or
    else of the group for everybody. Two lists: what is opened and closed, each (allow, path
    pattern), as the standard reads it; and what else is asked, each (field, value)."""
    groups, names, rules, naming, asks = [], [], [], False, []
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
        elif field in ("crawl-delay", "content-signal"):
            # Not in the standard, and not a line that ends a run of names there: so it is taken
            # for the names written above it so far, and one written above every group is for everybody.
            asks.append((tuple(names) if groups else ("*",), field, value))
    mine = agent.lower() if any(agent.lower() in names for names, _ in groups) else "*"
    return (tuple(rule for names, rules in groups if mine in names for rule in rules),
            tuple((field, value) for names, field, value in asks if mine in names))


def robots_rules(text, agent=AGENT):
    """What those lines open and close: each is (allow, path pattern)."""
    return robots_group(text, agent)[0]


def robots_asks(text, agent=AGENT):
    """What else the file asks of this program: (seconds to leave between two requests, whether it
    asks that its pages are not given to an AI model). Neither is in the standard; both are the
    site's own wish, plainly written, and what this worker reads does go to a model."""
    delay, no_ai = 0.0, False
    for field, value in robots_group(text, agent)[1]:
        if field == "crawl-delay":
            try:
                delay = max(delay, float(value))
            except ValueError:
                pass
        elif re.search(r"\bai-input\s*=\s*no\b", value, re.I):
            no_ai = True
    return (delay if 0 < delay < float("inf") else 0.0), no_ai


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


def under(host, domains):
    """The domain among these that a host is, or is under: or ""."""
    return next((domain for domain in domains if host == domain or host.endswith("." + domain)), "")


class Policy:
    def __init__(self, rules=RULES, unreviewed="robots", agent=AGENT, clock=time.monotonic,
                 commercial=COMMERCIAL_DOMAINS, archives=None, contact=""):
        if unreviewed not in ("robots", "never"):
            raise ValueError("Unreviewed sources that are not commercial are read where robots.txt allows "
                             "(robots), or never.")
        for rule in rules:
            if rule.access not in ACCESS or rule.kind not in KINDS or rule.held and not (
                    rule.api or rule.reads or rule.access == PERMITTED):
                raise ValueError("A source stands in one of four ways and is of a known kind, and only an "
                                 "adapter or an approved source can be held.")
            if rule.contact not in ("", "any", "mailbox") or rule.reads and rule.access != API_ONLY:
                raise ValueError("A contact is any address or a mailbox, and an access method is for a "
                                 "source whose pages are not read.")
            if rule.method and not (re.fullmatch(r"\d{4}-\d{2}-\d{2}", rule.reviewed) and rule.restrictions
                                    and rule.basis.startswith("https://") and rule.approach):
                raise ValueError("An approved source says how it is read, what that asks of a program, where "
                                 "that was read, and on what day.")
        self.rules, self.unreviewed, self.agent, self.clock = tuple(rules), unreviewed, agent, clock
        self.commercial = tuple(str(domain).lower().strip(".") for domain in commercial if str(domain).strip("."))
        # Local archives: directories on this machine that the owner named in the worker's private
        # settings. None is named anywhere else, and a file is in one only by where it really is.
        self.archives = {}
        for name, root in dict(archives or {}).items():
            if not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", str(name)) or not os.path.isabs(str(root)) \
                    or os.path.normpath(str(root)) == os.path.sep:
                raise ValueError("A local archive is a short name and a directory's full path.")
            self.archives[str(name)] = os.path.normpath(str(root))
        # How the owner can be reached, for the sources whose terms ask a program to say: an address
        # of a page or of a mailbox that he chose and set himself. It is sent to those sources only.
        self.contact = str(contact or "").strip()
        if self.contact and not re.fullmatch(r"https://[\w.-]+\.[a-z]{2,24}(?:/[\w./~-]*)?|[\w.+-]+@[\w-]+(?:\.[\w-]+)+",
                                             self.contact):
            raise ValueError("A contact is the address of a page (https) or of a mailbox, and nothing else.")
        self.kept, self.sellers, self.guard = {}, {}, threading.Lock()

    def rule(self, host):
        """The rule for a host: the one whose domain is the host's own or above it, the closest first.
        target.com.elsewhere.example is not Target's, and neither is nottarget.com."""
        host = str(host or "").lower().rstrip(".")
        fits = [(len(domain), rule) for rule in self.rules for domain in rule.domains
                if host == domain or host.endswith("." + domain)]
        return max(fits, key=lambda fit: fit[0])[1] if fits else None

    def seller(self, host):
        """The commercial source an unreviewed host is known to be, by its domain: or ""."""
        host = str(host or "").lower().rstrip(".")
        with self.guard:
            found = under(host, self.sellers)
        return under(host, self.commercial) or found

    def found_selling(self, host):
        """A page of this host was read and offers the thing for sale: it is a seller's, and is not
        read again while this program runs. (Nothing of that page is kept: the caller sees to that.)"""
        host = re.sub(r"^www\.", "", str(host or "").lower().rstrip("."))
        if host and not self.rule(host):
            with self.guard:
                while len(self.sellers) >= SELLERS_HELD:
                    self.sellers.pop(next(iter(self.sellers)))
                self.sellers[host] = True

    def standing(self, host, selling=False):
        """How a host stands, from the table alone: nothing is asked of anybody to know it.
        `selling` says the page is wanted to find a seller, a price or a listing: whatever source
        that is, it is being asked as a commercial one."""
        rule = self.rule(host)
        host = str(host or "").lower().rstrip(".")
        # A source is said by its own domain: of a rule's several, the one this host is under.
        named = dict(key=rule.key, site=max((d for d in rule.domains if under(host, (d,))), key=len),
                     kind=rule.kind) if rule else dict(site=host)
        if rule is None or rule.access == UNREVIEWED:
            known = "" if rule else self.seller(host)
            if known or selling or rule and rule.kind == COMMERCIAL:
                # A commercial source whose terms nobody here has read is never read: every seller's
                # terms that could be read forbid it, and a robots.txt does not speak for them.
                return Standing(host, UNREVIEWED, False, "commercial", **{**named, "kind": COMMERCIAL,
                                                                          "site": known or named["site"]})
            read = self.unreviewed == "robots"
            return Standing(host, UNREVIEWED, read, "" if read else "unreviewed", **named)
        if rule.method:
            if self.unmet(rule):
                # Its terms allow it on conditions that are not met yet: it is not read until they are.
                return Standing(host, rule.access, False, "conditions", **named)
            told = dict(pace=rule.pace, contact=self.contact if rule.contact else "", credit=rule.credit)
            if rule.access == PERMITTED:
                return Standing(host, PERMITTED, True, **told, **named)
            # Approved by its own published interface: its pages are still not asked for, and an
            # address of it is answered by the access method written for that interface.
            return Standing(host, API_ONLY, False, reads=rule.reads, **told, **named)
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

    def unmet(self, rule):
        """What an approved source still waits for before anything is asked of it: what is held in
        the table, and a contact where it asks for one and the owner has set none of that kind."""
        need = ("contact" if rule.contact and not self.contact else
                "mailbox" if rule.contact == "mailbox" and "@" not in self.contact else "")
        return list(rule.held) + [need] * bool(need)

    def waiting(self):
        """The sources that are approved on conditions that are not met yet, and what each waits for:
        "contact" (or "mailbox") is met by the owner setting one for this worker, anything else in
        the table."""
        return {rule.key: self.unmet(rule) for rule in self.rules if rule.method and self.unmet(rule)}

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
            delay, no_ai = robots_asks(text, self.agent) if state == "found" else (0.0, False)
            kept = (self.clock() + (ROBOTS_KEPT if state in ("found", "none") else ROBOTS_RETRY), state, lines,
                    delay, no_ai)
            with self.guard:
                while len(self.kept) >= ROBOTS_HELD:
                    self.kept.pop(next(iter(self.kept)))
                self.kept[origin] = kept
        _, state, lines, _, no_ai = kept
        if state in ("refused", "unreachable"):
            return state
        if no_ai:
            return "disallowed"         # it asks that nothing of it is given to a model: nothing is read
        path = (parsed.path or "/") + ("?" + parsed.query if parsed.query else "")
        return "allowed" if state == "none" or robots_allows(lines, path) else "disallowed"

    def delay(self, url):
        """How long the site's robots.txt asks a program to leave between two requests (its
        Crawl-delay), from the file as it was last read: 0 where it asks for none."""
        parsed = urlsplit(url)
        with self.guard:
            kept = self.kept.get(f"{parsed.scheme}://{parsed.netloc}".lower())
        return kept[3] if kept else 0.0


    def approved(self):
        """The approved registry: the sources with an approved method, by kind."""
        return {kind: [rule for rule in self.rules if rule.method and rule.kind == kind]
                for kind in KINDS if any(rule.method and rule.kind == kind for rule in self.rules)}

    def reader(self, name):
        """The rule that lets an access method ask a source's own interface, or None: the source must
        be in the table with that method written for it."""
        return next((rule for rule in self.rules if name and rule.reads == name), None)

    def archive(self, path):
        """The local archive a file is in, and where the file really is: (name, path). None where it
        is in none: a file is in an archive by where it really is on this machine, whatever its
        path says (a link out of the archive is not in it), and the archive itself must be there."""
        try:
            real = os.path.realpath(str(path))
            for name, root in self.archives.items():
                root = os.path.realpath(root)
                if (os.path.isdir(root) and os.path.exists(real) and real != root
                        and os.path.commonpath((real, root)) == root):
                    return name, real
        except (OSError, ValueError):
            pass
        return None


def excluded(standing, why):
    """The same host, left out for a reason found on the way (its robots.txt)."""
    return replace(standing, pages=False, reads="", why=why)


HOUSE = Policy()


def registry_table(policy=HOUSE):
    """The approved registry as the documentation shows it (docs/acquisitions/sources.md), made from
    the table so that the two cannot say different things: each source's approved method, what that
    asks of a program, and the day it was reviewed, with where."""
    waits = policy.waiting()
    lines = ["| Source | Kind | Approved method | Restrictions | Reviewed |", "|---|---|---|---|---|"]
    for kind, rows in policy.approved().items():
        for rule in rows:
            hosts = ", ".join(rule.domains)
            waiting = f" **Not read yet: waits for {' and '.join(WAITS[w] for w in waits[rule.key])}.**" if rule.key in waits else ""
            lines.append(f"| {rule.name} ({hosts}) | {kind} | {'API' if rule.method == API else 'pages'}: {rule.approach} "
                         f"| {rule.restrictions}{'; credited as: ' + rule.credit if rule.credit else ''}.{waiting} "
                         f"| {rule.reviewed}, [what was read]({rule.basis}) |")
    return "\n".join(lines)
