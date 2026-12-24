"""Access methods: a source's own published interface, asked in place of its pages.

For a source the access policy approves by its interface (policy.Rule.reads), an address of the
source is never fetched as a page. The method written for it turns the address into the one
request the source's own documentation gives for that content (`plan`), and the answer into a
title and its text (`read`). Where the interface has a search, the same for a search (`find`,
`hits`). docs/acquisitions/sources.md says where each was read and what it asks.

Nothing here sends anything, and nothing here decides whether a source may be asked: whoever
holds a method does the asking with its own guarded connection, after the access policy has said
the source may be asked that way. A method only ever names its source's own hosts (`serves`).

This file stands alone (the standard library only): the worker's reader and Douglas's own page
reader both load it, so that an address is answered the same way whoever reads it."""
import json
import re
from dataclasses import dataclass
from urllib.parse import quote, unquote, urlencode, urlsplit


@dataclass(frozen=True)
class Ask:
    """One request to a source's own interface."""
    host: str
    path: str               # the path and its question, as they are sent
    headers: tuple = ()     # beside who is asking, which the holder says itself
    verb: str = "GET"
    body: bytes = b""
    about: str = ""         # the address where a person would read the same thing
    title: str = ""         # what it is called, where the address says
    form: str = "text"      # how the answer is read: "text", "json", "rpc", or "html" (as a page is)


class Unanswered(ValueError):
    """The interface answered, and not as its documentation says it does."""


# A line that begins something of its own in a text file: a heading, a row of a table, an item of
# a list, a directive, a field. Anything else goes on with the paragraph it is in.
BEGINS = re.compile(r"\s*(?:#|\||[-*+] |\d{1,3}[.)] |\.\. |:[\w-]+[ :]|>)")
ITEM = re.compile(r"\s*(?:[-*+] |\d{1,3}[.)] )")
# What announces lines that are not prose (reStructuredText): a paragraph ending "::", or a directive for code.
CODE = re.compile(r"\.\. [\w-]*(?:code|literal|doctest|test)[\w-]*::")


def rows(text, most=3000, longest=1400):
    """Text as the blocks it is read by. A paragraph that a file wraps over several lines is one
    block, as it would be on a page: half a sentence says something else than the sentence. Lines
    belong to one paragraph while they are indented alike. A heading, an item of a list, a row of
    a table and a line of code each stay their own; a line that is only a rule (under a heading,
    around a table) is left out. No block is longer than `longest`: one that would be is cut at a line."""
    out, block, fenced, depth, literal = [], [], False, None, None

    def close():
        if block and len(out) < most:
            out.append(" ".join(block)[:longest])
        block.clear()

    for raw in str(text).splitlines():
        line = " ".join(re.sub(r"<[^>]{1,300}>", " ", raw).split())
        indent = len(raw) - len(raw.lstrip())
        if line.startswith(("```", "~~~")):
            close()
            fenced = not fenced
            continue
        if literal is not None and line and indent <= literal:
            literal = None          # back out of the lines that were announced
        announces = not fenced and literal is None and bool(
            CODE.match(line) or (line.endswith("::") and not line.startswith("..")))
        if not re.search(r"[^\W_]", line):
            close()                 # empty, or only a rule
        else:
            code = fenced or literal is not None
            if code or indent != depth or BEGINS.match(line) or sum(map(len, block)) + len(line) > longest:
                close()
            block.append(line)
            item = ITEM.match(raw)
            depth = len(item.group(0)) if item else indent      # an item's next lines stand under its words
            if code or line.startswith(("#", "|")):
                close()
        if announces:
            literal = indent
    close()
    return out


def said(raw):
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise Unanswered() from None


class Method:
    name = ""               # as the access policy's table names it (Rule.reads)
    pace = 1.0              # seconds left between two requests to it, whichever job is asking
    most = 1_000_000        # as much of an answer as is read
    ready = True            # False until it has asked the interface what it offers, where it must

    def serves(self, host):
        """Whether a host is one this method may ask: its source's own, and no other."""
        return False

    def plan(self, url, contact=""):
        """The request that stands for an address of the source: None where its interface has none."""
        return None

    def read(self, ask, raw):
        """(title, lines) from the answer to a planned request."""
        raise Unanswered()

    def find(self, words, contact=""):
        """The request that searches the source for some words: None where its interface has no search."""
        return None

    def hits(self, ask, raw):
        """[(title, address)] from the answer to a search: addresses a person would read."""
        return []


