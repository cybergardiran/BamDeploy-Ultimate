import json

from bamdeploy.build_plan import create_build_plan


def test_node_plan_uses_lockfile_and_declared_scripts(tmp_path):
    (tmp_path / "package-lock.json").write_text("{}")
    (tmp_path / "package.json").write_text(json.dumps({
        "dependencies": {"next": "15.0.0"},
        "scripts": {"build": "next build", "start": "next start"},
    }))
    report = create_build_plan(tmp_path)
    commands = [step["command"] for step in report["steps"]]
    assert "npm ci" in commands
    assert "npm run build" in commands
    assert "npm start" in commands
    assert report["execution_performed"] is False


def test_php_laravel_plan_is_suggested_not_executed(tmp_path):
    (tmp_path / "composer.json").write_text('{"require":{"laravel/framework":"^11.0"}}')
    (tmp_path / "artisan").write_text("#!/usr/bin/env php\n")
    report = create_build_plan(tmp_path)
    assert any(step["command"].startswith("composer install") for step in report["steps"])
    assert any(step["command"] == "php artisan optimize" for step in report["steps"])
    assert report["execution_performed"] is False


def test_python_plan_detects_requirements(tmp_path):
    (tmp_path / "requirements.txt").write_text("flask==3.0.0\n")
    report = create_build_plan(tmp_path)
    assert report["steps"][0]["command"] == "python -m pip install -r requirements.txt"


def test_unknown_project_has_no_execution_recipe(tmp_path):
    report = create_build_plan(tmp_path)
    assert report["steps"] == []
    assert report["execution_performed"] is False
