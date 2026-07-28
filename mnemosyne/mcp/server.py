"""Model Context Protocol server over stdio.

Implemented against the MCP stdio transport directly — newline-delimited JSON-RPC
2.0 on stdin/stdout — so Mnemosyne keeps its single-dependency promise instead of
pulling in an SDK.

Two rules govern this file:

* **Nothing but JSON-RPC may be written to stdout.** Every diagnostic goes to
  stderr; a stray ``print`` corrupts the stream and the client disconnects.
* **A tool never raises.** Errors come back as ``isError`` results so the model can
  read the message and adjust, rather than the server dying mid-session.

Run it with ``mnemosyne mcp``. Client config, e.g. Claude Code::

    {"mcpServers": {"mnemosyne": {"command": "mnemosyne", "args": ["mcp"]}}}
"""

from __future__ import annotations

import json
import sys
import traceback
from collections.abc import Callable
from typing import Any, BinaryIO

from ..core.errors import MnemosyneError
from ..core.vault import Vault
from ..retrieval.search import MemoryEngine

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "mnemosyne"

# JSON-RPC error codes (spec §5.1).
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INTERNAL_ERROR = -32603


def _text_result(text: str, *, is_error: bool = False) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def _json_result(payload: Any) -> dict[str, Any]:
    return _text_result(json.dumps(payload, indent=2, default=str, ensure_ascii=False))


