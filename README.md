# Mnemosyne

![Mnemosyne — local-first memory for AI agents](assets/hero.gif)

**Local-first AI memory layer. Plain markdown. Obsidian-native. Zero infrastructure.**

Mnemosyne gives AI applications persistent memory across sessions. Notes live as `.md` files on disk — readable by agents, editable in Obsidian, owned by you. Retrieval is BM25-ranked full-text search over a SQLite index that is rebuilt incrementally and can be deleted at any time without losing a byte.

No server. No embedding model. No vendor. One dependency (`pyyaml`).

---

## Quick Start

```bash
git clone https://github.com/seyhunak/mnemosyne.git
cd mnemosyne
python3 -m venv .venv && source .venv/bin/activate
pip install -e .

mnemosyne init ~/my-memory
mnemosyne ingest note --content "# Hello\nThis is my first memory."
mnemosyne search "first memory"
```

## Use as an MCP server

Mnemosyne speaks the Model Context Protocol over stdio, so Claude Code, Claude Desktop, Cursor, and any other MCP client get persistent memory as native tools — no shelling out to the CLI.

```bash
claude mcp add mnemosyne -- mnemosyne mcp
```

Or configure it by hand:

```json
{
  "mcpServers": {
    "mnemosyne": {
      "command": "mnemosyne",
      "args": ["mcp"],
      "env": { "MNEMOSYNE_VAULT": "/Users/you/my-memory" }
    }
  }
}
```

| Tool | Purpose |
|------|---------|
| `memory_search` | Ranked search with `tag:`/`path:` filters, phrases, prefix matching |
| `memory_save` | Write a note (optionally appending, optionally tagged) |
| `memory_get` | Read one note in full |
| `memory_list` | List notes, filtered by tag, sorted by path/recency/title |
| `memory_links` | Outbound `[[wiki-links]]` and backlinks for a note |
| `memory_tags` | Every tag with note counts |
| `memory_delete` | Remove a note |
| `memory_stats` | Note/tag/link counts, orphans, index health |

## Install as an AI Skill

