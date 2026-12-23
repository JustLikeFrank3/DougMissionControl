#!/usr/bin/env python3
"""douglas_svg - whether a drawing Douglas wrote is whole and safe, and the drawing as a picture.

Douglas writes vector drawings as SVG text. Before any of it is kept, shown or
handed to a browser, it comes through here. The text may have been steered by
something he read, so every source is treated as hostile.

The rule is a strict allowlist, refused with a reason, never rewritten:

    what is kept    the source exactly as it was submitted, character for
                    character, and it contains only constructs on the lists
                    below. Nothing is silently removed or repaired
    what is refused anything else, naming the first offending thing in words
                    Douglas can act on (Refused, with a code)
    a cut-off one   a reply that ran out of tokens stops in the middle of a
                    tag. It is never accepted, however much of it is there

Drawing it is done on the CPU by rsvg-convert, in a fenced child process:
an empty folder, a bare environment, limits on time, memory and output, and
the whole process group killed when the clock runs out. Nothing here ever
fetches anything: a drawing may only refer to things inside itself.

Standard library only. Imported by long-running services, so on bad input it
raises only Refused or Failed, and it never hangs.

    python3 douglas_svg.py check FILE
    python3 douglas_svg.py render FILE OUT.png [LONG_SIDE]
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import resource
import selectors
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
from xml.parsers import expat

MOST_BYTES = 300_000        # of source, as UTF-8
MOST_ELEMENTS = 20_000
MOST_DEPTH = 64
MOST_SIDE = 3840            # the long side of anything rendered
MOST_ADDRESS = 4 << 30      # of address space for the renderer: reserved, not used (what it uses is far less)
MOST_CANVAS = 100_000       # a canvas side past this is a mistake, not a drawing
MOST_ASPECT = 10.0
MOST_TITLE = 120
MOST_PNG = 64 * 1024 * 1024
RSVG = None                 # a path to use instead of the installed rsvg-convert (tests set it)

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
XML_NS = "http://www.w3.org/XML/1998/namespace"
SEP = " "                   # expat's separator between a namespace and a local name: a space never occurs in either

CODES = ("empty", "too_big", "cut_off", "not_xml", "not_svg", "no_namespace", "no_size", "unsafe", "not_allowed",
         "too_complex")


class Refused(Exception):
    """The source is not accepted. str(e) is one or two plain sentences for a person, saying what is wrong and
    (where it helps) what to do. e.code is one of CODES."""

    def __init__(self, code: str, words: str):
        super().__init__(words)
        self.code = code


class Failed(Exception):
    """Rendering did not work (no renderer installed, it timed out, it wrote no picture). str(e) says which."""


# -- the lists ------------------------------------------------------------

FILTERS = {"filter", "feBlend", "feColorMatrix", "feComponentTransfer", "feFuncR", "feFuncG", "feFuncB", "feFuncA",
           "feComposite", "feConvolveMatrix", "feDiffuseLighting", "feDisplacementMap", "feDistantLight",
           "fePointLight", "feSpotLight", "feDropShadow", "feFlood", "feGaussianBlur", "feMerge", "feMergeNode",
           "feMorphology", "feOffset", "feSpecularLighting", "feTile", "feTurbulence"}
ELEMENTS = {"svg", "g", "defs", "symbol", "use", "title", "desc", "path", "rect", "circle", "ellipse", "line",
            "polyline", "polygon", "text", "tspan", "textPath", "linearGradient", "radialGradient", "stop", "pattern",
            "clipPath", "mask", "marker", "style"} | FILTERS

# Elements that run, load, link or change the drawing after it was checked: "unsafe".
UNSAFE_ELEMENTS = {
    "script": "a drawing cannot run code",
    "handler": "a drawing cannot run code",
    "listener": "a drawing cannot run code",
    "foreignObject": "it can carry a web page inside the drawing",
    "iframe": "it loads another document",
    "object": "it loads another document",
    "embed": "it loads another document",
    "audio": "a drawing cannot play or load sound",
    "video": "a drawing cannot play or load video",
    "canvas": "it is drawn by code",
    "a": "a drawing cannot carry links",
    "image": "no embedded or outside pictures: the drawing must be vector shapes only",
    "feImage": "no embedded or outside pictures: the drawing must be vector shapes only",
    "animate": "a still picture has no animation, and animation can change links and attributes after the check",
    "set": "a still picture has no animation, and animation can change links and attributes after the check",
}
# Elements that are merely not supported here: "not_allowed".
NOT_ALLOWED_ELEMENTS = {
    "animateTransform": "a still picture has no animation",
    "animateMotion": "a still picture has no animation",
    "mpath": "a still picture has no animation",
    "discard": "a still picture has no animation",
    "metadata": "it can hold anything; leave it out",
    "switch": "draw one version of the picture, not alternatives",
}

ATTRIBUTES = set("""
id class style lang xml:lang xml:space version baseProfile viewBox preserveAspectRatio
x y x1 y1 x2 y2 cx cy r rx ry fx fy fr width height d points
transform gradientTransform patternTransform gradientUnits patternUnits patternContentUnits spreadMethod offset
clipPathUnits maskUnits maskContentUnits markerWidth markerHeight markerUnits refX refY orient
dx dy rotate textLength lengthAdjust startOffset method spacing pathLength
in in2 result stdDeviation mode type values operator k1 k2 k3 k4 scale xChannelSelector yChannelSelector
baseFrequency numOctaves seed stitchTiles radius order kernelMatrix divisor bias targetX targetY edgeMode
preserveAlpha surfaceScale diffuseConstant specularConstant specularExponent kernelUnitLength azimuth elevation z
pointsAtX pointsAtY pointsAtZ limitingConeAngle tableValues slope intercept amplitude exponent filterUnits
primitiveUnits flood-color flood-opacity lighting-color color-interpolation-filters
fill fill-opacity fill-rule stroke stroke-width stroke-opacity stroke-linecap stroke-linejoin stroke-miterlimit
stroke-dasharray stroke-dashoffset opacity color display visibility overflow clip-path clip-rule mask filter
marker-start marker-mid marker-end font font-family font-size font-style font-weight font-variant font-stretch
font-size-adjust font-kerning font-feature-settings font-variation-settings kerning
letter-spacing word-spacing text-anchor text-decoration dominant-baseline alignment-baseline baseline-shift
writing-mode direction unicode-bidi white-space paint-order vector-effect shape-rendering text-rendering
image-rendering color-rendering color-interpolation stop-color stop-opacity mix-blend-mode isolation
transform-origin transform-box pointer-events role href
""".split())

# Namespace declarations: the default must be SVG; xlink and svg prefixes only, each bound to its own namespace.
DECLARATIONS = {None: SVG_NS, "xlink": XLINK_NS, "svg": SVG_NS}

# What, in an attribute value or a style sheet, can run or load something. Matched on a flattened copy
# (see flat()), so escapes, comments, case and white space do not hide it.
CSS_DANGER = (
    ("@import", "@import loads another style sheet from outside the drawing"),
    ("expression(", "expression() runs code"),
    ("javascript:", "javascript: runs code"),
    ("vbscript:", "vbscript: runs code"),
    ("-moz-binding", "-moz-binding loads code from outside"),
    ("behavior:", "behavior: loads code from outside"),
    ("image-set(", "image-set() loads a picture from outside"),
    ("src(", "src() loads something from outside"),
)

_NUM = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
_LENGTH = re.compile(rf"\s*({_NUM})\s*(?:px)?\s*")
_VB_SPLIT = re.compile(r"[\s,]+")
_OPEN = re.compile(r"<svg(?=[\s/>])")
_OPEN_OR_CLOSE = re.compile(r"<svg(?=[\s/>])|</svg\s*>")
_DECL_BEFORE = re.compile(r"<\?xml\b[^<>]*\?>\s*\Z")
_DTD = re.compile(r"<!\s*(?:DOCTYPE|ENTITY|ELEMENT|ATTLIST|NOTATION)", re.I)
_CSS_COMMENT = re.compile(r"/\*.*?(?:\*/|\Z)", re.S)
_CSS_ESCAPE = re.compile(r"\\(?:([0-9a-fA-F]{1,6})[ \t\r\n\f]?|(.)|\Z)", re.S)
_INVISIBLE = re.compile("[\\s\x00-\x20\x7f-\x9f\u00ad\u200b-\u200f\u2028-\u202f\u2060-\u206f\ufeff]+")
_ENCODINGS = {"utf-8", "utf8"}

_PARTIAL = {expat.errors.codes[m] for m in (expat.errors.XML_ERROR_NO_ELEMENTS, expat.errors.XML_ERROR_UNCLOSED_TOKEN,
                                            expat.errors.XML_ERROR_PARTIAL_CHAR,
                                            expat.errors.XML_ERROR_UNCLOSED_CDATA_SECTION)}


# -- small things ---------------------------------------------------------

def shown(value: str, most: int = 48) -> str:
    """Some of what was written, safe to put in front of a person (and a model): printable, short."""
    out = "".join(ch if ch.isprintable() else "?" for ch in value[:most])
    return out + ("..." if len(value) > most else "")


def flat(value: str) -> str:
    """A value as a browser's CSS reader would see it, with nothing left to hide behind: comments taken out,
    escapes decoded, every kind of white space and control character removed, lower case. Removing white space
    is stricter than CSS (it can join words), which only ever refuses more."""
    value = _CSS_COMMENT.sub("", value)

    def unescape(m: re.Match) -> str:
        if m.group(1):
            n = int(m.group(1), 16)
            return chr(n) if 0 < n <= 0x10FFFF and not 0xD800 <= n <= 0xDFFF else "\ufffd"
        ch = m.group(2)
        return "" if ch is None or ch in "\r\n\f" else ch

    value = _CSS_ESCAPE.sub(unescape, value)
    return _INVISIBLE.sub("", value).lower()


def danger(value: str) -> str | None:
    """Why a value (an attribute, a style attribute, a style sheet) is unsafe, or None."""
    f = flat(value)
    start = 0
    while (at := f.find("url(", start)) >= 0:
        end = f.find(")", at + 4)
        target = (f[at + 4:] if end < 0 else f[at + 4:end]).strip("'\"")
        if not target.startswith("#"):
            return (f"it uses url({shown(target, 40)}); only url(#id), pointing at something inside the drawing, "
                    "is allowed")
        start = at + 4
    if "@font-face" in f:
        have = fonts()[:4]
        also = f" Use an installed family such as {', '.join(have)}." if have else ""
        return "it has @font-face: outside fonts cannot be loaded." + also
    for token, why in CSS_DANGER:
        if token in f:
            return why
    return None


def number(text: str) -> float | None:
    m = _LENGTH.fullmatch(text or "")
    if not m:
        return None
    v = float(m.group(1))
    return v if math.isfinite(v) else None


def tidy(v: float):
    return int(v) if v.is_integer() else v


# -- finding a drawing in a longer text -----------------------------------

def block(text: str) -> str | None:
    """The one complete SVG document inside a longer text (a chat message, a model's reply with words or code fences
    around it): from the first "<svg" (or an "<?xml" declaration directly before it) to the matching last "</svg>",
    as the exact substring, unchanged. None when there is no "<svg", or it is never closed (cut off)."""
    if isinstance(text, (bytes, bytearray)):
        text = bytes(text).decode("utf-8", "replace")
    if not isinstance(text, str):
        return None
    first = _OPEN.search(text)
    if not first:
        return None
    start = first.start()
    decl = _DECL_BEFORE.search(text, max(0, start - 400), start)
    if decl:
        start = decl.start()
    depth, end, at = 0, None, first.start()
    # Counting opens and closes in one pass; an open's own end is found by the next ">", which is wrong only
    # for a ">" inside an attribute value, and then the answer is checked() by the parser anyway.
    while m := _OPEN_OR_CLOSE.search(text, at):
        if m.group().startswith("</"):
            if depth > 0:
                depth -= 1
                if depth == 0:
                    end = m.end()
            at = m.end()
        else:
            gt = text.find(">", m.end())
            if gt < 0:
                return None                         # stops inside an <svg tag
            if text[gt - 1] == "/":
                if depth == 0:
                    end = gt + 1
            else:
                depth += 1
            at = gt + 1
    if depth or end is None:
        return None
    return text[start:end]


def cut_off(text: str) -> bool:
    """True when the text starts an SVG ("<svg" is in it) and never closes it."""
    if isinstance(text, (bytes, bytearray)):
        text = bytes(text).decode("utf-8", "replace")
    if not isinstance(text, str) or not _OPEN.search(text):
        return False
    return block(text) is None


# -- the check ------------------------------------------------------------

def _cut(svg: str) -> Refused:
    return Refused("cut_off", f"The drawing is cut off: it stops after {len(svg)} characters and never closes with "
                              "</svg>. Nothing was kept. Send the whole drawing again, shorter if it has to be "
                              "(fewer elements, shorter paths, fewer decimals).")


def _around() -> Refused:
    return Refused("not_svg", "There is text around the drawing. Send only the SVG itself, from <svg to </svg>, "
                              "with no words or code fences around it.")


def _text_of(source) -> str:
    if source is None:
        raise Refused("empty", "There is no drawing: the source is empty.")
    if isinstance(source, (bytes, bytearray, memoryview)):
        data = bytes(source)
        if len(data) > MOST_BYTES * 4 + 1024:       # far too big whatever it decodes to; do not decode it
            raise Refused("too_big", f"The drawing is {len(data)} bytes; the most accepted is {MOST_BYTES}. "
                                     "Make it smaller: fewer elements, shorter paths, fewer decimals.")
        try:
            source = data.decode("utf-8")
        except UnicodeDecodeError as e:
            raise Refused("not_xml", f"The drawing is not valid UTF-8 text (a bad byte at position {e.start}). "
                                     "Write it as UTF-8.") from None
    if not isinstance(source, str):
        raise Refused("not_xml", "The drawing must be given as text.")
    return source


def _size_of(svg: str) -> int:
    if len(svg) > MOST_BYTES:
        return len(svg)                             # at least this many bytes; enough to refuse
    try:
        return len(svg.encode("utf-8"))
    except UnicodeEncodeError:
        raise Refused("not_xml", "The drawing has characters that cannot be written as UTF-8 "
                                 "(a lone surrogate). Write it as plain UTF-8 text.") from None


class _Reader:
    """One pass of expat over the source, refusing at the first thing not on the lists."""

    def __init__(self, svg: str):
        self.svg = svg
        self.elements = 0
        self.depth = 0
        self.root = None                            # the root's attributes
        self.root_closed = False
        self.style_text: list | None = None
        self.style_line = 0
        self.title_text: list | None = None
        self.title = None
        p = self.p = expat.ParserCreate(namespace_separator=SEP)
        p.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
        p.UseForeignDTD(False)
        p.StartElementHandler = self.start
        p.EndElementHandler = self.end
        p.CharacterDataHandler = self.chars
        p.StartNamespaceDeclHandler = self.namespace
        p.ProcessingInstructionHandler = self.instruction
        p.StartDoctypeDeclHandler = self.doctype
        p.EntityDeclHandler = self.doctype
        p.ExternalEntityRefHandler = self.external
        p.XmlDeclHandler = self.declaration

    def line(self) -> str:
        return f"Line {self.p.CurrentLineNumber}"

    # handlers --------------------------------------------------------------

    def declaration(self, version, encoding, standalone):
        if encoding and encoding.strip().lower() not in _ENCODINGS:
            raise Refused("not_xml", f"The <?xml?> declaration says encoding=\"{shown(encoding, 20)}\". Write the "
                                     "drawing in UTF-8 and say encoding=\"UTF-8\", or leave the declaration out.")

    def doctype(self, *_):
        raise Refused("unsafe", "The drawing has a <!DOCTYPE> or <!ENTITY> declaration. These are not allowed: "
                                "they can make a reader expand or fetch outside content. Take it out; an SVG needs none.")

    def external(self, *_):
        raise Refused("unsafe", f"{self.line()}: the drawing refers to an outside entity. Nothing outside the "
                                "drawing may be loaded.")

    def instruction(self, target, data):
        raise Refused("unsafe", f"{self.line()}: the processing instruction <?{shown(target, 30)} ...?> is not "
                                "allowed: it can make a viewer load a style sheet or other outside file. Only one "
                                "<?xml ...?> declaration at the very start is allowed.")

    def namespace(self, prefix, uri):
        if prefix in DECLARATIONS and uri == DECLARATIONS[prefix]:
            return
        if prefix is None:
            return                                  # the element it is on says it better: every one must be SVG
        raise Refused("not_allowed", f"{self.line()}: the namespace declaration xmlns:{shown(prefix, 30)} is not "
                                     f"allowed. Only xmlns=\"{SVG_NS}\" and xmlns:xlink=\"{XLINK_NS}\" are.")

    def start(self, name, attrs):
        ns, _, local = name.rpartition(SEP)
        self.elements += 1
        self.depth += 1
        if self.depth == 1:
            if local == "svg" and ns == "":
                raise Refused("no_namespace", f"The <svg> tag has no namespace. Add xmlns=\"{SVG_NS}\" to the <svg> "
                                              "tag.")
            if local != "svg" or ns != SVG_NS:
                raise Refused("not_svg", f"The drawing must be one <svg> element; this one is <{shown(local, 30)}>.")
        if self.elements > MOST_ELEMENTS:
            raise Refused("too_complex", f"The drawing has more than {MOST_ELEMENTS} elements. Make it simpler: "
                                         "fewer shapes, or reuse one with <use href=\"#id\">.")
        if self.depth > MOST_DEPTH:
            raise Refused("too_complex", f"{self.line()}: the drawing is nested more than {MOST_DEPTH} deep. "
                                         "Flatten its groups.")
        tag = f"<{shown(local, 30)}>"
        if local in UNSAFE_ELEMENTS:
            raise Refused("unsafe", f"{self.line()}: {tag} is not allowed: {UNSAFE_ELEMENTS[local]}. Take it out.")
        if ns != SVG_NS:
            raise Refused("not_allowed", f"{self.line()}: {tag} is not an SVG element. Every element must be in the "
                                         f"SVG namespace, {SVG_NS}.")
        if local in NOT_ALLOWED_ELEMENTS:
            raise Refused("not_allowed", f"{self.line()}: {tag} is not allowed: {NOT_ALLOWED_ELEMENTS[local]}.")
        if local not in ELEMENTS:
            raise Refused("not_allowed", f"{self.line()}: {tag} is not on the list of elements a drawing may use. "
                                         "Use shapes, paths, text, gradients, patterns, masks and filters.")
        if self.style_text is not None or self.title_text is not None:
            raise Refused("not_allowed", f"{self.line()}: {tag} is inside a <style> or <title>, which hold text only.")
        for key, value in attrs.items():
            self.attribute(tag, key, value)
        if self.depth == 1:
            self.root = attrs
        if local == "style":
            self.style_text, self.style_line = [], self.p.CurrentLineNumber
        elif local == "title" and self.depth == 2 and self.title is None:
            self.title_text = []

    def attribute(self, tag: str, key: str, value: str):
        ns, _, local = key.rpartition(SEP)
        lower = local.lower()
        name = {"": local, XLINK_NS: f"xlink:{local}", XML_NS: f"xml:{local}"}.get(ns, shown(key, 60))
        where = f"{self.line()}: the attribute {name} on {tag}"
        if lower.startswith("on"):
            raise Refused("unsafe", f"{where} is not allowed: a drawing cannot run code (on... attributes are event "
                                    "handlers). Take it out.")
        if ns == XML_NS and lower == "base":
            raise Refused("unsafe", f"{where} is not allowed: it changes where links point.")
        if lower == "href" and ns in ("", XLINK_NS):
            target = _INVISIBLE.sub("", value)
            if not target.startswith("#"):
                raise Refused("unsafe", f"{where} points at \"{shown(target, 40)}\". A link may only point inside "
                                        "the drawing, like href=\"#star\"; nothing outside it can be loaded.")
        why = danger(value)
        if why:
            raise Refused("unsafe", f"{where} is not allowed: {why}.")
        if ns == "" and (local in ATTRIBUTES or local.startswith(("data-", "aria-"))):
            return
        if ns == XML_NS and local in ("lang", "space"):
            return
        if ns == XLINK_NS and local == "href":
            return
        raise Refused("not_allowed", f"{where} is not on the list of attributes a drawing may use. Take it out.")

    def chars(self, data):
        if self.style_text is not None:
            self.style_text.append(data)
        elif self.title_text is not None and sum(map(len, self.title_text)) < 4 * MOST_TITLE:
            self.title_text.append(data)

    def end(self, name):
        if self.style_text is not None:
            why = danger("".join(self.style_text))
            if why:
                raise Refused("unsafe", f"Line {self.style_line}: the <style> sheet is not allowed: {why}.")
            self.style_text = None
        if self.title_text is not None:
            self.title = " ".join("".join(self.title_text).split())[:MOST_TITLE]
            self.title_text = None
        self.depth -= 1
        if self.depth == 0:
            self.root_closed = True

    def read(self):
        try:
            self.p.Parse(self.svg, True)
        except expat.ExpatError as e:
            if self.root_closed:
                raise _around() from None
            if e.code in _PARTIAL:
                raise _cut(self.svg) from None
            raise Refused("not_xml", f"The drawing is not well-formed XML: {expat.errors.messages[e.code]} at line "
                                     f"{e.lineno}, column {e.offset + 1}. Check that every tag is closed and every "
                                     "& is written &amp;.") from None


def _prolog_ok(svg: str) -> bool:
    """Only an <?xml?> declaration, white space and comments before the first element."""
    at = 0
    if svg.startswith("<?xml"):
        end = svg.find("?>")
        if end < 0:
            return True                             # the parser says what is wrong with it
        at = end + 2
    while True:
        while at < len(svg) and svg[at] in " \t\r\n":
            at += 1
        if svg.startswith("<!--", at):
            end = svg.find("-->", at + 4)
            if end < 0:
                return True
            at = end + 3
            continue
        return svg.startswith("<", at)


def _tail(svg: str) -> str:
    """The source without white space and whole comments at its end."""
    s = svg.rstrip(" \t\r\n")
    while s.endswith("-->"):
        at = s.rfind("<!--")
        if at < 0:
            break
        s = s[:at].rstrip(" \t\r\n")
    return s


def _canvas(root: dict) -> tuple[float, float, list | None]:
    vb = None
    raw = root.get("viewBox")
    if raw is not None:
        parts = _VB_SPLIT.split(raw.strip())
        nums = [number(p) for p in parts] if len(parts) == 4 else []
        if len(nums) != 4 or None in nums or nums[2] <= 0 or nums[3] <= 0:
            raise Refused("no_size", f"The viewBox \"{shown(raw, 40)}\" is not four numbers with a positive width "
                                     "and height. Write it like viewBox=\"0 0 3840 2160\".")
        vb = nums
    w, h = number(root.get("width", "")), number(root.get("height", ""))
    if w is None or h is None:
        if vb is None:
            raise Refused("no_size", "The drawing has no size. Give the <svg> a viewBox, e.g. "
                                     "viewBox=\"0 0 3840 2160\".")
        w, h = vb[2], vb[3]
    if w <= 0 or h <= 0 or w > MOST_CANVAS or h > MOST_CANVAS or max(w / h, h / w) > MOST_ASPECT:
        raise Refused("no_size", f"The drawing's size, {shown(f'{w:g} x {h:g}', 40)}, is not usable: each side must be "
                                 f"above 0 and at most {MOST_CANVAS}, and neither more than {MOST_ASPECT:g} times the "
                                 "other. For a television, use viewBox=\"0 0 3840 2160\".")
    return w, h, vb


def _checked(source) -> tuple[dict, float, float]:
    text = _text_of(source)
    if text.startswith("\ufeff"):
        text = text[1:]
    svg = text.strip(" \t\r\n")
    if not svg:
        raise Refused("empty", "There is no drawing: the source is empty.")
    size = _size_of(svg)
    if size > MOST_BYTES:
        raise Refused("too_big", f"The drawing is {size} bytes; the most accepted is {MOST_BYTES}. "
                                 "Make it smaller: fewer elements, shorter paths, fewer decimals.")
    if not _prolog_ok(svg):
        raise _around()
    tail = _tail(svg)
    if not tail.endswith(">") and "</svg" not in tail:
        raise _cut(svg)                             # the usual reply that ran out of tokens; the parser finds the rest
    if _DTD.search(svg):
        raise Refused("unsafe", "The drawing has a <!DOCTYPE> or <!ENTITY> declaration. These are not allowed: "
                                "they can make a reader expand or fetch outside content. Take it out; an SVG needs none.")
    reader = _Reader(svg)
    reader.read()
    if reader.root is None:                         # cannot happen after a whole parse; never accept on a guess
        raise _cut(svg)
    w, h, vb = _canvas(reader.root)
    facts = {"svg": svg, "width": max(1, int(round(w))), "height": max(1, int(round(h))),
             "view_box": [tidy(v) for v in vb] if vb else None, "elements": reader.elements, "bytes": size,
             "sha256": hashlib.sha256(svg.encode("utf-8")).hexdigest(), "title": reader.title or ""}
    return facts, w, h


def checked(source: str | bytes) -> dict:
    """Refused, or {"svg": the source as str exactly as given (only a leading BOM and surrounding whitespace taken
    off), "width", "height" (the canvas in px: from the root's width/height when both are plain numbers or px,
    else from the viewBox), "view_box": [x, y, w, h] or None, "elements", "bytes", "sha256": hex of the UTF-8
    bytes of "svg", "title": the text of a top-level <title> (at most 120 characters) or ""}."""
    return _guarded(source)[0]


def _guarded(source) -> tuple[dict, float, float]:
    try:
        return _checked(source)
    except Refused:
        raise
    except Exception as e:                          # a bug here must still not take a service down
        raise Refused("not_xml", f"The drawing could not be read ({type(e).__name__}).") from None


# -- drawing it -----------------------------------------------------------

def renderer() -> str | None:
    """The path of rsvg-convert, or None."""
    if RSVG:
        return RSVG if os.path.isfile(RSVG) and os.access(RSVG, os.X_OK) else None
    found = shutil.which("rsvg-convert")
    if found:
        return found
    return "/usr/bin/rsvg-convert" if os.access("/usr/bin/rsvg-convert", os.X_OK) else None


_FONTS: list | None = None


def fonts() -> list[str]:
    """Font family names installed (fc-list : family), sorted, deduplicated; [] when unknown. Cached."""
    global _FONTS
    if _FONTS is None:
        found = set()
        fc = shutil.which("fc-list") or ("/usr/bin/fc-list" if os.access("/usr/bin/fc-list", os.X_OK) else None)
        if fc:
            try:
                out = subprocess.run([fc, ":", "family"], capture_output=True, timeout=10, check=False,
                                     env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}).stdout
                for line in out.decode("utf-8", "replace").splitlines():
                    for name in line.split(","):
                        name = name.replace("\\", "").strip()
                        if name and name.isprintable():
                            found.add(name)
            except (OSError, subprocess.SubprocessError):
                pass
        _FONTS = sorted(found)
    return list(_FONTS)


def png_size(data: bytes) -> tuple[int, int] | None:
    """Width and height from a PNG's IHDR, or None when it is not a PNG."""
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    w, h = struct.unpack(">II", data[16:24])
    return (w, h) if w and h else None


