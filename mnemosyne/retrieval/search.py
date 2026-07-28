"""The high-level memory API.

:class:`MemoryEngine` is what embedders and agents talk to. It owns the index
lifecycle so callers never have to think about sync: by default every search
first brings the index up to date (an incremental ``stat()`` pass), which means a
note written by any process — including Obsidian itself — is searchable
immediately.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from typing import Any

from ..core.config import Config
from ..core.errors import MnemosyneError
from ..core.note import Note
from ..core.vault import Vault
from ..index.sqlite_index import Index, SyncStats


class MemoryEngine:
    """Read/write memory over a vault, backed by a persistent SQLite index.

    Args:
        vault: A :class:`~mnemosyne.core.vault.Vault`, or a path to one.
        index_path: Where to keep the index. ``None`` uses the configured
            location; ``":memory:"`` keeps it ephemeral (useful in tests).
        auto_sync: Re-sync before each read. Disable for tight loops over a vault
            you know is not changing.
    """

    def __init__(self, vault: Vault | str | os.PathLike[str],
                 index_path: str | os.PathLike[str] | None = None, *,
                 auto_sync: bool = True, config: Config | None = None):
        self.vault = vault if isinstance(vault, Vault) else Vault(vault)
        self.config = config or Config()
        self.auto_sync = auto_sync

        if index_path is None:
            index_path = self.config.index_path()

        self.index = Index(self.vault, index_path)
        self._synced = False

    # ------------------------------------------------------------- lifecycle

    def close(self) -> None:
        self.index.close()

    def __enter__(self) -> MemoryEngine:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def sync(self, *, force: bool = False) -> SyncStats:
        """Bring the index in line with the vault and return what changed."""
        stats = self.index.sync(force=force)
        self._synced = True
        return stats

    def _ensure_synced(self) -> None:
        if self.auto_sync:
            self.sync()
        elif not self._synced and self.index.stats()["notes"] == 0:
            # Never serve an empty index just because auto-sync was disabled.
            self.sync()

    # ---------------------------------------------------------------- search

    def search(self, query: str, *, limit: int = 10, offset: int = 0,
               tags: Iterable[str] = (), raw: bool = False,
               highlight: tuple[str, str] = ("", ""),
               snippet_tokens: int = 40) -> list[dict[str, Any]]:
        """Ranked full-text search.

        Each result carries ``path``, ``title``, ``tags``, ``score`` and ``snippet``.
        ``content`` and ``context`` are aliases of ``snippet``, retained for
        compatibility with code written against the 0.1 docs.
        """
        self._ensure_synced()

        return self.index.search(
            query,
            limit=limit,
            offset=offset,
            tags=tags,
            raw=raw,
            highlight=highlight,
            snippet_tokens=snippet_tokens,
        )

    def recall(self, query: str, *, limit: int = 3, max_chars: int = 4000) -> str:
        """Search and format the hits as one prompt-ready context block.

        This is the shape agents actually want: a single string to drop into a
        system prompt, truncated to a character budget rather than a result count.
        """
        results = self.search(query, limit=limit)
        if not results:
            return ""

        separator = "\n\n---\n\n"
        blocks: list[str] = []
        used = 0

        for result in results:
            block = f"[{result['path']}]\n{result['snippet']}".strip()

            if used + len(block) > max_chars:
                # Returning nothing because the top hit is a few characters over
                # budget would silently drop the most relevant memory, so the first
                # block is truncated to fit instead. Later blocks are simply dropped
                # — a half-sentence from hit #3 is not worth the tokens.
                if blocks:
                    break

                remaining = max_chars - len("…")
                if remaining <= 0:
                    return ""

                blocks.append(block[:remaining].rstrip() + "…")
                break

            blocks.append(block)
            used += len(block) + len(separator)

        return separator.join(blocks)

    # ----------------------------------------------------------------- write

    def save(self, name: str, content: str, *, tags: Iterable[str] = (),
             append: bool = False) -> dict[str, Any]:
        """Write a note and index it immediately.

        ``tags`` are prepended as YAML frontmatter when the content has none.
        """
        tag_list = [str(tag).lstrip("#") for tag in tags]
        if tag_list and not content.lstrip().startswith("---"):
            front = "---\ntags:\n" + "".join(f"  - {tag}\n" for tag in tag_list) + "---\n\n"
            content = front + content

        abs_path = self.vault.save_note(name, content, append=append)
        note = self.vault.read(abs_path)
        self.index.upsert(note)

        return note.to_dict()

    def delete(self, name: str) -> str:
        """Remove a note from the vault and the index."""
        abs_path = self.vault.delete_note(name)
        self.index.remove(self.vault.relpath(abs_path))
        return abs_path

    # ------------------------------------------------------------------ read

    def get(self, name: str) -> Note:
        """Full note content by name or vault-relative path."""
        return self.vault.read(name)

    def list(self, *, limit: int = 100, offset: int = 0, tag: str | None = None,
             sort: str = "path") -> list[dict[str, Any]]:
        self._ensure_synced()
        return self.index.list_notes(limit=limit, offset=offset, tag=tag, sort=sort)

    def links(self, name: str) -> dict[str, Any]:
        """Outbound links and backlinks for one note."""
        self._ensure_synced()

        path = self._as_relpath(name)
        return {
            "path": path,
            "links": self.index.links_from(path),
            "backlinks": self.index.backlinks(path),
        }

    def tags(self) -> list[dict[str, Any]]:
        self._ensure_synced()
        return self.index.all_tags()

    def stats(self) -> dict[str, Any]:
        self._ensure_synced()
        return self.index.stats()

    def _as_relpath(self, name: str) -> str:
        try:
            return self.vault.relpath(self.vault.resolve(name))
        except (ValueError, MnemosyneError):
            return str(name)
