# Mnemosyne

![Mnemosyne logo](/assets/logo.png)

**Local-first AI memory layer. Plain markdown. Obsidian-native. Zero infrastructure.**

Mnemosyne gives AI applications persistent memory across sessions. Notes live as `.md` files on disk — readable by agents, editable in Obsidian, owned by you.

Built by [Crafted](https://we-crafted.com).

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

## Install as AI Skill

Add Mnemosyne as a skill for any supported agent (OpenCode, Claude Code, Cursor, Copilot, and [60+ more](https://agentskills.io)):

```bash
npx skills add seyhunak/mnemosyne
```

The skill teaches agents how to use Mnemosyne for persistent cross-session memory.

## Features

- **Vault** — a directory of `.md` files with `[[wiki-link]]` support
- **Ingest** — index notes into memory, extract link graphs
- **Search** — ranked substring search with context snippets
- **Write** — save notes from files, stdin, or inline content
- **Zero deps** — pure Python, only `pyyaml`

## CLI

| Command | Description |
|---------|-------------|
| `mnemosyne init <path>` | Set vault directory (one-time setup) |
| `mnemosyne ingest` | Ingest all vault notes into memory |
| `mnemosyne ingest --file <path>` | Save a file to vault and ingest |
| `mnemosyne ingest <name> --content "..."` | Write inline markdown and ingest |
| `cat file.md \| mnemosyne ingest <name> --stdin` | Pipe from stdin |
| `mnemosyne search <query>` | Search ingested notes |

Config is stored at `~/.mnemosyne/config.yaml`.

## Use as a Python Memory Layer

```python
from mnemosyne.core.config import Config
from mnemosyne.core.vault import Vault
from mnemosyne.ingest.ingest import IngestedVault
from mnemosyne.retrieval.search import MemoryEngine

config = Config()
config.set_vault("/path/to/vault")
vault = Vault(config.get_vault())
engine = MemoryEngine(vault)
```

### Save and retrieve

```python
# Save
vault.save_note("research/vector-dbs", "# Vector DBs\n\nFindings here.")

# Retrieve
results = engine.search("vector databases")
for r in results:
    print(f"{r['path']} (score={r['score']}): {r['context']}")
```

### Framework integrations

<details>
<summary><strong>LangChain / LangGraph</strong></summary>

```python
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langchain.agents import AgentExecutor, create_tool_calling_agent
from langchain_core.prompts import ChatPromptTemplate

@tool
def save_memory(content: str, title: str) -> str:
    """Save important information to long-term memory."""
    vault.save_note(f"langchain/{title}", content)
    return f"Saved to memory: {title}"

@tool
def search_memory(query: str) -> str:
    """Search long-term memory for relevant context."""
    results = engine.search(query)
    if not results:
        return "No memories found."
    return "\n---\n".join(
        f"[{r['path']}] {r['context']}" for r in results[:3]
    )

llm = ChatOpenAI(model="gpt-4o")
prompt = ChatPromptTemplate.from_messages([
    ("system", "You are a helpful assistant with long-term memory. "
               "Use search_memory to recall past context. "
               "Use save_memory to store important findings."),
    ("human", "{input}"),
    ("placeholder", "{agent_scratchpad}"),
])

agent = create_tool_calling_agent(llm, [save_memory, search_memory], prompt)
executor = AgentExecutor(agent=agent, tools=[save_memory, search_memory])

# Save context
executor.invoke({"input": "Save: our API rate limit is 1000 req/min"})

# Recall context later
executor.invoke({"input": "What's our API rate limit?"})
```

</details>

<details>
<summary><strong>CrewAI</strong></summary>

```python
from crewai import Agent, Task, Crew

def save_to_memory(content: str, note_name: str) -> str:
    vault.save_note(f"crewai/{note_name}", content)
    IngestedVault(vault).run()
    return f"Saved to vault: crewai/{note_name}"

def recall_from_memory(query: str) -> str:
    results = engine.search(query)
    if not results:
        return "No relevant memories found."
    return "\n\n".join(
        f"[{r['path']}]\n{r['context']}" for r in results[:3]
    )

researcher = Agent(
    role="Research Analyst",
    goal="Analyze data and save findings for future reference",
    backstory="You save all research findings to persistent memory.",
    verbose=True,
)

task = Task(
    description="""Research the topic. Check memory first with recall_from_memory,
    then save findings with save_to_memory.""",
    agent=researcher,
    expected_output="Research summary saved to memory",
)

crew = Crew(agents=[researcher], tasks=[task], verbose=True)
crew.kickoff()
```

</details>

<details>
<summary><strong>OpenAI SDK</strong></summary>

```python
from openai import OpenAI

client = OpenAI()

def chat_with_memory(user_message: str) -> str:
    # Retrieve context
    results = engine.search(user_message)
    context = "\n".join(r["context"] for r in results[:3])

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": f"Use this context from past sessions:\n{context}"},
            {"role": "user", "content": user_message},
        ],
    )
    answer = response.choices[0].message.content

    # Save the exchange
    vault.save_note(f"openai/{user_message[:50]}", f"Q: {user_message}\n\nA: {answer}")
    return answer
```

</details>

<details>
<summary><strong>Anthropic SDK</strong></summary>

```python
import anthropic

client = anthropic.Anthropic()

def chat_with_memory(user_message: str) -> str:
    results = engine.search(user_message)
    context = "\n".join(r["context"] for r in results[:3])

    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1024,
        messages=[
            {"role": "user", "content": f"Context from past sessions:\n{context}\n\n{user_message}"},
        ],
    )
    answer = response.content[0].text

    vault.save_note(f"anthropic/{user_message[:50]}", f"Q: {user_message}\n\nA: {answer}")
    return answer
```

</details>

<details>
<summary><strong>Google Gemini</strong></summary>

```python
import google.generativeai as genai

genai.configure(api_key="YOUR_API_KEY")
model = genai.GenerativeModel("gemini-2.0-flash")

def chat_with_memory(user_message: str) -> str:
    results = engine.search(user_message)
    context = "\n".join(r["context"] for r in results[:3])

    response = model.generate_content(
        f"Context from past sessions:\n{context}\n\n{user_message}"
    )
    answer = response.text

    vault.save_note(f"gemini/{user_message[:50]}", f"Q: {user_message}\n\nA: {answer}")
    return answer
```

</details>

<details>
<summary><strong>LM Studio</strong></summary>

```python
import requests

def chat_with_memory(user_message: str) -> str:
    results = engine.search(user_message)
    context = "\n".join(r["context"] for r in results[:3])

    response = requests.post("http://localhost:1234/v1/chat/completions", json={
        "messages": [
            {"role": "system", "content": f"Context:\n{context}"},
            {"role": "user", "content": user_message},
        ],
    })
    answer = response.json()["choices"][0]["message"]["content"]

    vault.save_note(f"lmstudio/{user_message[:50]}", f"Q: {user_message}\n\nA: {answer}")
    return answer
```

</details>

<details>
<summary><strong>Ollama</strong></summary>

```python
import requests

def chat_with_memory(user_message: str) -> str:
    results = engine.search(user_message)
    context = "\n".join(r["context"] for r in results[:3])

    response = requests.post("http://localhost:11434/api/chat", json={
        "model": "llama3",
        "messages": [
            {"role": "system", "content": f"Context:\n{context}"},
            {"role": "user", "content": user_message},
        ],
        "stream": False,
    })
    answer = response.json()["message"]["content"]

    vault.save_note(f"ollama/{user_message[:50]}", f"Q: {user_message}\n\nA: {answer}")
    return answer
```

</details>

<details>
<summary><strong>Agno (formerly Phidata)</strong></summary>

```python
from agno.agent import Agent
from agno.models.openai import OpenChat

def save_to_memory(content: str, title: str) -> str:
    vault.save_note(f"agno/{title}", content)
    return f"Saved: {title}"

def search_memory(query: str) -> str:
    results = engine.search(query)
    return "\n---\n".join(f"[{r['path']}] {r['context']}" for r in results[:3])

agent = Agent(
    model=OpenChat(id="gpt-4o"),
    tools=[save_to_memory, search_memory],
    instructions="Use search_memory for context. Use save_memory to store findings.",
)

agent.run("Save this finding: our deploy pipeline uses GitHub Actions")
agent.run("What does our deploy pipeline use?")
```

</details>

<details>
<summary><strong>Smolagents (HuggingFace)</strong></summary>

```python
from smolagents import CodeAgent, HfEngine

def save_memory(content: str, title: str) -> str:
    vault.save_note(f"smol/{title}", content)
    return f"Saved: {title}"

def search_memory(query: str) -> str:
    results = engine.search(query)
    return "\n".join(f"[{r['path']}] {r['context']}" for r in results[:3])

agent = CodeAgent(
    model=HfEngine("Qwen/Qwen2.5-Coder-32B-Instruct"),
    tools=[save_memory, search_memory],
)

agent.run("Remember that the staging server is at 10.0.1.42")
agent.run("What's the staging server address?")
```

</details>

## How It Works

```
┌──────────┐     ┌──────────┐     ┌──────────┐
│  Vault   │────▶│ Ingest   │────▶│  Search  │
│ (.md)    │     │ (index)  │     │ (query)  │
└──────────┘     └──────────┘     └──────────┘
     │                                   │
     └───── [[wiki-links]] ─────────────┘
```

1. **Vault** scans a directory for `.md` files
2. **Ingest** indexes note content and extracts `[[wiki-link]]` references
3. **Search** performs ranked substring matching with context extraction

## License

[MIT](LICENSE) — Seyhun Akyurek by Crafted we-crafted.com
