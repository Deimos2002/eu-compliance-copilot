"""Fetch EU regulations from the Publications Office (Cellar) and parse them into citable chunks.

EUR-Lex's HTML endpoint answers scripts with a bot challenge; the Cellar content-negotiation
endpoint serves the same official XHTML. One chunk per article paragraph, recital, or annex
window, each carrying a language-independent reference such as "GDPR Art. 17(1)".

Amended acts (the AI Act, amended by Regulation (EU) 2026/1744) are read from their latest consolidated
version, looked up on every run, so the weekly refresh picks up a new amendment by itself once the
Publications Office consolidates it. Consolidated texts carry no recitals: those still come from the act as
published in the Official Journal. Each chunk records the CELEX number of the text it was read from.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
import warnings

import httpx
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

CELLAR_URL = "http://publications.europa.eu/resource/celex/{celex}"
SPARQL_URL = "https://publications.europa.eu/webapi/rdf/sparql"
# doc key -> (CELEX number of the act as published, canonical reference label)
DOCS = {"gdpr": ("32016R0679", "GDPR"), "aiact": ("32024R1689", "AI Act")}
# Read articles and annexes from the latest consolidated version (current law); recitals from the OJ text.
CONSOLIDATED = {"aiact"}
KINDS = ("article", "recital", "annex")
LANGS = {"en": "eng", "fr": "fra"}
DISPLAY = {("gdpr", "fr"): "RGPD", ("aiact", "fr"): "Règlement IA", ("gdpr", "en"): "GDPR", ("aiact", "en"): "AI Act"}
ANNEX_WINDOW_CHARS = 1200
MAX_CHUNK_CHARS = 2000  # longer article paragraphs (e.g. definition lists) are split at point boundaries

_PARA_ID = re.compile(r"^\d{3}\.\d{3}$")
# Consolidated paragraph labels: "1.", "1a." (EN), "1 bis." (FR). Quoted ones ("‘5.", amending another act) are not.
_PARA_LABEL = re.compile(r"(\d+)(?:([a-f])|\s+(bis|ter|quater|quinquies|sexies|septies))?[.)]")  # FR Art. 97(6) is labelled "6)"
_LATIN = {"bis": "a", "ter": "b", "quater": "c", "quinquies": "d", "sexies": "e", "septies": "f"}
_LATIN_FR = {v: k for k, v in _LATIN.items()}  # Article 4a is "Article 4 bis" in French
_MARKER = re.compile(r"[►▼▲](?:[A-Z]+\d*)?|◄")  # consolidation markers: ▼B (original act), ►M1 … ◄ (amendment)
_CONSOLIDATED_CELEX = re.compile(r"^0\d{4}[A-Z]\d{4}-(\d{4})(\d{2})(\d{2})$")
# Point markers: English "(1)" / "(a)", French "1)" / "a)".
_POINT_START = re.compile(r"\s(?=\(?(?:\d+|[a-z]{1,4})\)\s)")
_SENTENCE_END = re.compile(r"(?<=[.;:])\s+(?=[A-ZÀ-Ý«\"'])")


def _pack(pieces: list[str], limit: int) -> list[str]:
    windows, cur = [], ""
    for piece in pieces:
        if cur and len(cur) + len(piece) + 1 > limit:
            windows.append(cur)
            cur = ""
        cur = f"{cur} {piece}".strip()
    if cur:
        windows.append(cur)
    return windows


def split_long(text: str, limit: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split text into windows under ``limit`` chars: first at point markers, then at sentence ends."""
    if len(text) <= limit:
        return [text]
    out = []
    for window in _pack(_POINT_START.split(text), limit):
        out.extend(_pack(_SENTENCE_END.split(window), limit) if len(window) > limit else [window])
    return out


def latest_consolidated(doc: str, client: httpx.Client) -> str:
    """CELEX number of the newest consolidated version of ``doc``, e.g. "02024R1689-20260727"."""
    base = "0" + DOCS[doc][0][1:]
    query = ("PREFIX cdm: <http://publications.europa.eu/ontology/cdm#> SELECT DISTINCT ?celex WHERE { "
             f'?w cdm:resource_legal_id_celex ?celex . FILTER(STRSTARTS(STR(?celex), "{base}-")) }}')
    r = client.get(SPARQL_URL, params={"query": query, "format": "application/sparql-results+json"}, timeout=60)
    r.raise_for_status()
    found = [b["celex"]["value"] for b in r.json()["results"]["bindings"]]
    versions = [c for c in found if _CONSOLIDATED_CELEX.match(c)]
    if not versions:
        raise ValueError(f"no consolidated version of {base} found")
    return max(versions)  # same prefix, so the YYYYMMDD suffix orders them


