#!/usr/bin/env python3
"""No file of the page and no route it calls may have a name that a content
blocker blocks, and every module the page imports has to be there.

The panel's browser has a content blocker (uBlock Origin Lite comes with
Raspberry Pi OS's Chromium). Its lists block requests by name, the page is
one graph of modules, and one module that does not arrive stops every
script of it. On 2026-12-20 the lamp's card went in as js/beacon.js;
EasyPrivacy blocks "/beacon.js"; the panel showed its frame, "connecting…",
and nothing else until the file was renamed. Every other browser was fine,
which is why nothing here had noticed.

What is checked: every file under pi/deck-ui at the address it is served
at, and every /api/ path its scripts and pages name, against

  1. the names below, anywhere (this is what CI runs), and
  2. a blocker's own rules, where they are at hand: uBlock Origin Lite's
     `rulesets` folder, found in the Chromium profile of whoever runs this,
     or named with --rules.

On the panel's machine, before a page file or a route gets a new name:

    python3 test_ui_names.py --ui /opt/flightdeck/deck-ui

No Pi and no browser needed for the first part."""
import json, os, pathlib, re, sys

HERE = pathlib.Path(__file__).resolve().parent
args = sys.argv[1:]
def arg(name, default=None):
    return args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else default
UI = pathlib.Path(arg("--ui", HERE.parent / "deck-ui")).resolve()
RULES = arg("--rules")

fails = []
def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f" want {want!r}"))
    if not ok: fails.append(label)

# Names a page file must not have, written the way the lists write them:
# plain text is found anywhere in the address, * is anything, ^ is a
# separator or the end, | an end of the address, || the start of a host.
# These are the forms the panel's lists had for a script on 2026-12-21;
# the lists change, which is what the second part is for.
BLOCKED = ("/beacon.js", "/beacon.min.js", ".beacon.min.js", "-beacon.js", "_beacon.js", "/beacon.gif?", "/beacon.cgi?")

HOST = "http://127.0.0.1:8088"

def pattern(f: str) -> str:
    """A list's pattern as a regular expression."""
    head = tail = ""
    if f.startswith("||"):
        head, f = r"^[a-z][a-z0-9+.-]*://(?:[^/?#]*\.)?", f[2:]
    elif f.startswith("|"):
        head, f = "^", f[1:]
    if f.endswith("|"):
        tail, f = "$", f[:-1]
    return head + "".join(".*" if c == "*" else r"(?:[^A-Za-z0-9_.%-]|$)" if c == "^" else re.escape(c) for c in f) + tail

def needle(f: str) -> str:
    """The longest stretch of plain text in a pattern: an address without
    it cannot match, and looking for it is far cheaper than the pattern."""
    return max(re.split(r"[*^|]", f), key=len).lower()

def named(url: str, patterns=BLOCKED) -> list:
    return [f for f in patterns if re.search(pattern(f), url, re.I)]

# ── the page: its files, and the routes it names ───────────────────────────
KIND = {".js": "script", ".mjs": "script", ".css": "stylesheet", ".html": "sub_frame", ".htm": "sub_frame",
        ".png": "image", ".jpg": "image", ".jpeg": "image", ".gif": "image", ".svg": "image", ".webp": "image",
        ".ico": "image", ".woff": "font", ".woff2": "font", ".ttf": "font", ".mp3": "media", ".wav": "media",
        ".mp4": "media", ".webm": "media", ".json": "xmlhttprequest"}
FILES = sorted("/" + p.relative_to(UI).as_posix() for p in UI.rglob("*") if p.is_file())
TEXT = {f: (UI / f[1:]).read_text(errors="replace") for f in FILES if f.endswith((".js", ".mjs", ".html", ".css"))}
ROUTES = sorted({m for t in TEXT.values() for m in re.findall(r"""['"`](/api/[A-Za-z0-9_/.-]*[A-Za-z0-9_])""", t)})
# A route is asked for by fetch or EventSource, and some as a picture, a
# sound or a frame: a rule for any of these counts. A rule for pings only
# (the lists have one for "/api/events") counts once the page sends one.
PINGS = any("sendBeacon(" in t or " ping=" in t for t in TEXT.values())
ROUTE_KINDS = {"xmlhttprequest", "other", "image", "media", "sub_frame"} | ({"ping"} if PINGS else set())

def kinds(path: str) -> set:
    if path.startswith("/api/"):
        return ROUTE_KINDS
    return {KIND.get(os.path.splitext(path)[1].lower(), "other")}

