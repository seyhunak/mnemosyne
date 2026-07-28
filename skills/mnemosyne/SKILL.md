---
name: mnemosyne
description: Local-first AI memory layer using Obsidian vaults. Save, search, and link markdown notes with BM25 full-text retrieval for persistent cross-session memory.
metadata:
  author: "Seyhun Akyurek"
  version: "0.2.0"
---

# Mnemosyne

Persistent memory for AI agents, stored as plain markdown in an Obsidian-compatible vault. Retrieval is BM25 full-text search over a SQLite index. The markdown files are the source of truth; the index is a cache that rebuilds itself.

## When to Use

Use this skill when:
- The user says "remember this", "save to memory", "store this note", "recall", or "search my notes"
- You are about to answer something that may depend on a previous session — **search first**
- You learn a durable fact: a decision, a preference, a credential location, an architecture choice
- Building or operating an agent that needs memory across runs
- Working with markdown notes that use `[[wiki-links]]`

Do **not** use it for transient working state that only matters inside the current task.

## Prerequisites

```bash
cd /path/to/mnemosyne
python3 -m venv .venv && source .venv/bin/activate
pip install -e .

mnemosyne init ~/memory     # one-time; writes ~/.mnemosyne/config.yaml
```

Verify with `mnemosyne doctor`.

## Preferred: MCP tools

If the host supports MCP, register the server once and use the tools directly instead of shelling out:

```bash
claude mcp add mnemosyne -- mnemosyne mcp
```

| Tool | Use it to |
|------|-----------|
| `memory_search` | Find relevant notes. **Call before answering anything that might rely on past context.** |
| `memory_save` | Persist a finding. `append: true` adds to an existing note. |
| `memory_get` | Read a note in full when the search snippet isn't enough. |
| `memory_list` | Orient yourself in an unfamiliar vault. |
| `memory_links` | Traverse related memory via wiki-links and backlinks. |
| `memory_tags` | Discover what topics exist. |
| `memory_delete` | Remove a note — confirm with the user first. |
| `memory_stats` | Vault health: counts, orphans, broken links. |

## CLI

```bash
mnemosyne init /path/to/vault                     # one-time setup
mnemosyne ingest                                  # sync index with the vault
mnemosyne ingest my-note --content "# Title\n..."  # write inline, then index
mnemosyne ingest --file /path/to/note.md          # copy a file in, then index
cat file.md | mnemosyne ingest my-note --stdin    # pipe in
mnemosyne search "query"                          # ranked search
mnemosyne show my-note                            # print a note
mnemosyne list --tag infra                        # browse
mnemosyne links my-note                           # links + backlinks
mnemosyne tags                                    # all tags with counts
mnemosyne stats                                   # vault statistics
mnemosyne doctor                                  # diagnose problems
mnemosyne rm my-note --yes                        # delete
```

Add `--json` to any command for parseable output — prefer it when you need to act on the result. `--vault <path>` overrides the configured vault. Both work before or after the subcommand.

### Search syntax

| Form | Meaning |
|------|---------|
| `rate limit` | both terms must appear |
| `"rate limit"` | exact phrase |
| `throt*` | prefix match |
| `tag:infra` | restrict to a tag |
| `path:research/` | restrict to a path fragment |
| `-draft` | exclude a term |
| `--raw` | pass the query to SQLite FTS5 verbatim (`OR`, `NEAR`, …) |

Results are ranked by BM25 with title matches weighted above body matches. `score` is normalized so the best hit in each result set is `1.0`.

## Python API

```python
from mnemosyne import MemoryEngine

memory = MemoryEngine("~/memory")

# Save — tags become YAML frontmatter
memory.save("research/rate-limits",
            "Rate limit is 1000 req/min. See [[api-design]].",
            tags=["infra"])

# Search — list of dicts with path, title, tags, score, snippet
for hit in memory.search("rate limit", limit=5):
    print(hit["path"], hit["score"], hit["snippet"])

# Recall — one prompt-ready string, budgeted by characters
context = memory.recall("rate limit", limit=3, max_chars=4000)

memory.get("research/rate-limits")   # full Note object
memory.list(tag="infra")             # browse
memory.links("research/rate-limits") # {"links": [...], "backlinks": [...]}
memory.stats()                       # counts, orphans, broken links
memory.delete("research/rate-limits")
```

`MemoryEngine` re-syncs before every read, so notes written by Obsidian or another process are searchable immediately. No manual ingest step is needed from Python.

## Note Format

Plain `.md` files. Frontmatter and tags are optional but improve retrieval:

```markdown
---
title: Rate Limiting Strategy
tags:
  - infra
  - api
---

# Rate Limiting Strategy

The API allows 1000 requests per minute, enforced with a token bucket. #architecture

Related: [[api-design]], [[deployment-notes]]
```

- **Frontmatter** — `title` overrides the H1; `tags` is a list or a comma-separated string
- **Inline tags** — `#tag` and `#nested/tag`; tags inside code blocks are ignored
- **Wiki-links** — `[[note]]`, `[[note#heading]]`, `[[note|alias]]`; targets resolve loosely by basename, so `[[API Design]]` finds `api-design.md`

## Workflow

1. **Search before answering.** `memory_search` / `mnemosyne search` — cheap, and prevents contradicting a past decision.
2. **Save durable findings** with a descriptive path (`research/`, `decisions/`, `people/`) so the vault stays navigable.
3. **Link related notes** with `[[wiki-links]]` — backlinks make memory traversable later.
4. **Tag** for filtering: `tag:infra` narrows search sharply in a large vault.

## Behavior Notes

- Note names are resolved against the vault root — `../` is rejected, not silently escaped
- Writes are atomic (write-then-rename), so a crash cannot truncate an existing note
- The index at `~/.mnemosyne/index.db` is a cache; deleting it is safe and costs one re-sync
- Sync is incremental: unchanged notes cost one `stat()` call each
- If SQLite lacks FTS5, search silently falls back to substring scanning — `mnemosyne doctor` reports which is active
- Config: `~/.mnemosyne/config.yaml`. Override with `MNEMOSYNE_HOME`, `MNEMOSYNE_VAULT`, `MNEMOSYNE_INDEX`