def out_size(width: float, height: float, long_side: int) -> tuple[int, int]:
    side = max(1, min(int(long_side), MOST_SIDE))
    if width >= height:
        return side, max(1, int(round(side * height / width)))
    return max(1, int(round(side * width / height))), side


def _limits(cpu_s: int):
    """What the child does before it becomes the renderer. Each step on its own: a service under a seccomp
    filter may be refused any of them, and then the wall clock and the process-group kill are the limit."""
    def fence():
        try:
            os.setsid()
        except OSError:
            pass
        for what, value in ((resource.RLIMIT_CPU, (cpu_s, cpu_s + 1)),
                            (resource.RLIMIT_AS, (MOST_ADDRESS, MOST_ADDRESS)),
                            (resource.RLIMIT_FSIZE, (64 << 20, 64 << 20)),
                            (resource.RLIMIT_NOFILE, (64, 64)),
                            (resource.RLIMIT_CORE, (0, 0))):
            try:
                resource.setrlimit(what, value)
            except (OSError, ValueError):
                pass
    return fence


def _stop(proc: subprocess.Popen, own_group: bool) -> None:
    """Kill the renderer and everything it started. Its process group is killed only when it is its own (the
    child's setsid may have been refused, and then the group is ours)."""
    try:
        if own_group:
            os.killpg(proc.pid, signal.SIGKILL)
        elif proc.returncode is None:
            proc.kill()
    except OSError:
        pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def rendered(svg: str, long_side: int = 1920, timeout_s: float = 40.0) -> tuple[bytes, int, int]:
    """PNG bytes and their width and height: the artwork drawn on the CPU by rsvg-convert, its long side `long_side`
    (never more than MOST_SIDE), same aspect as the canvas, on a white background. Calls checked() first (so Refused
    can come out of it too). Failed when it cannot be drawn."""
    facts, w, h = _guarded(svg)
    if isinstance(long_side, bool) or not isinstance(long_side, int):
        raise Failed("the long side must be a whole number of pixels")
    try:
        timeout_s = min(600.0, max(0.1, float(timeout_s)))
    except (TypeError, ValueError):
        raise Failed("the time limit must be a number of seconds") from None
    if not math.isfinite(timeout_s):
        timeout_s = 600.0
    exe = renderer()
    if not exe:
        raise Failed("no SVG renderer is installed (rsvg-convert)")
    ow, oh = out_size(w, h, long_side)
    args = [exe, "--format=png", f"--width={ow}", f"--height={oh}", "--background-color=white"]
    deadline = time.monotonic() + timeout_s
    try:
        return _draw(args, facts["svg"], deadline, timeout_s)
    except OSError as e:                            # no room for the temporary folder, and the like
        raise Failed(f"the renderer could not be run ({type(e).__name__}: {e.strerror})") from None


