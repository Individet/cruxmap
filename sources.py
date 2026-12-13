"""Allowlisted source access for the debate harness.

The model never touches the network. It asks for a search or a read, and this
module decides whether the request is allowed, fetches it, cleans it, stores it
in a shared registry (so both debaters can cite the same [S#] ids) and returns
plain text. Fetched text is data, never instructions.
"""
from __future__ import annotations

import html
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse, quote

import requests

import sources_politics as politics

UA = {"User-Agent": "local-debate-harness/0.1 (research experiment)"}

# Extend this list over time. A host matches if it equals an entry or is a subdomain of one.
ALLOWED_DOMAINS = [
    "en.wikipedia.org",
    "plato.stanford.edu",
    "iep.utm.edu",  # Internet Encyclopedia of Philosophy (read by URL; no search endpoint)
    "api.openalex.org",  # scholarly works: title, authors, year, abstract
    "pmc.ncbi.nlm.nih.gov",  # open-access full text of biomedical/psychology papers (read by URL)
    "sacred-texts.com",  # primary texts (read by URL)
    "aynrandlexicon.com",
    "courses.aynrand.org",  # essays by Ayn Rand
    "aynrand.org",
    "marxists.org",  # Encyclopedia of Marxism and primary works
]

PAGE_CHARS = 9000  # characters returned per read call (~2.5K tokens)
MAX_SEARCH_RESULTS = 6


def host_allowed(url: str) -> bool:
    p = urlparse(url)
    if p.scheme != "https" or not p.hostname:
        return False
    h = p.hostname.lower()
    return any(h == d or h.endswith("." + d) for d in ALLOWED_DOMAINS)


class _Text(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "section", "blockquote", "h1", "h2", "h3", "h4", "h5", "ul", "ol", "table"}
    SKIP = {"script", "style", "nav", "noscript", "sup"}

    def __init__(self):
        super().__init__()
        self.out: list[str] = []
        self.skip = 0
        self.heading = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        if tag in self.BLOCK:
            self.out.append("\n")
        if tag in ("h1", "h2", "h3", "h4", "h5"):
            self.out.append("\n## ")
        if tag == "li":
            self.out.append("- ")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(fragment: str) -> str:
    p = _Text()
    p.feed(fragment)
    text = html.unescape("".join(p.out))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text)
    return "\n".join(line.strip() for line in text.splitlines()).strip()


class Registry:
    """Shared source register. Ids are stable across the whole debate."""

    def __init__(self, directory: Path):
        self.dir = directory
        self.dir.mkdir(parents=True, exist_ok=True)
        self.index_path = self.dir / "index.json"
        self.items: dict[str, dict] = {}
        self.by_url: dict[str, str] = {}
        if self.index_path.exists():
            self.items = json.loads(self.index_path.read_text(encoding="utf-8"))
            self.by_url = {v["url"]: k for k, v in self.items.items()}

    def add(self, title: str, url: str, text: str) -> str:
        if url in self.by_url:
            return self.by_url[url]
        sid = f"S{len(self.items) + 1}"
        (self.dir / f"{sid}.txt").write_text(text, encoding="utf-8")
        self.items[sid] = {"id": sid, "title": title, "url": url, "chars": len(text)}
        self.by_url[url] = sid
        self.index_path.write_text(json.dumps(self.items, indent=2), encoding="utf-8")
        return sid

    def text(self, sid: str) -> str:
        return (self.dir / f"{sid}.txt").read_text(encoding="utf-8")

    def listing(self) -> str:
        if not self.items:
            return "(no sources read yet)"
        return "\n".join(f"[{v['id']}] {v['title']} - {v['url']} ({v['chars']} chars)" for v in self.items.values())


def _get(url: str, **kw) -> requests.Response:
    r = requests.get(url, headers=UA, timeout=30, **kw)
    if not host_allowed(r.url):
        raise PermissionError(f"redirected outside allowlist: {r.url}")
    r.raise_for_status()
    return r


# ---------------------------------------------------------------- search

def search_wikipedia(query: str) -> str:
    r = _get(
        "https://en.wikipedia.org/w/api.php",
        params={"action": "query", "list": "search", "srsearch": query, "format": "json", "srlimit": MAX_SEARCH_RESULTS},
    )
    rows = []
    for x in r.json()["query"]["search"]:
        snip = html_to_text(x["snippet"])
        url = "https://en.wikipedia.org/wiki/" + quote(x["title"].replace(" ", "_"))
        rows.append(f"- {x['title']}\n  url: {url}\n  {snip}")
    return "\n".join(rows) or "(no results)"


_SEP_INDEX: list = []