class MnemosyneMCPServer:
    """Exposes a vault as MCP tools."""

    def __init__(self, engine: MemoryEngine, *, version: str = "0.0.0"):
        self.engine = engine
        self.version = version
        self._tools: dict[str, tuple[dict[str, Any], Callable[[dict], dict]]] = {}
        self._register_tools()

    # ----------------------------------------------------------------- tools

    def _tool(self, name: str, description: str, schema: dict[str, Any],
              handler: Callable[[dict], dict]) -> None:
        self._tools[name] = (
            {"name": name, "description": description, "inputSchema": schema},
            handler,
        )

    def _register_tools(self) -> None:
        self._tool(
            "memory_search",
            "Search long-term memory for notes relevant to a query. Call this BEFORE "
            "answering anything that might depend on earlier sessions. Supports "
            "`tag:name` and `path:fragment` filters, \"quoted phrases\", and prefix* "
            "matching. Returns ranked snippets with their note paths.",
            {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search terms."},
                    "limit": {"type": "integer", "default": 5, "minimum": 1, "maximum": 50},
                    "tags": {
                        "type": "array", "items": {"type": "string"},
                        "description": "Restrict results to notes carrying all of these tags.",
                    },
                },
                "required": ["query"],
            },
            self._handle_search,
        )

        self._tool(
            "memory_save",
            "Write a note into long-term memory so it survives this session. Use for "
            "decisions, findings, preferences, and facts worth recalling later. Link "
            "related notes with [[wiki-link]] syntax.",
            {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "Note name or path, e.g. 'research/rate-limits'. "
                                       "'.md' is appended automatically.",
                    },
                    "content": {"type": "string", "description": "Markdown body."},
                    "tags": {"type": "array", "items": {"type": "string"}},
                    "append": {
                        "type": "boolean", "default": False,
                        "description": "Append to an existing note instead of overwriting it.",
                    },
                },
                "required": ["name", "content"],
            },
            self._handle_save,
        )

        self._tool(
            "memory_get",
            "Read one note in full by name or vault-relative path. Use after "
            "memory_search when a snippet is not enough.",
            {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
            self._handle_get,
        )

        self._tool(
            "memory_list",
            "List notes in memory. Useful for orienting in an unfamiliar vault.",
            {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "default": 50, "minimum": 1, "maximum": 500},
                    "tag": {"type": "string", "description": "Only notes with this tag."},
                    "sort": {"type": "string", "enum": ["path", "recent", "title"],
                             "default": "path"},
                },
            },
            self._handle_list,
        )

        self._tool(
            "memory_links",
            "Show a note's outbound [[wiki-links]] and its backlinks — what it "
            "references and what references it. Use to traverse related memory.",
            {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
            self._handle_links,
        )

        self._tool(
            "memory_tags",
            "List every tag in memory with note counts, to discover what topics exist.",
            {"type": "object", "properties": {}},
            self._handle_tags,
        )

        self._tool(
            "memory_delete",
            "Permanently delete a note from memory. Confirm with the user first.",
            {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
            self._handle_delete,
        )

        self._tool(
            "memory_stats",
            "Vault health: note count, tags, links, orphans, index location.",
            {"type": "object", "properties": {}},
            self._handle_stats,
        )

    # -------------------------------------------------------------- handlers

    def _handle_search(self, args: dict) -> dict:
        query = str(args.get("query", "")).strip()
        if not query:
            return _text_result("A non-empty 'query' is required.", is_error=True)

        results = self.engine.search(
            query,
            limit=int(args.get("limit", 5)),
            tags=args.get("tags") or (),
        )

        if not results:
            return _text_result(f"No memories found for: {query}")

        blocks = [
            f"## {result['title'] or result['path']}\n"
            f"path: {result['path']}"
            + (f"  ·  tags: {', '.join(result['tags'])}" if result["tags"] else "")
            + f"  ·  score: {result['score']}\n\n{result['snippet']}"
            for result in results
        ]

        return _text_result(
            f"{len(results)} result(s) for {query!r}:\n\n" + "\n\n---\n\n".join(blocks)
        )

    def _handle_save(self, args: dict) -> dict:
        name = str(args.get("name", "")).strip()
        content = args.get("content")

        if not name:
            return _text_result("A non-empty 'name' is required.", is_error=True)
        if not isinstance(content, str) or not content.strip():
            return _text_result("A non-empty 'content' string is required.", is_error=True)

        saved = self.engine.save(
            name,
            content,
            tags=args.get("tags") or (),
            append=bool(args.get("append")),
        )

        verb = "Appended to" if args.get("append") else "Saved"
        detail = f" (tags: {', '.join(saved['tags'])})" if saved["tags"] else ""
        return _text_result(f"{verb} memory: {saved['path']}{detail}")

    def _handle_get(self, args: dict) -> dict:
        note = self.engine.get(str(args.get("name", "")))
        header = f"# {note.title}\npath: {note.path}"
        if note.tags:
            header += f"\ntags: {', '.join(note.tags)}"
        return _text_result(f"{header}\n\n{note.raw}")

    def _handle_list(self, args: dict) -> dict:
        notes = self.engine.list(
            limit=int(args.get("limit", 50)),
            tag=args.get("tag"),
            sort=str(args.get("sort", "path")),
        )

        if not notes:
            return _text_result("Memory is empty.")

        lines = [
            f"- {note['path']}"
            + (f" — {note['title']}" if note["title"] and note["title"] not in note["path"] else "")
            + (f"  [{', '.join(note['tags'])}]" if note["tags"] else "")
            for note in notes
        ]
        return _text_result(f"{len(notes)} note(s):\n" + "\n".join(lines))

    def _handle_links(self, args: dict) -> dict:
        return _json_result(self.engine.links(str(args.get("name", ""))))

    def _handle_tags(self, args: dict) -> dict:
        tags = self.engine.tags()
        if not tags:
            return _text_result("No tags in memory.")
        return _text_result("\n".join(f"#{t['tag']} ({t['count']})" for t in tags))

    def _handle_delete(self, args: dict) -> dict:
        path = self.engine.delete(str(args.get("name", "")))
        return _text_result(f"Deleted: {path}")

    def _handle_stats(self, args: dict) -> dict:
        return _json_result(self.engine.stats())

    # ------------------------------------------------------------ dispatch

    def handle(self, message: dict[str, Any]) -> dict[str, Any] | None:
        """Route one JSON-RPC message. Returns ``None`` for notifications."""
        method = message.get("method")
        msg_id = message.get("id")
        params = message.get("params") or {}
        is_notification = "id" not in message

        try:
            if method == "initialize":
                result: Any = {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": SERVER_NAME, "version": self.version},
                }
            elif method in ("notifications/initialized", "initialized", "notifications/cancelled"):
                return None
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": [schema for schema, _ in self._tools.values()]}
            elif method == "tools/call":
                result = self._call_tool(params)
            elif method in ("resources/list", "prompts/list"):
                # Declared unsupported, but answering keeps chatty clients happy.
                result = {"resources": []} if method.startswith("resources") else {"prompts": []}
            else:
                if is_notification:
                    return None
                return self._error(msg_id, METHOD_NOT_FOUND, f"Unknown method: {method}")

        except Exception as exc:  # noqa: BLE001 - the loop must survive any handler
            print(traceback.format_exc(), file=sys.stderr)
            if is_notification:
                return None
            return self._error(msg_id, INTERNAL_ERROR, str(exc))

        if is_notification:
            return None

        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    def _call_tool(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        args = params.get("arguments") or {}

        entry = self._tools.get(name)
        if entry is None:
            return _text_result(f"Unknown tool: {name}", is_error=True)

        try:
            return entry[1](args)
        except MnemosyneError as exc:
            return _text_result(str(exc), is_error=True)
        except Exception as exc:  # noqa: BLE001 - surface, don't crash
            print(traceback.format_exc(), file=sys.stderr)
            return _text_result(f"{type(exc).__name__}: {exc}", is_error=True)

    @staticmethod
    def _error(msg_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}

    # ------------------------------------------------------------- transport

    def serve(self, stdin: BinaryIO | None = None, stdout: BinaryIO | None = None) -> None:
        """Read newline-delimited JSON-RPC from ``stdin`` until EOF."""
        stdin = stdin if stdin is not None else sys.stdin.buffer
        stdout = stdout if stdout is not None else sys.stdout.buffer

        for line in stdin:
            line = line.strip()
            if not line:
                continue

            try:
                message = json.loads(line)
            except json.JSONDecodeError as exc:
                self._write(stdout, self._error(None, PARSE_ERROR, f"Invalid JSON: {exc}"))
                continue

            # A client may batch requests into a JSON array.
            batch = message if isinstance(message, list) else [message]
            for item in batch:
                if not isinstance(item, dict):
                    self._write(stdout, self._error(None, INVALID_REQUEST, "Expected an object"))
                    continue

                response = self.handle(item)
                if response is not None:
                    self._write(stdout, response)

    @staticmethod
    def _write(stdout: BinaryIO, payload: dict[str, Any]) -> None:
        stdout.write((json.dumps(payload, default=str) + "\n").encode("utf-8"))
        stdout.flush()


def serve(vault_path: str, *, index_path: str | None = None, version: str = "0.0.0") -> None:
    """Entry point used by ``mnemosyne mcp``."""
    vault = Vault(vault_path, create=True)
    engine = MemoryEngine(vault, index_path)

    print(f"mnemosyne mcp: serving vault {vault.root}", file=sys.stderr)

    try:
        MnemosyneMCPServer(engine, version=version).serve()
    finally:
        engine.close()
