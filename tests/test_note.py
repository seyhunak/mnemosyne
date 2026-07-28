from mnemosyne.core.note import extract_links, extract_tags, parse_note, split_frontmatter


def test_frontmatter_is_split_from_body():
    front, body = split_frontmatter("---\ntitle: Hi\ntags: [a]\n---\n\n# Heading\n")

    assert front == {"title": "Hi", "tags": ["a"]}
    assert body.strip() == "# Heading"


def test_malformed_frontmatter_is_treated_as_body():
    content = "---\ntitle: [unclosed\n---\n\nbody\n"
    front, body = split_frontmatter(content)

    assert front == {}
    assert body == content


def test_non_mapping_frontmatter_is_treated_as_body():
    content = "---\n- just\n- a list\n---\n\nbody\n"
    front, _ = split_frontmatter(content)

    assert front == {}


def test_horizontal_rule_is_not_frontmatter():
    front, body = split_frontmatter("Some text\n\n---\n\nmore text\n")

    assert front == {}
    assert body.startswith("Some text")


def test_title_precedence():
    assert parse_note("n.md", "---\ntitle: From Front\n---\n\n# From H1\n").title == "From Front"
    assert parse_note("n.md", "# From H1\n").title == "From H1"
    assert parse_note("dir/from-filename.md", "no heading\n").title == "from-filename"


def test_wikilinks_capture_heading_and_alias():
    links = extract_links("See [[target#Section|the alias]] and [[plain]].")

    assert [link.target for link in links] == ["target", "plain"]
    assert links[0].heading == "Section"
    assert links[0].alias == "the alias"


def test_duplicate_links_are_collapsed():
    assert len(extract_links("[[a]] [[a]] [[b]]")) == 2


def test_tags_merge_frontmatter_and_inline():
    tags = extract_tags("Body with #inline and #nested/tag", {"tags": ["Front", "#Hash"]})

    assert tags == ["front", "hash", "inline", "nested/tag"]


def test_headings_are_not_tags():
    assert extract_tags("# Heading\n## Another\n", {}) == []


def test_tags_inside_code_are_ignored():
    body = "```c\n#include <stdio.h>\n```\n\nand `#inline_code` here, but #real counts"

    assert extract_tags(body, {}) == ["real"]


def test_comma_separated_frontmatter_tags():
    assert extract_tags("", {"tags": "alpha, beta"}) == ["alpha", "beta"]


def test_url_fragment_is_not_a_tag():
    assert extract_tags("see https://example.com/page#section", {}) == []
