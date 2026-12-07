#!/usr/bin/env python3
"""douglas_pdf.py: a document of words written out as a PDF, read back here
by taking the file apart the way a reader does (the table of where each
object is, the pages, each page's text), with nothing but the Python that
ships with Ubuntu. That real readers open what it writes was seen once by
hand, with two of them; this holds it to what they needed.

    python3 douglas/test_douglas_pdf.py
"""

import importlib.util
import os
import re
import sys
import zlib

FAILS = 0


def check(name, got, want):
    global FAILS
    ok = got == want
    FAILS += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: got {got!r}" + ("" if ok else f", want {want!r}"))


here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("douglas_pdf", os.path.join(here, "douglas_pdf.py"))
pdf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pdf)


def taken_apart(data: bytes) -> dict:
    """The file as a reader finds it: from the end, the table; from the
    table, each object; from the pages, what is drawn on each."""
    out = {"head": data[:8], "tail": data.rstrip()[-5:]}
    at = int(re.search(rb"startxref\n(\d+)\n%%EOF", data).group(1))
    out["xref_there"] = data[at:at + 4] == b"xref"
    rows = re.findall(rb"(\d{10}) (\d{5}) ([nf]) \n", data[at:])
    out["objects"] = len(rows) - 1
    out["offsets_right"] = all(data[int(off):].startswith(b"%d 0 obj\n" % n)
                               for n, (off, _g, kind) in enumerate(rows) if kind == b"n")
    out["rows_20"] = all(len(off + g + kind) + 4 == 20 for off, g, kind in rows)
    out["trailer"] = re.search(rb"trailer\n<< /Size (\d+) /Root (\d+) 0 R /Info (\d+) 0 R >>", data) is not None
    out["count"] = int(re.search(rb"/Type /Pages /Count (\d+)", data).group(1))
    out["pages"] = []
    for m in re.finditer(rb"<< /Length (\d+) /Filter /FlateDecode >>\nstream\n", data):
        raw = data[m.end():m.end() + int(m.group(1))]
        out["pages"].append(zlib.decompress(raw).decode("latin-1"))
    out["length_right"] = all(data[m.end() + int(m.group(1)):].startswith(b"\nendstream")
                              for m in re.finditer(rb"<< /Length (\d+) /Filter /FlateDecode >>\nstream\n", data))
    return out


def drawn(page: str) -> list:
    """[(x, y, size, font, text)] of everything written on a page."""
    out = []
    for m in re.finditer(r"BT /(F\d) ([\d.]+) Tf [\d.]+ g ([\d.]+) ([\d.]+) Td \((.*?)(?<!\\)\) Tj ET", page):
        text = re.sub(r"\\(\d{3})", lambda o: bytes([int(o.group(1), 8)]).decode("cp1252"), m.group(5))
        text = text.replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")
        out.append((float(m.group(3)), float(m.group(4)), float(m.group(2)), m.group(1), text))
    return out


def words(data: bytes) -> str:
    return "\n".join(t for page in taken_apart(data)["pages"] for *_x, t in drawn(page))


print("-- the letters there are --")
check("plain words are themselves", pdf.plain("Ring them on Friday."), ("Ring them on Friday.", 0))
check("Western letters, quotes, dashes and the pound are there", pdf.plain("café “quoted” — £14,000 naïve"),
      ("café “quoted” — £14,000 naïve", 0))
check("a letter with a mark the letters do not have is the letter without it; one with no plainer form is ?",
      pdf.plain("Dvořák, Łódź"), ("Dvorák, ?ódz", 1))
check("writing they do not have at all is ?, and counted", pdf.plain("日本語 ok"), ("??? ok", 3))
check("what cannot be printed is left out, and a tab is a space", pdf.plain("a\tb\x00\x07c\x7f"), ("a bc", 0))

print("-- how wide, and where a line ends --")
check("a word is as wide as its letters", round(pdf.width("Hello", 10), 2), 22.78)
check("bold is wider", pdf.width("Hello", 10, "bold") > pdf.width("Hello", 10), True)
check("a letter with a mark is as wide as the letter", pdf.width("é", 10), pdf.width("e", 10))
check("one nobody knows is taken as a wide one, never a narrow", pdf.width("\u0152", 10) >= pdf.width("O", 10) * 0.8, True)
lines = pdf.wrap("They agreed to go with Harlow for the kitchen, and Ben will ring them on Friday to confirm.", 10, 200)
check("a paragraph is cut between words", lines,
      ["They agreed to go with Harlow for the", "kitchen, and Ben will ring them on Friday to", "confirm."])
check("and no line is wider than it may be", all(pdf.width(x, 10) <= 200 for x in lines), True)
long = pdf.wrap("x" * 100, 10, 200)
check("a word longer than a line is broken, not run off the page",
      (len(long) > 1, all(pdf.width(x, 10) <= 200 for x in long), "".join(long)), (True, True, "x" * 100))
check("a new line in the words is a new line", pdf.wrap("one\ntwo", 10, 200), ["one", "two"])
check("nothing is one empty line", pdf.wrap("", 10, 200), [""])

