"""Exercise the managed release bundle, including a failed in-place upgrade."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from thinkroom import skills


def _install_previous(root):
    # Unchanged agent metadata is shared. Validate every byte against the old manifest.
    fixture = Path(__file__).parent / "fixtures" / "skills-v041"
    raw = (fixture / "manifest.json.txt").read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    assert digest == "aa669dbd1305b0cfde9a8fa707060b5ac41d0b7621f563f859cd9a13eba24f53"
    manifest = json.loads(raw)
    root.mkdir(mode=0o700)
    for entry in manifest["entries"]:
        rel = Path(entry["path"])
        src = (
            fixture / (rel.parent.name + ".txt") if rel.name == "SKILL.md" else skills.BUNDLE / rel
        )
        data = src.read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"]
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    receipt = root / skills.RECEIPT_REL
    receipt.parent.mkdir()
    receipt.write_bytes(
        (
            json.dumps(
                {
                    "receipt_version": "1",
                    "bundle_version": "0.4.1",
                    "manifest_sha256": digest,
                    "files": manifest["entries"],
                },
                indent=2,
            )
            + "\n"
        ).encode()
    )


def _files(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_upgrade_from_previous_bundle_preserves_custom_files(tmp_path):
    root = tmp_path / "skills"
    _install_previous(root)
    note = root / "notes"
    note.write_text("keep")
    planned = skills.status(root)
    assert len(planned) == 8
    assert all(
        p["classification"] == ("UPDATE" if p["path"].endswith(".md") else "EXACT") for p in planned
    )
    assert skills.install(root) == planned
    assert {e["classification"] for e in skills.install(root)} == {"EXACT"}
    before = _files(root)
    path = root / "thinkroom-operate/SKILL.md"
    path.write_bytes(b"personal edits")
    modified = _files(root)
    for action in (skills.install, skills.uninstall):
        with pytest.raises(ValueError, match="DIVERGED"):
            action(root)
        assert _files(root) == modified
    path.write_bytes(before[path.relative_to(root)])
    skills.uninstall(root)
    assert _files(root) == {Path("notes"): b"keep"}


@pytest.mark.parametrize("upgrade", [False, True])
def test_failed_publication_restores_the_complete_tree(tmp_path, monkeypatch, upgrade):
    root = tmp_path / "skills"
    if upgrade:
        _install_previous(root)
    before = _files(root)
    if os.name == "nt":
        from thinkroom.windows_skills import WindowsTree as Tree
    else:
        from thinkroom.skills import _SecureTree as Tree
    publish = Tree.publish

    def stop_at_receipt(self, relative, data, previous):
        if relative == skills.RECEIPT_REL.as_posix():
            raise OSError("interrupted")
        return publish(self, relative, data, previous)

    monkeypatch.setattr(Tree, "publish", stop_at_receipt)
    with pytest.raises(OSError, match="interrupted"):
        skills.install(root)
    assert _files(root) == before
    if not upgrade:
        assert not root.exists()