def as_of(celex: str) -> str | None:
    """ISO date a consolidated CELEX number is current at ("02024R1689-20260727" -> "2026-07-27"), else None."""
    m = _CONSOLIDATED_CELEX.match(celex or "")
    return "-".join(m.groups()) if m else None


def law_versions(chunks) -> list[dict]:
    """The text of each regulation the chunks were read from: its latest consolidated version when it has one
    (recitals come from the act as published), else the act as published."""
    found: dict[str, set[str]] = {}
    for c in chunks:
        if c.get("doc") in DOCS:
            found.setdefault(c["doc"], set()).add(c.get("source_celex") or DOCS[c["doc"]][0])
    out = []
    for doc, celexes in sorted(found.items()):
        consolidated = sorted(c for c in celexes if as_of(c))
        celex = consolidated[-1] if consolidated else DOCS[doc][0]
        out.append({"doc": doc, "name": DOCS[doc][1], "celex": celex, "as_of": as_of(celex),
                    "url": f"https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{celex}"})
    return out


def fetch(doc: str, lang: str, client: httpx.Client, celex: str | None = None) -> tuple[bytes, str]:
    celex = celex or DOCS[doc][0]
    url = CELLAR_URL.format(celex=celex)
    r = client.get(
        url,
        headers={"Accept": "application/xhtml+xml", "Accept-Language": LANGS[lang]},
        follow_redirects=True,
        timeout=120,
    )
    r.raise_for_status()
    return r.content, url


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def clean(text: str) -> str:
    text = _MARKER.sub(" ", unicodedata.normalize("NFKC", text))
    return re.sub(r"\s+", " ", text).strip()


def _chapter(node) -> str:
    for anc in node.parents:
        cid = anc.get("id") if hasattr(anc, "get") else None
        if cid and re.fullmatch(r"cpt_[IVXLC]+", cid):
            title = anc.find(id=f"{cid}.tit_1")
            return f"{cid.replace('cpt_', 'Chapter ')}: {clean(title.get_text(' '))}" if title else cid
    return ""


def _consolidated_paragraphs(art, tdiv) -> list[tuple[str | None, str]]:
    """Paragraphs of a consolidated article: each starts at a block with a "1." / "1a." label; the unnumbered
    blocks after it (points, subparagraphs) belong to it. An article without numbered paragraphs is one part."""
    parts: list[list] = []
    for c in art.find_all(recursive=False):
        if c is tdiv or "title-article-norm" in (c.get("class") or []):
            continue
        num = c.find("span", class_="no-parag", recursive=False)
        m = _PARA_LABEL.fullmatch(clean(num.get_text())) if num else None
        if m or not parts:  # "1 bis" is cited as 1a, as in the English text
            parts.append([m[1] + (m[2] or _LATIN.get(m[3] or "", "")) if m else None, []])
        parts[-1][1].append(clean(c.get_text(" ")))
    return [(p, " ".join(t for t in texts if t)) for p, texts in parts]


def _number(label: str) -> int:
    return int(re.match(r"\d+", label).group(0))  # type: ignore[union-attr]


def _base(doc: str, lang: str, sha: str, celex: str) -> dict:
    return {"doc": doc, "lang": lang, "source_sha256": sha, "source_celex": celex}


