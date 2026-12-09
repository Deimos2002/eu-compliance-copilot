"""Parquet storage for the chunk and embedding layers, written and read through DuckDB.

Writes are atomic (temp file + rename) so the API, which may start while the ingestion job is
writing to the shared volume, never reads a half-written file.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import duckdb

COLUMNS = [
    ("chunk_id", "VARCHAR"),
    ("doc", "VARCHAR"),
    ("lang", "VARCHAR"),
    ("kind", "VARCHAR"),
    ("article", "INTEGER"),
    ("paragraph", "INTEGER"),
    ("ref", "VARCHAR"),
    ("article_ref", "VARCHAR"),
    ("title", "VARCHAR"),
    ("chapter", "VARCHAR"),
    ("header", "VARCHAR"),
    ("text", "VARCHAR"),
    ("source_sha256", "VARCHAR"),
    ("source_celex", "VARCHAR"),  # the text a chunk was read from, e.g. a consolidated version "02024R1689-20260727"
]
EMB_KEY_COLUMNS = ["chunk_id", "lang", "text_sha", "model"]


def _copy_atomic(con: duckdb.DuckDBPyConnection, query: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    con.execute(f"COPY ({query}) TO '{tmp.as_posix()}' (FORMAT parquet)")
    os.replace(tmp, path)


def write_chunks(rows: list[dict], path: Path) -> None:
    con = duckdb.connect()
    con.execute("CREATE TABLE chunks (" + ", ".join(f"{n} {t}" for n, t in COLUMNS) + ")")
    names = [n for n, _ in COLUMNS]
    con.executemany(
        f"INSERT INTO chunks VALUES ({', '.join('?' for _ in names)})",
        [[r.get(n) for n in names] for r in rows],
    )
    _copy_atomic(con, "SELECT * FROM chunks ORDER BY doc, lang, chunk_id", path)


def load_vectors(con: duckdb.DuckDBPyConnection, table: str, rows: list[tuple], columns: list[str], dim: int) -> None:
    """Bulk-load rows whose last field is a vector into ``table`` (text columns + ``vec FLOAT[dim]``).

    Goes through a temporary TSV read by DuckDB's native reader: binding Python lists of
    floats as parameters (or executemany) is orders of magnitude slower on this path.
    """
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "rows.tsv"
        with path.open("w", encoding="utf-8", newline="") as f:
            f.write("\t".join(columns + ["vec"]) + "\n")
            for *fields, vec in rows:
                f.write("\t".join(str(x) for x in fields) + "\t" + json.dumps(vec, separators=(",", ":")) + "\n")
        spec = ", ".join(f"'{c}': 'VARCHAR'" for c in columns + ["vec"])
        con.execute(
            f"CREATE TABLE {table} AS SELECT {', '.join(columns)}, vec::FLOAT[{dim}] AS vec "
            f"FROM read_csv('{path.as_posix()}', delim='\t', header=true, quote='', columns={{{spec}}})"
        )


def existing_embedding_keys(path: Path) -> set[tuple[str, str, str, str]]:
    """(chunk_id, lang, text_sha, model) already embedded in ``path`` (empty if absent)."""
    if not path.exists():
        return set()
    return set(duckdb.sql(f"SELECT {', '.join(EMB_KEY_COLUMNS)} FROM read_parquet('{path.as_posix()}')").fetchall())


def write_embeddings(
    new_rows: list[tuple[str, str, str, str, list[float]]],
    path: Path,
    dim: int,
    keep_keys: set[tuple[str, str, str, str]] | None = None,
) -> None:
    """Write embeddings: ``new_rows`` (chunk_id, lang, text_sha, model, vector) plus, when
    ``keep_keys`` is given, the rows of the existing file whose key is in it (incremental update)."""
    con = duckdb.connect()
    load_vectors(con, "new", new_rows, EMB_KEY_COLUMNS, dim)
    query = "SELECT * FROM new"
    if keep_keys and path.exists():
        with tempfile.TemporaryDirectory() as tmp:
            keys = Path(tmp) / "keys.tsv"
            keys.write_text("\t".join(EMB_KEY_COLUMNS) + "\n" + "\n".join("\t".join(k) for k in keep_keys) + "\n", encoding="utf-8")
            spec = ", ".join(f"'{c}': 'VARCHAR'" for c in EMB_KEY_COLUMNS)
            con.execute(f"CREATE TABLE keys AS SELECT * FROM read_csv('{keys.as_posix()}', delim='\t', header=true, quote='', columns={{{spec}}})")
        con.execute(
            f"CREATE TABLE kept AS SELECT e.chunk_id, e.lang, e.text_sha, e.model, e.vec::FLOAT[{dim}] AS vec "
            f"FROM read_parquet('{path.as_posix()}') e JOIN keys USING ({', '.join(EMB_KEY_COLUMNS)})"
        )
        query = "SELECT * FROM kept UNION ALL SELECT * FROM new"
    _copy_atomic(con, f"SELECT * FROM ({query}) ORDER BY chunk_id", path)


def read_chunks(path: Path) -> list[dict]:
    rel = duckdb.sql(f"SELECT * FROM read_parquet('{path.as_posix()}')")
    cols = rel.columns
    return [dict(zip(cols, row, strict=True)) for row in rel.fetchall()]