print(f"the page: {UI}")
check("the page was found", (len(FILES) > 20, "/index.html" in FILES, "/deck.js" in FILES, len(ROUTES) > 20), (True, True, True, True))

# ── the patterns mean what the lists mean by them ──────────────────────────
check("the name that stopped the panel is refused", named(HOST + "/js/beacon.js"), ["/beacon.js"])
check("and so it is on any host", named("https://deck.example/js/beacon.js"), ["/beacon.js"])
check("whatever the case", named(HOST + "/js/Beacon.JS"), ["/beacon.js"])
check("the lamp's card under its name passes", named(HOST + "/js/dougbeacon-control.js"), [])
check("a name that only contains the word passes", named(HOST + "/js/dougbeacon.js"), [])
check("the same word after a dash does not", named(HOST + "/js/lamp-beacon.js"), ["-beacon.js"])
check("* is anything", bool(re.search(pattern("/a*/x.js"), HOST + "/abc/d/x.js")), True)
check("^ is a separator", [bool(re.search(pattern("/track^"), HOST + p)) for p in ("/track?x=1", "/track", "/track/", "/tracks", "/track.js")],
      [True, True, True, False, False])
check("| ends the address", [bool(re.search(pattern("/x.js|"), HOST + p)) for p in ("/x.js", "/x.js?v=1")], [True, False])
check("|| starts a host", [bool(re.search(pattern("||example.com^"), u)) for u in
                           ("http://example.com/a", "https://www.example.com/", "http://notexample.com/", "http://x.test/?u=example.com/")],
      [True, True, False, False])
check("the plain text of a pattern", [needle(f) for f in ("/beacon.js", "||ads.example.com^*/Pixel.gif|", "*")],
      ["/beacon.js", "ads.example.com", ""])

# ── part one: the names, anywhere ──────────────────────────────────────────
check("no file of the page has a blocked name", {f: named(HOST + f) for f in FILES if named(HOST + f)}, {})
check("no route of the page has a blocked name", {r: named(HOST + r) for r in ROUTES if named(HOST + r)}, {})

# ── every module the page imports is a file of the page ────────────────────
# A module that is not there stops the page exactly as a blocked one does.
IMPORT = re.compile(r"""(?:^|[\n;])\s*(?:import|export)\b[^'"`;]*?\bfrom\s*['"]([^'"]+)['"]|(?:^|[\n;])\s*import\s*['"]([^'"]+)['"]|\bimport\(\s*['"]([^'"]+)['"]\s*\)""")
def imports(f: str) -> list:
    out = []
    for m in IMPORT.finditer(TEXT[f]):
        spec = next(g for g in m.groups() if g)
        if spec.startswith((".", "/")):
            out.append("/" + os.path.normpath(os.path.join(os.path.dirname(f), spec)).lstrip("/") if spec.startswith(".") else spec)
    return out
ENTRIES = sorted({"/" + os.path.normpath(os.path.join(os.path.dirname(f), src)).lstrip("/")
                  for f, t in TEXT.items() if f.endswith(".html")
                  for src in re.findall(r"""<script\b[^>]*\bsrc=["']([^"':?#]+)["']""", t)})
seen, todo, missing = set(), [e for e in ENTRIES], {}
while todo:
    f = todo.pop()
    if f in seen:
        continue
    seen.add(f)
    if f not in TEXT:
        continue
    for dep in imports(f):
        if dep not in FILES:
            missing.setdefault(dep, []).append(f)
        todo.append(dep)
check("the pages have their scripts", (len(ENTRIES) >= 2, [e for e in ENTRIES if e not in FILES]), (True, []))
check("every module a page imports is there", missing, {})
check("the lamp's card is one of them", "/js/dougbeacon-control.js" in seen, True)
check("under no other name", [f for f in FILES if f.endswith(("/beacon.js", "/beacon.min.js"))], [])

# ── part two: a blocker's own rules, where they are at hand ────────────────
def find_rules() -> pathlib.Path | None:
    if RULES:
        return pathlib.Path(RULES)
    ext = pathlib.Path.home() / ".config/chromium/Default/Extensions/ddkjiahejlhfcafbddmgiahcphecmpfh"   # uBlock Origin Lite
    found = sorted(ext.glob("*/rulesets")) if ext.is_dir() else []
    return found[-1] if found else None

