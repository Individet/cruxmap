"""Deterministic quotation lookup over whole source documents.

Handles the ways a faithful quotation differs from the page: case, punctuation, curly quotes,
ellipses ("...") and editorial [insertions].
"""
from __future__ import annotations

import re

# opening quote: start/space/bracket before it, non-space after; closing quote: non-space before, space/punct/end after
QUOTED = re.compile(r'(?:(?<=^)|(?<=[\s(\[]))["“](?=\S)([^"“”\n]{8,600}?)(?<=\S)["”](?=$|[\s.,;:!?)\]—-])', re.M)
_GAP = re.compile(r"…|\.\s?\.\s?\.|\[[^\]]*\]")
MAX_GAP_CHARS = 2500      # how far apart the pieces of an elided quotation may be


def normalise(text: str) -> tuple[str, list[int]]:
    """Lower-case words separated by single spaces, plus the original offset of every output character."""
    out, pos, space = [" "], [0], True
    for i, ch in enumerate(text):
        if ch.isalnum():
            out.append(ch.lower()[0])
            pos.append(i)
            space = False
        elif not space:
            out.append(" ")
            pos.append(i)
            space = True
    if not space:
        out.append(" ")
        pos.append(len(text))
    return "".join(out), pos


def quoted_spans(text: str, min_words: int) -> list[str]:
    return [q.strip() for q in QUOTED.findall(text) if len(normalise(q)[0].split()) >= min_words]


def find(quote: str, text: str) -> tuple[int, int] | None:
    """(start, end) offsets of the quotation in `text`, or None. Pieces around an ellipsis must appear in order."""
    pieces = [n for n in (normalise(p)[0] for p in _GAP.split(quote)) if n.strip()]
    if not pieces:
        return None
    hay, pos = normalise(text)
    first = hay.find(pieces[0])
    while first != -1:
        end = first + len(pieces[0])
        for piece in pieces[1:]:
            j = hay.find(piece, end - 1)
            if j == -1 or pos[j] - pos[end - 1] > MAX_GAP_CHARS:
                break
            end = j + len(piece)
        else:
            return pos[first + 1], pos[end - 1]
        first = hay.find(pieces[0], first + 1)
    return None


def sentences(text: str) -> list[str]:
    """Split into sentences without cutting inside a quotation or before a trailing [S#]."""
    masked = QUOTED.sub(lambda m: re.sub(r'[.!?](?!["”]$)', "_", m.group()), text)
    boundary = r'[.!?]["”]?\s+(?!\[S\d)|[.!?]["”]\s*\[S\d[^\]]*\]\.?\s+(?=[A-Z"“])|\n\s*\n'
    cuts = [0] + [m.end() for m in re.finditer(boundary, masked)] + [len(text)]
    return [s for s in (text[a:b].strip() for a, b in zip(cuts, cuts[1:])) if s]
