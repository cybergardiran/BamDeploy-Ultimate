import json

from bamdeploy.runtime import inspect_runtime


def test_reads_declared_node_and_python_constraints(tmp_path):
    (tmp_path / ".nvmrc").write_text("22", encoding="utf-8")
    pyproject_text = "[project]" + chr(10) + 'requires-python = ">=3.11,<3.14"' + chr(10)
    (tmp_path / "pyproject.toml").write_text(pyproject_text, encoding="utf-8")
    (tmp_path / "package.json").write_text(json.dumps({
        "engines": {"node": ">=20"}
    }), encoding="utf-8")

    result = inspect_runtime(tmp_path)
    pairs = {(item["runtime"], item["constraint"]) for item in result["requirements"]}
    assert ("Node.js", "22") in pairs
    assert ("Node", ">=20") in pairs
    assert ("Python", ">=3.11,<3.14") in pairs
    assert result["mode"] == "read-only"


def test_runtime_unknown_is_not_guessed(tmp_path):
    result = inspect_runtime(tmp_path)
    assert result["requirements"] == []
    assert any("No explicit" in warning for warning in result["warnings"])
