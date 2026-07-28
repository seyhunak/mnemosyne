"""Persistent SQLite index over the vault.

Design notes:

* The index is a **cache**, never the source of truth. The markdown files own the
  data; deleting ``index.db`` costs exactly one re-sync.
* FTS5 is used as an *external content* table (``content='notes'``), so note bodies
  are stored once. Triggers keep the two in step.
* Sync is incremental: a note is re-parsed only when its ``(mtime, size)`` differs
  from what was indexed. A full re-parse of an unchanged vault is one cheap
  ``stat()`` per file.
* If the interpreter's SQLite was built without FTS5, the index still works —
  ``search`` degrades to a ``LIKE`` scan over the same tables. Check
  :attr:`Index.fts_available` to know which path is live.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core.note import Note
from ..core.vault import Vault
from . import query as query_mod

SCHEMA_VERSION = 1

_BASE_SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    id          INTEGER PRIMARY KEY,
    path        TEXT    NOT NULL UNIQUE,
    abs_path    TEXT    NOT NULL DEFAULT '',
    title       TEXT    NOT NULL DEFAULT '',
    tags        TEXT    NOT NULL DEFAULT '',
    body        TEXT    NOT NULL DEFAULT '',
    frontmatter TEXT    NOT NULL DEFAULT '{}',
    mtime       REAL    NOT NULL DEFAULT 0,
    size        INTEGER NOT NULL DEFAULT 0,
    sha1        TEXT    NOT NULL DEFAULT '',
    indexed_at  REAL    NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS tags (
    note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    tag     TEXT    NOT NULL,
    PRIMARY KEY (note_id, tag)
);
CREATE INDEX IF NOT EXISTS tags_tag ON tags(tag);

CREATE TABLE IF NOT EXISTS links (
    source_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    target    TEXT    NOT NULL,
    norm      TEXT    NOT NULL,
    heading   TEXT,
    alias     TEXT
);
CREATE INDEX IF NOT EXISTS links_source ON links(source_id);
CREATE INDEX IF NOT EXISTS links_norm ON links(norm);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""

_FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
    title, tags, body,
    content='notes',
    content_rowid='id',
    tokenize='unicode61 remove_diacritics 2'
);

CREATE TRIGGER IF NOT EXISTS notes_ai AFTER INSERT ON notes BEGIN
    INSERT INTO notes_fts(rowid, title, tags, body)
    VALUES (new.id, new.title, new.tags, new.body);
END;

CREATE TRIGGER IF NOT EXISTS notes_ad AFTER DELETE ON notes BEGIN
    INSERT INTO notes_fts(notes_fts, rowid, title, tags, body)
    VALUES ('delete', old.id, old.title, old.tags, old.body);
END;

CREATE TRIGGER IF NOT EXISTS notes_au AFTER UPDATE ON notes BEGIN
    INSERT INTO notes_fts(notes_fts, rowid, title, tags, body)
    VALUES ('delete', old.id, old.title, old.tags, old.body);
    INSERT INTO notes_fts(rowid, title, tags, body)
    VALUES (new.id, new.title, new.tags, new.body);
END;
"""

# Field weights for bm25(): a title hit outranks a tag hit, which outranks a body hit.
_BM25_WEIGHTS = (10.0, 6.0, 1.0)


@dataclass
class SyncStats:
    """Outcome of an :meth:`Index.sync` run."""

    added: int = 0
    updated: int = 0
    removed: int = 0
    unchanged: int = 0
    duration: float = 0.0
    errors: list[str] = field(default_factory=list)

    @property
    def changed(self) -> int:
        return self.added + self.updated + self.removed

    @property
    def total(self) -> int:
        return self.added + self.updated + self.unchanged

    def to_dict(self) -> dict[str, Any]:
        return {
            "added": self.added,
            "updated": self.updated,
            "removed": self.removed,
            "unchanged": self.unchanged,
            "total": self.total,
            "duration": round(self.duration, 4),
            "errors": list(self.errors),
        }

    def __str__(self) -> str:
        return (
            f"{self.total} notes indexed "
            f"(+{self.added} new, ~{self.updated} updated, -{self.removed} removed, "
            f"={self.unchanged} unchanged) in {self.duration:.2f}s"
        )


