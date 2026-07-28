"""Shared fixtures.

Every test runs against a throwaway vault and an in-memory index, and every test
gets ``MNEMOSYNE_HOME`` pointed at a tmpdir so nothing touches the developer's real
``~/.mnemosyne``.
"""

from __future__ import annotations

import pytest

from mnemosyne.core.vault import Vault
from mnemosyne.retrieval.search import MemoryEngine

NOTES = {
    "research/rate-limits.md": (
        "---\n"
        "title: Rate Limits\n"
        "tags:\n"
        "  - infra\n"
        "  - api\n"
        "---\n\n"
        "# Rate Limits\n\n"
        "Our API rate limit is 1000 requests per minute. Throttling uses a token bucket.\n\n"
        "Related: [[api-design]] and [[missing-note]].\n"
    ),
    "api-design.md": (
        "# API Design\n\n"
        "REST with cursor pagination. #architecture\n\n"
        "Back to [[rate-limits]].\n"
    ),
    "journal/2026-01-04.md": (
        "# Standup\n\n"
        "Discussed deployment. Nothing about throttling here. #journal\n"
    ),
}


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Keep config and index writes inside the test's tmpdir."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("MNEMOSYNE_HOME", str(home))
    monkeypatch.delenv("MNEMOSYNE_VAULT", raising=False)
    monkeypatch.delenv("MNEMOSYNE_INDEX", raising=False)
    return home


@pytest.fixture
def vault_path(tmp_path):
    root = tmp_path / "vault"
    for rel, body in NOTES.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    return root


@pytest.fixture
def vault(vault_path):
    return Vault(vault_path)


@pytest.fixture
def engine(vault):
    with MemoryEngine(vault, ":memory:") as memory:
        memory.sync()
        yield memory
