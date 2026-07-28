"""Configuration: where the vault lives and where the index is cached.

Home directory resolution, in precedence order:

1. ``MNEMOSYNE_HOME`` environment variable
2. ``~/.mnemosyne``

Vault resolution, in precedence order:

1. explicit argument passed by the caller
2. ``MNEMOSYNE_VAULT`` environment variable
3. ``vault_path`` in ``$MNEMOSYNE_HOME/config.yaml``

The environment override exists so a single machine can run several agents against
separate vaults without them fighting over one config file.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

from .errors import VaultNotConfigured

DEFAULT_HOME = "~/.mnemosyne"


def home_dir() -> Path:
    return Path(os.environ.get("MNEMOSYNE_HOME", DEFAULT_HOME)).expanduser()


# Module-level names kept for backwards compatibility with 0.1. They snapshot the
# environment at import time; prefer :func:`home_dir` / ``Config.path`` in new code.
CONFIG_DIR = str(home_dir())
CONFIG_PATH = str(home_dir() / "config.yaml")

DEFAULTS: dict[str, Any] = {
    "vault_path": None,
    "index_path": None,      # defaults to <home>/index.db
    "search_limit": 10,
    "snippet_tokens": 40,
    "auto_sync": True,       # re-sync the index before each search
}


class Config:
    """YAML-backed settings file."""

    def __init__(self, path: str | os.PathLike[str] | None = None):
        self.home = Path(path).expanduser().parent if path else home_dir()
        self.path = Path(path).expanduser() if path else self.home / "config.yaml"
        self.data: dict[str, Any] = {}
        self._loaded = False

    # ----------------------------------------------------------------- io

    def load(self) -> dict[str, Any]:
        """Read the config file. A missing or malformed file yields defaults."""
        if not self.path.exists():
            self.data = {}
            self._loaded = True
            return self.data

        try:
            loaded = yaml.safe_load(self.path.read_text(encoding="utf-8"))
        except (yaml.YAMLError, OSError):
            loaded = None

        self.data = loaded if isinstance(loaded, dict) else {}
        self._loaded = True
        return self.data

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            yaml.safe_dump(self.data, default_flow_style=False, sort_keys=True),
            encoding="utf-8",
        )

    def _ensure_loaded(self) -> None:
        if not self._loaded:
            self.load()

    # ------------------------------------------------------------ accessors

    def get(self, key: str, default: Any = None) -> Any:
        self._ensure_loaded()
        if key in self.data:
            return self.data[key]
        return DEFAULTS.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self._ensure_loaded()
        self.data[key] = value
        self.save()

    def as_dict(self) -> dict[str, Any]:
        self._ensure_loaded()
        merged = dict(DEFAULTS)
        merged.update(self.data)
        merged["vault_path"] = self.get_vault()
        merged["index_path"] = str(self.index_path())
        return merged

    # ---------------------------------------------------------------- vault

    def set_vault(self, path: str | os.PathLike[str]) -> str:
        """Persist the vault path, stored absolute so a later ``cd`` cannot break it."""
        resolved = str(Path(path).expanduser().resolve())
        self._ensure_loaded()
        self.data["vault_path"] = resolved
        self.save()
        return resolved

    def get_vault(self) -> str | None:
        env = os.environ.get("MNEMOSYNE_VAULT")
        if env:
            return str(Path(env).expanduser().resolve())

        self.load()
        value = self.data.get("vault_path")
        return str(Path(value).expanduser()) if value else None

    def require_vault(self) -> str:
        """Vault path, or raise :class:`VaultNotConfigured`."""
        vault = self.get_vault()
        if not vault:
            raise VaultNotConfigured()
        return vault

    # ---------------------------------------------------------------- index

    def index_path(self) -> Path:
        """Where the SQLite index lives.

        The index is a derived cache, never the source of truth — deleting it costs
        one re-sync and nothing else.
        """
        env = os.environ.get("MNEMOSYNE_INDEX")
        if env:
            return Path(env).expanduser()

        configured = self.get("index_path")
        if configured:
            return Path(configured).expanduser()

        return self.home / "index.db"
