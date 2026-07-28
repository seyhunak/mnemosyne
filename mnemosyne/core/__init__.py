"""Core domain: config, vault, note parsing, errors."""

from .config import Config
from .errors import (
    MnemosyneError,
    NoteNotFound,
    QueryError,
    UnsafePath,
    VaultNotConfigured,
    VaultNotFound,
)
from .note import Note, WikiLink, parse_note
from .vault import Vault

__all__ = [
    "Config", "Note", "WikiLink", "parse_note", "Vault",
    "MnemosyneError", "NoteNotFound", "QueryError", "UnsafePath",
    "VaultNotConfigured", "VaultNotFound",
]
