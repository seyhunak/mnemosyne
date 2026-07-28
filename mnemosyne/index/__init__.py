"""Persistent SQLite/FTS5 index over a vault."""

from .sqlite_index import Index, SyncStats, fts5_available, normalize_link

__all__ = ["Index", "SyncStats", "fts5_available", "normalize_link"]