def _draw(args: list, svg: str, deadline: float, timeout_s: float) -> tuple[bytes, int, int]:
    with tempfile.TemporaryDirectory(prefix="douglas-svg-", ignore_cleanup_errors=True) as tmp:
        work, home, cache = (os.path.join(tmp, n) for n in ("work", "home", "cache"))
        for d in (work, home, cache):
            os.mkdir(d, 0o700)
        source = os.path.join(tmp, "in.svg")
        with open(source, "wb") as f:
            f.write(svg.encode("utf-8"))
        # The renderer draws filters on a pool of threads, one for each
        # processor, and each thread reserves address space of its own: on a
        # machine with many processors that alone passed the limit, and a
        # card with a blur in it could not be drawn. A few threads are plenty.
        env = {"PATH": "/usr/bin:/bin", "HOME": home, "XDG_CACHE_HOME": cache, "LANG": "C.UTF-8",
               "RAYON_NUM_THREADS": "4", "MALLOC_ARENA_MAX": "2"}
        errors = os.path.join(tmp, "stderr")
        try:
            with open(source, "rb") as stdin, open(errors, "wb") as stderr:
                proc = subprocess.Popen(args, stdin=stdin, stdout=subprocess.PIPE, stderr=stderr, cwd=work, env=env,
                                        close_fds=True, preexec_fn=_limits(int(math.ceil(timeout_s)) + 1))
        except (OSError, subprocess.SubprocessError) as e:
            raise Failed(f"the renderer could not be started ({type(e).__name__})") from None
        try:                                        # it has not been waited for, so it is there even if it ended
            own_group = os.getpgid(proc.pid) == proc.pid
        except OSError:
            own_group = False
        chunks, total, why = [], 0, None
        try:
            with selectors.DefaultSelector() as sel:
                sel.register(proc.stdout, selectors.EVENT_READ)
                while True:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        why = f"the renderer took longer than {timeout_s:g} s and was stopped"
                        break
                    if not sel.select(left):
                        continue
                    chunk = os.read(proc.stdout.fileno(), 1 << 20)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MOST_PNG:
                        why = f"the renderer wrote more than {MOST_PNG >> 20} MiB and was stopped"
                        break
                    chunks.append(chunk)
            if why is None:
                try:
                    proc.wait(timeout=max(0.01, deadline - time.monotonic()))
                except subprocess.TimeoutExpired:
                    why = f"the renderer took longer than {timeout_s:g} s and was stopped"
        finally:
            _stop(proc, own_group)                  # also whatever it started and left behind
            proc.stdout.close()
        if why:
            raise Failed(why)
        if proc.returncode != 0:
            raise Failed(f"the renderer stopped with exit status {proc.returncode}: {_said(errors)}")
        png = b"".join(chunks)
        if not png:
            raise Failed("the renderer wrote no picture")
        got = png_size(png)
        if not got:
            raise Failed("the renderer wrote something that is not a PNG picture")
    return png, got[0], got[1]


