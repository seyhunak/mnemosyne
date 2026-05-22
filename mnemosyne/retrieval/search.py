import re


class MemoryEngine:
    def __init__(self, vault):
        self.vault = vault

    def search(self, query: str):
        results = []
        q = query.lower()

        for note in self.vault.iter_notes():
            content = note["content"]

            # text match
            if q in content.lower():
                score = content.lower().count(q)

                # extract basic context snippet
                snippet = self._snippet(content, q)

                results.append({
                    "path": note["path"],
                    "content": snippet,
                    "score": score
                })

        return sorted(results, key=lambda x: x["score"], reverse=True)[:10]

    def _snippet(self, text, query, window=900):
        idx = text.lower().find(query.lower())
        if idx == -1:
            return text[:window]

        start = max(0, idx - window // 2)
        end = min(len(text), idx + window // 2)

        return text[start:end]