"""The vault: a directory of markdown files, and the only filesystem boundary.

Every path that enters the vault is resolved against the vault root and rejected if
it escapes — a note name is untrusted input when it arrives from an LLM tool call.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Iterator
from pathlib import Path

from .errors import NoteNotFound, UnsafePath, VaultNotFound
from .note import Note, parse_note

#: Directory names skipped during a scan. ``.obsidian`` holds vault config, not notes.
DEFAULT_EXCLUDES = frozenset({
    ".git", ".obsidian", ".trash", ".venv", "venv", "node_modules",
    "__pycache__", ".mnemosyne",
})

MARKDOWN_SUFFIXES = (".md", ".markdown", ".mdx")


class Vault:
    """A directory of ``.md`` files.

    Args:
        path: Vault root. ``~`` is expanded.
        excludes: Directory names to skip, replacing :data:`DEFAULT_EXCLUDES`.
        create: Create the root directory if it is missing.
    """

    def __init__(self, path: str | os.PathLike[str], *, excludes: Iterable[str] | None = None,
                 create: bool = False):
        self.root = Path(path).expanduser().resolve()
        self.excludes = frozenset(excludes) if excludes is not None else DEFAULT_EXCLUDES

        if create:
            self.root.mkdir(parents=True, exist_ok=True)

    # Kept as ``path`` for backwards compatibility with the 0.1 API.
    @property
    def path(self) -> str:
        return str(self.root)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Vault({str(self.root)!r})"

    def exists(self) -> bool:
        return self.root.is_dir()

    def require(self) -> None:
        """Raise if the vault root is missing."""
        if not self.root.is_dir():
            raise VaultNotFound(f"Vault directory does not exist: {self.root}")

    # ---------------------------------------------------------------- paths

    def resolve(self, name: str | os.PathLike[str]) -> Path:
        """Resolve a note name to an absolute path inside the vault.

        Appends ``.md`` when no markdown suffix is present. Raises
        :class:`UnsafePath` for absolute paths or ``..`` traversal that would land
        outside the vault root.
        """
        raw = str(name).strip()
        if not raw:
            raise UnsafePath("Note name must not be empty.")

        candidate = Path(raw)
        if candidate.is_absolute():
            # Absolute paths are allowed only if they already point inside the vault.
            resolved = candidate.resolve()
        else:
            resolved = (self.root / candidate).resolve()

        if resolved.suffix.lower() not in MARKDOWN_SUFFIXES:
            resolved = resolved.with_name(resolved.name + ".md")

        if resolved != self.root and self.root not in resolved.parents:
            raise UnsafePath(f"Note path escapes the vault root: {name}")

        return resolved

    def relpath(self, abs_path: str | os.PathLike[str]) -> str:
        """Vault-relative, POSIX-separated path — the stable note identity."""
        return Path(abs_path).resolve().relative_to(self.root).as_posix()

    # ---------------------------------------------------------------- reads

    def iter_paths(self) -> Iterator[Path]:
        """Yield every markdown file in the vault, skipping excluded directories."""
        if not self.root.is_dir():
            return

        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames if d not in self.excludes and not d.startswith(".")]

            for filename in sorted(filenames):
                if filename.lower().endswith(MARKDOWN_SUFFIXES):
                    yield Path(dirpath) / filename

    def read(self, name: str | os.PathLike[str]) -> Note:
        """Read and parse a single note. Raises :class:`NoteNotFound` if absent."""
        abs_path = self.resolve(name)
        if not abs_path.is_file():
            raise NoteNotFound(f"Note not found: {name}")

        return self._read_path(abs_path)

    def _read_path(self, abs_path: Path) -> Note:
        stat = abs_path.stat()
        content = abs_path.read_text(encoding="utf-8", errors="replace")

        return parse_note(
            self.relpath(abs_path),
            content,
            abs_path=str(abs_path),
            mtime=stat.st_mtime,
            size=stat.st_size,
        )

    def iter_notes(self) -> Iterator[Note]:
        """Stream parsed notes. Unreadable files are skipped rather than fatal.

        Unlike the 0.1 implementation this is genuinely lazy — it does not
        materialize the whole vault before yielding the first note.
        """
        for abs_path in self.iter_paths():
            try:
                yield self._read_path(abs_path)
            except OSError:
                continue

    def scan(self) -> list[dict]:
        """Legacy 0.1 API: every note as ``{"path", "content"}`` with absolute paths."""
        return [{"path": note.abs_path, "content": note.raw} for note in self.iter_notes()]

    def list_notes(self) -> list[str]:
        """Vault-relative paths of every note, sorted."""
        return sorted(self.relpath(p) for p in self.iter_paths())

    # --------------------------------------------------------------- writes

    def save_note(self, note_name: str, content: str, *, append: bool = False) -> str:
        """Write ``content`` to ``note_name`` and return the absolute path.

        Parent directories are created. ``append`` adds to an existing note
        (separated by a blank line) instead of overwriting it.
        """
        abs_path = self.resolve(note_name)
        abs_path.parent.mkdir(parents=True, exist_ok=True)

        if append and abs_path.exists():
            existing = abs_path.read_text(encoding="utf-8", errors="replace")
            content = existing.rstrip("\n") + "\n\n" + content

        if not content.endswith("\n"):
            content += "\n"

        # Write-then-rename so a crash mid-write cannot truncate an existing note.
        tmp_path = abs_path.with_name(abs_path.name + ".mnemosyne-tmp")
        tmp_path.write_text(content, encoding="utf-8")
        os.replace(tmp_path, abs_path)

        return str(abs_path)

    def delete_note(self, note_name: str) -> str:
        """Delete a note and return the absolute path that was removed."""
        abs_path = self.resolve(note_name)
        if not abs_path.is_file():
            raise NoteNotFound(f"Note not found: {note_name}")

        abs_path.unlink()
        return str(abs_path)
