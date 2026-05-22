# Mnemosyne

![Mnemosyne logo](/assets/logo.png)


Local-first AI memory layer for your AI applications; it simply uses Obsidian vaults.

Mnemosyne is a lightweight Python tool for ingesting Obsidian-style markdown notes into a local vault and searching them using a simple text-memory engine. Built by Crafted - we-crafted.com

## Features

- Configure a local Obsidian vault path
- Save markdown notes into the vault from a file, stdin, or CLI string
- Ingest vault markdown files and build an in-memory note graph
- Search notes by text content with ranked results

## Install

Recommended: use a Python virtual environment.

```bash
cd /path/to/mnemosyne
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

This installs the `mnemosyne` console script.

## CLI Usage

### Initialize a vault

Set the vault directory where markdown notes are stored.

```bash
mnemosyne init /path/to/obsidian-vault
```

### Ingest notes

Ingest all markdown files from the configured vault into memory.

```bash
mnemosyne ingest
```

### Ingest a markdown file into the vault

Save a markdown file into the configured vault and ingest it.

```bash
mnemosyne ingest --file /tmp/note.md
```

If you want the vault note to use the source filename automatically, omit the note name and the CLI will derive it from the file path.

```bash
mnemosyne ingest --file /tmp/note.md
```

### Ingest markdown content directly

Save markdown text into the vault from the command line.

```bash
mnemosyne ingest note-name --content "# Hello\nThis is a note."
```

### Ingest markdown from stdin

```bash
cat /tmp/note.md | mnemosyne ingest note-name --stdin
```

### Search notes

Search the ingested vault for matching text.

```bash
mnemosyne search hello
```

## Using Mnemosyne in your AI application

Use the package API to import the project, ingest vault notes, and search from Python.

```python
from mnemosyne.core.config import Config
from mnemosyne.core.vault import Vault
from mnemosyne.ingest.ingest import IngestedVault
from mnemosyne.retrieval.search import MemoryEngine

# load or configure the vault
config = Config()
vault_path = config.get_vault()
if not vault_path:
    config.set_vault("/path/to/obsidian-vault")
    vault_path = config.get_vault()

vault = Vault(vault_path)

# example LLM response containing markdown content to save
llm_response = {
    "title": "Project kickoff notes",
    "markdown": "# Project kickoff\n\nToday we defined the product scope, target audience, and next milestones."
}

note_name = llm_response["title"].lower().replace(" ", "-")
vault.save_note(note_name, llm_response["markdown"])

# ingest the updated vault into memory
ingested = IngestedVault(vault).run()
print(f"Ingested {len(ingested.notes)} notes")

# perform a search from the AI application
engine = MemoryEngine(vault)
query = "product scope"
results = engine.search(query)
for note in results:
    print(note["path"])
    print(note["content"])
```

## How it works

### Configuration

- `mnemosyne/core/config.py`
- Stores the vault path in `~/.mnemosyne/config.yaml`
- Provides `Config.set_vault(path)` and `Config.get_vault()`

### Vault handling

- `mnemosyne/core/vault.py`
- `Vault.scan()` walks the vault directory recursively and reads `.md` files
- `Vault.iter_notes()` yields note dictionaries with `path` and `content`
- `Vault.save_note()` saves markdown content to the vault and creates directories as needed

### Ingestion

- `mnemosyne/ingest/ingest.py`
- `IngestedVault.run()` iterates all vault notes and stores them in `self.notes`
- `IngestedVault._index_links()` extracts Obsidian-style `[[link]]` references into `self.graph`

### Search

- `mnemosyne/retrieval/search.py`
- `MemoryEngine.search(query)` performs a case-insensitive substring search over note content
- Results are ranked by occurrence count and returned with a context snippet

### CLI entry point

- `mnemosyne/cli/main.py`
- Supports commands: `init`, `ingest`, and `search`
- Loads the vault path from config and runs the matching action

## Example workflow

```bash
mnemosyne init ~/Notes/my-obsidian-vault
mnemosyne ingest --file ~/Downloads/new-note.md
mnemosyne search Obsidian
```

## Notes

- The current search engine is a simple in-memory text matcher.
- Ingestion builds a basic link graph but does not persist the graph or index yet.
- This repository is currently a scaffold for a local Obsidian memory layer.

## Next improvements

- Persist ingest index to disk
- Add fuzzy matching and vector search
- Index note metadata and frontmatter
- Support note deletion and vault synchronization
- Improve `[[link]]` resolution and backlink graph construction

## Author

Seyhun Akyurek — Crafted — we-crafted.com

## License

This project is licensed under the [MIT License](LICENSE).
