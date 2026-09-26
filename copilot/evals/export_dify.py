"""Export our chunks as upload files for the Dify baseline's knowledge base.

    python -m copilot.evals.export_dify            # -> results/dify_upload/{gdpr,aiact}_{en,fr}.txt

One file per regulation and language, one chunk per block separated by DELIMITER. In Dify choose
"custom" chunking with that delimiter so Dify indexes exactly our chunks: the comparison then isolates
retrieval and generation from chunking. Every block starts with "[<ref>] <header>" so answers and retrieved
passages can be mapped back to articles.
"""
from __future__ import annotations

from copilot.config import CHUNKS, RESULTS
from copilot.lakehouse import read_chunks

DELIMITER = "====="
OUT = RESULTS / "dify_upload"


def blocks(chunks: list[dict]) -> dict[str, list[str]]:
    files: dict[str, list[str]] = {}
    for c in chunks:
        files.setdefault(f"{c['doc']}_{c['lang']}.txt", []).append(f"[{c['ref']}] {c['header']}\n{c['text'].strip()}")
    return files


def main() -> None:
    chunks = read_chunks(CHUNKS)
    if any(DELIMITER in c["text"] for c in chunks):
        raise SystemExit(f"delimiter {DELIMITER!r} occurs in the corpus; pick another")
    OUT.mkdir(parents=True, exist_ok=True)
    for name, bs in blocks(chunks).items():
        (OUT / name).write_text(f"\n\n{DELIMITER}\n\n".join(bs) + "\n", encoding="utf-8")
        print(f"{name}: {len(bs)} chunks, {(OUT / name).stat().st_size // 1024} KB")
    print(f"-> {OUT}  (Dify: custom chunking, delimiter {DELIMITER}, max chunk length 1000 tokens)")


if __name__ == "__main__":
    main()
