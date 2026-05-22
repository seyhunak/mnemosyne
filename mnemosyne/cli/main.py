import argparse
import os
import sys
from mnemosyne.core.vault import Vault
from mnemosyne.retrieval.search import MemoryEngine
from mnemosyne.core.config import Config
from mnemosyne.ingest.ingest import IngestedVault


def main():
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command")

    init_parser = subparsers.add_parser("init")
    init_parser.add_argument("vault_path")

    ingest_parser = subparsers.add_parser("ingest")
    ingest_parser.add_argument("note_name", nargs="?", default=None,
                               help="Optional note name to save markdown content into the vault")
    ingest_parser.add_argument("--file", "-f", default=None,
                               help="Path to a markdown file to save into the vault")
    ingest_parser.add_argument("--content", "-c", default=None,
                               help="Markdown content to write into the vault")
    ingest_parser.add_argument("--stdin", action="store_true",
                               help="Read markdown content from stdin")

    search_parser = subparsers.add_parser("search")
    search_parser.add_argument("query", nargs="?", default=None)

    args = parser.parse_args()
    config = Config()

    if args.command == "init":
        config.set_vault(args.vault_path)
        print(f"Vault set to: {args.vault_path}")
        return

    vault_path = config.get_vault()
    if not vault_path:
        print("No vault configured. Run: mnemosyne init <vault_path>")
        return

    vault = Vault(vault_path)
    engine = MemoryEngine(vault)

    if args.command == "ingest":
        if args.file or args.content or args.stdin:
            if sum(bool(x) for x in (args.file, args.content, args.stdin)) > 1:
                print("Please provide only one of --file, --content, or --stdin.")
                return

            if args.file:
                try:
                    with open(args.file, "r", encoding="utf-8") as f:
                        content = f.read()
                except FileNotFoundError:
                    print(f"File not found: {args.file}")
                    return

                if not args.note_name:
                    args.note_name = os.path.splitext(os.path.basename(args.file))[0]
            else:
                if not args.note_name:
                    print("Please provide a note name when saving markdown content.")
                    return

                content = sys.stdin.read() if args.stdin else args.content

            saved_path = vault.save_note(args.note_name, content)
            print(f"Saved note: {saved_path}")

        ingested = IngestedVault(vault).run()
        print(f"Ingested {len(ingested.notes)} notes")
        return

    if args.command == "search":
        if not args.query:
            print("Please provide a search query.")
            return

        results = engine.search(args.query)
        if not results:
            print("No matches found.")
            return

        for r in results:
            print("\n---")
            print(r["path"])
            print(r["content"])
        return

    parser.print_help()


if __name__ == "__main__":
    main()