def _sep_index_matches(query: str, n: int = 3) -> list[tuple[str, str]]:
    """Match query words against SEP entry titles (SEP's own full-text search is weak for names)."""
    if not _SEP_INDEX:
        t = _get("https://plato.stanford.edu/contents.html").text
        for href, title in re.findall(r'<a href="(entries/[^/"]+/)"[^>]*>(.*?)</a>', t, re.S):
            _SEP_INDEX.append((href, html_to_text(title)))
    words = {w for w in re.findall(r"[a-z]{4,}", query.lower())}
    scored = []
    for href, title in _SEP_INDEX:
        tw = set(re.findall(r"[a-z]{4,}", title.lower()))
        if words & tw:
            scored.append((len(words & tw), title, "https://plato.stanford.edu/" + href))
    scored.sort(key=lambda x: -x[0])
    return [(title, url) for _, title, url in scored[:n]]


def search_sep(query: str) -> str:
    r = _get("https://plato.stanford.edu/search/searcher.py", params={"query": query})
    rows = []
    try:
        for title, url in _sep_index_matches(query):
            rows.append(f"- {title} (title match)\n  url: {url}")
    except Exception:
        pass
    for block in re.findall(r'<div class="result_listing">(.*?)<!-- end result_snippet -->', r.text, re.S):
        m = re.search(r"entry=(/entries/[^/&]+/)", block)
        t = re.search(r'<div class="result_title">.*?>(.*?)</a>', block, re.S)
        s = re.search(r'<div class="result_snippet">(.*)', block, re.S)
        if not (m and t):
            continue
        rows.append(
            f"- {html_to_text(t.group(1))}\n  url: https://plato.stanford.edu{m.group(1)}\n  "
            f"{html_to_text(s.group(1))[:300] if s else ''}"
        )
        if len(rows) >= MAX_SEARCH_RESULTS:
            break
    return "\n".join(rows) or "(no results)"


def _openalex_abstract(w: dict) -> str:
    inv = w.get("abstract_inverted_index") or {}
    words = sorted((pos, word) for word, poss in inv.items() for pos in poss)
    return " ".join(word for _, word in words)


def _openalex_authors(w: dict, n: int = 4) -> str:
    names = [a["author"]["display_name"] for a in w.get("authorships", []) if a.get("author")]
    return ", ".join(names[:n]) + (" et al." if len(names) > n else "")


OPENALEX_SELECT = "id,title,publication_year,authorships,abstract_inverted_index,doi,cited_by_count,primary_location,type"


def search_openalex(query: str) -> str:
    r = _get("https://api.openalex.org/works", params={"search": query, "per-page": MAX_SEARCH_RESULTS, "select": OPENALEX_SELECT})
    rows = []
    for w in r.json()["results"]:
        wid = w["id"].rsplit("/", 1)[-1]
        venue = ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or "?"
        has = "abstract available" if w.get("abstract_inverted_index") else "no abstract"
        rows.append(f"- {w['title']} ({_openalex_authors(w)}, {w.get('publication_year')}, {venue}; cited by {w.get('cited_by_count')}; {has})\n"
                    f"  url: https://api.openalex.org/works/{wid}")
    return "\n".join(rows) or "(no results)"


def fetch_openalex(url: str) -> tuple[str, str]:
    wid = url.rstrip("/").rsplit("/", 1)[-1]
    w = _get(f"https://api.openalex.org/works/{wid}", params={"select": OPENALEX_SELECT}).json()
    venue = ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or "unknown venue"
    text = (f"{w['title']}\nAuthors: {_openalex_authors(w, 12)}\nYear: {w.get('publication_year')}  Venue: {venue}  "
            f"Type: {w.get('type')}  Cited by: {w.get('cited_by_count')}\nDOI: {w.get('doi')}\n\n"
            f"ABSTRACT (full text is not available through this tool):\n{_openalex_abstract(w) or '(no abstract on record)'}")
    return w["title"], text


SEARCHERS = {"wikipedia": search_wikipedia, "sep": search_sep, "openalex": search_openalex,
             "aynrand": lambda q: politics.search_aynrand(q, _get, html_to_text),
             "mia": lambda q: politics.search_mia(q, _get, html_to_text)}


# ---------------------------------------------------------------- fetch

def fetch_page(url: str) -> tuple[str, str]:
    """Return (title, clean_text) for an allowlisted URL."""
    if not host_allowed(url):
        raise PermissionError("URL is not on the allowlist: " + ", ".join(ALLOWED_DOMAINS))
    host = urlparse(url).hostname.lower()
    if host == "api.openalex.org":
        return fetch_openalex(url)
    if host.endswith("wikipedia.org"):
        title = urlparse(url).path.rsplit("/", 1)[-1]
        r = _get(
            "https://en.wikipedia.org/w/api.php",
            params={"action": "query", "prop": "extracts", "explaintext": 1, "titles": requests.utils.unquote(title),
                    "format": "json", "redirects": 1},
        )
        page = next(iter(r.json()["query"]["pages"].values()))
        if "extract" not in page:
            raise LookupError("Wikipedia page not found")
        return page["title"], page["extract"]
    r = _get(url)
    raw = r.text
    t = re.search(r"<title>(.*?)</title>", raw, re.S)
    title = html_to_text(t.group(1)) if t else url
    if host == "plato.stanford.edu":
        a = raw.find('id="aueditable"')
        b = raw.find('id="academic-tools"')
        if a != -1:
            raw = raw[raw.find(">", a) + 1: b if b > a else None]
        title = title.replace(" (Stanford Encyclopedia of Philosophy)", "")
    entry = politics.glossary_entry(url, raw)
    if entry:
        if urlparse(url).fragment:
            title = f"{urlparse(url).fragment} (Encyclopedia of Marxism)"
        return title, html_to_text(entry)
    return title, html_to_text(raw)


