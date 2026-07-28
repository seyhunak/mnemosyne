"""End-to-end CLI tests driving ``main(argv)`` directly."""

import json

import pytest

from mnemosyne.cli.main import main


@pytest.fixture
def cli(vault_path, isolated_home, monkeypatch, capsys):
    """Return a ``run(*argv)`` helper bound to an initialized vault."""
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    assert main(["init", str(vault_path)]) == 0
    capsys.readouterr()  # discard init output so tests can assert on their own

    def run(*argv):
        return main(list(argv))

    return run


def read_json(capsys):
    return json.loads(capsys.readouterr().out)


def test_init_sets_the_vault(cli, capsys, vault_path):
    assert cli("--json", "init", str(vault_path)) == 0
    assert read_json(capsys)["vault_path"] == str(vault_path)


def test_init_creates_a_missing_directory(tmp_path, isolated_home):
    target = tmp_path / "fresh-vault"
    assert main(["init", str(target)]) == 0
    assert target.is_dir()


def test_ingest_indexes_everything(cli, capsys):
    assert cli("ingest", "--json") == 0
    assert read_json(capsys)["sync"]["total"] == 3


def test_second_ingest_reports_no_changes(cli, capsys):
    cli("ingest")
    capsys.readouterr()

    cli("ingest", "--json")
    assert read_json(capsys)["sync"]["unchanged"] == 3


def test_ingest_with_inline_content(cli, capsys):
    assert cli("ingest", "cli-note", "--content", "# From CLI\n\nunique-marker", "-t", "cli") == 0
    capsys.readouterr()

    cli("search", "unique-marker", "--json")
    results = read_json(capsys)["results"]
    assert results[0]["path"] == "cli-note.md"
    assert results[0]["tags"] == ["cli"]


def test_ingest_from_a_file(cli, capsys, tmp_path):
    source = tmp_path / "imported.md"
    source.write_text("# Imported\n\ncontent-from-file\n")

    assert cli("ingest", "--file", str(source)) == 0
    capsys.readouterr()

    cli("search", "content-from-file", "--json")
    assert read_json(capsys)["results"][0]["path"] == "imported.md"


def test_ingest_rejects_multiple_sources(cli):
    assert cli("ingest", "n", "--content", "a", "--stdin") == 1


def test_ingest_requires_a_name_for_inline_content(cli):
    assert cli("ingest", "--content", "orphaned content") == 1


def test_json_flag_works_after_the_subcommand(cli, capsys):
    cli("ingest")
    capsys.readouterr()

    assert cli("search", "token", "bucket", "--json") == 0
    assert read_json(capsys)["count"] == 1


def test_json_flag_works_before_the_subcommand(cli, capsys):
    cli("ingest")
    capsys.readouterr()

    assert cli("--json", "search", "token bucket") == 0
    assert read_json(capsys)["count"] == 1


def test_search_without_a_query_fails(cli):
    assert cli("search") == 1


def test_search_reports_no_matches_cleanly(cli, capsys):
    assert cli("search", "zzzz-nothing") == 0
    assert "No matches" in capsys.readouterr().out


def test_show_prints_the_whole_note(cli, capsys):
    assert cli("show", "api-design.md") == 0
    assert "cursor pagination" in capsys.readouterr().out


def test_list_and_tags(cli, capsys):
    assert cli("list", "--json") == 0
    assert read_json(capsys)["count"] == 3

    assert cli("tags", "--json") == 0
    assert "infra" in {t["tag"] for t in read_json(capsys)["tags"]}


def test_links_command(cli, capsys):
    assert cli("links", "research/rate-limits.md", "--json") == 0
    assert read_json(capsys)["backlinks"][0]["path"] == "api-design.md"


def test_rm_deletes_with_yes(cli, capsys, vault_path):
    assert cli("rm", "api-design.md", "--yes") == 0
    assert not (vault_path / "api-design.md").exists()


def test_stats_and_doctor(cli, capsys):
    assert cli("stats", "--json") == 0
    assert read_json(capsys)["notes"] == 3

    assert cli("doctor", "--json") == 0
    assert all(check["ok"] for check in read_json(capsys)["checks"])


def test_reindex_rebuilds(cli, capsys):
    assert cli("reindex", "--yes", "--json") == 0
    assert read_json(capsys)["sync"]["added"] == 3


def test_missing_vault_config_exits_two(isolated_home, capsys):
    assert main(["search", "anything"]) == 2
    assert "No vault configured" in capsys.readouterr().err


def test_bare_invocation_prints_help(capsys):
    assert main([]) == 0
    assert "usage:" in capsys.readouterr().out


def test_unsafe_note_name_is_reported_not_raised(cli, capsys):
    assert cli("ingest", "../escape", "--content", "x") == 1
    assert "escapes the vault" in capsys.readouterr().err