SEGMENT = r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}"


class GitHub(Method):
    """GitHub's REST API, without signing in: public repositories only.

    docs.github.com/en/rest: 60 requests an hour for one address without a token, ten searches a
    minute; a User-Agent that names the application is required; when it answers 403 or 429 nothing
    more is asked until the time it gives. Its acceptable use policies say that what is had through
    the API is not scraping, and is under the API terms (terms of service, section H)."""
    name = "github"
    HOST = "api.github.com"
    VERSION = "2022-11-28"          # supported until 2028-03-10 (rest/about-the-rest-api/api-versions)
    # Not a person's or an organisation's name: the site's own pages, which the API has nothing for.
    SITE = {"about", "apps", "collections", "codespaces", "customer-stories", "enterprise", "events", "explore",
            "features", "issues", "join", "login", "marketplace", "new", "notifications", "organizations", "orgs",
            "pricing", "pulls", "readme", "search", "security", "settings", "signup", "site", "sponsors", "team",
            "topics", "trending"}

    def serves(self, host):
        return host == self.HOST

    def headers(self, raw=False):
        return (("Accept", "application/vnd.github.raw+json" if raw else "application/vnd.github+json"),
                ("X-GitHub-Api-Version", self.VERSION))

    def plan(self, url, contact=""):
        parsed = urlsplit(url)
        parts = [part for part in parsed.path.split("/") if part]
        if (parsed.hostname not in ("github.com", "www.github.com") or len(parts) < 2
                or parts[0].lower() in self.SITE or not all(re.fullmatch(SEGMENT, part) for part in parts)):
            return None
        owner, repo = parts[0], re.sub(r"\.git$", "", parts[1])
        home = f"https://github.com/{owner}/{repo}"
        if len(parts) == 2:
            return Ask(self.HOST, f"/repos/{owner}/{repo}/readme", self.headers(raw=True), about=home,
                       title=f"{owner}/{repo}: README")
        if parts[2] == "blob" and len(parts) >= 5:
            # A file as it stands at a branch, a tag or a commit. (A branch whose name has a slash
            # in it cannot be told from a folder here, and is answered as not found.)
            path = "/".join(quote(part) for part in parts[4:])
            return Ask(self.HOST, f"/repos/{owner}/{repo}/contents/{path}?" + urlencode({"ref": parts[3]}),
                       self.headers(raw=True), about=f"{home}/blob/{parts[3]}/{'/'.join(parts[4:])}",
                       title=f"{owner}/{repo}: {'/'.join(parts[4:])}")
        if parts[2] == "releases" and parts[3:] in ([], ["latest"]):
            return Ask(self.HOST, f"/repos/{owner}/{repo}/releases/latest", self.headers(), about=f"{home}/releases/latest",
                       title=f"{owner}/{repo}: latest release", form="json")
        return None

    def read(self, ask, raw):
        if ask.form == "json":
            data = said(raw)
            if not isinstance(data, dict) or not isinstance(data.get("tag_name"), str):
                raise Unanswered()
            named = " ".join(str(data.get(key) or "") for key in ("name", "tag_name")).strip()
            return f"{ask.title} {named}"[:150], rows(
                f"Release {named}, published {data.get('published_at') or 'at a time not given'}.\n\n"
                + str(data.get("body") or ""))
        return ask.title, rows(raw.decode("utf-8", "replace"))

    def find(self, words, contact=""):
        # Repositories that say the words of themselves (their name, description or topics), the
        # most starred first. Their READMEs are not searched: tried against the real API, that
        # found the largest lists of other projects, which say every word and are about none.
        return Ask(self.HOST, "/search/repositories?" + urlencode(
            {"q": str(words)[:200], "sort": "stars", "order": "desc", "per_page": 5}), self.headers(), form="json")

    def hits(self, ask, raw):
        data = said(raw)
        found = data.get("items") if isinstance(data, dict) else None
        if not isinstance(found, list):
            raise Unanswered()
        return [(f"{row['full_name']}: {row.get('description') or ''}"[:140], f"https://github.com/{row['full_name']}")
                for row in found[:5] if isinstance(row, dict) and isinstance(row.get("full_name"), str)
                and re.fullmatch(f"{SEGMENT}/{SEGMENT}", row["full_name"])]