# ---------------------------------------------------------------- tool handlers

class Tools:
    def __init__(self, registry: Registry):
        self.reg = registry

    def search(self, source: str, query: str) -> str:
        fn = SEARCHERS.get(source)
        if not fn:
            return f"Unknown source '{source}'. Use one of: {', '.join(SEARCHERS)}."
        try:
            res = fn(query)
            return res + "\n\nNext step: call read_source with one of the exact URLs above. Do not guess URLs. Shorter queries (2-3 keywords) work best."
        except Exception as e:  # network or parse errors are reported, never raised into the loop
            return f"Search failed: {e}"

    def read(self, ref: str, offset: int = 0, find: str = "") -> str:
        ref = ref.strip().strip("[]").strip()
        try:
            if re.fullmatch(r"S\d+", ref):
                if ref not in self.reg.items:
                    return f"Unknown source id {ref}."
                sid, text = ref, self.reg.text(ref)
            else:
                # A bare title is treated as a Wikipedia article title; otherwise a full URL is required.
                url = ref if ref.startswith("http") else "https://en.wikipedia.org/wiki/" + quote(ref.replace(" ", "_"))
                if url in self.reg.by_url:
                    sid = self.reg.by_url[url]
                    text = self.reg.text(sid)
                else:
                    title, text = fetch_page(url)
                    sid = self.reg.add(title, url, text)
        except Exception as e:
            return f"Read failed: {e}"
        meta = self.reg.items[sid]
        offset = max(0, int(offset or 0))
        found = ""
        if find:
            hits = [m.start() for m in re.finditer(re.escape(find), text, re.I)]
            if not hits:
                words = [w for w in re.findall(r"\w{4,}", find.lower())]
                lower = text.lower()
                hits = sorted({lower.find(w) for w in words if lower.find(w) != -1})
            if hits:
                offset = max(0, hits[0] - 600)
                found = f"[find '{find}': {len(hits)} match(es) at offsets {hits[:8]}; showing the first]\n"
            else:
                found = f"[find '{find}': no match in this document]\n"
        chunk = text[offset: offset + PAGE_CHARS]
        end = offset + len(chunk)
        more = f"\n[... {len(text) - end} more chars; call read_source with offset={end} to continue]" if end < len(text) else "\n[end of document]"
        outline = ""
        if offset == 0 and len(text) > PAGE_CHARS:
            skip = ("references", "external links", "notes", "further reading", "see also", "citations", "sources", "bibliography")
            heads = [(m.start(), m.group(2).strip()) for m in re.finditer(r"^(={2,}|## )\s*(.+?)\s*=*\s*$", text, re.M)]
            heads = [(o, h) for o, h in heads if h and h.lower() not in skip]
            if heads:
                outline = ("\nOUTLINE (offset: heading); jump with read_source(ref, offset):\n"
                           + "\n".join(f"  {o}: {h}" for o, h in heads[:40]) + "\n")
        return f"[{sid}] {meta['title']} ({meta['url']}) chars {offset}-{end} of {len(text)}\n{found}{outline}\n{chunk}{more}"


TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "search_sources",
            "description": "Search an allowlisted reference source. Returns titles, URLs and snippets. "
                           "source is one of: wikipedia; sep (Stanford Encyclopedia of Philosophy); openalex (scholarly papers and books: title, authors, year, abstract; use it to find actual research, e.g. phylogenetic or experimental studies); aynrand (Ayn Rand Lexicon entries and Rand's essays; short queries such as 'value' or 'rights'); mia (Encyclopedia of Marxism entries and works of Marx and Engels). Other allowlisted hosts (iep.utm.edu, pmc.ncbi.nlm.nih.gov, sacred-texts.com) can be read directly by URL with read_source.",
            "parameters": {
                "type": "object",
                "properties": {"source": {"type": "string", "enum": list(SEARCHERS)}, "query": {"type": "string"}},
                "required": ["source", "query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_source",
            "description": "Read a page. ref is either a URL from a search result or an existing source id such as S3. "
                           "Long pages come in chunks; pass offset to continue, or pass find (a word or phrase) to jump to where it "
                           "occurs in the document (use this to check a quotation or reach a section of a long page). "
                           "Every page you read gets a citable id like [S3].",
            "parameters": {
                "type": "object",
                "properties": {"ref": {"type": "string"}, "offset": {"type": "integer"}, "find": {"type": "string"}},
                "required": ["ref"],
            },
        },
    },
]
