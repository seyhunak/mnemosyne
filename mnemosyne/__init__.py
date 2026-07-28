"""Mnemosyne — a local-first memory layer for AI agents.

Storage is a directory of markdown files. Retrieval is SQLite FTS5. There is no
server, no embedding model, and no vendor: the notes remain readable and editable
without this package.

Quick start::

    from mnemosyne import MemoryEngine

    memory = MemoryEngine("~/my-vault")
    memory.save("api/limits", "Rate limit is 1000 req/min. See [[api-design]].",
                tags=["infra"])

    for hit in memory.search("rate limit"):
        print(hit["path"], hit["score"], hit["snippet"])

    context = memory.recall("rate limit")   # prompt-ready string
"""

__version__ = "0.2.0"

from .core.config import Config
from .core.errors import (
    MnemosyneError,
    NoteNotFound,
    QueryError,
    UnsafePath,
    VaultNotConfigured,
    VaultNotFound,
)
from .core.note import Note, WikiLink, parse_note
from .core.vault import Vault
from .index.sqlite_index import Index, SyncStats
from .ingest.ingest import IngestedVault
from .retrieval.search import MemoryEngine

__all__ = [
    "__version__",
    "MemoryEngine", "Vault", "Index", "Config", "IngestedVault",
    "Note", "WikiLink", "SyncStats", "parse_note",
    "MnemosyneError", "NoteNotFound", "QueryError", "UnsafePath",
    "VaultNotConfigured", "VaultNotFound",
]
