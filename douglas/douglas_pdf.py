#!/usr/bin/env python3
"""douglas_pdf.py - a document of words, written out as a PDF.

Loaded from beside whatever uses it, as douglas_capabilities.py is. The
Python that ships with Ubuntu and nothing else: a PDF of plain text needs
no library, only care. No I/O in it: `Doc.pdf()` returns the bytes, and
the same words make the same bytes.

    doc = Doc("The kitchen", footer="Exported from Douglas")
    doc.heading("The kitchen")
    doc.para("They agreed to go with Harlow.")
    doc.row("00:06", "Ben will ring them on Friday.")
    data = doc.pdf()

The letters are the ones every PDF reader has (Helvetica), so no font is
carried in the file. They cover Western European writing. A character they
do not have is written as its nearest plain letter where it has one, and as
"?" where it has none; `doc.lost` says how many of those there were, so
that the document can say so itself rather than pass them off.
"""

from __future__ import annotations

from itertools import zip_longest
import unicodedata
import zlib

A4 = (595.28, 841.89)                   # points
FONTS = {"regular": ("F1", "Helvetica"), "bold": ("F2", "Helvetica-Bold"), "oblique": ("F3", "Helvetica-Oblique")}

# How wide each letter is, in thousandths of its size: Helvetica's own
# measures for the 95 printable ASCII characters, from space to tilde.
_REGULAR = (278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
            556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
            1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
            667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
            333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
            556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584)
_BOLD = (278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278,
         556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611,
         975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778,
         667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556,
         333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611,
         611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584)
# The few beyond ASCII that are not a letter with a mark on it.
_OTHER = {"–": 556, "—": 1000, "…": 1000, "•": 350, "‘": 222, "’": 222,
          "“": 333, "”": 333, "°": 400, "·": 278, " ": 278, "×": 584, "©": 737}


def plain(text) -> tuple[str, int]:
    """(the text in the letters there are, how many it did not have)."""
    out, lost = [], 0
    for ch in str(text):
        if ch in "\t\n":
            out.append(" " if ch == "\t" else "\n")
            continue
        if ch < " " or ch == "\x7f":
            continue
        try:
            ch.encode("cp1252")
            out.append(ch)
            continue
        except UnicodeEncodeError:
            pass
        base = "".join(c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c))
        try:
            base.encode("cp1252")
        except UnicodeEncodeError:
            base = ""
        if base:
            out.append(base)
        else:
            out.append("?")
            lost += 1
    return "".join(out), lost


def width(text: str, size: float, font: str = "regular") -> float:
    """How wide the text is, in points. A letter with a mark on it is as
    wide as the letter; one that is not known is taken as a wide one, so
    that a line is never thought shorter than it is."""
    table = _BOLD if font == "bold" else _REGULAR
    total = 0
    for ch in text:
        n = ord(ch)
        if 32 <= n < 127:
            total += table[n - 32]
        elif ch in _OTHER:
            total += _OTHER[ch]
        else:
            base = unicodedata.normalize("NFKD", ch)[:1]
            total += table[ord(base) - 32] if base and 32 <= ord(base) < 127 else 667
    return total * size / 1000.0


def wrap(text: str, size: float, most: float, font: str = "regular") -> list[str]:
    """The text in lines no wider than `most`. A word longer than a line is
    broken where the line ends: nothing runs off the page."""
    lines = []
    for para in text.split("\n"):
        line = ""
        for word in para.split():
            trial = (line + " " + word) if line else word
            if width(trial, size, font) <= most:
                line = trial
                continue
            if line:
                lines.append(line)
            while width(word, size, font) > most:
                cut = len(word)
                while cut > 1 and width(word[:cut], size, font) > most:
                    cut -= 1
                lines.append(word[:cut])
                word = word[cut:]
            line = word
        lines.append(line)
    return lines


def _string(text: str) -> bytes:
    """A PDF string of it: the bytes of the Western encoding, with what
    would end the string, and everything beyond ASCII, written as escapes."""
    out = bytearray(b"(")
    for b in text.encode("cp1252", "replace"):
        if b in (0x28, 0x29, 0x5c):
            out += b"\\" + bytes([b])
        elif b < 32 or b > 126:
            out += b"\\%03o" % b
        else:
            out.append(b)
    return bytes(out + b")")


def _meta(text: str) -> bytes:
    """A string for the file's own description (its title). Those are not
    read in the page's encoding: plain ASCII is written as it is, and
    anything else as UTF-16, which every reader takes."""
    if all(32 <= ord(c) < 127 for c in text):
        return _string(text)
    return b"<" + ("\ufeff" + text).encode("utf-16-be").hex().upper().encode() + b">"


