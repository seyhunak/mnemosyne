from mnemosyne.core.vault import Vault


class IngestedVault:
    def __init__(self, vault):
        self.vault = vault
        self.notes = []
        self.graph = {}

    def run(self):
        for note in self.vault.iter_notes():
            self.notes.append(note)

            self._index_links(note)

        return self

    def _index_links(self, note):
        content = note["content"]

        # very simple [[link]] extraction
        import re
        links = re.findall(r"\[\[(.*?)\]\]", content)

        for link in links:
            self.graph.setdefault(note["path"], []).append(link)