from __future__ import annotations

import zipfile

import pytest

from bamdeploy.backup import BackupError, create_filesystem_backup, restore_filesystem_backup


def test_backup_and_restore_round_trip(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "config.txt").write_text("non-secret fixture", encoding="utf-8")
    nested = source / "data"
    nested.mkdir()
    (nested / "record.json").write_text('{"ok":true}', encoding="utf-8")
    backup = tmp_path / "backup.zip"

    created = create_filesystem_backup(source, backup)
    restored = tmp_path / "restored"
    result = restore_filesystem_backup(backup, restored)

    assert created["verified"] is True
    assert result["database_restored"] is False
    assert (restored / "config.txt").read_text(encoding="utf-8") == "non-secret fixture"
    assert (restored / "data" / "record.json").is_file()
    assert backup.stat().st_mode & 0o777 == 0o600


def test_backup_rejects_symlink_in_source(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    (source / "link.txt").symlink_to(outside)

    with pytest.raises(BackupError, match="Non-regular"):
        create_filesystem_backup(source, tmp_path / "backup.zip")


def test_backup_must_be_outside_source_tree(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    with pytest.raises(BackupError, match="outside"):
        create_filesystem_backup(source, source / "backup.zip")


def test_restore_never_overwrites_existing_destination(tmp_path):
    backup = tmp_path / "backup.zip"
    with zipfile.ZipFile(backup, "w") as archive:
        archive.writestr("safe.txt", "safe")
    destination = tmp_path / "existing"
    destination.mkdir()

    with pytest.raises(BackupError, match="new absolute"):
        restore_filesystem_backup(backup, destination)


def test_restore_rejects_zip_traversal(tmp_path):
    backup = tmp_path / "bad.zip"
    with zipfile.ZipFile(backup, "w") as archive:
        archive.writestr("../escape.txt", "bad")

    with pytest.raises(ValueError):
        restore_filesystem_backup(backup, tmp_path / "restored")
    assert not (tmp_path / "escape.txt").exists()
