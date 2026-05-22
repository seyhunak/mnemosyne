import os

class Vault:
    def __init__(self, path: str):
        self.path = path

    def scan(self):
        notes = []

        for root, _, files in os.walk(self.path):
            for f in files:
                if f.endswith(".md"):
                    full_path = os.path.join(root, f)

                    try:
                        with open(full_path, "r", encoding="utf-8") as file:
                            notes.append({
                                "path": full_path,
                                "content": file.read()
                            })
                    except Exception:
                        continue

        return notes

    def iter_notes(self):
        """Yield notes from the vault one by one."""
        for note in self.scan():
            yield note

    def save_note(self, note_name: str, content: str):
        if not note_name.endswith(".md"):
            note_name = f"{note_name}.md"

        full_path = os.path.join(self.path, note_name)
        os.makedirs(os.path.dirname(full_path), exist_ok=True)

        with open(full_path, "w", encoding="utf-8") as file:
            file.write(content)

        return full_path
