import json

import pytest

from bamdeploy.scanner import scan_project


def test_detects_nextjs(tmp_path):
    (tmp_path / "package.json").write_text(json.dumps({
        "dependencies": {"next": "15.0.0", "react": "19.0.0"}
    }), encoding="utf-8")
    result = scan_project(tmp_path)
    stacks = {item["stack"] for item in result["findings"]}
    assert {"Node.js", "Next.js", "React"} <= stacks
    assert result["mode"] == "read-only"


def test_unknown_project_is_explicit(tmp_path):
    assert scan_project(tmp_path)["findings"][0]["stack"] == "Unknown"


def test_rejects_file_as_project(tmp_path):
    file_path = tmp_path / "file.txt"
    file_path.write_text("x", encoding="utf-8")
    with pytest.raises(NotADirectoryError):
        scan_project(file_path)