Add Mnemosyne as a skill for any supported agent (OpenCode, Claude Code, Cursor, Copilot, and [60+ more](https://agentskills.io)):

```bash
npx skills add seyhunak/mnemosyne
```

## Features

- **Vault** — a directory of `.md` files; Obsidian-compatible, human-owned
- **Frontmatter & tags** — YAML frontmatter, inline `#tags`, nested `#a/b` tags
- **Wiki-links** — `[[note]]`, `[[note#heading]]`, `[[note|alias]]`, with backlinks and broken-link detection
- **BM25 search** — SQLite FTS5, field-weighted so title hits outrank body hits
- **Query language** — `"exact phrases"`, `prefix*`, `tag:infra`, `path:research/`, `-excluded`
- **Incremental index** — persistent, synced by `(mtime, size)`; unchanged notes cost one `stat()`
- **Safe writes** — atomic write-then-rename; note names are resolved against the vault root, so `../` can't escape
- **Graceful degradation** — no FTS5 in your SQLite build? Search falls back to a `LIKE` scan automatically
- **One dependency** — `pyyaml`; `sqlite3` is stdlib

## CLI

| Command | Description |
|---------|-------------|
| `mnemosyne init <path>` | Set the vault directory (one-time setup) |
| `mnemosyne ingest` | Sync the index with the vault |
| `mnemosyne ingest --file <path>` | Save a file to the vault and index it |
| `mnemosyne ingest <name> --content "..."` | Write inline markdown and index it |
| `cat f.md \| mnemosyne ingest <name> --stdin` | Pipe from stdin |
| `mnemosyne search <query>` | Ranked full-text search |
| `mnemosyne show <name>` | Print one note |
| `mnemosyne list` | List indexed notes |
| `mnemosyne links <name>` | Links and backlinks for a note |
| `mnemosyne tags` | All tags with counts |
| `mnemosyne stats` | Vault and index statistics |
| `mnemosyne doctor` | Diagnose config and index problems |
| `mnemosyne reindex` | Drop and rebuild the index |
| `mnemosyne rm <name>` | Delete a note |
| `mnemosyne mcp` | Run the MCP server over stdio |

Add `--json` to any command for machine-readable output; `--vault <path>` overrides the configured vault. Both work before or after the subcommand.

### Search syntax

```bash
mnemosyne search 'rate limit'            # both terms
mnemosyne search '"rate limit"'          # exact phrase
mnemosyne search 'throt*'                # prefix match
mnemosyne search 'api tag:infra'         # restrict to a tag
mnemosyne search 'api path:research/'    # restrict to a path
mnemosyne search 'api -draft'            # exclude a term
mnemosyne search 'a NEAR(b, 5)' --raw    # raw FTS5 syntax
```

Queries are parsed before they reach SQLite, so pasted text is safe: unbalanced quotes and stray operators are treated as literals rather than syntax errors, and characters the tokenizer cannot index — emoji, arrows, bullets — are ignored instead of silently zeroing out the whole query. `🚀 deploy` returns what `deploy` returns.

### Configuration

| Setting | Default | Override |
|---------|---------|----------|
| Config file | `~/.mnemosyne/config.yaml` | `MNEMOSYNE_HOME` |
| Vault path | from config | `MNEMOSYNE_VAULT`, or `--vault` |
| Index file | `~/.mnemosyne/index.db` | `MNEMOSYNE_INDEX` |

The index is a derived cache. Delete it whenever you like — the next command rebuilds it.

## Use as a Python Memory Layer

```python
from mnemosyne import MemoryEngine

memory = MemoryEngine("~/my-memory")

memory.save("research/rate-limits",
            "Rate limit is 1000 req/min. See [[api-design]].",
            tags=["infra"])

for hit in memory.search("rate limit"):
    print(hit["path"], hit["score"], hit["snippet"])
```

`MemoryEngine` re-syncs before every read, so notes written by Obsidian — or by another process — are searchable immediately.

### `recall()` — the one call agents actually want

```python
context = memory.recall("rate limit", limit=3, max_chars=4000)
```

Returns a single prompt-ready string, budgeted by characters rather than by result count. If even the top hit exceeds the budget it is truncated rather than dropped, so a tight budget still returns your most relevant memory instead of nothing. Empty string only when nothing matches.

### Other operations

```python
memory.get("research/rate-limits")        # full Note (title, tags, links, frontmatter, raw)
memory.list(tag="infra", sort="recent")   # browse
memory.links("research/rate-limits")      # {"links": [...], "backlinks": [...]}
memory.tags()                             # [{"tag": "infra", "count": 3}, ...]
memory.stats()                            # notes, tags, links, orphans, broken links
memory.delete("research/rate-limits")
memory.sync(force=True)                   # re-parse everything
```

Search results carry `path`, `title`, `tags`, `score` (1.0 = best hit), `snippet`, and `raw_score`. The keys `content` and `context` are aliases of `snippet`, kept so code written against the 0.1 docs keeps working.

### Framework integrations

Every example below uses one shared helper. **Never pass raw user text as a note name** — `/` silently creates nested directories, `../` relocates the note elsewhere in the vault, and an all-punctuation message collapses to the parent directory name and overwrites it:

```python
import re
from datetime import date

def note_name(prefix: str, text: str) -> str:
    """Turn arbitrary text into a safe, readable, collision-resistant note name."""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]
    return f"{prefix}/{date.today()}-{slug or 'untitled'}"
```

<details>
<summary><strong>LangChain / LangGraph</strong></summary>

```python
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langchain.agents import AgentExecutor, create_tool_calling_agent
from langchain_core.prompts import ChatPromptTemplate
from mnemosyne import MemoryEngine

memory = MemoryEngine("~/my-memory")

@tool
def save_memory(content: str, title: str) -> str:
    """Save important information to long-term memory."""
    memory.save(note_name("langchain", title), content)
    return f"Saved to memory: {title}"

@tool
def search_memory(query: str) -> str:
    """Search long-term memory for relevant context."""
    return memory.recall(query) or "No memories found."

llm = ChatOpenAI(model="gpt-4o")
prompt = ChatPromptTemplate.from_messages([
    ("system", "You are a helpful assistant with long-term memory. "
               "Use search_memory to recall past context. "
               "Use save_memory to store important findings."),
    ("human", "{input}"),
    ("placeholder", "{agent_scratchpad}"),
])

tools = [save_memory, search_memory]
executor = AgentExecutor(agent=create_tool_calling_agent(llm, tools, prompt), tools=tools)

executor.invoke({"input": "Save: our API rate limit is 1000 req/min"})
executor.invoke({"input": "What's our API rate limit?"})
```

</details>

<details>
<summary><strong>CrewAI</strong></summary>

```python
from crewai import Agent, Task, Crew
from crewai.tools import tool
from mnemosyne import MemoryEngine

memory = MemoryEngine("~/my-memory")

@tool("save_to_memory")
def save_to_memory(title: str, content: str) -> str:
    """Save a finding to long-term memory so later tasks and runs can recall it."""
    saved = memory.save(note_name("crewai", title), content)
    return f"Saved to vault: {saved['path']}"

@tool("recall_from_memory")
def recall_from_memory(query: str) -> str:
    """Search long-term memory for relevant context before starting work."""
    return memory.recall(query) or "No relevant memories found."

researcher = Agent(
    role="Research Analyst",
    goal="Analyze data and save findings for future reference",
    backstory="You save all research findings to persistent memory.",
    tools=[save_to_memory, recall_from_memory],   # without this the agent cannot call them
    verbose=True,
)

task = Task(
    description="""Research the topic. Check memory first with recall_from_memory,
    then save findings with save_to_memory.""",
    agent=researcher,
    expected_output="Research summary saved to memory",
)

Crew(agents=[researcher], tasks=[task], verbose=True).kickoff()
```

</details>

<details>
<summary><strong>Anthropic SDK</strong></summary>

```python
import anthropic
from mnemosyne import MemoryEngine

client = anthropic.Anthropic()
memory = MemoryEngine("~/my-memory")

def chat_with_memory(user_message: str) -> str:
    context = memory.recall(user_message)

    kwargs = {}
    if context:
        kwargs["system"] = f"Context from past sessions:\n{context}"

    response = client.messages.create(
        model="claude-opus-5",
        max_tokens=16000,
        messages=[{"role": "user", "content": user_message}],
        **kwargs,
    )

    if response.stop_reason == "refusal":
        return "The model declined this request."

    # Thinking is on by default, so content[0] is often a ThinkingBlock —
    # indexing it blindly raises AttributeError. Select the text block.
    answer = next(b.text for b in response.content if b.type == "text")

    memory.save(note_name("anthropic", user_message), f"Q: {user_message}\n\nA: {answer}")
    return answer
```

</details>

<details>
<summary><strong>OpenAI SDK</strong></summary>

```python
from openai import OpenAI
from mnemosyne import MemoryEngine

client = OpenAI()
memory = MemoryEngine("~/my-memory")

def chat_with_memory(user_message: str) -> str:
    context = memory.recall(user_message)

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": f"Use this context from past sessions:\n{context}"},
            {"role": "user", "content": user_message},
        ],
    )
    answer = response.choices[0].message.content

    memory.save(note_name("openai", user_message), f"Q: {user_message}\n\nA: {answer}")
    return answer
```

</details>

<details>
<summary><strong>Google Gemini</strong></summary>

```python
import google.generativeai as genai
from mnemosyne import MemoryEngine

genai.configure(api_key="YOUR_API_KEY")
model = genai.GenerativeModel("gemini-2.0-flash")
memory = MemoryEngine("~/my-memory")

def chat_with_memory(user_message: str) -> str:
    context = memory.recall(user_message)
    answer = model.generate_content(
        f"Context from past sessions:\n{context}\n\n{user_message}"
    ).text

    memory.save(note_name("gemini", user_message), f"Q: {user_message}\n\nA: {answer}")
    return answer
```

</details>

<details>
<summary><strong>Ollama / LM Studio</strong></summary>

```python
import requests
from mnemosyne import MemoryEngine

memory = MemoryEngine("~/my-memory")

# LM Studio: http://localhost:1234/v1/chat/completions  (OpenAI-compatible)
ENDPOINT = "http://localhost:11434/api/chat"

def chat_with_memory(user_message: str) -> str:
    context = memory.recall(user_message)

    response = requests.post(ENDPOINT, json={
        "model": "llama3",
        "messages": [
            {"role": "system", "content": f"Context:\n{context}"},
            {"role": "user", "content": user_message},
        ],
        "stream": False,
    })
    answer = response.json()["message"]["content"]

    memory.save(note_name("ollama", user_message), f"Q: {user_message}\n\nA: {answer}")
    return answer
```

</details>

<details>
<summary><strong>Agno / Smolagents</strong></summary>

```python
from agno.agent import Agent
from agno.models.openai import OpenAIChat
from mnemosyne import MemoryEngine

memory = MemoryEngine("~/my-memory")

def save_to_memory(content: str, title: str) -> str:
    memory.save(note_name("agno", title), content)
    return f"Saved: {title}"

def search_memory(query: str) -> str:
    return memory.recall(query) or "No memories found."

agent = Agent(
    model=OpenAIChat(id="gpt-4o"),
    tools=[save_to_memory, search_memory],
    instructions="Use search_memory for context. Use save_to_memory to store findings.",
)

agent.run("Save this finding: our deploy pipeline uses GitHub Actions")
agent.run("What does our deploy pipeline use?")
```

For `smolagents`, the same two functions need its own decorator — `CodeAgent` rejects undecorated callables:

```python
from smolagents import CodeAgent, InferenceClientModel, tool

save_to_memory = tool(save_to_memory)
search_memory = tool(search_memory)

agent = CodeAgent(model=InferenceClientModel(), tools=[save_to_memory, search_memory])
```

</details>

## How It Works

```
   ┌───────────┐   walk + stat    ┌───────────┐   BM25 / FTS5   ┌───────────┐
   │   Vault   │ ───────────────▶ │   Index   │ ──────────────▶ │  Search   │
   │  (*.md)   │   incremental    │ (SQLite)  │   ranked hits   │  recall() │
   └───────────┘                  └───────────┘                 └───────────┘
         │                              ▲                             │
         │  frontmatter · #tags         │  derived cache —            │
         │  [[wiki-links]]              │  safe to delete             │
         └──────────────────────────────┴─────────────────────────────┘
                          markdown files stay the source of truth
```

1. **Vault** walks the directory and parses each note: frontmatter, title, tags, wiki-links
2. **Index** stores notes, tags, and links in SQLite; FTS5 mirrors title/tags/body as an external-content table
3. **Sync** compares `(mtime, size)` per file — unchanged notes are skipped entirely
4. **Search** runs BM25 with field weights (title ≫ tags ≫ body) and returns snippets

## Development

```bash
pip install -e ".[dev]"
pytest                     # full suite
pytest tests/test_mcp.py   # one file
pytest -k backlinks        # one test
ruff check mnemosyne tests
python examples/memory_roundtrip.py   # end-to-end store / retrieve / search check
```

The banner is generated, not hand-drawn — `pip install pillow && python assets/generate_hero.py` re-renders `assets/hero.gif` deterministically from the palette in `assets/logo.png`.

## License

[MIT](LICENSE) — Seyhun Akyurek
