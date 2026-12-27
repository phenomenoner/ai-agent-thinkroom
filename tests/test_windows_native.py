"""Exercise the native ACLs, file identities and handles on an actual NTFS drive."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from thinkroom import skills
from thinkroom.local import LocalResearch

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows NTFS")


@pytest.mark.parametrize(
    "unsafe",
    [
        r"\\invalid.example\share\book",
        r"\\?\C:\book",
        r"C:book",
        r"C:\a\..\book",
        r"C:\book:stream",
        r"C:\book.",
        r"C:\COM1.txt",
        "relative",
    ],
)
def test_ambiguous_or_remote_name_is_refused_before_lookup(unsafe, monkeypatch):
    from thinkroom import windows_storage

    def unexpected(*args):
        pytest.fail("opened an ambiguous path")

    monkeypatch.setattr(windows_storage.wf, "GetDriveType", unexpected)
    with pytest.raises(ValueError):
        LocalResearch(Path(unsafe))
    with pytest.raises(ValueError):
        skills.status(Path(unsafe))


def test_ancestor_junction_does_not_create_a_notebook_or_write_skills(tmp_path):
    import _winapi

    folder = tmp_path / "real"
    folder.mkdir(mode=0o700)
    link = tmp_path / "link"
    _winapi.CreateJunction(str(folder), str(link))
    for use in (LocalResearch, skills.status, skills.install, skills.uninstall):
        with pytest.raises(ValueError):
            use(link / "new")
    assert not list(folder.iterdir())


def test_live_file_checks_private_readers_and_link_count(tmp_path, non_private):
    book = LocalResearch(tmp_path / "決策 筆記")
    with non_private(book.path):
        assert not book.ready()
    assert book.ready()
    second = tmp_path / "second"
    second.hardlink_to(book.path)
    assert not book.ready()
    second.unlink()
    assert book.ready()


def test_skills_allow_host_readers_but_refuse_other_writers(tmp_path, non_private):
    root = tmp_path / "skills"
    root.mkdir(mode=0o700)
    with non_private(root, access=0x1200A9):
        skills.install(root)
    managed = root / "thinkroom-operate/SKILL.md"
    for obj in (root, managed.parent, managed):
        with non_private(obj, access=0x2):
            for action in (skills.install, skills.status, skills.uninstall):
                with pytest.raises(ValueError, match="private"):
                    action(root)
    extra = root / "also"
    extra.hardlink_to(managed)
    for action in (skills.install, skills.status, skills.uninstall):
        with pytest.raises(ValueError, match="one name"):
            action(root)
    extra.unlink()
    skills.uninstall(root)


def test_publishing_never_replaces_a_concurrent_creation(tmp_path, monkeypatch):
    from thinkroom import windows_skills

    root = tmp_path / "skills"
    root.mkdir(mode=0o700)
    target = root / "thinkroom-operate/SKILL.md"
    target.parent.mkdir(mode=0o700)
    rename = windows_skills._rename

    def competing_publish(handle, path):
        if path == target:
            path.write_bytes(b"other writer")
        rename(handle, path)

    monkeypatch.setattr(windows_skills, "_rename", competing_publish)
    with pytest.raises(OSError):
        skills.install(root)
    assert target.read_bytes() == b"other writer"
    assert [p for p in root.rglob("*") if p.is_file()] == [target]


def test_notebook_directory_is_pinned_while_in_use(tmp_path):
    from thinkroom.windows_storage import notebook_lock

    root = tmp_path / "book"
    LocalResearch(root)
    with notebook_lock(root):
        with pytest.raises(OSError):
            root.rename(tmp_path / "moved")
    root.rename(tmp_path / "moved")


def test_skills_pin_the_ancestor_and_existing_parent(tmp_path):
    from thinkroom.windows_skills import WindowsTree

    parent = tmp_path / "profile"
    root = parent / "skills"
    skills.install(root)
    tree = WindowsTree(root, create=False)
    try:
        tree.snapshot("thinkroom-operate/SKILL.md")
        for path in (parent, root, root / "thinkroom-operate"):
            with pytest.raises(OSError):
                path.rename(path.with_name("moved"))
    finally:
        tree.close()
    parent.rename(tmp_path / "moved")


def test_dont_resolve_a_database_reparse_target(tmp_path, monkeypatch):
    import _winapi

    from thinkroom import local

    other = tmp_path / "elsewhere"
    other.mkdir(mode=0o700)
    book = tmp_path / "book"
    book.mkdir(mode=0o700)
    _winapi.CreateJunction(str(other), str(book / "agent-rooms.sqlite3"))
    monkeypatch.setattr(
        local, "canonical_database_path", lambda _: pytest.fail("resolved before checking")
    )
    with pytest.raises(ValueError, match="reparse"):
        LocalResearch(book)
    assert not list(other.iterdir())


@pytest.mark.parametrize("command", ["local", "mcp"])
@pytest.mark.parametrize("suffix", [r"notebook-check:stream", r"notebook-check\..\book"])
def test_cli_rejects_ambiguous_directory_before_any_lookup(tmp_path, monkeypatch, command, suffix):
    from typer.testing import CliRunner

    from thinkroom import windows_storage
    from thinkroom.cli import app

    value = str(tmp_path / suffix)
    lookups = []

    def intercept(operation):
        def observe(path, *args, **kwargs):
            if isinstance(path, (str, bytes, os.PathLike)) and "notebook-check" in os.fsdecode(
                path
            ):
                lookups.append(operation.__name__)
                raise FileNotFoundError
            return operation(path, *args, **kwargs)

        return observe

    def unexpected_drive(*args):
        pytest.fail("drive lookup before lexical validation")

    monkeypatch.setattr(os, "stat", intercept(os.stat))
    monkeypatch.setattr(os, "lstat", intercept(os.lstat))
    monkeypatch.setattr(windows_storage.wf, "GetDriveType", unexpected_drive)
    argv = (
        ["mcp", "--local", value]
        if command == "mcp"
        else ["local", "--directory", value, "capabilities"]
    )
    result = CliRunner().invoke(app, argv)
    assert result.exit_code == 1 and "LOCAL_STORAGE_UNAVAILABLE" in result.output
    assert "notebook-check" not in result.output
    assert lookups == []
