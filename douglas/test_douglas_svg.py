#!/usr/bin/env python3
"""A drawing Douglas wrote is kept only when it is whole and on the list, and
it is kept exactly as he wrote it. A reply that ran out of tokens is never
accepted, nothing that can run, load or link gets through however it is
spelled, and nothing but Refused (or Failed, from drawing) ever comes out.

Drawing is tested with stand-in renderers everywhere, and with the real
rsvg-convert where it is installed.

    python3 douglas/test_douglas_svg.py
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import random
import struct
import sys
import tempfile
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = 0


def check(name: str, got, want=True) -> None:
    global FAILS
    if got != want:
        FAILS += 1
        print(f"FAIL {name}: got {got!r}, want {want!r}")
    else:
        print(f"ok   {name}")


def load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


sv = load("douglas_svg", "douglas_svg.py")
NS = 'xmlns="http://www.w3.org/2000/svg"'


def refusal(source):
    """The code a source is refused with, "accepted", or the name of anything else that came out."""
    try:
        sv.checked(source)
        return "accepted"
    except sv.Refused as e:
        return e.code
    except Exception as e:                          # noqa: BLE001 - this is what the test is looking for
        return f"raised {type(e).__name__}"


def words(source) -> str:
    try:
        sv.checked(source)
        return ""
    except sv.Refused as e:
        return str(e)


def svg(body: str, attrs: str = 'viewBox="0 0 100 100"') -> str:
    return f'<svg {NS} {attrs}>{body}</svg>'


# -- a good card ----------------------------------------------------------
CARD = f"""<?xml version="1.0" encoding="UTF-8"?>
<svg {NS} xmlns:xlink="http://www.w3.org/1999/xlink" width="3840" height="2160" viewBox="0 0 3840 2160">
  <title>  A winter card
     for the family </title>
  <desc>Snow, a tree and a greeting.</desc>
  <defs>
    <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#0b1d3a"/>
      <stop offset="1" stop-color="#3a5f8f"/>
    </linearGradient>
    <radialGradient id="moon" cx="0.5" cy="0.5" r="0.5">
      <stop offset="0" stop-color="#fffbe6"/>
      <stop offset="1" stop-color="#fffbe6" stop-opacity="0"/>
    </radialGradient>
    <filter id="glow" x="-50%" y="-50%" width="200%" height="200%">
      <feGaussianBlur in="SourceGraphic" stdDeviation="12" result="blur"/>
      <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
    <symbol id="flake" viewBox="-10 -10 20 20">
      <path d="M0 -9 L0 9 M-8 -4 L8 4 M-8 4 L8 -4" stroke="white" stroke-width="1.5"/>
    </symbol>
    <style><![CDATA[
      .greeting {{ font-family: 'DejaVu Serif', serif; font-size: 180px; fill: url(#moon); }}
      .tree {{ fill: #1f6b3a; filter: url( "#glow" ); }}
    ]]></style>
  </defs>
  <!-- the sky -->
  <rect width="3840" height="2160" fill="url(#sky)"/>
  <circle cx="3200" cy="400" r="220" fill="url(#moon)" filter="url(#glow)"/>
  <polygon class="tree" points="1920,500 1500,1700 2340,1700"/>
  <use href="#flake" x="300" y="300" width="80" height="80"/>
  <use xlink:href="#flake" x="900" y="200" width="60" height="60"/>
  <text class="greeting" x="1920" y="1950" text-anchor="middle" data-role="greeting" aria-label="Greeting">
    Season's <tspan font-weight="bold">greetings</tspan> &amp; cheer
  </text>
</svg>
"""

facts = sv.checked(CARD)
check("a good card is accepted", refusal(CARD), "accepted")
check("what is kept is what was written (only surrounding white space off)", facts["svg"], CARD.strip())
check("its width", facts["width"], 3840)
check("its height", facts["height"], 2160)
check("its viewBox", facts["view_box"], [0, 0, 3840, 2160])
check("its title, white space tidied", facts["title"], "A winter card for the family")
check("its size in bytes", facts["bytes"], len(CARD.strip().encode()))
check("its element count", facts["elements"], CARD.count("<") - CARD.count("</") - CARD.count("<!") - CARD.count("<?"))
check("its sha256", facts["sha256"], hashlib.sha256(CARD.strip().encode()).hexdigest())
check("the same card as bytes with a BOM", sv.checked(b"\xef\xbb\xbf" + CARD.encode())["svg"], CARD.strip())
check("size from the viewBox alone", (lambda f: (f["width"], f["height"]))(sv.checked(svg("", 'viewBox="0 0 640 480"'))),
      (640, 480))
check("size from px width and height", (lambda f: (f["width"], f["height"]))(sv.checked(svg("", 'width="800px" height="600"'))),
      (800, 600))
check("width in % falls back to the viewBox", sv.checked(svg("", 'width="100%" height="100%" viewBox="0 0 300 200"'))["width"],
      300)
check("a self-closed drawing is whole", refusal(f'<svg {NS} viewBox="0 0 10 10"/>'), "accepted")
check("a comment after the drawing is fine", refusal(svg("") + "\n<!-- done -->\n"), "accepted")
check("prefix svg: bound to the SVG namespace", refusal(
    '<svg:svg xmlns:svg="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><svg:rect width="1" height="1"/></svg:svg>'),
    "accepted")

# -- finding it in a reply ------------------------------------------------
REPLY = f"Here is the card you asked for!\n\n```svg\n{CARD.strip()}\n```\n\nHope Shan... I hope it is liked <3"
check("block() takes the drawing out of a reply, declaration and all", sv.block(REPLY), CARD.strip())
check("block() of a reply is not cut off", sv.cut_off(REPLY), False)
check("checked() of the whole reply: text around it", refusal(REPLY), "not_svg")
check("checked() of the drawing in fences: text around it", refusal("```svg\n" + svg("") + "\n```"), "not_svg")
check("text after the root alone", refusal(svg("") + " thanks!"), "not_svg")
check("text before the root alone", refusal("Sure: " + svg("")), "not_svg")
check("block() with no drawing", sv.block("no drawing here, just <svgfoo>"), None)
check("cut_off() with no drawing", sv.cut_off("no drawing here"), False)
NESTED = svg('<svg x="1" viewBox="0 0 1 1"><rect width="1" height="1"/></svg>')
check("block() keeps a nested svg whole", sv.block("x " + NESTED + " y"), NESTED)
check("block() of a self-closed one", sv.block(f'see <svg {NS} viewBox="0 0 1 1"/> there'), f'<svg {NS} viewBox="0 0 1 1"/>')

# -- the real case: a reply that ran out of tokens ------------------------
CUT_REPLY = ("Here you go:\n```svg\n" + f'<svg {NS} viewBox="0 0 24 24">\n  <g fill="none">\n'
             '    <path d="M12 2 L12 22')
check("block() of a cut-off reply", sv.block(CUT_REPLY), None)
check("cut_off() of a cut-off reply", sv.cut_off(CUT_REPLY), True)
CUT = CUT_REPLY[CUT_REPLY.index("<svg"):]
check("checked() of a cut-off drawing", refusal(CUT), "cut_off")
check("the words say it is cut off and nothing was kept", "cut off" in words(CUT) and "Nothing was kept" in words(CUT), True)
check("cut after a nested </svg>", refusal(svg('<svg viewBox="0 0 1 1"></svg>')[:-6]), "cut_off")
check("cut_off() after a nested </svg>", sv.cut_off(svg('<svg viewBox="0 0 1 1"></svg>')[:-6]), True)
check("cut inside text", refusal(f'<svg {NS} viewBox="0 0 9 9"><text>Merry Chr'), "cut_off")
check("cut inside the closing tag", refusal(svg("")[:-2]), "cut_off")

# Every shorter piece of the card is refused, never accepted, and refused only with Refused.
bad = []
small = CARD.strip()
for n in range(1, len(small)):
    piece = small[:n]
    if piece.rstrip() == small:
        continue
    r = refusal(piece)
    if r == "accepted" or r.startswith("raised"):
        bad.append((n, r))
check(f"none of the {len(small) - 1} shorter pieces of the card is accepted", bad, [])
check("cut_off() is true for every shorter piece that has begun the drawing",
      [n for n in range(small.index("<svg") + 5, len(small) - 1) if not sv.cut_off(small[:n])], [])

# -- refusals, one of each ------------------------------------------------
CASES = [
    ("empty", "", "empty"),
    ("white space only", "  \n\t ", "empty"),
    ("None", None, "empty"),
    ("not text at all", 12345, "not_xml"),
    ("too big", svg(f'<path d="{"M0 0 L1 1 " * 40000}"/>'), "too_big"),
    ("invalid UTF-8 bytes", svg("<text>caf\xe9</text>").encode("latin-1"), "not_xml"),
    ("a lone surrogate", svg("<text>\ud800</text>"), "not_xml"),
    ("not well-formed", svg('<rect width="1" height="1"></circle>'), "not_xml"),
    ("an undefined entity", svg("<text>&nbsp;</text>"), "not_xml"),
    ("a non-UTF-8 encoding declared", '<?xml version="1.0" encoding="ISO-8859-1"?>' + svg(""), "not_xml"),
    ("no xmlns", '<svg viewBox="0 0 10 10"></svg>', "no_namespace"),
    ("wrong root", '<html xmlns="http://www.w3.org/1999/xhtml"><svg/></html>', "not_svg"),
    ("svg in the wrong namespace", '<svg xmlns="http://example.com/x" viewBox="0 0 1 1"></svg>', "not_svg"),
    ("no size", svg("", ""), "no_size"),
    ("a bad viewBox", svg("", 'viewBox="0 0 wide tall"'), "no_size"),
    ("a zero side", svg("", 'width="0" height="10"'), "no_size"),
    ("an absurd side", svg("", 'viewBox="0 0 200000 100000"'), "no_size"),
    ("an aspect beyond 10:1", svg("", 'viewBox="0 0 1100 100"'), "no_size"),
    ("an infinite side", svg("", 'width="1e999" height="10"'), "no_size"),
    ("<script>", svg("<script>alert(1)</script>"), "unsafe"),
    ("onload", svg("", 'viewBox="0 0 9 9" onload="alert(1)"'), "unsafe"),
    ("ONCLICK in capitals", svg('<rect ONCLICK="x()" width="1" height="1"/>'), "unsafe"),
    ("javascript: href", svg('<use href="javascript:alert(1)"/>'), "unsafe"),
    ("javascript: href, entity-spelled", svg('<use href="&#106;avascript:alert(1)"/>'), "unsafe"),
    ("javascript: href behind white space", svg('<use href=" &#9;java&#10;script:alert(1)"/>'), "unsafe"),
    ("an http href on <use>", svg('<use href="http://example.com/a.svg#x"/>'), "unsafe"),
    ("a // href on <use>", svg('<use href="//example.com/a.svg#x"/>'), "unsafe"),
    ("xlink:href to a file", svg('<use xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="file:///etc/passwd#x"/>'),
     "unsafe"),
    ("a relative href", svg('<use href="other.svg#x"/>'), "unsafe"),
    ("a data: href on a gradient", svg('<linearGradient href="data:image/svg+xml,abc"/>'), "unsafe"),
    ("xml:base", svg('<g xml:base="http://example.com/"/>'), "unsafe"),
    ("<image>", svg('<image href="#x" width="1" height="1"/>'), "unsafe"),
    ("<feImage>", svg('<filter id="f"><feImage href="#x"/></filter>'), "unsafe"),
    ("<foreignObject>", svg('<foreignObject width="9" height="9"><div xmlns="http://www.w3.org/1999/xhtml"/></foreignObject>'),
     "unsafe"),
    ("<a>", svg('<a href="#x"><rect width="1" height="1"/></a>'), "unsafe"),
    ("<animate>", svg('<rect width="1" height="1"><animate attributeName="x" to="5" dur="1s"/></rect>'), "unsafe"),
    ("<set>", svg('<rect width="1" height="1"><set attributeName="fill" to="red"/></rect>'), "unsafe"),
    ("<animateTransform>", svg('<g><animateTransform type="rotate"/></g>'), "not_allowed"),
    ("<iframe> in the SVG namespace", svg("<iframe/>"), "unsafe"),
    ("<script> in the XHTML namespace", svg('<script xmlns="http://www.w3.org/1999/xhtml">x()</script>'), "unsafe"),
    ("<metadata>", svg("<metadata>anything</metadata>"), "not_allowed"),
    ("<switch>", svg("<switch><rect/></switch>"), "not_allowed"),
    ("an unknown element", svg("<sparkle/>"), "not_allowed"),
    ("an element in another namespace", svg('<x:thing xmlns:x="http://example.com/x"/>'), "not_allowed"),
    ("an element in no namespace", svg('<rect xmlns="" width="1" height="1"/>'), "not_allowed"),
    ("an unknown attribute", svg('<rect width="1" height="1" sparkle="yes"/>'), "not_allowed"),
    ("tabindex", svg('<rect width="1" height="1" tabindex="0"/>'), "not_allowed"),
    ("another namespace declared", svg("", f'viewBox="0 0 9 9" xmlns:ink="http://example.com/ink"'), "not_allowed"),
    ("an element inside <style>", svg("<style>.a{}<rect/></style>"), "not_allowed"),
    ("DOCTYPE", '<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">'
                + svg(""), "unsafe"),
    ("an ENTITY bomb", '<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;'
                       '&a;&a;&a;&a;"><!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">]>' + svg("<text>&c;</text>"), "unsafe"),
    ("an outside entity", '<!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]>' + svg("<text>&x;</text>"), "unsafe"),
    ("xml-stylesheet", '<?xml version="1.0"?><?xml-stylesheet href="http://example.com/a.css"?>' + svg(""), "unsafe"),
    ("a processing instruction inside", svg("<?php echo 1 ?>"), "unsafe"),
    ("@import", svg("<style>@import url(#x); .a{fill:red}</style>"), "unsafe"),
    ("@import with a string", svg("<style>@IMPORT 'a.css';</style>"), "unsafe"),
    ("@font-face with an https src", svg("<style>@font-face{font-family:F;src:url(https://example.com/f.woff2)}</style>"),
     "unsafe"),
    ("@font-face pointing inside", svg("<style>@font-face{font-family:F;src:url(#f)}</style>"), "unsafe"),
    ("url(http..) in a fill", svg('<rect fill="url(http://example.com/p.svg#g)" width="1" height="1"/>'), "unsafe"),
    ("url(data:..) in a mask", svg('<rect mask="url(data:image/svg+xml;base64,AAAA)" width="1" height="1"/>'), "unsafe"),
    ("URL( in capitals", svg('<rect fill="URL(HTTP://EXAMPLE.COM/x)" width="1" height="1"/>'), "unsafe"),
    ("url in a style attribute", svg('<rect style="fill:url(//example.com/x)" width="1" height="1"/>'), "unsafe"),
    ("u\\72l( escape in a style attribute", svg('<rect style="fill:u\\72l(http://example.com/x)" width="1" height="1"/>'),
     "unsafe"),
    ("u\\rl( escape in a style sheet", svg("<style>.a{fill:u\\rl(http://example.com/x)}</style>"), "unsafe"),
    ("a CSS comment inside url", svg("<style>.a{fill:ur/**/l(http://example.com/x)}</style>"), "unsafe"),
    ("a CSS comment inside the target", svg("<style>.a{fill:url(/**/http://example.com/x)}</style>"), "unsafe"),
    ("a quoted url with white space", svg("<style>.a{fill:url(  'http://example.com/x'  )}</style>"), "unsafe"),
    ("a newline inside url", svg('<rect style="fill:u&#10;rl(http://example.com/x)" width="1" height="1"/>'), "unsafe"),
    ("java\\nscript: in a style", svg("<style>.a{background:url(#a);x:java\\\nscript:alert(1)}</style>"), "unsafe"),
    ("expression(", svg('<rect style="width:expression(alert(1))" width="1" height="1"/>'), "unsafe"),
    ("-moz-binding", svg("<style>.a{-moz-binding:url(#x)}</style>"), "unsafe"),
    ("behavior:", svg("<style>.a{BEHAVIOR : url(#x)}</style>"), "unsafe"),
    ("image-set(", svg("<style>svg{background:image-set('http://example.com/x.png' 1x)}</style>"), "unsafe"),
    ("too many elements", svg("<g/>" * (sv.MOST_ELEMENTS + 1)), "too_complex"),
    ("too deep", svg("<g>" * (sv.MOST_DEPTH + 1) + "</g>" * (sv.MOST_DEPTH + 1)), "too_complex"),
]
for name, source, want in CASES:
    check(f"refused: {name}", refusal(source), want)

check("the words for no xmlns say what to add", 'xmlns="http://www.w3.org/2000/svg"' in words(CASES[10][1]), True)
check("the words for no size say what to add", 'viewBox="0 0 3840 2160"' in words(svg("", "")), True)
check("the words for too big name the size and the limit",
      all(s in words(CASES[4][1]) for s in (str(len(CASES[4][1])), str(sv.MOST_BYTES))), True)
check("the words name the element and its line", words(svg("\n\n<script>x</script>")).startswith("Line 3: <script>"), True)
check("the words for a bad href quote it, harmlessly", '"http://example.com/a.svg#x"' in words(CASES[25][1]), True)
check("refused words carry no control characters",
      all(str(words(s)).isprintable() for _n, s, _w in CASES), True)
check("text inside <title> and <desc> is only text, never checked as CSS",
      refusal(svg("<desc>behaviour: url(http://example.com) is only words here</desc>")), "accepted")
check("an http namespace URL is not a link", refusal(svg("", 'viewBox="0 0 9 9" xmlns:xlink="http://www.w3.org/1999/xlink"')),
      "accepted")
check("a wrong URL for xlink:", refusal(svg("", 'viewBox="0 0 9 9" xmlns:xlink="http://example.com/"')), "not_allowed")
check("every code a refusal can have is one of the ten", {w for _n, _s, w in CASES} <= set(sv.CODES), True)

# -- nothing but Refused, whatever comes in -------------------------------
rng = random.Random(25)
raised = []
base = CARD.encode()
for n in range(600):
    data = bytearray(base)
    for _ in range(rng.randint(1, 8)):
        at = rng.randrange(len(data))
        how = rng.random()
        if how < 0.4:
            data[at] = rng.randrange(256)
        elif how < 0.7:
            del data[at:at + rng.randint(1, 40)]
        else:
            data[at:at] = rng.choice([b"<", b">", b"&", b'"', b"<!--", b"]]>", b"<![CDATA[", b"\x00", b"\xff",
                                      b"<script>", b" onload=x", b"url(http://x)", b"</svg>", b"<svg>"])
    for source in (bytes(data), bytes(data).decode("utf-8", "replace")):
        r = refusal(source)
        if r.startswith("raised"):
            raised.append((n, r))
        for f in (sv.block, sv.cut_off):
            try:
                f(source)
            except Exception as e:                  # noqa: BLE001
                raised.append((n, f.__name__, type(e).__name__))
check("600 mangled cards: nothing but Refused came out", raised, [])
odd = [b"", b"\xef\xbb\xbf", "\ufeff", "<", "<svg", "</svg>", "<svg/>", "<?xml?>", "<!---->", 3.5, [], b"\x00" * 9,
       bytearray(b"<svg/>"), memoryview(b"<svg/>"), "<svg " + "a" * 100000]
check("odd inputs: nothing but Refused came out", [r for r in map(refusal, odd) if r.startswith("raised")], [])
odd_raised = []
for x in odd:
    try:
        sv.block(x), sv.cut_off(x)
    except Exception as e:                          # noqa: BLE001
        odd_raised.append(type(e).__name__)
check("block() and cut_off() of odd inputs never raise", odd_raised, [])

t0 = time.monotonic()
for source in (svg('<path d="' + "M0 0" * 70000 + '"/>'), "<svg " * 60000, "<" * 290000,
               svg("<style>" + "url(" * 70000 + "</style>"), svg("<style>" + "/*" * 140000 + "</style>")):
    refusal(source)
check("large hostile inputs are dealt with quickly", time.monotonic() - t0 < 10, True)

# -- drawing it: stand-in renderers ---------------------------------------
TMP = tempfile.mkdtemp(prefix="test-douglas-svg-")


def png(w: int, h: int) -> bytes:
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    raw = zlib.compress(b"".join(b"\x00" + b"\xff" * (w * 3) for _ in range(h)))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", raw)
            + chunk(b"IEND", b""))


def stand_in(name: str, body: str) -> str:
    """A renderer that is a small Python script, told where to write what it saw."""
    path = os.path.join(TMP, name)
    report = os.path.join(TMP, name + ".seen")
    with open(path, "w") as f:
        f.write(f"#!{sys.executable} -I\nimport json, os, resource, sys, time, struct, zlib, subprocess\n"
                f"REPORT = {report!r}\n{body}\n")
    os.chmod(path, 0o755)
    return path


GOOD = stand_in("good", """
w = int([a for a in sys.argv if a.startswith("--width=")][0].split("=")[1])
h = int([a for a in sys.argv if a.startswith("--height=")][0].split("=")[1])
data = sys.stdin.buffer.read()
lim = {n: resource.getrlimit(getattr(resource, n)) for n in ("RLIMIT_CPU", "RLIMIT_AS", "RLIMIT_FSIZE", "RLIMIT_NOFILE")}
json.dump({"argv": sys.argv[1:], "env": dict(os.environ), "cwd": os.getcwd(), "files": os.listdir("."),
           "sid": os.getsid(0) == os.getpid(), "limits": lim, "stdin": data.decode()}, open(REPORT, "w"))
def chunk(kind, d):
    return struct.pack(">I", len(d)) + kind + d + struct.pack(">I", zlib.crc32(kind + d))
sys.stdout.buffer.write(b"\\x89PNG\\r\\n\\x1a\\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                        + chunk(b"IEND", b""))
""")
SLOW = stand_in("slow", """
child = subprocess.Popen(["/bin/sleep", "60"])
open(REPORT, "w").write(str(child.pid))
time.sleep(60)
""")
TEXT = stand_in("text", "sys.stdout.write('this is not a picture')")
EMPTY = stand_in("empty", "pass")
EXIT = stand_in("exit", "sys.stderr.write('rsvg: Error reading SVG: boom\\n'); sys.exit(3)")
FLOOD = stand_in("flood", "b = b'x' * (1 << 20)\nfor _ in range(80):\n    sys.stdout.buffer.write(b)")


def failure(f, *a, **k):
    try:
        f(*a, **k)
        return "drawn"
    except sv.Failed as e:
        return str(e)
    except sv.Refused as e:
        return f"refused {e.code}"
    except Exception as e:                          # noqa: BLE001
        return f"raised {type(e).__name__}: {e}"



sv.RSVG = GOOD
check("renderer() is the stand-in", sv.renderer(), GOOD)
got = sv.rendered(CARD, 1920)
check("the stand-in's picture comes back with its size", got[1:], (1920, 1080))
check("it is a PNG", got[0][:8], b"\x89PNG\r\n\x1a\n")
seen = json.load(open(GOOD + ".seen"))
check("arguments", seen["argv"], ["--format=png", "--width=1920", "--height=1080", "--background-color=white"])
check("never --unlimited", "--unlimited" in " ".join(seen["argv"]), False)
check("the source on stdin, exactly", seen["stdin"], CARD.strip())
check("a bare environment", sorted(seen["env"]), ["HOME", "LANG", "MALLOC_ARENA_MAX", "PATH", "RAYON_NUM_THREADS", "XDG_CACHE_HOME"])
check("a few threads, however many processors there are", seen["env"]["RAYON_NUM_THREADS"], "4")
check("PATH", seen["env"]["PATH"], "/usr/bin:/bin")
check("LANG", seen["env"]["LANG"], "C.UTF-8")
check("HOME and the cache inside the temporary folder",
      all(seen["env"][k].startswith(os.path.dirname(seen["cwd"])) for k in ("HOME", "XDG_CACHE_HOME")), True)
check("an empty working folder", seen["files"], [])
check("a session of its own", seen["sid"], True)
check("the CPU limit is about the timeout", 40 <= seen["limits"]["RLIMIT_CPU"][0] <= 45, True)
check("the memory limit", seen["limits"]["RLIMIT_AS"][0], sv.MOST_ADDRESS)
check("the file size limit", seen["limits"]["RLIMIT_FSIZE"][0], 64 << 20)
check("few open files", seen["limits"]["RLIMIT_NOFILE"][0] <= 64, True)
check("the temporary folder is gone afterwards", os.path.exists(seen["cwd"]), False)
check("3840 asked: 3840 x 2160", sv.rendered(CARD, 3840)[1:], (3840, 2160))
check("more than 3840 asked: still 3840", sv.rendered(CARD, 10000)[1:], (3840, 2160))
check("a tall canvas: the long side is the height", sv.rendered(svg("", 'viewBox="0 0 1000 2000"'), 1000)[1:], (500, 1000))
check("a tiny long side: at least one pixel", sv.rendered(svg("", 'viewBox="0 0 1000 100"'), 5)[1:], (5, 1))
check("a refused source is refused before drawing", failure(sv.rendered, svg("<script/>")), "refused unsafe")
check("a long side that is not a number", failure(sv.rendered, CARD, "big"), "the long side must be a whole number of pixels")

# The service may run where setrlimit and setsid are refused (a seccomp filter): drawing still works.
real_setrlimit, real_setsid = sv.resource.setrlimit, sv.os.setsid


def refused_call(*_a):
    raise PermissionError(1, "Operation not permitted")


sv.resource.setrlimit = refused_call
sv.os.setsid = refused_call
try:
    check("setrlimit and setsid refused: still drawn", failure(sv.rendered, CARD), "drawn")
    seen = json.load(open(GOOD + ".seen"))
    check("... and then no session of its own (so our group is never killed)", seen["sid"], False)
    sv.RSVG = SLOW
    t0 = time.monotonic()
    check("... and a slow one is still stopped by the clock",
          failure(sv.rendered, CARD, 1920, 1.5).startswith("the renderer took longer"), True)
    check("... in time, and this test is still alive (our own group was not killed)", time.monotonic() - t0 < 10, True)
finally:
    sv.resource.setrlimit, sv.os.setsid = real_setrlimit, real_setsid
    sv.RSVG = GOOD

sv.RSVG = SLOW
t0 = time.monotonic()
said = failure(sv.rendered, CARD, 1920, 1.5)
took = time.monotonic() - t0
check("a renderer that hangs is stopped", said, "the renderer took longer than 1.5 s and was stopped")
check("... within the time limit", took < 6, True)
time.sleep(0.3)
try:
    pid = int(open(SLOW + ".seen").read())
    os.kill(pid, 0)
    alive = os.path.exists(f"/proc/{pid}") and open(f"/proc/{pid}/stat").read().split(")")[1].split()[0] != "Z"
except (OSError, ValueError, IndexError):
    alive = False
check("... and what it started is killed with it", alive, False)
sv.RSVG = TEXT
check("a renderer that writes text", failure(sv.rendered, CARD), "the renderer wrote something that is not a PNG picture")
sv.RSVG = EMPTY
check("a renderer that writes nothing", failure(sv.rendered, CARD), "the renderer wrote no picture")
sv.RSVG = EXIT
check("a renderer that fails says how", failure(sv.rendered, CARD),
      "the renderer stopped with exit status 3: rsvg: Error reading SVG: boom")
sv.RSVG = FLOOD
check("a renderer that floods is stopped", failure(sv.rendered, CARD), "the renderer wrote more than 64 MiB and was stopped")
sv.RSVG = os.path.join(TMP, "missing")
check("no renderer", failure(sv.rendered, CARD), "no SVG renderer is installed (rsvg-convert)")
sv.RSVG = None
check("png_size of a real PNG", sv.png_size(png(7, 3)), (7, 3))
check("png_size of not a PNG", sv.png_size(b"GIF89a" + b"\x00" * 30), None)
check("fonts() is a sorted list without repeats", (lambda f: f == sorted(set(f)))(sv.fonts()), True)

# -- drawing it: the real renderer ----------------------------------------
if sv.renderer() is None:
    print("SKIP  rendering: rsvg-convert is not installed here")
else:
    data, w, h = sv.rendered(CARD, 1920)
    check("real: the card at 1920", (w, h, data[:8]), (1920, 1080, b"\x89PNG\r\n\x1a\n"))
    data, w, h = sv.rendered(CARD, 3840)
    check("real: the card at 3840 is exactly 3840 x 2160", (w, h), (3840, 2160))
    try:
        from PIL import Image
        import io
        blank = Image.open(io.BytesIO(sv.rendered(svg("", 'viewBox="0 0 400 300"'), 400)[0])).convert("RGB")
        check("real: an empty drawing is white", blank.getextrema(), ((255, 255), (255, 255), (255, 255)))
    except ImportError:
        data = sv.rendered(svg("", 'viewBox="0 0 40 30"'), 40)[0]
        check("real: an empty drawing comes back", sv.png_size(data), (40, 30))
        print("SKIP  the white check: Pillow is not here to read the picture")
    for name, slow in (("a huge blur over turbulence", svg(
            '<filter id="f" x="0" y="0" width="1" height="1"><feTurbulence baseFrequency="0.9" numOctaves="10"/>'
            '<feGaussianBlur stdDeviation="5000"/><feGaussianBlur stdDeviation="5000"/></filter>'
            + '<rect width="3840" height="2160" filter="url(#f)"/>' * 30, 'viewBox="0 0 3840 2160"')),
            # As many as a drawing may be long: a longer one is refused before it is drawn.
            ("thousands of elements", svg('<circle r="40" opacity=".01"/>' * min(sv.MOST_ELEMENTS - 1, (sv.MOST_BYTES - 400) // 30),
                                          'viewBox="0 0 100 100"'))):
        t0 = time.monotonic()
        said = failure(sv.rendered, slow, 3840, 10)
        took = time.monotonic() - t0
        check(f"real: {name} is drawn or stopped, in time ({said[:40]}, {took:.1f} s)",
              (said == "drawn" or said.startswith("the renderer")) and took < 20, True)

if FAILS:
    print(f"{FAILS} failed")
    sys.exit(1)
print("all passed")
