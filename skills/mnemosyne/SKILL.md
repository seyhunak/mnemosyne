---
name: mnemosyne
description: Local-first AI memory layer using Obsidian vaults. Store, ingest, and search markdown notes with wiki-style links for persistent cross-session memory.
metadata:
  author: "Seyhun Akyurek"
  version: "0.1.0"
---

# Mnemosyne

A local-first AI memory layer that uses Obsidian vaults as its storage backend. Gives AI applications persistent memory across sessions via plain markdown files on disk.

## When to Use

Use this skill when:
- The user wants to save information for later retrieval across sessions
- Building or operating an AI agent that needs persistent memory
- Storing research findings, decisions, or context in a searchable knowledge base
- Working with markdown notes that use `[[wiki-style links]]`
- The user says "remember this", "save to memory", "store this note", "recall", or "search my notes"

## Prerequisites

Mnemosyne must be installed locally:

```bash
cd /path/to/mnemosyne
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

The CLI entry point is `mnemosyne`.

## Core Concepts

- **Vault**: A directory of `.md` markdown files (Obsidian-compatible)
- **Ingest**: Indexing vault notes into memory for search
- **Search**: Case-insensitive substring search with ranked results and context snippets
- **Wiki-links**: `[[note-name]]` syntax for linking notes, extracted into a graph on ingest

## CLI Commands

### Initialize a vault

```bash
mnemosyne init /path/to/vault
```

Sets the vault directory in `~/.mnemosyne/config.yaml`. Only needs to be run once.

### Ingest notes

```bash
mnemosyne ingest
```

Scans the vault, indexes all `.md` files, and extracts `[[wiki-link]]` references.

### Ingest a single file

```bash
mnemosyne ingest --file /path/to/note.md
```

Saves a file to the vault, then ingests it.

### Ingest inline content

```bash
mnemosyne ingest my-note --content "# Title\n\nContent here"
```

Writes inline markdown to the vault, then ingests.

### Ingest from stdin

```bash
cat file.md | mnemosyne ingest my-note --stdin
```

### Search notes

```bash
mnemosyne search "query term"
```

Returns up to 10 ranked results with context snippets (~900 chars around each match).

## Python API

```python
from mnemosyne.core.config import Config
from mnemosyne.core.vault import Vault
from mnemosyne.ingest.ingest import IngestedVault
from mnemosyne.retrieval.search import MemoryEngine

# Configure vault path
config = Config()
config.set_vault("/path/to/vault")

# Write a note
vault = Vault(config.get_vault())
vault.save_note("my-note", "# Title\nContent here")

# Ingest and index
ingested = IngestedVault(vault).run()
print(f"Ingested {len(ingested.notes)} notes")

# Search
engine = MemoryEngine(vault)
results = engine.search("query term")
for r in results:
    print(f"{r['path']} (score={r['score']}): {r['context']}")
```

## Typical Agent Workflow

1. **Initialize** the vault once: `mnemosyne init ~/memory`
2. **Save** important findings as notes: `mnemosyne ingest discovery --content "..."`
3. **Search** for relevant context before answering: `mnemosyne search "topic"`
4. **Link** related notes using `[[wiki-link]]` syntax for graph connections

## File Format

Notes are plain `.md` files. Use standard markdown with optional `[[wiki-links]]`:

```markdown
# Research Session 2026-06-17

Findings from the API analysis:

- Endpoint returns paginated results
- Rate limit is 100 req/min

Related: [[api-design-notes]], [[rate-limiting-strategy]]
```

## Notes

- Search is in-memory substring matching (no fuzzy/vector search yet)
- The ingest index is not persisted to disk — re-run `mnemosyne ingest` after restart
- Vault path is stored in `~/.mnemosyne/config.yaml`
- Zero external dependencies beyond `pyyaml`
