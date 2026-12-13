"""Primary and reference sources for the Objectivist vs Marxist debate.

Symmetry by design: each side gets a glossary (Ayn Rand Lexicon / Encyclopedia of Marxism)
and a set of primary works. Both debaters can read everything, so either can check the other.
Imported by sources.py.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

_LEXICON: list = []
_MIA_TERMS: list = []

# Primary works, listed explicitly so both sides have a fair, findable reading list.
RAND_WORKS = {
    "The Objectivist Ethics": "https://courses.aynrand.org/works/the-objectivist-ethics/",
    "Man's Rights": "https://courses.aynrand.org/works/mans-rights/",
    "What Is Capitalism?": "https://courses.aynrand.org/works/what-is-capitalism/",
    "The Nature of Government": "https://courses.aynrand.org/works/the-nature-of-government/",
    "Philosophy: Who Needs It": "https://courses.aynrand.org/works/philosophy-who-needs-it/",
}
_M = "https://www.marxists.org/archive/"
MARX_WORKS = {
    "Marx: Theses on Feuerbach (materialism, practice, human essence)": _M + "marx/works/1845/theses/theses.htm",
    "Marx/Engels: The German Ideology, ch. 1 (historical materialism)": _M + "marx/works/1845/german-ideology/ch01a.htm",
    "Marx: Preface to A Contribution to the Critique of Political Economy (base and superstructure)": _M + "marx/works/1859/critique-pol-economy/preface.htm",
    "Marx: Estranged Labour (alienation)": _M + "marx/works/1844/manuscripts/labour.htm",
    "Marx/Engels: Communist Manifesto, ch. 1 (class struggle)": _M + "marx/works/1848/communist-manifesto/ch01.htm",
    "Marx/Engels: Communist Manifesto, ch. 2 (property, the individual, objections answered)": _M + "marx/works/1848/communist-manifesto/ch02.htm",
    "Marx: Capital vol. 1, ch. 1 (commodity, value)": _M + "marx/works/1867-c1/ch01.htm",
    "Marx: Capital vol. 1, ch. 7 (labour process, surplus value)": _M + "marx/works/1867-c1/ch07.htm",
    "Marx: Value, Price and Profit, ch. 2 (short statement of exploitation theory)": _M + "marx/works/1865/value-price-profit/ch02.htm",
    "Marx: Critique of the Gotha Programme (rights, needs, distribution)": _M + "marx/works/1875/gotha/ch01.htm",
    "Engels: Socialism, Utopian and Scientific, ch. 3": _M + "marx/works/1880/soc-utop/ch03.htm",
}


def _words(text: str) -> set:
    return set(re.findall(r"[a-z]{3,}", text.lower())) - {"the", "and", "for", "what"}


def _rank(query: str, pairs, limit: int) -> list:
    q = _words(query)
    scored = []
    for title, url in pairs:
        hit = len(q & _words(title))
        if hit:
            scored.append((-hit, len(title), title, url))
    out, seen = [], set()
    for _, _, t, u in sorted(scored):
        if u not in seen:
            seen.add(u)
            out.append((t, u))
    return out[:limit]


def _rows(found) -> str:
    return "\n".join(f"- {t}\n  url: {u}" for t, u in found) or "(no title match; try one or two key terms, e.g. 'value', 'rights')"


def search_aynrand(query: str, get, to_text) -> str:
    if not _LEXICON:
        page = get("https://aynrandlexicon.com/lexicon/index.html").text
        for href, title in re.findall(r"<a href=['\"]?(/lexicon/[^'\">\s]+\.html)['\"]?[^>]*>(.*?)</a>", page, re.S | re.I):
            _LEXICON.append((to_text(title), "https://aynrandlexicon.com" + href))
    works = _rank(query, RAND_WORKS.items(), 3) or list(RAND_WORKS.items())[:3]
    return "LEXICON ENTRIES:\n" + _rows(_rank(query, _LEXICON, 6)) + "\n\nESSAYS BY AYN RAND (ARI Campus):\n" + _rows(works)


def search_mia(query: str, get, to_text) -> str:
    if not _MIA_TERMS:
        for letter in "abcdefghijklmnopqrstuvw":
            try:
                page = get(f"https://www.marxists.org/glossary/{letter}.htm").text
            except Exception:
                continue
            for href, title in re.findall(r'<a[^>]+href\s*=\s*"(terms/[^"]+#[^"]+)"[^>]*>(.*?)</a>', page, re.S | re.I):
                _MIA_TERMS.append((to_text(title), "https://www.marxists.org/glossary/" + href))
    works = _rank(query, MARX_WORKS.items(), 5) or list(MARX_WORKS.items())[:5]
    return "ENCYCLOPEDIA OF MARXISM:\n" + _rows(_rank(query, _MIA_TERMS, 6)) + "\n\nPRIMARY WORKS (Marxists Internet Archive):\n" + _rows(works)


def glossary_entry(url: str, raw: str) -> str | None:
    """Return just the article part of a page, or None to keep the whole page.

    Ayn Rand pages are trimmed of navigation; Encyclopedia of Marxism pages are cut to one term,
    identified by the URL fragment.
    """
    host = urlparse(url).hostname or ""
    if host.endswith("aynrandlexicon.com"):
        a, b = raw.find("<article"), raw.rfind("</article>")
        return raw[a:b] if a != -1 and b > a else None
    if host.endswith("courses.aynrand.org"):
        a, b = raw.find("<h1"), raw.find("About the Author")
        return raw[a:b if b > a else None] if a != -1 else None
    frag = urlparse(url).fragment
    if "marxists.org/glossary/" not in url or not frag:
        return None
    start = re.search(rf'<a\s+name\s*=\s*"{re.escape(frag)}"', raw, re.I)
    if not start:
        return None
    nxt = re.search(r'<a\s+name\s*=\s*"', raw[start.end():], re.I)
    return raw[start.start(): start.end() + nxt.start() if nxt else None]
