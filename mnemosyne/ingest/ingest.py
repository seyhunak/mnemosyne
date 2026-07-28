"""Ingest: bring the persistent index in line with the vault.

:class:`IngestedVault` keeps the 0.1 call shape (``IngestedVault(vault).run()``
exposing ``.notes`` and ``.graph``) because that is what the README, the skill, and
any existing embedder call. It is now a thin wrapper over the SQLite index rather
than a throwaway in-memory dict — the work it does persists.
"""

from __future__ import annotations

import os
from typing import Any

from ..core.config import Config
from ..core.vault import Vault
from ..index.sqlite_index import Index, SyncStats


class IngestedVault:
    """Index every note in a vault and expose the resulting link graph.

    Args:
        vault: The vault to ingest.
        index_path: Index location. ``None`` uses the configured path, so a run
            here is visible to a later ``mnemosyne search``.
        force: Re-parse notes even when unchanged since the last run.
    """

    def __init__(self, vault: Vault, index_path: str | os.PathLike[str] | None = None, *,
                 force: bool = False):
        self.vault = vault
        self.force = force
        self.index = Index(vault, index_path if index_path is not None else Config().index_path())

        self.stats: SyncStats = SyncStats()
        self.notes: list[dict[str, Any]] = []
        self.graph: dict[str, list[str]] = {}

    def run(self) -> IngestedVault:
        """Sync the index, then populate :attr:`notes` and :attr:`graph`."""
        self.stats = self.index.sync(force=self.force)

        self.notes = self.index.list_notes(limit=10_000_000)
        self.graph = self.index.graph()

        return self

    def close(self) -> None:
        self.index.close()

    def __enter__(self) -> IngestedVault:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def __len__(self) -> int:
        return len(self.notes)
