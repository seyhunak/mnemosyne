"""Markdown note parsing: frontmatter, title, tags, and wiki-links.

This replaces the former placeholder ``core/parser.py``. Parsing is deliberately
tolerant — a malformed frontmatter block degrades to "no frontmatter" rather than
raising, because a vault is user-owned and half-written notes are normal.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

import yaml

# ``---\n ... \n---`` at the very start of the file.
_FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)

# ``[[target]]``, ``[[target#heading]]``, ``[[target|alias]]``, ``[[target#heading|alias]]``
_WIKILINK_RE = re.compile(
    r"\[\[\s*([^\[\]|#]+?)\s*(?:#\s*([^\[\]|]+?)\s*)?(?:\|\s*([^\[\]]*?)\s*)?\]\]"
)

# ``#tag``, ``#nested/tag``. Rejects markdown headings ("# Foo" has a space) and
# anything preceded by a word character (so ``example.com/page#frag`` is not a tag).
_TAG_RE = re.compile(r"(?<![\w#/])#([A-Za-z][\w-]*(?:/[\w-]+)*)")

_H1_RE = re.compile(r"^#[ \t]+(.+?)[ \t]*#*[ \t]*$", re.MULTILINE)

# Fenced code blocks and inline code — stripped before tag extraction so that
# ``#include <stdio.h>`` in a C snippet does not become a tag.
_FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,}).*?^[ \t]*\1[ \t]*$", re.MULTILINE | re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`[^`\n]*`")


@dataclass
class WikiLink:
    """A single ``[[wiki-link]]`` occurrence."""

    target: str
    heading: str | None = None
    alias: str | None = None

    def __str__(self) -> str:  # pragma: no cover - convenience only
        return self.alias or self.target


@dataclass
class Note:
    """A parsed markdown note.

    ``path`` is vault-relative and POSIX-separated; it is the stable identity used
    by the index. ``abs_path`` is filesystem-absolute and platform-native.
    """

    path: str
    abs_path: str = ""
    raw: str = ""
    body: str = ""
    title: str = ""
    frontmatter: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    links: list[WikiLink] = field(default_factory=list)
    mtime: float = 0.0
    size: int = 0

    @property
    def sha1(self) -> str:
        return hashlib.sha1(self.raw.encode("utf-8", "replace")).hexdigest()

    @property
    def content(self) -> str:
        """Alias for :attr:`raw`, kept for backwards compatibility."""
        return self.raw

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "abs_path": self.abs_path,
            "title": self.title,
            "tags": list(self.tags),
            "links": [link.target for link in self.links],
            "frontmatter": dict(self.frontmatter),
            "mtime": self.mtime,
            "size": self.size,
        }


def split_frontmatter(content: str) -> tuple[dict[str, Any], str]:
    """Return ``(frontmatter, body)``.

    A block that is not valid YAML, or that does not parse to a mapping, is treated
    as ordinary body text.
    """
    match = _FRONTMATTER_RE.match(content)
    if not match:
        return {}, content

    try:
        data = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        return {}, content

    if not isinstance(data, dict):
        return {}, content

    return data, content[match.end():]


def extract_links(body: str) -> list[WikiLink]:
    """Extract ``[[wiki-links]]`` in document order, de-duplicated by (target, heading, alias)."""
    seen: set[tuple[str, str | None, str | None]] = set()
    links: list[WikiLink] = []

    for target, heading, alias in _WIKILINK_RE.findall(body):
        target = target.strip()
        if not target:
            continue

        key = (target, heading or None, alias or None)
        if key in seen:
            continue

        seen.add(key)
        links.append(WikiLink(target=target, heading=heading or None, alias=alias or None))

    return links


def extract_tags(body: str, frontmatter: dict[str, Any] | None = None) -> list[str]:
    """Collect tags from frontmatter (``tags:``) and inline ``#tag`` syntax.

    Tags are lower-cased and de-duplicated while preserving first-seen order.
    """
    tags: list[str] = []
    seen: set[str] = set()

    def add(value: Any) -> None:
        if value is None:
            return
        if isinstance(value, (list, tuple, set)):
            for item in value:
                add(item)
            return

        text = str(value).strip().lstrip("#")
        if not text:
            return

        lowered = text.lower()
        if lowered not in seen:
            seen.add(lowered)
            tags.append(lowered)

    if frontmatter:
        for key in ("tags", "tag", "keywords"):
            if key in frontmatter:
                value = frontmatter[key]
                # ``tags: a, b`` in YAML is a single string, not a list.
                if isinstance(value, str) and "," in value:
                    add([part for part in value.split(",")])
                else:
                    add(value)

    stripped = _INLINE_CODE_RE.sub(" ", _FENCE_RE.sub(" ", body))
    for match in _TAG_RE.findall(stripped):
        add(match)

    return tags


def derive_title(frontmatter: dict[str, Any], body: str, path: str) -> str:
    """Title precedence: frontmatter ``title`` → first ``# H1`` → filename stem."""
    raw_title = frontmatter.get("title")
    if isinstance(raw_title, str) and raw_title.strip():
        return raw_title.strip()

    heading = _H1_RE.search(body)
    if heading:
        return heading.group(1).strip()

    stem = path.rsplit("/", 1)[-1]
    if stem.endswith(".md"):
        stem = stem[:-3]

    return stem


def parse_note(path: str, content: str, *, abs_path: str = "", mtime: float = 0.0,
               size: int | None = None) -> Note:
    """Parse raw markdown into a :class:`Note`."""
    frontmatter, body = split_frontmatter(content)

    return Note(
        path=path,
        abs_path=abs_path,
        raw=content,
        body=body,
        title=derive_title(frontmatter, body, path),
        frontmatter=frontmatter,
        tags=extract_tags(body, frontmatter),
        links=extract_links(body),
        mtime=mtime,
        size=len(content.encode("utf-8")) if size is None else size,
    )