class Wikipedia(Method):
    """Wikipedia through the MediaWiki REST API on the wiki itself (/w/rest.php/v1).

    The Wikimedia Foundation's API usage guidelines say that use which follows its policies needs
    no permission beforehand; its User-Agent policy asks a program to say how its owner can be
    reached, so the access policy lets this method ask only once the owner has set a contact.
    Requests one after another, compressed answers, and a wait when it answers 429."""
    name = "wikipedia"
    WIKI = re.compile(r"(?!www\.)(?:[a-z]{2,3}|simple)\.wikipedia\.org")     # a wiki in one language
    # Pages that are not articles: discussions, the site's own pages, and pages about its users.
    APART = re.compile(r"(?i)(?:special|user|talk|file|template|category|help|wikipedia|portal|draft|module|"
                       r"mediawiki|media|timedtext|book)(?:[_ ]talk)?:|[^:]{1,40}[_ ]talk:")

    def serves(self, host):
        return bool(self.WIKI.fullmatch(host or ""))

    def plan(self, url, contact=""):
        parsed = urlsplit(url)
        host = re.sub(r"\.m\.wikipedia\.org$", ".wikipedia.org", parsed.hostname or "")
        named = re.fullmatch(r"/wiki/([^?#]{1,255})", parsed.path)
        if not self.serves(host) or not named:
            return None
        title = unquote(named[1]).replace(" ", "_")
        if self.APART.match(title):
            return None
        return Ask(host, f"/w/rest.php/v1/page/{quote(title, safe='')}/html", about=f"https://{host}/wiki/{quote(title)}",
                   title=title.replace("_", " ")[:150], form="html")

    def find(self, words, contact=""):
        return Ask("en.wikipedia.org", "/w/rest.php/v1/search/page?" + urlencode({"q": str(words)[:200], "limit": 5}),
                   form="json")

    def hits(self, ask, raw):
        data = said(raw)
        found = data.get("pages") if isinstance(data, dict) else None
        if not isinstance(found, list):
            raise Unanswered()
        return [(f"{row.get('title') or row['key']}: {row.get('description') or ''}"[:140],
                 f"https://{ask.host}/wiki/{quote(row['key'])}")
                for row in found[:5] if isinstance(row, dict) and isinstance(row.get("key"), str) and row["key"]]


class PubMed(Method):
    """PubMed through NCBI's E-utilities.

    ncbi.nlm.nih.gov/home/about/policies: no more than three requests a second, sent to the
    E-utilities' own host, with the `email` parameter and the program's name as `tool`. So the
    access policy lets this method ask only once the owner has set a contact that is a mailbox.
    What it gives is said to be courtesy of the U.S. National Library of Medicine; an abstract may
    be under its publisher's copyright, and only short excerpts of it are kept."""
    name = "pubmed"
    HOST = "eutils.ncbi.nlm.nih.gov"
    TOOL = "DougShopping"

    def serves(self, host):
        return host == self.HOST

    def who(self, contact):
        return {"tool": self.TOOL, **({"email": contact} if "@" in str(contact) else {})}

    def plan(self, url, contact=""):
        parsed = urlsplit(url)
        record = re.fullmatch(r"/([1-9][0-9]{0,8})/?", parsed.path)
        if parsed.hostname != "pubmed.ncbi.nlm.nih.gov" or not record:
            return None
        return Ask(self.HOST, "/entrez/eutils/efetch.fcgi?" + urlencode(
            {"db": "pubmed", "id": record[1], "rettype": "abstract", "retmode": "text", **self.who(contact)}),
            about=f"https://pubmed.ncbi.nlm.nih.gov/{record[1]}/", title=f"PubMed {record[1]}")

    def read(self, ask, raw):
        text = raw.decode("utf-8", "replace")
        # The record as text: where it was published, then its title, then who wrote it.
        parts = [" ".join(part.split()) for part in re.split(r"\n\s*\n", text) if part.strip()]
        if not parts or "PMID" not in text:
            raise Unanswered()
        title = parts[1] if len(parts) > 1 else ask.title
        return f"{title[:120]} ({ask.title})", rows("\n\n".join(parts))

    def find(self, words, contact=""):
        return Ask(self.HOST, "/entrez/eutils/esearch.fcgi?" + urlencode(
            {"db": "pubmed", "term": str(words)[:200], "retmax": 5, "sort": "relevance", "retmode": "json",
             **self.who(contact)}), form="json")

    def hits(self, ask, raw):
        data = said(raw)
        found = data.get("esearchresult", {}).get("idlist") if isinstance(data, dict) else None
        if not isinstance(found, list):
            raise Unanswered()
        return [(f"PubMed {ident}", f"https://pubmed.ncbi.nlm.nih.gov/{ident}/") for ident in found[:5]
                if isinstance(ident, str) and re.fullmatch(r"[1-9][0-9]{0,8}", ident)]


