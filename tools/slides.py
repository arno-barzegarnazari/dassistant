"""Tool 1: read lecture slides (PDF or PPTX) and search inside them.

Every slide keeps its original number, so any part of the plan can point back
to "slide 16". Search uses BM25: rare words count more than common ones, and
repeating a word helps less and less.
"""
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pymupdf

pymupdf.TOOLS.mupdf_display_errors(False)

STOPWORDS = set(
    "a an the of to in on for and or is are was were be been being it its this that these those with as at by from "
    "we you they he she i our your their can could will would should may might not no do does did has have had if "
    "then than so but how what which who when where why into about over also more most such using use used let".split()
)


class SlideError(Exception):
    """A problem with the file, worded so it can be shown to the user."""


@dataclass
class Slide:
    number: int
    title: str
    text: str


def words(text):
    """Lowercase words without stopwords; plural 's' removed so 'retrievers' matches 'retriever'."""
    found = re.findall(r"[^\W_]+(?:-[^\W_]+)*", text.lower())
    out = []
    for w in found:
        for part in {w, *w.split("-")}:
            if part in STOPWORDS or len(part) < 2:
                continue
            out.append(part[:-1] if len(part) > 4 and part.endswith("s") and not part.endswith("ss") else part)
    return out


def _clean(text):
    text = unicodedata.normalize("NFKC", text).replace("­", "")
    lines = []
    for line in text.splitlines():
        line = re.sub(r"^[\s●○•▪■◦–—\-*]+", "", line)
        line = re.sub(r"\s+", " ", line).strip()
        if line and not re.fullmatch(r"[\d\s/|.!]+", line):  # drop page numbers and empty bullets
            lines.append(line)
    return "\n".join(lines)


def _pdf_slides(path):
    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            raise SlideError("This PDF is password protected. Please upload an unlocked copy.")
        for number, page in enumerate(doc, 1):
            # The title is the text with the biggest font on the page.
            spans = [s for b in page.get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"]
                     if len(s["text"].strip()) > 1]
            biggest = max((s["size"] for s in spans), default=0)
            title = "".join(s["text"] for s in spans if s["size"] > biggest - 0.5)
            if len(re.findall(r"[^\W\d_]{3,}", title)) < 1:  # formulas are not titles
                title = ""
            yield number, title, page.get_text()


def _pptx_slides(path):
    from pptx import Presentation

    for number, slide in enumerate(Presentation(str(path)).slides, 1):
        parts = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                parts.append(shape.text_frame.text)
            elif getattr(shape, "has_table", False) and shape.has_table:
                parts += [" | ".join(c.text for c in row.cells) for row in shape.table.rows]
        title = slide.shapes.title.text if slide.shapes.title is not None else ""
        yield number, title, "\n".join(parts)


class Deck:
    """The uploaded slides plus a small search index over them."""

    def __init__(self, name, slides):
        self.name = name
        self.slides = slides
        self.by_number = {s.number: s for s in slides}
        self._build_index()

    @property
    def readable(self):
        return [s for s in self.slides if len(s.text) >= 40]

    # ---- search -------------------------------------------------------
    def _build_index(self):
        self._chunks = []  # (slide number, word counts, length)
        for i, slide in enumerate(self.slides):
            # Animated decks repeat a slide with more text each time: keep only the last version.
            following = self.slides[i + 1].text if i + 1 < len(self.slides) else ""
            if slide.text and slide.text in following:
                continue
            for piece in self._split(slide.text):
                counts = Counter(words(piece) + words(slide.title) * 2)  # title words count more
                if counts:
                    self._chunks.append((slide.number, counts, sum(counts.values())))
        self._df = Counter(w for _, counts, _ in self._chunks for w in counts)
        self._avg = sum(n for *_, n in self._chunks) / max(1, len(self._chunks))

    @staticmethod
    def _split(text, size=900):
        """One slide is one chunk, unless it is very long."""
        pieces, current = [], ""
        for line in text.splitlines():
            if current and len(current) + len(line) > size:
                pieces.append(current)
                current = ""
            current += line + "\n"
        return pieces + [current]

    def search(self, query, k=4, k1=1.4, b=0.7):
        """Return the k slides that match the query best."""
        scores = {}
        n = len(self._chunks)
        for number, counts, length in self._chunks:
            score = 0.0
            for w in set(words(query)):
                tf = counts.get(w, 0)
                if tf:
                    idf = math.log(1 + (n - self._df[w] + 0.5) / (self._df[w] + 0.5))
                    score += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * length / self._avg))
            if score > 0:
                scores[number] = max(score, scores.get(number, 0))
        best = sorted(scores, key=scores.get, reverse=True)[:k]
        return [self.by_number[i] for i in best]

    # ---- text for the prompts -----------------------------------------
    def outline(self, max_chars=8500):
        """A short view of the whole lecture: every slide, but only its first words."""
        seen, rows = set(), []
        slides = [s for s in self.slides if s.text and not (s.text in seen or seen.add(s.text))]
        room = max(60, max_chars // max(1, len(slides)) - 12)
        for s in slides:
            body = s.text.replace("\n", " ")
            if s.title and not body.startswith(s.title):
                body = f"{s.title}: {body}"
            rows.append(f"[{s.number}] {body[:room]}")
        return "\n".join(rows)[:max_chars]

    def excerpts(self, slides, chars_each=650):
        return "\n\n".join(f"[Slide {s.number}] {s.text[:chars_each]}" for s in slides)

    # ---- grounding check ----------------------------------------------
    def find_quote(self, quote, candidates=None):
        """Which slide contains this quote? Returns the slide number or None.

        Allows small differences (a missing word), but at least 85% of the words
        must be on one slide and the quote needs 4 or more words.
        """
        wanted = re.findall(r"\w+", unicodedata.normalize("NFKC", quote).lower())
        if len(wanted) < 4:
            return None
        for s in candidates or self.slides:
            have = re.findall(r"\w+", s.text.lower())
            if " ".join(wanted) in " ".join(have):
                return s.number
        for s in candidates or self.slides:
            have = set(re.findall(r"\w+", s.text.lower()))
            if sum(w in have for w in wanted) / len(wanted) >= 0.85:
                return s.number
        return None


def read_deck(path, name=None):
    """Open a file and return a Deck. Raises SlideError with a friendly message."""
    path = Path(path)
    kind = path.suffix.lower()
    if kind not in (".pdf", ".pptx"):
        raise SlideError(f"I can read PDF and PPTX files, but not “{kind or 'this type'}”.")
    try:
        raw = list(_pdf_slides(path) if kind == ".pdf" else _pptx_slides(path))
    except SlideError:
        raise
    except Exception as error:
        raise SlideError("I could not open this file. It looks damaged. Please export it again and retry.") from error
    slides = [Slide(n, re.sub(r"\s+", " ", _clean(t))[:120], _clean(body)) for n, t, body in raw]
    deck = Deck(name or path.name, slides)
    if not deck.readable:
        raise SlideError("I found no readable text in these slides. They may be scanned images, which I cannot read.")
    return deck
