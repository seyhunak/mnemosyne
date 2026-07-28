"""Translate human queries into FTS5 MATCH expressions.

Raw user text cannot be handed to FTS5 directly: bare ``-``, unbalanced quotes, or a
stray ``AND`` either change the meaning or raise ``sqlite3.OperationalError``. This
module parses a small, predictable query language and emits a safe expression.

Supported syntax::

    rate limit              both terms must appear (implicit AND)
    "rate limit"            exact phrase
    throt*                  prefix match
    tag:infra               restrict to a tag (structured filter, not FTS)
    path:research/          restrict to paths containing a substring
    title:api               term must appear in the title field
    -draft                  exclude notes containing the term

``raw=True`` bypasses all of this and passes the string to FTS5 verbatim, for callers
who know the syntax and want ``NEAR``/``OR``/column filters.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_TOKEN_RE = re.compile(r'''
    (?P<neg>-)?
    (?:(?P<field>tag|path|title|body):)?
    (?:"(?P<phrase>[^"]*)"|(?P<word>[^\s"]+))
''', re.VERBOSE)

#: FTS5 bareword operators — quoted so they are matched as literals, not syntax.
_FTS_KEYWORDS = frozenset({"AND", "OR", "NOT", "NEAR"})


@dataclass
class ParsedQuery:
    """A query split into an FTS expression plus structured filters."""

    match: str = ""
    tags: list[str] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)
    raw_text: str = ""

    @property
    def is_empty(self) -> bool:
        """True when there is nothing to search for and nothing to filter on."""
        return not self.match and not self.tags and not self.paths

    @property
    def has_match(self) -> bool:
        return bool(self.match)


def _quote(term: str) -> str:
    """Wrap a term as an FTS5 string literal, escaping embedded double quotes."""
    return '"' + term.replace('"', '""') + '"'


def is_tokenizable(term: str) -> bool:
    """Whether FTS5's ``unicode61`` tokenizer would produce any token for ``term``.

    Emoji, arrows, box-drawing characters and bare punctuation are all separators
    to the tokenizer, so a term made only of those yields *zero* tokens. FTS5 can
    never match a zero-token phrase, and because terms are ANDed together one such
    term silently zeroes out the entire query — pasting "🚀 deploy" into search
    would return nothing while "deploy" returns dozens of notes.

    ``str.isalnum`` is the right test rather than ASCII-only: it keeps ``café`` and
    ``中文``, which the tokenizer does index, while rejecting ``🚀`` and ``→``.
    """
    return any(char.isalnum() for char in term)


def _fts_term(text: str, *, field_name: str | None = None) -> str | None:
    """Render one term as an FTS5 sub-expression."""
    prefix = text.endswith("*")
    body = text[:-1] if prefix else text

    # Strip characters FTS5 treats as syntax; the tokenizer drops them anyway.
    body = body.strip().strip("()^:")
    if not body or not is_tokenizable(body):
        return None

    expr = _quote(body) + ("*" if prefix else "")

    if field_name in ("title", "body"):
        return f"{field_name} : {expr}"

    return expr


def parse(text: str, *, raw: bool = False) -> ParsedQuery:
    """Parse ``text`` into a :class:`ParsedQuery`."""
    text = (text or "").strip()
    if raw:
        return ParsedQuery(match=text, raw_text=text)

    if not text:
        return ParsedQuery(raw_text=text)

    include: list[str] = []
    exclude: list[str] = []
    tags: list[str] = []
    paths: list[str] = []

    for match in _TOKEN_RE.finditer(text):
        term = match.group("phrase")
        is_phrase = term is not None
        if not is_phrase:
            term = match.group("word")
        if not term:
            continue

        field_name = match.group("field")
        negated = bool(match.group("neg"))

        if field_name == "tag":
            tags.append(term.lower().lstrip("#"))
            continue

        if field_name == "path":
            paths.append(term)
            continue

        if is_phrase:
            if not is_tokenizable(term):
                continue

            expr = _quote(term)
            if field_name in ("title", "body"):
                expr = f"{field_name} : {expr}"
        else:
            # A bareword operator on its own is intent to search for the word.
            if term.upper() in _FTS_KEYWORDS and not field_name:
                expr = _quote(term)
            else:
                rendered = _fts_term(term, field_name=field_name)
                if rendered is None:
                    continue
                expr = rendered

        (exclude if negated else include).append(expr)

    parts: list[str] = []
    if include:
        parts.append(" AND ".join(include))
    if exclude:
        if not parts:
            # FTS5 has no way to express "everything except X"; anchor on the
            # exclusions being absent is meaningless without a positive term, so
            # the exclusion is dropped and the caller falls back to a filter scan.
            exclude = []
        else:
            parts.append("NOT (" + " OR ".join(exclude) + ")")

    return ParsedQuery(match=" ".join(parts), tags=tags, paths=paths, raw_text=text)
