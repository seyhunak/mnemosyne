import time

from mnemosyne.index.query import parse
from mnemosyne.index.sqlite_index import Index, normalize_link

# ------------------------------------------------------------------- queries


def test_plain_terms_become_an_and_expression():
    assert parse("rate limit").match == '"rate" AND "limit"'


def test_quoted_phrase_is_preserved():
    assert parse('"rate limit"').match == '"rate limit"'


def test_prefix_marker_survives_quoting():
    assert parse("throt*").match == '"throt"*'


def test_tag_and_path_become_filters_not_match_terms():
    parsed = parse("throttle tag:infra path:research/")

    assert parsed.tags == ["infra"]
    assert parsed.paths == ["research/"]
    assert parsed.match == '"throttle"'


def test_negation_produces_a_not_clause():
    assert parse("api -draft").match == '"api" NOT ("draft")'


def test_bare_operators_are_quoted_as_literals():
    # Without quoting, FTS5 would parse this as a dangling AND and raise.
    assert parse("and").match == '"and"'


def test_raw_mode_passes_through():
    assert parse("a OR b", raw=True).match == "a OR b"


def test_empty_query_is_empty():
    assert parse("").is_empty


def test_untokenizable_terms_are_dropped_not_anded_in():
    # "🚀" yields zero FTS tokens, so ANDing it in would make the whole query
    # unmatchable and "🚀 deploy" would silently return nothing.
    assert parse("🚀 deploy").match == '"deploy"'
    assert parse("deploy → ship").match == '"deploy" AND "ship"'
    assert parse('"→"').is_empty
    assert parse("🚀").is_empty


def test_non_ascii_words_are_kept():
    assert parse("café").match == '"café"'
    assert parse("中文").match == '"中文"'


# --------------------------------------------------------------------- links


def test_normalize_link_folds_separators_and_extensions():
    assert normalize_link("API Design") == "api-design"
    assert normalize_link("notes/API_Design.md") == "api-design"
    assert normalize_link("api-design") == "api-design"


# --------------------------------------------------------------------- index


def test_sync_reports_added_then_unchanged(vault):
    with Index(vault, ":memory:") as index:
        first = index.sync()
        assert first.added == 3
        assert first.unchanged == 0

        second = index.sync()
        assert second.added == 0
        assert second.unchanged == 3


def test_sync_detects_edits_and_deletions(vault):
    with Index(vault, ":memory:") as index:
        index.sync()

        # mtime has 1s granularity on some filesystems; make the change unambiguous.
        target = vault.root / "api-design.md"
        target.write_text("# API Design\n\nRewritten entirely.\n")
        import os
        os.utime(target, (time.time() + 10, time.time() + 10))

        (vault.root / "journal" / "2026-01-04.md").unlink()

        stats = index.sync()
        assert stats.updated == 1
        assert stats.removed == 1


def test_search_finds_the_right_note(vault):
    with Index(vault, ":memory:") as index:
        index.sync()
        results = index.search("token bucket")

        assert [r["path"] for r in results] == ["research/rate-limits.md"]


def test_top_result_is_normalized_to_one(vault):
    with Index(vault, ":memory:") as index:
        index.sync()
        results = index.search("api")

        assert results
        assert results[0]["score"] == 1.0
        assert all(0.0 <= r["score"] <= 1.0 for r in results)


def test_title_matches_outrank_body_matches(vault):
    with Index(vault, ":memory:") as index:
        index.sync()
        results = index.search("design")

        assert results[0]["path"] == "api-design.md"


def test_tag_filter_narrows_results(vault):
    with Index(vault, ":memory:") as index:
        index.sync()

        assert [r["path"] for r in index.search("api", tags=["infra"])] == [
            "research/rate-limits.md"
        ]
        assert index.search("api", tags=["nonexistent"]) == []


def test_malformed_fts_expression_falls_back_instead_of_raising(vault):
    with Index(vault, ":memory:") as index:
        index.sync()

        # Deliberately invalid FTS5 syntax, forced through with raw=True.
        results = index.search("throttling AND AND", raw=True)

        assert isinstance(results, list)


def test_backlinks_resolve_across_naming_styles(vault):
    with Index(vault, ":memory:") as index:
        index.sync()

        backlinks = index.backlinks("research/rate-limits.md")
        assert [b["path"] for b in backlinks] == ["api-design.md"]


def test_unresolved_links_are_reported(vault):
    with Index(vault, ":memory:") as index:
        index.sync()

        links = {link["target"]: link["resolved"] for link in
                 index.links_from("research/rate-limits.md")}

        assert links["api-design"] == "api-design.md"
        assert links["missing-note"] is None


def test_stats_counts(vault):
    with Index(vault, ":memory:") as index:
        index.sync()
        stats = index.stats()

        assert stats["notes"] == 3
        assert stats["broken_links"] == 1
        assert stats["orphans"] == 1  # the journal note is linked from nowhere


def test_reset_clears_then_rebuilds(vault):
    with Index(vault, ":memory:") as index:
        index.sync()
        index.reset()
        assert index.stats()["notes"] == 0

        assert index.sync().added == 3


def test_index_persists_across_connections(vault, tmp_path):
    path = tmp_path / "index.db"

    with Index(vault, path) as index:
        index.sync()

    with Index(vault, path) as reopened:
        assert reopened.stats()["notes"] == 3
        assert reopened.sync().unchanged == 3
