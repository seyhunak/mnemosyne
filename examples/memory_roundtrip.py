#!/usr/bin/env python3
"""Exercise Mnemosyne's three core operations: store, retrieve, search.

    python examples/memory_roundtrip.py

Exits 0 if every check passes, 1 otherwise — usable as a smoke test in CI or
after an install.

This deliberately takes **no vault argument**. It writes, overwrites and deletes
notes, and its assertions assume an otherwise-empty vault, so pointing it at a
real one would both corrupt data and report spurious failures. The vault is
always a fresh temp directory, and the index is in-memory, so a run cannot touch
``~/.mnemosyne`` either.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from mnemosyne import MemoryEngine

# ---------------------------------------------------------------- test harness

PASSED: list[str] = []
FAILED: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> bool:
    """Record one assertion. Returns the condition so callers can branch on it."""
    (PASSED if condition else FAILED).append(label)
    mark = "\033[32m✓\033[0m" if condition else "\033[31m✗\033[0m"
    print(f"  {mark} {label}" + (f"  \033[2m{detail}\033[0m" if detail else ""))
    return condition


def section(title: str) -> None:
    print(f"\n\033[1m{title}\033[0m")


# ------------------------------------------------------------------- fixtures

NOTES = [
    (
        "research/rate-limits",
        "# Rate Limiting\n\n"
        "The public API allows 1000 requests per minute, enforced with a token\n"
        "bucket. Bursts up to 50 are tolerated.\n\n"
        "Related: [[api-design]]\n",
        ["infra", "api"],
    ),
    (
        "research/api-design",
        "# API Design\n\n"
        "REST with cursor pagination. Errors follow RFC 7807 problem+json.\n"
        "Throttling is described in [[rate-limits]].\n",
        ["api"],
    ),
    (
        "decisions/adr-001-postgres",
        "# ADR-001: Use PostgreSQL\n\n"
        "Chosen over MongoDB for transactional integrity and mature tooling.\n"
        "Accepted 2026-03-11.\n",
        ["database", "decision"],
    ),
    (
        "people/ada",
        "# Ada\n\n"
        "Prefers async written updates over meetings. Owns the deploy pipeline.\n",
        ["team"],
    ),
]


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="mnemosyne-demo-") as tmp:
        vault_root = Path(tmp)
        print(f"\033[1mMnemosyne round-trip\033[0m\nvault: {vault_root}")

        # An in-memory index keeps this run isolated from ~/.mnemosyne/index.db.
        with MemoryEngine(vault_root, ":memory:") as memory:
            run_store(memory)
            run_retrieve(memory)
            run_search(memory)
            run_links_and_tags(memory)
            run_update_and_delete(memory)

    section("Summary")
    print(f"  {len(PASSED)} passed, {len(FAILED)} failed")
    for label in FAILED:
        print(f"    \033[31mFAILED\033[0m  {label}")

    return 1 if FAILED else 0


# ----------------------------------------------------------------------- store


def run_store(memory: MemoryEngine) -> None:
    section("STORE")

    for name, body, tags in NOTES:
        saved = memory.save(name, body, tags=tags)
        check(
            f"save {name}",
            saved["path"] == f"{name}.md",
            f"tags={saved['tags']}",
        )

    on_disk = sorted(p.name for p in Path(memory.vault.root).rglob("*.md"))
    check("all notes written to disk", len(on_disk) == len(NOTES), f"{on_disk}")

    check(
        "tags became YAML frontmatter",
        memory.get("research/rate-limits").raw.startswith("---"),
    )

    # A note name is untrusted when it comes from an LLM tool call.
    try:
        memory.save("../escaped", "should never be written")
        check("path traversal rejected", False, "no exception raised")
    except Exception as exc:
        check("path traversal rejected", True, type(exc).__name__)


# -------------------------------------------------------------------- retrieve


def run_retrieve(memory: MemoryEngine) -> None:
    section("RETRIEVE")

    note = memory.get("research/rate-limits")
    check("title parsed", note.title == "Rate Limiting", repr(note.title))
    check("tags parsed", set(note.tags) == {"infra", "api"}, str(note.tags))
    check("body content intact", "token" in note.raw and "1000" in note.raw)
    check("wiki-link extracted", [x.target for x in note.links] == ["api-design"])

    listed = memory.list(limit=100)
    check("list returns every note", len(listed) == len(NOTES), f"{len(listed)} notes")

    tagged = memory.list(tag="api")
    check(
        "list filters by tag",
        {n["path"] for n in tagged}
        == {"research/rate-limits.md", "research/api-design.md"},
        f"{len(tagged)} notes tagged #api",
    )

    try:
        memory.get("does-not-exist")
        check("missing note raises", False, "no exception raised")
    except Exception as exc:
        check("missing note raises", True, type(exc).__name__)


# ---------------------------------------------------------------------- search


def paths(results: list[dict]) -> list[str]:
    return [r["path"] for r in results]


def run_search(memory: MemoryEngine) -> None:
    section("SEARCH")

    hits = memory.search("token bucket")
    check("finds the right note", paths(hits) == ["research/rate-limits.md"],
          f"score={hits[0]['score'] if hits else '—'}")

    check("snippet is populated", bool(hits and hits[0]["snippet"].strip()))
    check("top score normalized to 1.0", bool(hits) and hits[0]["score"] == 1.0)

    check("implicit AND intersects, not unions",
          set(paths(memory.search("cursor pagination")))
          <= set(paths(memory.search("pagination"))))

    check("exact phrase narrows the result set",
          len(memory.search('"cursor pagination"')) <= len(memory.search("cursor pagination")))

    check("prefix match", paths(memory.search("throttl*")) != [])

    check("tag: filter", all("api" in r["tags"] for r in memory.search("design tag:api")))

    check("path: filter",
          all("decisions/" in p for p in paths(memory.search("postgres path:decisions/"))))

    excluded = set(paths(memory.search("api -pagination")))
    check("negation excludes", "research/api-design.md" not in excluded, f"{len(excluded)} hits")

    check("case insensitive",
          paths(memory.search("POSTGRESQL")) == paths(memory.search("postgresql")))

    check("scores descend",
          all(a["score"] >= b["score"] for a, b in zip(hits, hits[1:], strict=False)))

    check("no matches returns empty list", memory.search("zzzz-nonexistent") == [])

    # Junk that would otherwise reach SQLite as FTS5 syntax and raise.
    for hostile in ['"', "((", "AND", "-", "'; DROP TABLE notes;--", "🚀 pagination"]:
        try:
            memory.search(hostile)
            ok = True
        except Exception:
            ok = False
        check(f"survives hostile query {hostile!r}", ok)

    check("emoji does not zero out the query",
          paths(memory.search("🚀 pagination")) == paths(memory.search("pagination")))

    # recall() — the prompt-ready form agents actually use.
    context = memory.recall("token bucket")
    check("recall returns a context block",
          "research/rate-limits.md" in context and "token" in context.lower())
    check("recall respects its budget", 0 < len(memory.recall("api", max_chars=200)) <= 200)
    check("recall is empty when nothing matches", memory.recall("zzzz-nonexistent") == "")


# ------------------------------------------------------------ links, tags, stats


def run_links_and_tags(memory: MemoryEngine) -> None:
    section("LINKS & TAGS")

    links = memory.links("research/rate-limits.md")
    check("outbound link resolved",
          [x["resolved"] for x in links["links"]] == ["research/api-design.md"])
    check("backlink found",
          [b["path"] for b in links["backlinks"]] == ["research/api-design.md"])

    tags = {t["tag"]: t["count"] for t in memory.tags()}
    check("tag counts aggregate", tags.get("api") == 2, str(tags))

    stats = memory.stats()
    check("stats counts notes", stats["notes"] == len(NOTES), f"{stats['notes']} notes")
    check("stats reports FTS5", isinstance(stats["fts5"], bool), f"fts5={stats['fts5']}")


# ----------------------------------------------------------- update and delete


def run_update_and_delete(memory: MemoryEngine) -> None:
    section("UPDATE & DELETE")

    memory.save("research/rate-limits", "Now mentions kubernetes autoscaling.")
    check("edit is searchable immediately",
          paths(memory.search("kubernetes autoscaling")) == ["research/rate-limits.md"])
    check("old content no longer matches", memory.search("token bucket") == [])

    memory.save("research/rate-limits", "Appended paragraph about quotas.", append=True)
    note = memory.get("research/rate-limits")
    check("append preserves prior content",
          "kubernetes" in note.raw and "quotas" in note.raw)

    memory.delete("people/ada")
    check("delete removes from search", memory.search("async written updates") == [])
    check("delete removes from disk",
          not (Path(memory.vault.root) / "people" / "ada.md").exists())
    check("delete removes from list",
          "people/ada.md" not in {n["path"] for n in memory.list(limit=100)})


if __name__ == "__main__":
    sys.exit(main())
