import pytest

from mnemosyne.core.config import Config
from mnemosyne.core.errors import VaultNotConfigured
from mnemosyne.ingest.ingest import IngestedVault
from mnemosyne.retrieval.search import MemoryEngine


def test_save_is_searchable_immediately(engine):
    engine.save("new/finding", "The staging server lives at 10.0.1.42.")

    results = engine.search("staging server")
    assert results[0]["path"] == "new/finding.md"


def test_saved_tags_land_in_frontmatter_and_the_index(engine):
    engine.save("tagged", "body text", tags=["alpha", "#beta"])

    assert engine.get("tagged").raw.startswith("---")
    assert set(engine.get("tagged").tags) == {"alpha", "beta"}
    assert [t["tag"] for t in engine.tags() if t["tag"] == "alpha"]


def test_external_edits_are_picked_up_by_auto_sync(engine, vault):
    (vault.root / "external.md").write_text("# External\n\nWritten by Obsidian.\n")

    assert engine.search("written by obsidian")


def test_delete_removes_from_both_vault_and_index(engine):
    engine.save("throwaway", "ephemeral content marker")
    assert engine.search("ephemeral content marker")

    engine.delete("throwaway")
    assert engine.search("ephemeral content marker") == []


def test_result_keys_include_legacy_aliases(engine):
    result = engine.search("token bucket")[0]

    assert result["content"] == result["snippet"]
    assert result["context"] == result["snippet"]


def test_recall_returns_a_prompt_ready_block(engine):
    context = engine.recall("token bucket")

    assert "research/rate-limits.md" in context
    assert "token bucket" in context.lower()


def test_recall_respects_the_character_budget(engine):
    context = engine.recall("api", limit=5, max_chars=200)

    assert 0 < len(context) <= 200


def test_recall_truncates_rather_than_dropping_the_top_hit(engine):
    # The best match alone exceeds the budget: truncate it, do not return "".
    context = engine.recall("api", limit=5, max_chars=40)

    assert context.endswith("…")
    assert len(context) <= 40


def test_recall_drops_later_hits_instead_of_truncating_them(engine):
    full = engine.recall("api", limit=5, max_chars=10_000)
    first_block = full.split("\n\n---\n\n")[0]

    # A budget that fits block one but not block two yields exactly block one.
    assert engine.recall("api", limit=5, max_chars=len(first_block) + 3) == first_block


def test_recall_is_empty_when_nothing_matches(engine):
    assert engine.recall("zzzz-no-such-term") == ""


def test_links_reports_both_directions(engine):
    data = engine.links("research/rate-limits.md")

    assert {link["target"] for link in data["links"]} == {"api-design", "missing-note"}
    assert [b["path"] for b in data["backlinks"]] == ["api-design.md"]


def test_list_can_filter_by_tag(engine):
    paths = [note["path"] for note in engine.list(tag="infra")]

    assert paths == ["research/rate-limits.md"]


def test_search_with_no_terms_returns_nothing(engine):
    assert engine.search("") == []


# ------------------------------------------------- backwards compatibility


def test_legacy_ingested_vault_shape(vault, tmp_path):
    with IngestedVault(vault, tmp_path / "legacy.db") as ingested:
        ingested.run()

        assert len(ingested.notes) == 3
        assert "research/rate-limits.md" in ingested.graph
        assert "api-design" in ingested.graph["research/rate-limits.md"]


def test_engine_accepts_a_bare_path(vault_path):
    with MemoryEngine(str(vault_path), ":memory:") as memory:
        assert memory.search("token bucket")


# ------------------------------------------------------------------ config


def test_require_vault_raises_when_unset(tmp_path):
    config = Config(tmp_path / "config.yaml")

    with pytest.raises(VaultNotConfigured):
        config.require_vault()


def test_vault_path_is_stored_absolute(tmp_path, monkeypatch):
    config = Config(tmp_path / "config.yaml")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "rel").mkdir()

    config.set_vault("rel")
    monkeypatch.chdir(tmp_path.parent)

    assert config.get_vault() == str(tmp_path / "rel")


def test_environment_overrides_the_config_file(tmp_path, monkeypatch):
    config = Config(tmp_path / "config.yaml")
    config.set_vault(tmp_path)

    monkeypatch.setenv("MNEMOSYNE_VAULT", str(tmp_path / "other"))
    assert config.get_vault() == str(tmp_path / "other")


def test_corrupt_config_falls_back_to_defaults(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("{[not: valid yaml")

    assert Config(path).load() == {}