class Learn(Method):
    """Microsoft Learn through the Microsoft Learn MCP Server (learn.microsoft.com/api/mcp).

    learn.microsoft.com/en-us/training/support/mcp: no sign-in, made for AI agents, under the Learn
    terms of use. Microsoft asks a client to list the server's tools when it starts and not to take
    their names for granted, so nothing is asked until the server has said it offers the two tools
    this method uses, and it is asked again after an answer that says a tool is not there. Its rate
    limits are not published: requests go one after another, with time between.

    Spoken as the Model Context Protocol's revision of 2026-07-28 gives it for HTTP (each request
    whole in itself: no handshake, no session), which the server's release notes say it speaks."""
    name = "learn"
    HOST, PATH = "learn.microsoft.com", "/api/mcp"
    PROTOCOL = "2026-07-28"
    CLIENT = {"name": "DougShopping", "version": "1"}
    FETCH, SEARCH = "microsoft_docs_fetch", "microsoft_docs_search"
    ready = False

    def __init__(self):
        self.ready, self.marked = False, {}

    def serves(self, host):
        return host == self.HOST

    @staticmethod
    def plainly(value):
        """A value as a header carries it: as it is where that is safe, and otherwise in base64."""
        value = str(value)
        if re.fullmatch(r"[\x21-\x7e](?:[\x20-\x7e]{0,400}[\x21-\x7e])?", value) and not value.startswith("=?"):
            return value
        import base64
        return "=?base64?" + base64.b64encode(value.encode()).decode("ascii") + "?="

    def call(self, method, name="", arguments=None, **kept):
        meta = {"io.modelcontextprotocol/protocolVersion": self.PROTOCOL,
                "io.modelcontextprotocol/clientCapabilities": {}, "io.modelcontextprotocol/clientInfo": self.CLIENT}
        params = {**({"name": name, "arguments": arguments or {}} if name else {}), "_meta": meta}
        headers = [("Content-Type", "application/json"), ("Accept", "application/json, text/event-stream"),
                   ("MCP-Protocol-Version", self.PROTOCOL), ("Mcp-Method", method)]
        if name:
            headers.append(("Mcp-Name", self.plainly(name)))
            # A parameter the server marks to be sent as a header too is sent as one.
            headers += [(f"Mcp-Param-{header}", self.plainly(arguments[key]))
                        for key, header in self.marked.get(name, {}).items() if arguments.get(key) is not None]
        return Ask(self.HOST, self.PATH, tuple(headers), "POST",
                   json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode(), form="rpc", **kept)

    def result(self, raw):
        """The answer to the one call that was made: sent as itself, or as an event of a stream
        (where whatever else the stream carries has no result and is passed over)."""
        text = raw.decode("utf-8", "replace").strip()
        answers = [text] if text.startswith("{") else [
            "\n".join(line[5:].lstrip(" ") for line in event.splitlines() if line.startswith("data:"))
            for event in re.split(r"\r?\n\r?\n", text)]
        for row in reversed(answers):
            try:
                answer = json.loads(row)
            except ValueError:
                continue
            if isinstance(answer, dict) and answer.get("id") == 1:
                if (isinstance(answer.get("result"), dict)
                        and answer["result"].get("resultType", "complete") == "complete"):
                    return answer["result"]
                self.ready = False          # a tool that is not there, or not as it was: ask again what it offers
                break
        raise Unanswered()

    def setup(self):
        """What is asked before anything else: which tools the server offers."""
        return self.call("tools/list")

    def settle(self, raw):
        """Ready only if it offers both tools, each taking the one thing this method gives it."""
        tools = self.result(raw).get("tools")
        takes = {tool.get("name"): (tool.get("inputSchema") or {}).get("properties") or {}
                 for tool in tools if isinstance(tool, dict)} if isinstance(tools, list) else {}
        fetch, search = takes.get(self.FETCH), takes.get(self.SEARCH)
        if not (isinstance(fetch, dict) and "url" in fetch and isinstance(search, dict) and "query" in search):
            self.ready = False
            raise Unanswered()
        self.marked = {name: {key: str(spec["x-mcp-header"]) for key, spec in fields.items()
                              if isinstance(spec, dict) and re.fullmatch(r"[A-Za-z0-9-]{1,40}", str(spec.get("x-mcp-header") or ""))}
                       for name, fields in ((self.FETCH, fetch), (self.SEARCH, search))}
        self.ready = True

    def answered(self, raw):
        result = self.result(raw)
        if result.get("isError"):
            self.ready = False
            raise Unanswered()
        return result

    def text(self, raw):
        """What a tool gave: its first part of text, and no more. The server sends a second part
        that is a note to the program that asked (a session id, and what to do with it): that is
        not the document, and it is not passed on as what the source says."""
        parts = [part.get("text") for part in self.answered(raw).get("content") or [] if isinstance(part, dict)
                 and part.get("type") == "text" and isinstance(part.get("text"), str)]
        if not parts or not parts[0].strip():
            raise Unanswered()
        return parts[0]

    # Not its documentation: questions and answers (people's words), people's pages, the site's own.
    APART = {"answers", "users", "api", "search", "credentials", "profile", "collections", "plans", "events", "shows"}

    def page(self, url):
        """A documentation page's address as it is asked for and said: in a language (English where
        the address names none), with no question and no place in the page. None for anything else."""
        parsed = urlsplit(str(url))
        path = parsed.path if re.match(r"/[a-z]{2}-[a-z]{2}/", parsed.path) else "/en-us" + parsed.path
        if (parsed.scheme != "https" or parsed.hostname != self.HOST or path.split("/")[2:3] in ([], [""])
                or not re.fullmatch(r"/[a-z]{2}-[a-z]{2}/[A-Za-z0-9_/.+~()\-]{1,400}", path)
                or path.split("/")[2].lower() in self.APART):
            return None
        return f"https://{self.HOST}{path}"

    def plan(self, url, contact=""):
        address = self.page(url)
        if address is None:
            return None                     # a documentation page: not the site's other parts
        return self.call("tools/call", self.FETCH, {"url": address}, about=address)

    def read(self, ask, raw):
        text = self.text(raw)
        heading = re.search(r"(?m)^#\s+(.{1,150})$", text) or re.search(r"(?m)^title:\s*(.{1,150})$", text)
        return (heading[1].strip() if heading else "Microsoft Learn"), rows(text)

    def find(self, words, contact=""):
        return self.call("tools/call", self.SEARCH, {"query": str(words)[:200]})

    def hits(self, ask, raw):
        # The results as the server gives them to a program (structuredContent), or else as the
        # first part of its text. An address is taken only from a result's own field for it: never
        # picked out of what a document says.
        result = self.answered(raw)
        found = result.get("structuredContent")
        if not isinstance(found, dict):
            try:
                found, _ = json.JSONDecoder().raw_decode(self.text(raw).lstrip())
            except ValueError:
                raise Unanswered() from None
        found = found.get("results") if isinstance(found, dict) else None
        if not isinstance(found, list):
            raise Unanswered()
        out = []
        for row in found:
            address = self.page(row.get("contentUrl")) if isinstance(row, dict) else None
            if address and address not in [seen for _, seen in out]:
                out.append((str(row.get("title") or "Microsoft Learn")[:140], address))
        return out[:5]


def methods():
    """One of each, for whoever holds them: a method that must ask what its interface offers
    remembers the answer, so each holder has its own."""
    return {method.name: method for method in (GitHub(), Wikipedia(), PubMed(), Learn())}