def load_rules(root: pathlib.Path) -> tuple[list, list]:
    """The rules that can touch this page: blocking ones, not tied to other
    sites, not for third parties only. From the lists the blocker has on
    as it comes; from all of them when it does not say which."""
    on = None
    try:
        res = json.loads((root.parent / "manifest.json").read_text())["declarative_net_request"]["rule_resources"]
        on = {r["id"] for r in res if r.get("enabled")} or None
    except (OSError, ValueError, KeyError, TypeError):
        pass
    rules, lists = [], set()
    for sub in ("main", "regex"):
        for p in sorted((root / sub).glob("*.json")) if (root / sub).is_dir() else []:
            if on is not None and p.stem not in on:
                continue
            try:
                got = json.loads(p.read_text())
            except (OSError, ValueError):
                continue
            for r in got if isinstance(got, list) else []:
                c = r.get("condition") or {}
                if (r.get("action") or {}).get("type") != "block":
                    continue
                if c.get("requestDomains") or c.get("initiatorDomains") or c.get("domainType") == "thirdParty":
                    continue
                if not (c.get("urlFilter") or c.get("regexFilter")):
                    continue
                rules.append((p.stem, c))
                lists.add(p.stem)
    return rules, sorted(lists)

def blocked_by(rules: list, paths: list) -> dict:
    urls = {p: HOST + p for p in paths}
    hay = "\n".join(urls.values()).lower()
    out = {}
    for name, c in rules:
        f, rx = c.get("urlFilter"), c.get("regexFilter")
        if f:
            if needle(f) not in hay:
                continue
            try:
                test = re.compile(pattern(f), 0 if c.get("isUrlFilterCaseSensitive") else re.I)
            except re.error:
                continue
        else:
            try:
                test = re.compile(rx, 0 if c.get("isUrlFilterCaseSensitive") else re.I)
            except re.error:
                continue
        only, never = c.get("resourceTypes"), set(c.get("excludedResourceTypes") or [])
        for p, u in urls.items():
            k = kinds(p) - never
            if only is not None:
                k &= set(only)
            if k and test.search(u):
                out.setdefault(p, []).append(f"{name}: {f or rx}")
    return out

# The reading of a rule, on rules made up here.
R = lambda **c: [("made-up", c)]
check("a rule with no kinds stops a script", blocked_by(R(urlFilter="/beacon.js"), ["/js/beacon.js", "/js/dougbeacon-control.js"]),
      {"/js/beacon.js": ["made-up: /beacon.js"]})
check("a rule for pings does not stop the stream", (PINGS, blocked_by(R(urlFilter="/api/events|", resourceTypes=["ping"]), ["/api/events"])),
      (False, {}))
check("a rule for fetches does", blocked_by(R(urlFilter="/api/events|", resourceTypes=["xmlhttprequest"]), ["/api/events", "/api/events/x"]),
      {"/api/events": ["made-up: /api/events|"]})
check("a rule for scripts leaves a stylesheet", blocked_by(R(urlFilter="/deck.", resourceTypes=["script"]), ["/deck.js", "/deck.css"]),
      {"/deck.js": ["made-up: /deck."]})
check("a kind left out is left out", blocked_by(R(urlFilter="/deck.", excludedResourceTypes=["script"]), ["/deck.js", "/deck.css"]),
      {"/deck.css": ["made-up: /deck."]})
check("a rule written as an expression", blocked_by(R(regexFilter=r"/js/[a-z]+con\.js$"), ["/js/beacon.js", "/js/fleet.js"]),
      {"/js/beacon.js": ["made-up: /js/[a-z]+con\\.js$"]})
check("case is the rule's to say", [bool(blocked_by(R(urlFilter="/Beacon.js", **k), ["/js/beacon.js"])) for k in ({}, {"isUrlFilterCaseSensitive": True})],
      [True, False])

root = find_rules()
if root is None:
    print("  ----  no blocker's rules on this machine: part two not run (see the top of this file)")
elif not root.is_dir():
    check("the rules named with --rules are there", str(root), "a folder")
else:
    rules, lists = load_rules(root)
    print(f"  a blocker's rules: {len(rules)} that could touch this page, from {', '.join(lists) or 'no list'}")
    check("the rules were read", len(rules) > 1000, True)
    check("they refuse the name that stopped the panel", bool(blocked_by(rules, ["/js/beacon.js"])), True)
    check("no file of the page is blocked by them", blocked_by(rules, FILES), {})
    check("no route of the page is blocked by them", blocked_by(rules, ROUTES), {})

print(f"\n{'FAILED: ' + ', '.join(fails) if fails else 'all passed'}")
sys.exit(1 if fails else 0)
