import zipfile

import pytest

from bamdeploy.archive import UnsafeArchiveError, inspect_zip


def test_inspects_zip_without_extracting(tmp_path):
    path = tmp_path / "ok.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("app/package.json", "{}")
    result = inspect_zip(str(path))
    assert result["safe_to_extract"] is True
    assert result["files"] == 1
    assert result["mode"] == "inspect-only"


@pytest.mark.parametrize("member", ["../escape.txt", "/etc/passwd", "a/../../escape"])
def test_rejects_unsafe_paths(tmp_path, member):
    path = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(member, "bad")
    with pytest.raises(UnsafeArchiveError):
        inspect_zip(str(path))