def normalize_link(target: str) -> str:
    """Normalize a wiki-link target so ``[[API Design]]`` matches ``api-design.md``.

    Lower-cases, drops the extension and any directory prefix, and treats spaces,
    underscores and hyphens as equivalent — matching how Obsidian resolves links
    loosely by basename.
    """
    text = target.strip().lower()
    text = text.rsplit("/", 1)[-1]

    for suffix in (".md", ".markdown", ".mdx"):
        if text.endswith(suffix):
            text = text[: -len(suffix)]
            break

    return "".join("-" if ch in " _-" else ch for ch in text).strip("-")


def fts5_available(conn: sqlite3.Connection | None = None) -> bool:
    """Whether this interpreter's SQLite was compiled with FTS5."""
    own = conn is None
    conn = conn or sqlite3.connect(":memory:")
    try:
        conn.execute("CREATE VIRTUAL TABLE __fts5_probe USING fts5(x)")
        conn.execute("DROP TABLE __fts5_probe")
        return True
    except sqlite3.Error:
        return False
    finally:
        if own:
            conn.close()


class Index:
    """A SQLite full-text index over one vault."""

    def __init__(self, vault: Vault, path: str | os.PathLike[str] | None = None):
        self.vault = vault
        self.path = Path(path).expanduser() if path is not None else Path(":memory:")

        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)

        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA synchronous = NORMAL")

        self.fts_available = fts5_available(self.conn)
        self._create_schema()

    # ------------------------------------------------------------- lifecycle

    def _create_schema(self) -> None:
        with self.conn:
            self.conn.executescript(_BASE_SCHEMA)
            if self.fts_available:
                self.conn.executescript(_FTS_SCHEMA)

            self.conn.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )
            self.conn.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES ('vault_path', ?)",
                (str(self.vault.root),),
            )

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> Index:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def reset(self) -> None:
        """Drop every indexed row. The next :meth:`sync` rebuilds from scratch."""
        with self.conn:
            self.conn.execute("DELETE FROM notes")
            if self.fts_available:
                self.conn.execute("INSERT INTO notes_fts(notes_fts) VALUES('rebuild')")

    # ------------------------------------------------------------------ sync

    def sync(self, *, force: bool = False) -> SyncStats:
        """Bring the index in line with the vault.

        Args:
            force: Re-parse every note even when ``(mtime, size)`` is unchanged.
        """
        started = time.time()
        stats = SyncStats()

        known: dict[str, tuple[float, int]] = {
            row["path"]: (row["mtime"], row["size"])
            for row in self.conn.execute("SELECT path, mtime, size FROM notes")
        }
        seen: set[str] = set()

        for abs_path in self.vault.iter_paths():
            try:
                rel = self.vault.relpath(abs_path)
                stat = abs_path.stat()
            except (OSError, ValueError) as exc:
                stats.errors.append(f"{abs_path}: {exc}")
                continue

            seen.add(rel)
            fingerprint = (stat.st_mtime, stat.st_size)

            if not force and known.get(rel) == fingerprint:
                stats.unchanged += 1
                continue

            try:
                note = self.vault._read_path(abs_path)
            except OSError as exc:
                stats.errors.append(f"{rel}: {exc}")
                continue

            existed = rel in known
            self.upsert(note)

            if existed:
                stats.updated += 1
            else:
                stats.added += 1

        for stale in known.keys() - seen:
            self.remove(stale)
            stats.removed += 1

        stats.duration = time.time() - started

        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES ('last_sync', ?)",
                (str(time.time()),),
            )

        return stats

    def upsert(self, note: Note) -> int:
        """Insert or replace a single note. Returns its row id."""
        payload = (
            note.title,
            note.abs_path,
            " ".join(note.tags),
            note.body,
            json.dumps(note.frontmatter, default=str, ensure_ascii=False),
            note.mtime,
            note.size,
            note.sha1,
            time.time(),
        )

        with self.conn:
            row = self.conn.execute(
                "SELECT id FROM notes WHERE path = ?", (note.path,)
            ).fetchone()

            if row:
                note_id = row["id"]
                self.conn.execute(
                    """UPDATE notes SET title=?, abs_path=?, tags=?, body=?, frontmatter=?,
                                        mtime=?, size=?, sha1=?, indexed_at=?
                       WHERE id=?""",
                    (*payload, note_id),
                )
                self.conn.execute("DELETE FROM tags WHERE note_id = ?", (note_id,))
                self.conn.execute("DELETE FROM links WHERE source_id = ?", (note_id,))
            else:
                cursor = self.conn.execute(
                    """INSERT INTO notes(path, title, abs_path, tags, body, frontmatter,
                                         mtime, size, sha1, indexed_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (note.path, *payload),
                )
                note_id = int(cursor.lastrowid)

            if note.tags:
                self.conn.executemany(
                    "INSERT OR IGNORE INTO tags(note_id, tag) VALUES (?, ?)",
                    [(note_id, tag) for tag in note.tags],
                )

            if note.links:
                self.conn.executemany(
                    "INSERT INTO links(source_id, target, norm, heading, alias) VALUES (?,?,?,?,?)",
                    [
                        (note_id, link.target, normalize_link(link.target),
                         link.heading, link.alias)
                        for link in note.links
                    ],
                )

        return note_id

    def remove(self, path: str) -> bool:
        """Drop a note from the index by vault-relative path."""
        with self.conn:
            cursor = self.conn.execute("DELETE FROM notes WHERE path = ?", (path,))
        return cursor.rowcount > 0

    # ---------------------------------------------------------------- search

    def search(self, text: str, *, limit: int = 10, offset: int = 0, raw: bool = False,
               tags: Iterable[str] = (), snippet_tokens: int = 40,
               highlight: tuple[str, str] = ("", "")) -> list[dict[str, Any]]:
        """Full-text search. Returns result dicts ordered best-first."""
        parsed = query_mod.parse(text, raw=raw)
        parsed.tags.extend(tag.lower().lstrip("#") for tag in tags)

        if parsed.is_empty:
            return []

        results: list[dict[str, Any]] | None = None

        if self.fts_available and parsed.has_match:
            try:
                results = self._search_fts(parsed, limit, offset, snippet_tokens, highlight)
            except sqlite3.OperationalError:
                # Malformed MATCH expression — fall back to the LIKE scan rather
                # than failing the caller's query outright.
                results = None

        if results is None:
            results = self._search_like(parsed, limit, offset, snippet_tokens, highlight)

        return _normalize_scores(results)

    def _filters(self, parsed: query_mod.ParsedQuery) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []

        for tag in parsed.tags:
            clauses.append("n.id IN (SELECT note_id FROM tags WHERE tag = ?)")
            params.append(tag)

        for fragment in parsed.paths:
            clauses.append("n.path LIKE ?")
            params.append(f"%{fragment}%")

        return (" AND " + " AND ".join(clauses) if clauses else ""), params

    def _search_fts(self, parsed: query_mod.ParsedQuery, limit: int, offset: int,
                    snippet_tokens: int, highlight: tuple[str, str]) -> list[dict[str, Any]]:
        filter_sql, filter_params = self._filters(parsed)
        open_tag, close_tag = highlight

        sql = f"""
            SELECT n.id, n.path, n.abs_path, n.title, n.tags, n.mtime, n.size,
                   snippet(notes_fts, 2, ?, ?, ' … ', ?) AS snip,
                   bm25(notes_fts, ?, ?, ?) AS bm25_score
            FROM notes_fts
            JOIN notes n ON n.id = notes_fts.rowid
            WHERE notes_fts MATCH ?{filter_sql}
            ORDER BY bm25_score
            LIMIT ? OFFSET ?
        """
        params = [
            open_tag, close_tag, max(8, snippet_tokens),
            *_BM25_WEIGHTS,
            parsed.match,
            *filter_params,
            limit, offset,
        ]

        rows = self.conn.execute(sql, params).fetchall()
        # bm25() is negative and ascending-better; flip it so callers see "higher is better".
        return [self._row_to_result(row, score=-float(row["bm25_score"])) for row in rows]

    def _search_like(self, parsed: query_mod.ParsedQuery, limit: int, offset: int,
                     snippet_tokens: int, highlight: tuple[str, str]) -> list[dict[str, Any]]:
        """Fallback path: no FTS5, or an FTS expression SQLite rejected."""
        filter_sql, filter_params = self._filters(parsed)
        needle = parsed.raw_text.strip().strip('"')

        clauses = ["1 = 1"]
        params: list[Any] = []

        if needle:
            clauses = ["(n.body LIKE ? OR n.title LIKE ? OR n.path LIKE ?)"]
            like = f"%{needle}%"
            params = [like, like, like]

        sql = f"""
            SELECT n.id, n.path, n.abs_path, n.title, n.tags, n.mtime, n.size, n.body
            FROM notes n
            WHERE {' AND '.join(clauses)}{filter_sql}
        """
        rows = self.conn.execute(sql, [*params, *filter_params]).fetchall()

        results = []
        for row in rows:
            body = row["body"] or ""
            score = float(body.lower().count(needle.lower())) if needle else 0.0
            results.append(self._row_to_result(
                row,
                score=score,
                snippet=_window(body, needle, snippet_tokens * 8, highlight),
            ))

        results.sort(key=lambda item: (-item["score"], item["path"]))
        return results[offset:offset + limit]

    def _row_to_result(self, row: sqlite3.Row, *, score: float,
                       snippet: str | None = None) -> dict[str, Any]:
        text = snippet if snippet is not None else (row["snip"] or "")

        return {
            "path": row["path"],
            "abs_path": row["abs_path"],
            "title": row["title"],
            "tags": row["tags"].split() if row["tags"] else [],
            # ``score`` is normalized to 1.0 for the best hit in each result set by
            # :func:`_normalize_scores`. Raw BM25 magnitudes are corpus-dependent and
            # collapse toward zero in small vaults, so they are useless to display —
            # ``raw_score`` keeps them for callers doing their own ranking.
            "score": round(score, 4),
            "raw_score": score,
            "snippet": text,
            # ``content`` and ``context`` are aliases kept so code written against
            # the 0.1 README (which documented ``context``) keeps working.
            "content": text,
            "context": text,
            "mtime": row["mtime"],
            "size": row["size"],
        }

    # ----------------------------------------------------------------- reads

    def get(self, path: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT * FROM notes WHERE path = ?", (path,)
        ).fetchone()
        return dict(row) if row else None

    def list_notes(self, *, limit: int = 100, offset: int = 0,
                   tag: str | None = None, sort: str = "path") -> list[dict[str, Any]]:
        order = {"path": "n.path ASC", "recent": "n.mtime DESC",
                 "title": "n.title ASC"}.get(sort, "n.path ASC")

        if tag:
            sql = f"""SELECT n.path, n.title, n.tags, n.mtime, n.size FROM notes n
                      JOIN tags t ON t.note_id = n.id AND t.tag = ?
                      ORDER BY {order} LIMIT ? OFFSET ?"""
            params: list[Any] = [tag.lower().lstrip("#"), limit, offset]
        else:
            sql = f"""SELECT n.path, n.title, n.tags, n.mtime, n.size FROM notes n
                      ORDER BY {order} LIMIT ? OFFSET ?"""
            params = [limit, offset]

        return [
            {**dict(row), "tags": row["tags"].split() if row["tags"] else []}
            for row in self.conn.execute(sql, params)
        ]

    def links_from(self, path: str) -> list[dict[str, Any]]:
        """Outbound wiki-links, with ``resolved`` set when the target exists."""
        rows = self.conn.execute(
            """SELECT l.target, l.norm, l.heading, l.alias
               FROM links l JOIN notes n ON n.id = l.source_id
               WHERE n.path = ? ORDER BY l.rowid""",
            (path,),
        ).fetchall()

        results = []
        for row in rows:
            resolved = self._resolve_norm(row["norm"])
            results.append({
                "target": row["target"],
                "heading": row["heading"],
                "alias": row["alias"],
                "resolved": resolved,
            })

        return results

    def backlinks(self, path: str) -> list[dict[str, Any]]:
        """Notes that link *to* ``path``."""
        note = self.get(path)
        norm = normalize_link(note["path"] if note else path)

        rows = self.conn.execute(
            """SELECT DISTINCT n.path, n.title, l.alias
               FROM links l JOIN notes n ON n.id = l.source_id
               WHERE l.norm = ? ORDER BY n.path""",
            (norm,),
        ).fetchall()

        return [dict(row) for row in rows]

    def _norm_map(self) -> dict[str, str]:
        """``{normalized-basename: vault-path}`` for every indexed note."""
        return {
            normalize_link(row["path"]): row["path"]
            for row in self.conn.execute("SELECT path FROM notes ORDER BY path DESC")
        }

    def _resolve_norm(self, norm: str) -> str | None:
        return self._norm_map().get(norm)

    def graph(self) -> dict[str, list[str]]:
        """Legacy shape: ``{source_path: [target, ...]}``."""
        graph: dict[str, list[str]] = {}
        for row in self.conn.execute(
            """SELECT n.path AS source, l.target FROM links l
               JOIN notes n ON n.id = l.source_id ORDER BY n.path, l.rowid"""
        ):
            graph.setdefault(row["source"], []).append(row["target"])
        return graph

    def all_tags(self) -> list[dict[str, Any]]:
        return [
            {"tag": row["tag"], "count": row["count"]}
            for row in self.conn.execute(
                "SELECT tag, COUNT(*) AS count FROM tags GROUP BY tag ORDER BY count DESC, tag"
            )
        ]

    def stats(self) -> dict[str, Any]:
        def scalar(sql: str) -> int:
            return int(self.conn.execute(sql).fetchone()[0] or 0)

        last_sync = self.conn.execute(
            "SELECT value FROM meta WHERE key = 'last_sync'"
        ).fetchone()

        # A note is an orphan when nothing links to it. Normalization happens in
        # Python because SQLite cannot express :func:`normalize_link`.
        linked = {row["norm"] for row in self.conn.execute("SELECT DISTINCT norm FROM links")}
        orphans = sum(1 for norm in self._norm_map() if norm not in linked)

        broken = sum(
            1 for row in self.conn.execute("SELECT DISTINCT norm FROM links")
            if row["norm"] not in self._norm_map()
        )

        return {
            "vault": str(self.vault.root),
            "index": str(self.path),
            "notes": scalar("SELECT COUNT(*) FROM notes"),
            "tags": scalar("SELECT COUNT(DISTINCT tag) FROM tags"),
            "links": scalar("SELECT COUNT(*) FROM links"),
            "bytes": scalar("SELECT COALESCE(SUM(size), 0) FROM notes"),
            "orphans": orphans,
            "broken_links": broken,
            "fts5": self.fts_available,
            "last_sync": float(last_sync["value"]) if last_sync else None,
            "schema_version": SCHEMA_VERSION,
        }


def _normalize_scores(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rescale scores so the best hit is 1.0 and the rest are proportional.

    Results are already ordered; this only makes the numbers legible.
    """
    best = max((result["raw_score"] for result in results), default=0.0)

    for result in results:
        result["score"] = round(result["raw_score"] / best, 4) if best > 0 else 0.0

    return results


def _window(text: str, needle: str, width: int, highlight: tuple[str, str]) -> str:
    """Extract a context window around the first occurrence of ``needle``."""
    if not text:
        return ""
    if not needle:
        return text[:width]

    idx = text.lower().find(needle.lower())
    if idx == -1:
        return text[:width]

    start = max(0, idx - width // 2)
    end = min(len(text), idx + width // 2)
    snippet = text[start:end]

    open_tag, close_tag = highlight
    if open_tag or close_tag:
        local = snippet.lower().find(needle.lower())
        if local != -1:
            snippet = (snippet[:local] + open_tag + snippet[local:local + len(needle)]
                       + close_tag + snippet[local + len(needle):])

    prefix = "… " if start > 0 else ""
    suffix = " …" if end < len(text) else ""
    return prefix + snippet + suffix