def parse(html: str | bytes, doc: str, lang: str, sha: str = "", *, celex: str = "",
          kinds: tuple[str, ...] = KINDS) -> list[dict]:
    """Chunks of the given kinds. Reads both the Official Journal layout and the consolidated-text layout."""
    soup = BeautifulSoup(html, "lxml")
    for marker in soup.select("p.modref, p.arrow"):  # "▼M1" lines naming the act a passage comes from
        marker.decompose()
    label, display = DOCS[doc][1], DISPLAY[(doc, lang)]
    celex = celex or DOCS[doc][0]
    rows: list[dict] = []

    for art in soup.find_all("div", id=re.compile(r"^art_\d+[a-z]*$")) if "article" in kinds else []:
        art_no = str(art["id"])[4:]  # "4" or, for an inserted article, "4a"
        tdiv = art.find(id=f"art_{art_no}.tit_1")
        title = clean(tdiv.get_text(" ")) if tdiv else ""
        chapter = _chapter(art)
        sep = " : " if lang == "fr" else ": "
        shown = re.sub(r"^(\d+)([a-f])$", lambda m: f"{m[1]} {_LATIN_FR[m[2]]}", art_no) if lang == "fr" else art_no
        header = f"{display} — Article {shown}" + (f"{sep}{title}" if title else "")
        paras = [d for d in art.find_all("div", recursive=False) if _PARA_ID.match(str(d.get("id") or ""))]
        if paras:
            parts: list[tuple[str | None, str]] = [(str(int(str(d["id"]).split(".")[1])), clean(d.get_text(" "))) for d in paras]
        elif art.find("span", class_="no-parag"):
            parts = _consolidated_paragraphs(art, tdiv)
        else:
            body = [c for c in art.find_all(recursive=False)
                    if not {"oj-ti-art", "title-article-norm"} & set(c.get("class") or []) and c is not tdiv]
            parts = [(None, clean(" ".join(c.get_text(" ") for c in body)))]
        for p, full_text in parts:
            if not full_text:
                continue
            ref = f"{label} Art. {art_no}" + (f"({p})" if p else "")
            base_id = f"{doc}.{lang}.art{art_no}" + (f".{p}" if p else "")
            windows = split_long(full_text)
            for w, text in enumerate(windows, 1):
                rows.append(
                    _base(doc, lang, sha, celex)
                    | {
                        "chunk_id": base_id + (f".w{w}" if len(windows) > 1 else ""),
                        "kind": "article",
                        "article": _number(art_no),  # Art. 4a -> 4: the label is in "ref" and "chunk_id"
                        "paragraph": _number(p) if p else None,
                        "ref": ref,
                        "article_ref": f"{label} Art. {art_no}",
                        "title": title,
                        "chapter": chapter,
                        "header": header,
                        "text": text,
                    }
                )

    for rct in soup.find_all("div", id=re.compile(r"^rct_\d+$")) if "recital" in kinds else []:
        n = int(str(rct["id"])[4:])
        cells = rct.find_all("td")
        full_text = clean(cells[-1].get_text(" ")) if cells else clean(rct.get_text(" "))
        word = "Considérant" if lang == "fr" else "Recital"
        windows = split_long(full_text)
        for w, text in enumerate(windows, 1):
            rows.append(
                _base(doc, lang, sha, celex)
                | {
                    "chunk_id": f"{doc}.{lang}.rct{n}" + (f".w{w}" if len(windows) > 1 else ""),
                    "kind": "recital",
                    "article": None,
                    "paragraph": None,
                    "ref": f"{label} Recital {n}",
                    "article_ref": f"{label} Recital {n}",
                    "title": "",
                    "chapter": "",
                    "header": f"{display} — {word} {n}",
                    "text": text,
                }
            )

    heading = {"oj-doc-ti", "title-annex-1", "title-annex-2"}  # Official Journal / consolidated layout
    for anx in soup.find_all("div", id=re.compile(r"^anx_[IVXLC]+$")) if "annex" in kinds else []:
        roman = anx["id"][4:]
        heads = [clean(p.get_text(" ")) for p in anx.find_all("p", class_=list(heading))]
        title = heads[1] if len(heads) > 1 else ""
        blocks = [clean(c.get_text(" ")) for c in anx.find_all(recursive=False) if not heading & set(c.get("class") or [])]
        pieces = [p for b in blocks if b for p in split_long(b, ANNEX_WINDOW_CHARS)]
        windows = _pack(pieces, ANNEX_WINDOW_CHARS)
        word = "Annexe" if lang == "fr" else "Annex"
        for i, text in enumerate(windows, 1):
            rows.append(
                _base(doc, lang, sha, celex)
                | {
                    "chunk_id": f"{doc}.{lang}.anx{roman}.{i}",
                    "kind": "annex",
                    "article": None,
                    "paragraph": i,
                    "ref": f"{label} Annex {roman}",
                    "article_ref": f"{label} Annex {roman}",
                    "title": title,
                    "chapter": "",
                    "header": f"{display} — {word} {roman}" + (f": {title}" if title else ""),
                    "text": text,
                }
            )
    return rows