def _said(path: str) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.path.getsize(path) - 600))
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return "(nothing said)"
    return shown(" ".join(text.split()), 300) or "(nothing said)"


# -- for an operator ------------------------------------------------------

def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "check":
        try:
            with open(argv[1], "rb") as f:
                facts = checked(f.read(MOST_BYTES * 4 + 2048))
        except OSError as e:
            print(f"cannot read {argv[1]}: {e.strerror}")
            return 1
        except Refused as e:
            print(f"refused ({e.code}): {e}")
            return 1
        print(json.dumps({k: v for k, v in facts.items() if k != "svg"}, indent=2))
        return 0
    if len(argv) >= 3 and argv[0] == "render":
        try:
            side = int(argv[3]) if len(argv) > 3 else 1920
            with open(argv[1], "rb") as f:
                png, w, h = rendered(f.read(MOST_BYTES * 4 + 2048).decode("utf-8", "replace"), side)
            with open(argv[2], "wb") as f:
                f.write(png)
        except ValueError:
            print("LONG_SIDE must be a whole number")
            return 1
        except OSError as e:
            print(f"cannot read or write: {e.strerror}")
            return 1
        except Refused as e:
            print(f"refused ({e.code}): {e}")
            return 1
        except Failed as e:
            print(f"failed: {e}")
            return 1
        print(f"wrote {argv[2]}: {w} x {h}, {len(png)} bytes")
        return 0
    print(__doc__.strip().splitlines()[-2].strip())
    print(__doc__.strip().splitlines()[-1].strip())
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
