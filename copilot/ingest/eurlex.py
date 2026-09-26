"""Fetch EU regulations from the Publications Office (Cellar) and parse them into citable chunks.

EUR-Lex's HTML endpoint answers scripts with a bot challenge; the Cellar content-negotiation
endpoint serves the same official XHTML. One chunk per article paragraph, recital, or annex
window, each carrying a language-independent reference such as "GDPR Art. 17(1)".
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
# doc key -> (CELEX number, canonical reference label)
DOCS = {"gdpr": ("32016R0679", "GDPR"), "aiact": ("32024R1689", "AI Act")}
LANGS = {"en": "eng", "fr": "fra"}
DISPLAY = {("gdpr", "fr"): "RGPD", ("aiact", "fr"): "Règlement IA", ("gdpr", "en"): "GDPR", ("aiact", "en"): "AI Act"}
ANNEX_WINDOW_CHARS = 1200
MAX_CHUNK_CHARS = 2000  # longer article paragraphs (e.g. definition lists) are split at point boundaries

_PARA_ID = re.compile(r"^\d{3}\.\d{3}$")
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


def fetch(doc: str, lang: str, client: httpx.Client) -> tuple[bytes, str]:
    celex = DOCS[doc][0]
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
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", " ", text).strip()


def _chapter(node) -> str:
    for anc in node.parents:
        cid = anc.get("id") if hasattr(anc, "get") else None
        if cid and re.fullmatch(r"cpt_[IVXLC]+", cid):
            title = anc.find(id=f"{cid}.tit_1")
            return f"{cid.replace('cpt_', 'Chapter ')}: {clean(title.get_text(' '))}" if title else cid
    return ""


def _base(doc: str, lang: str, sha: str) -> dict:
    return {"doc": doc, "lang": lang, "source_sha256": sha}


def parse(html: str | bytes, doc: str, lang: str, sha: str = "") -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    label, display = DOCS[doc][1], DISPLAY[(doc, lang)]
    rows: list[dict] = []

    for art in soup.find_all("div", id=re.compile(r"^art_\d+$")):
        n = int(str(art["id"])[4:])
        tdiv = art.find(id=f"art_{n}.tit_1")
        title = clean(tdiv.get_text(" ")) if tdiv else ""
        chapter = _chapter(art)
        sep = " : " if lang == "fr" else ": "
        header = f"{display} — Article {n}" + (f"{sep}{title}" if title else "")
        paras = [d for d in art.find_all("div", recursive=False) if _PARA_ID.match(str(d.get("id") or ""))]
        if paras:
            parts: list[tuple[int | None, str]] = [(int(str(d["id"]).split(".")[1]), clean(d.get_text(" "))) for d in paras]
        else:
            body = [c for c in art.find_all(recursive=False) if "oj-ti-art" not in (c.get("class") or []) and c is not tdiv]
            parts = [(None, clean(" ".join(c.get_text(" ") for c in body)))]
        for p, full_text in parts:
            if not full_text:
                continue
            ref = f"{label} Art. {n}" + (f"({p})" if p else "")
            base_id = f"{doc}.{lang}.art{n}" + (f".{p}" if p else "")
            windows = split_long(full_text)
            for w, text in enumerate(windows, 1):
                rows.append(
                    _base(doc, lang, sha)
                    | {
                        "chunk_id": base_id + (f".w{w}" if len(windows) > 1 else ""),
                        "kind": "article",
                        "article": n,
                        "paragraph": p,
                        "ref": ref,
                        "article_ref": f"{label} Art. {n}",
                        "title": title,
                        "chapter": chapter,
                        "header": header,
                        "text": text,
                    }
                )

    for rct in soup.find_all("div", id=re.compile(r"^rct_\d+$")):
        n = int(str(rct["id"])[4:])
        cells = rct.find_all("td")
        full_text = clean(cells[-1].get_text(" ")) if cells else clean(rct.get_text(" "))
        word = "Considérant" if lang == "fr" else "Recital"
        windows = split_long(full_text)
        for w, text in enumerate(windows, 1):
            rows.append(
                _base(doc, lang, sha)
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

    for anx in soup.find_all("div", id=re.compile(r"^anx_[IVXLC]+$")):
        roman = anx["id"][4:]
        heads = [clean(p.get_text(" ")) for p in anx.find_all("p", class_="oj-doc-ti")]
        title = heads[1] if len(heads) > 1 else ""
        blocks = [clean(c.get_text(" ")) for c in anx.find_all(recursive=False) if "oj-doc-ti" not in (c.get("class") or [])]
        pieces = [p for b in blocks if b for p in split_long(b, ANNEX_WINDOW_CHARS)]
        windows = _pack(pieces, ANNEX_WINDOW_CHARS)
        word = "Annexe" if lang == "fr" else "Annex"
        for i, text in enumerate(windows, 1):
            rows.append(
                _base(doc, lang, sha)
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
