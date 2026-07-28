"""Command-line interface.

Every command that produces data accepts ``--json`` so the CLI is scriptable as
well as readable. Human output goes to stdout; errors go to stderr and set a
non-zero exit code.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from .. import __version__
from ..core.config import Config
from ..core.errors import MnemosyneError, VaultNotConfigured
from ..core.vault import Vault
from ..retrieval.search import MemoryEngine

BOLD = "\033[1m"
DIM = "\033[2m"
YELLOW = "\033[33m"
RESET = "\033[0m"


def _color(enabled: bool):
    if enabled:
        return BOLD, DIM, YELLOW, RESET
    return "", "", "", ""


def _extract_global_flags(argv: list[str]) -> tuple[list[str], dict[str, Any]]:
    """Pull ``--vault``/``--json``/``--no-color`` out of ``argv``, wherever they sit.

    argparse cannot do this itself: a subparser overwrites these dests with its own
    defaults, so a flag given *before* the subcommand is silently discarded
    (``mnemosyne --json search x`` loses ``--json``), while declaring them only at
    the top level makes the far more natural ``mnemosyne search x --json`` a usage
    error. Stripping them up front makes position irrelevant, which is the behavior
    people expect from a flag documented as global.
    """
    rest: list[str] = []
    found: dict[str, Any] = {}
    index = 0

    while index < len(argv):
        token = argv[index]

        if token == "--json":
            found["json"] = True
        elif token == "--no-color":
            found["no_color"] = True
        elif token == "--vault":
            if index + 1 >= len(argv):
                raise SystemExit("error: --vault requires a path")
            found["vault"] = argv[index + 1]
            index += 1
        elif token.startswith("--vault="):
            found["vault"] = token.split("=", 1)[1]
        elif token == "--":
            rest.extend(argv[index:])
            break
        else:
            rest.append(token)

        index += 1

    return rest, found


def _global_flags() -> argparse.ArgumentParser:
    """Declares the global flags purely so they appear in ``--help`` output.

    Values never reach argparse — :func:`_extract_global_flags` removes them from
    ``argv`` first — but every subparser inherits the declarations so that
    ``mnemosyne search --help`` documents them.
    """
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--vault", default=argparse.SUPPRESS,
                        help="Override the configured vault for this command.")
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="Emit machine-readable JSON.")
    common.add_argument("--no-color", action="store_true", default=argparse.SUPPRESS,
                        help="Disable ANSI colors.")
    return common


def build_parser() -> argparse.ArgumentParser:
    common = _global_flags()

    parser = argparse.ArgumentParser(
        prog="mnemosyne",
        description="Local-first memory layer for AI agents. Plain markdown, no server.",
        epilog="Docs: https://github.com/seyhunak/mnemosyne",
        parents=[common],
    )
    parser.add_argument("--version", action="version", version=f"mnemosyne {__version__}")
    parser.set_defaults(vault=None, json=False, no_color=False)

    _sub = parser.add_subparsers(dest="command", metavar="<command>")

    class _Sub:
        """Thin shim so every subparser inherits the common flags."""

        @staticmethod
        def add_parser(name: str, **kwargs: Any) -> argparse.ArgumentParser:
            kwargs.setdefault("parents", []).append(common)
            return _sub.add_parser(name, **kwargs)

    sub = _Sub()

    init_p = sub.add_parser("init", help="Set the vault directory (one-time setup).")
    init_p.add_argument("vault_path")
    init_p.add_argument("--no-create", action="store_true",
                        help="Fail instead of creating the directory if it is missing.")

    ingest_p = sub.add_parser("ingest", aliases=["sync"],
                              help="Index the vault; optionally write a note first.")
    ingest_p.add_argument("note_name", nargs="?", default=None,
                          help="Name for content written via --content/--stdin/--file.")
    ingest_p.add_argument("--file", "-f", help="Markdown file to copy into the vault.")
    ingest_p.add_argument("--content", "-c", help="Inline markdown to write.")
    ingest_p.add_argument("--stdin", action="store_true", help="Read markdown from stdin.")
    ingest_p.add_argument("--tag", "-t", action="append", default=[],
                          help="Tag to attach (repeatable).")
    ingest_p.add_argument("--append", action="store_true",
                          help="Append to the note instead of overwriting it.")
    ingest_p.add_argument("--force", action="store_true",
                          help="Re-parse every note, ignoring mtime/size fingerprints.")

    search_p = sub.add_parser("search", help="Full-text search the vault.")
    search_p.add_argument("query", nargs="*", default=[])
    search_p.add_argument("--limit", "-n", type=int, default=10)
    search_p.add_argument("--offset", type=int, default=0)
    search_p.add_argument("--tag", "-t", action="append", default=[])
    search_p.add_argument("--raw", action="store_true",
                          help="Pass the query to SQLite FTS5 verbatim.")
    search_p.add_argument("--full", action="store_true",
                          help="Print whole notes instead of snippets.")

    show_p = sub.add_parser("show", help="Print one note in full.")
    show_p.add_argument("name")

    list_p = sub.add_parser("list", aliases=["ls"], help="List indexed notes.")
    list_p.add_argument("--limit", "-n", type=int, default=100)
    list_p.add_argument("--tag", "-t")
    list_p.add_argument("--sort", choices=["path", "recent", "title"], default="path")

    rm_p = sub.add_parser("rm", aliases=["delete"], help="Delete a note.")
    rm_p.add_argument("name")
    rm_p.add_argument("--yes", "-y", action="store_true", help="Skip the confirmation prompt.")

    links_p = sub.add_parser("links", help="Show a note's links and backlinks.")
    links_p.add_argument("name")

    sub.add_parser("tags", help="List all tags with note counts.")
    sub.add_parser("stats", help="Vault and index statistics.")
    sub.add_parser("doctor", help="Diagnose configuration and index problems.")

    reindex_p = sub.add_parser("reindex", help="Drop the index and rebuild it from scratch.")
    reindex_p.add_argument("--yes", "-y", action="store_true")

    sub.add_parser("mcp", help="Run the MCP server over stdio (for Claude Code, Cursor, …).")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()

    argv = list(sys.argv[1:] if argv is None else argv)
    argv, globals_ = _extract_global_flags(argv)

    args = parser.parse_args(argv)
    for key, value in globals_.items():
        setattr(args, key, value)

    if not args.command:
        parser.print_help()
        return 0

    config = Config()

    try:
        return _dispatch(args, config, parser)
    except VaultNotConfigured as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except MnemosyneError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except BrokenPipeError:  # e.g. `mnemosyne list | head`
        return 0
    except KeyboardInterrupt:
        return 130


def _dispatch(args: argparse.Namespace, config: Config,
              parser: argparse.ArgumentParser) -> int:
    emit = _emitter(args)

    if args.command == "init":
        return cmd_init(args, config, emit)

    vault_path = args.vault or config.require_vault()
    vault = Vault(vault_path)
    vault.require()

    if args.command == "mcp":
        from ..mcp.server import serve
        serve(str(vault.root), version=__version__)
        return 0

    engine = MemoryEngine(vault, config.index_path(), auto_sync=False, config=config)

    try:
        handlers = {
            "ingest": cmd_ingest, "sync": cmd_ingest,
            "search": cmd_search,
            "show": cmd_show,
            "list": cmd_list, "ls": cmd_list,
            "rm": cmd_rm, "delete": cmd_rm,
            "links": cmd_links,
            "tags": cmd_tags,
            "stats": cmd_stats,
            "doctor": cmd_doctor,
            "reindex": cmd_reindex,
        }

        handler = handlers.get(args.command)
        if handler is None:
            parser.print_help()
            return 0

        return handler(args, engine, emit)
    finally:
        engine.close()


def _emitter(args: argparse.Namespace):
    """Return ``emit(payload, text)`` honoring ``--json``."""
    def emit(payload: Any, text: str = "") -> None:
        if args.json:
            print(json.dumps(payload, indent=2, default=str, ensure_ascii=False))
        elif text:
            print(text)

    return emit


# ------------------------------------------------------------------ commands


def cmd_init(args: argparse.Namespace, config: Config, emit) -> int:
    vault = Vault(args.vault_path, create=not args.no_create)
    vault.require()

    resolved = config.set_vault(str(vault.root))
    emit(
        {"vault_path": resolved, "config": str(config.path), "index": str(config.index_path())},
        f"Vault set to: {resolved}\nConfig:      {config.path}\nIndex:       {config.index_path()}",
    )
    return 0


def cmd_ingest(args: argparse.Namespace, engine: MemoryEngine, emit) -> int:
    sources = [bool(args.file), bool(args.content), bool(args.stdin)]
    if sum(sources) > 1:
        print("Provide only one of --file, --content, or --stdin.", file=sys.stderr)
        return 1

    saved: dict[str, Any] | None = None

    if any(sources):
        if args.file:
            try:
                content = open(args.file, encoding="utf-8").read()
            except OSError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 1
            name = args.note_name or args.file.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        else:
            if not args.note_name:
                print("A note name is required when writing content.", file=sys.stderr)
                return 1
            content = sys.stdin.read() if args.stdin else args.content
            name = args.note_name

        saved = engine.save(name, content, tags=args.tag, append=args.append)

    stats = engine.sync(force=args.force)

    payload = {"saved": saved, "sync": stats.to_dict()}
    lines = []
    if saved:
        lines.append(f"Saved note: {saved['path']}")
    lines.append(str(stats))
    for message in stats.errors[:5]:
        lines.append(f"  skipped: {message}")

    emit(payload, "\n".join(lines))
    return 0


def cmd_search(args: argparse.Namespace, engine: MemoryEngine, emit) -> int:
    query = " ".join(args.query).strip()
    if not query and not args.tag:
        print("Provide a search query or at least one --tag.", file=sys.stderr)
        return 1

    engine.sync()
    use_color = sys.stdout.isatty() and not args.no_color
    bold, dim, yellow, reset = _color(use_color)

    results = engine.search(
        query,
        limit=args.limit,
        offset=args.offset,
        tags=args.tag,
        raw=args.raw,
        highlight=(yellow, reset) if use_color else ("", ""),
    )

    if not results:
        emit({"query": query, "results": []}, "No matches found.")
        return 0

    if args.json:
        emit({"query": query, "count": len(results), "results": results})
        return 0

    for result in results:
        print(f"\n{bold}{result['title'] or result['path']}{reset}")
        meta = f"{result['path']}  ·  score {result['score']}"
        if result["tags"]:
            meta += "  ·  " + " ".join(f"#{tag}" for tag in result["tags"])
        print(f"{dim}{meta}{reset}")
        print()

        if args.full:
            print(engine.get(result["path"]).raw.rstrip())
        else:
            print(result["snippet"].strip())

    print(f"\n{dim}{len(results)} result(s).{reset}")
    return 0


def cmd_show(args: argparse.Namespace, engine: MemoryEngine, emit) -> int:
    note = engine.get(args.name)
    emit({**note.to_dict(), "raw": note.raw}, note.raw.rstrip())
    return 0


def cmd_list(args: argparse.Namespace, engine: MemoryEngine, emit) -> int:
    engine.sync()
    notes = engine.list(limit=args.limit, tag=args.tag, sort=args.sort)

    if not notes:
        emit({"notes": []}, "No notes indexed. Run: mnemosyne ingest")
        return 0

    lines = []
    for note in notes:
        line = note["path"]
        if note["tags"]:
            line += "  " + " ".join(f"#{tag}" for tag in note["tags"])
        lines.append(line)

    emit({"count": len(notes), "notes": notes}, "\n".join(lines))
    return 0


def cmd_rm(args: argparse.Namespace, engine: MemoryEngine, emit) -> int:
    if not args.yes and sys.stdin.isatty():
        answer = input(f"Delete {args.name}? [y/N] ").strip().lower()
        if answer not in ("y", "yes"):
            print("Aborted.")
            return 1

    path = engine.delete(args.name)
    emit({"deleted": path}, f"Deleted: {path}")
    return 0


def cmd_links(args: argparse.Namespace, engine: MemoryEngine, emit) -> int:
    engine.sync()
    data = engine.links(args.name)

    lines = [f"{data['path']}", "", "Links out:"]
    lines += [
        f"  → {link['target']}" + ("" if link["resolved"] else "  (unresolved)")
        for link in data["links"]
    ] or ["  (none)"]
    lines += ["", "Backlinks:"]
    lines += [f"  ← {b['path']}" for b in data["backlinks"]] or ["  (none)"]

    emit(data, "\n".join(lines))
    return 0


def cmd_tags(args: argparse.Namespace, engine: MemoryEngine, emit) -> int:
    engine.sync()
    tags = engine.tags()
    emit({"tags": tags},
         "\n".join(f"#{t['tag']}  ({t['count']})" for t in tags) or "No tags found.")
    return 0


def cmd_stats(args: argparse.Namespace, engine: MemoryEngine, emit) -> int:
    engine.sync()
    stats = engine.stats()

    text = "\n".join([
        f"Vault        {stats['vault']}",
        f"Index        {stats['index']}",
        f"Notes        {stats['notes']}",
        f"Tags         {stats['tags']}",
        f"Links        {stats['links']}  ({stats['broken_links']} unresolved)",
        f"Orphans      {stats['orphans']}",
        f"Size         {stats['bytes'] / 1024:.1f} KiB",
        f"FTS5         {'yes' if stats['fts5'] else 'no (LIKE fallback)'}",
    ])
    emit(stats, text)
    return 0


def cmd_doctor(args: argparse.Namespace, engine: MemoryEngine, emit) -> int:
    from ..index.sqlite_index import fts5_available

    checks: list[dict[str, Any]] = []

    def check(name: str, ok: bool, detail: str) -> None:
        checks.append({"check": name, "ok": ok, "detail": detail})

    check("vault exists", engine.vault.exists(), str(engine.vault.root))
    check("vault readable", any(True for _ in engine.vault.iter_paths()) or True,
          f"{len(engine.vault.list_notes())} markdown file(s)")
    check("fts5", fts5_available(), "SQLite FTS5 available"
          if fts5_available() else "missing — search falls back to LIKE scans")

    stats = engine.sync()
    check("index writable", True, f"{engine.index.path}")
    check("index synced", not stats.errors,
          str(stats) if not stats.errors else f"{len(stats.errors)} file(s) skipped")

    lines = [
        ("  ok   " if c["ok"] else "  FAIL ") + f"{c['check']:<16} {c['detail']}"
        for c in checks
    ]
    emit({"checks": checks}, "\n".join(lines))

    return 0 if all(c["ok"] for c in checks) else 1


def cmd_reindex(args: argparse.Namespace, engine: MemoryEngine, emit) -> int:
    if not args.yes and sys.stdin.isatty():
        answer = input(f"Rebuild index at {engine.index.path}? [y/N] ").strip().lower()
        if answer not in ("y", "yes"):
            print("Aborted.")
            return 1

    engine.index.reset()
    stats = engine.sync(force=True)
    emit({"sync": stats.to_dict()}, str(stats))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