class Doc:
    """A4, one column. Things are added from the top down and a new page is
    begun when one is full; a heading is never left alone at the foot."""

    def __init__(self, title: str = "", footer: str = "", when: str = "", margin: float = 56.0) -> None:
        self.title, self.lost = plain(title)
        self.footer, self.when = plain(footer)[0], when
        self.w, self.h = A4
        self.left, self.right, self.top, self.bottom = margin, self.w - margin, self.h - margin, margin + 18
        self.pages: list[list[bytes]] = [[]]
        self.y = self.top

    # -- putting things on the page ---------------------------------------

    def _room(self, need: float) -> None:
        if self.y - need < self.bottom and self.pages[-1]:
            self.pages.append([])
            self.y = self.top

    def _text(self, x: float, y: float, text: str, size: float, font: str, grey: float) -> None:
        if text:
            self.pages[-1].append(b"BT /%s %.1f Tf %.2f g %.2f %.2f Td %s Tj ET" % (
                FONTS[font][0].encode(), size, grey, x, y, _string(text)))

    def _lines(self, lines: list[str], x: float, size: float, font: str, grey: float, lead: float) -> None:
        for line in lines:
            self._room(lead)
            self.y -= lead
            self._text(x, self.y, line, size, font, grey)

    def space(self, points: float) -> None:
        if self.pages[-1]:              # not at the head of a page: that is space enough
            self.y -= points

    def heading(self, text, size: float = 13.0, before: float = 14.0) -> None:
        text, lost = plain(text)
        self.lost += lost
        lines = wrap(text, size, self.right - self.left, "bold")
        self.space(before)
        self._room(len(lines) * size * 1.3 + 30)        # with a line or two of what it heads
        self._lines(lines, self.left, size, "bold", 0.0, size * 1.3)
        self.y -= 3

    def para(self, text, size: float = 10.0, font: str = "regular", grey: float = 0.0, indent: float = 0.0,
             after: float = 4.0) -> None:
        text, lost = plain(text)
        self.lost += lost
        self._lines(wrap(text, size, self.right - self.left - indent, font), self.left + indent, size, font, grey,
                    size * 1.4)
        self.y -= after

    def row(self, label, text, size: float = 10.0, column: float = 46.0, font: str = "regular",
            after: float = 2.5) -> None:
        """A label in a narrow column (a time), and beside it what it is
        the label of, wrapped under itself."""
        label, lost_a = plain(label)
        text, lost_b = plain(text)
        self.lost += lost_a + lost_b
        lines = wrap(text, size, self.right - self.left - column, font) or [""]
        label_size = size - 1.5
        labels = wrap(label, label_size, column - 4)
        lead = size * 1.4
        for label_line, text_line in zip_longest(labels, lines, fillvalue=""):
            self._room(lead)
            self.y -= lead
            self._text(self.left, self.y, label_line, label_size, "regular", 0.45)
            self._text(self.left + column, self.y, text_line, size, font, 0.0)
        self.y -= after

    def page_break(self) -> None:
        if self.pages[-1]:
            self.pages.append([])
            self.y = self.top

    def rule(self) -> None:
        self._room(10)
        self.y -= 6
        self.pages[-1].append(b"0.75 G 0.5 w %.2f %.2f m %.2f %.2f l S" % (self.left, self.y, self.right, self.y))
        self.y -= 4

    # -- and out ------------------------------------------------------------

    def pdf(self) -> bytes:
        pages = self.pages if self.pages[-1] or len(self.pages) == 1 else self.pages[:-1]
        objs: list[bytes] = []

        def add(body: bytes) -> int:
            objs.append(body)
            return len(objs)

        catalog, tree = add(b""), add(b"")              # filled in below, once the pages have numbers
        fonts = {key: add(b"<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>" % base.encode())
                 for key, (_n, base) in FONTS.items()}
        res = b"<< /Font << " + b" ".join(b"/%s %d 0 R" % (FONTS[k][0].encode(), n) for k, n in fonts.items()) + b" >> >>"
        kids = []
        for i, ops in enumerate(pages, 1):
            foot = []
            if self.footer or self.title:
                left = wrap(" - ".join(x for x in (self.title, self.footer) if x), 8, self.right - self.left - 80)[0]
                foot.append(b"BT /F1 8 Tf 0.45 g %.2f %.2f Td %s Tj ET" % (self.left, self.bottom - 26, _string(left)))
            mark = "page %d of %d" % (i, len(pages))
            foot.append(b"BT /F1 8 Tf 0.45 g %.2f %.2f Td %s Tj ET" % (
                self.right - width(mark, 8), self.bottom - 26, _string(mark)))
            stream = zlib.compress(b"\n".join(ops + foot), 9)
            content = add(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream")
            kids.append(add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %.2f %.2f] /Resources %s /Contents %d 0 R >>"
                            % (tree, self.w, self.h, res, content)))
        objs[catalog - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % tree
        objs[tree - 1] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (len(kids), b" ".join(b"%d 0 R" % k for k in kids))
        meta = b"<< /Title %s /Producer (Douglas)" % _meta(self.title)
        if self.when:
            meta += b" /CreationDate (D:%s)" % self.when.encode("ascii", "ignore")
        info = add(meta + b" >>")

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for n, body in enumerate(objs, 1):
            offsets.append(len(out))
            out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
        for off in offsets:
            out += b"%010d 00000 n \n" % off
        out += b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
            len(objs) + 1, catalog, info, xref)
        return bytes(out)