print("-- a document --")
doc = pdf.Doc("The (kitchen) \\ plan", footer="from Douglas, 4 December 2026", when="20261204101500Z")
doc.heading("The (kitchen) \\ plan", size=18, before=0)
doc.para("Recorded 3 December 2026.", size=9, grey=0.4)
doc.rule()
doc.heading("Summary")
doc.para("They agreed to go with Harlow — “the best of three” — for £14,000.")
doc.heading("What was said")
for i in range(120):
    doc.row("%02d:%02d" % (i * 7 // 60, i * 7 % 60), "Line %d. " % i + "We should probably look at the worktops again. " * (1 + i % 3))
data = doc.pdf()
t = taken_apart(data)
check("it begins and ends as a PDF does", (t["head"], t["tail"]), (b"%PDF-1.4", b"%%EOF"))
check("the table of objects is where the end says, and every object where the table says",
      (t["xref_there"], t["offsets_right"], t["rows_20"], t["trailer"], t["length_right"]), (True,) * 5)
check("as many pages as it says", (t["count"], len(t["pages"]), len(doc.pages)), (len(doc.pages),) * 3)
check("more than one, for this much", len(doc.pages) > 3, True)
check("no font is carried in it: the three every reader has", sorted(set(re.findall(rb"/BaseFont /([A-Za-z-]+)", data))),
      [b"Helvetica", b"Helvetica-Bold", b"Helvetica-Oblique"])
said = words(data)
check("the words are in it, brackets and backslash and all",
      ["The (kitchen) \\ plan" in said, "“the best of three” — for £14,000." in said, "Line 119." in said], [True] * 3)
every = [d for page in t["pages"] for d in drawn(page)]
check("nothing is drawn outside the margins",
      all(doc.left - 0.01 <= x and x + pdf.width(text, size, "bold" if font == "F2" else "regular") <= doc.right + 0.5
          and 20 <= y <= doc.top for x, y, size, font, text in every), True)
check("every page says which it is, and of how many",
      [drawn(p)[-1][4] for p in t["pages"]], ["page %d of %d" % (i, len(doc.pages)) for i in range(1, len(doc.pages) + 1)])
check("and what it is a page of", all("The (kitchen) \\ plan - from Douglas" in drawn(p)[-2][4] for p in t["pages"]), True)
check("its name and when it was made are in the file", (b"/Title (The \\(kitchen\\) \\\\ plan)" in data,
                                                         b"/CreationDate (D:20261204101500Z)" in data), (True, True))
named = pdf.Doc("Harlow’s quote — £14,000").pdf()
check("a name with more than plain letters in it is written the way a file's own description is read",
      re.search(rb"/Title <([0-9A-F]+)>", named).group(1).decode() ==
      ("\ufeff" + "Harlow’s quote — £14,000").encode("utf-16-be").hex().upper(), True)
check("the same words make the same file", pdf.Doc("x").pdf() == pdf.Doc("x").pdf() and data == doc.pdf(), True)

print("-- where things fall --")
doc = pdf.Doc("t")
for i in range(38):                              # a page holds 39 of these: room for a heading, not for what it heads
    doc.para("line %d" % i)
doc.heading("A heading near the foot")
doc.para("what it heads")
t = taken_apart(doc.pdf())
last, first = [d[4] for d in drawn(t["pages"][0])], [d[4] for d in drawn(t["pages"][1])]
check("a heading is not left alone at the foot of a page: it goes over with what it heads",
      ("A heading near the foot" in last, first[:2]), (False, ["A heading near the foot", "what it heads"]))
doc = pdf.Doc("t")
doc.y = doc.bottom + 15
citations = "00:02, 05:15, 11:28, 18:36"
doc.row(citations, "A finding.")
doc.row("20:00", "Next finding.")
pages = [drawn(page)[:-2] for page in taken_apart(doc.pdf())["pages"]]
labels = [(x, size, text) for page in pages for x, _, size, _, text in page if x == doc.left]
check("every source time fits the margin and survives a page break",
      (len(pages), " ".join(text for _, _, text in labels),
       all(x + pdf.width(text, size) <= doc.left + 42 for x, size, text in labels)),
      (2, citations + " 20:00", True))
check("a following note starts below the last source time",
      (pages[0][0][1] == pages[0][1][1], pages[-1][-2][1] < pages[-1][-3][1], pages[-1][-1][4]),
      (True, True, "Next finding."))
doc = pdf.Doc("t")
doc.row("00:00", "word " * 400)
ys = [y for _x, y, *_r in drawn(taken_apart(doc.pdf())["pages"][0])][:-2]
check("lines go down the page, evenly", (ys == sorted(ys, reverse=True), len({round(a - b, 2) for a, b in zip(ys[1:-1], ys[2:])})),
      (True, 1))
check("an empty document is one empty page", (taken_apart(pdf.Doc("").pdf())["count"], len(pdf.Doc("").pdf()) < 1500),
      (1, True))
doc = pdf.Doc("日本")
doc.para("日本語")
check("what it could not write is counted, for the document to say so itself", doc.lost, 5)

print("douglas pdf tests passed" if not FAILS else f"{FAILS} FAILED")
sys.exit(1 if FAILS else 0)
