import pytest

from mnemosyne.core.errors import NoteNotFound, UnsafePath
from mnemosyne.core.vault import Vault


def test_resolve_appends_markdown_suffix(vault):
    assert vault.resolve("notes/thing").name == "thing.md"
    assert vault.resolve("notes/thing.md").name == "thing.md"


@pytest.mark.parametrize("name", ["../escape", "../../etc/passwd", "a/../../outside"])
def test_resolve_rejects_traversal(vault, name):
    with pytest.raises(UnsafePath):
        vault.resolve(name)


def test_resolve_rejects_absolute_paths_outside_vault(vault):
    with pytest.raises(UnsafePath):
        vault.resolve("/etc/passwd")


def test_resolve_rejects_empty_name(vault):
    with pytest.raises(UnsafePath):
        vault.resolve("   ")


def test_save_creates_nested_directories(vault):
    path = vault.save_note("deep/nested/note", "# Hi")

    assert vault.read("deep/nested/note").title == "Hi"
    assert path.endswith("deep/nested/note.md")


def test_save_is_atomic_and_leaves_no_temp_files(vault):
    vault.save_note("atomic", "# Content")

    assert not list(vault.root.glob("*.mnemosyne-tmp"))


def test_append_preserves_existing_content(vault):
    vault.save_note("log", "first")
    vault.save_note("log", "second", append=True)

    assert vault.read("log").raw.strip() == "first\n\nsecond"


def test_iter_notes_skips_excluded_directories(vault):
    (vault.root / ".obsidian").mkdir()
    (vault.root / ".obsidian" / "config.md").write_text("# not a note")

    assert all(".obsidian" not in path for path in vault.list_notes())


def test_delete_removes_the_file(vault):
    vault.save_note("temp", "x")
    vault.delete_note("temp")

    with pytest.raises(NoteNotFound):
        vault.read("temp")


def test_reading_a_missing_note_raises(vault):
    with pytest.raises(NoteNotFound):
        vault.read("nope")


def test_legacy_scan_shape_is_preserved(vault):
    notes = vault.scan()

    assert notes and set(notes[0]) == {"path", "content"}


def test_create_flag_makes_the_directory(tmp_path):
    root = tmp_path / "brand-new"
    Vault(root, create=True)

    assert root.is_dir()
