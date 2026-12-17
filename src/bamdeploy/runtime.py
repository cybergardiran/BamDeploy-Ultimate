"""Read-only inspection of runtime requirements declared by project files."""
from __future__ import annotations

import json
import re
from pathlib import Path


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None


def inspect_runtime(path: str | Path) -> dict:
    root = Path(path).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(f"Project path is not a directory: {root}")

    requirements: list[dict[str, str]] = []
    warnings: list[str] = []
    lockfiles = [
        name for name in (
            "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb",
            "poetry.lock", "uv.lock", "Pipfile.lock", "requirements.txt", "composer.lock",
            "Gemfile.lock", "Cargo.lock", "go.sum",
        ) if (root / name).is_file()
    ]
    manager_files = [
        name for name in (
            ".nvmrc", ".node-version", ".python-version", ".ruby-version",
            ".java-version", ".go-version", ".tool-versions", ".mise.toml",
        ) if (root / name).is_file()
    ]

    for filename, runtime in [
        (".nvmrc", "Node.js"),
        (".node-version", "Node.js"),
        (".python-version", "Python"),
        (".ruby-version", "Ruby"),
    ]:
        value = _read_text(root / filename)
        if value:
            requirements.append({"runtime": runtime, "constraint": value, "source": filename})

    package_json = root / "package.json"
    if package_json.is_file():
        try:
            package = json.loads(package_json.read_text(encoding="utf-8"))
            engines = package.get("engines", {})
            if isinstance(engines, dict):
                for runtime in ("node", "npm", "pnpm", "yarn"):
                    value = engines.get(runtime)
                    if isinstance(value, str) and value.strip():
                        requirements.append({
                            "runtime": runtime.capitalize(),
                            "constraint": value.strip(),
                            "source": "package.json:engines",
                        })
        except (json.JSONDecodeError, UnicodeDecodeError, AttributeError, TypeError):
            warnings.append("package.json is invalid; its engine constraints were skipped.")

    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        text = _read_text(pyproject)
        if text:
            match = re.search(r"(?m)^requires-python\s*=\s*['\"]([^'\"]+)['\"]", text)
            if match:
                requirements.append({
                    "runtime": "Python",
                    "constraint": match.group(1),
                    "source": "pyproject.toml:project.requires-python",
                })

    composer_json = root / "composer.json"
    if composer_json.is_file():
        try:
            composer = json.loads(composer_json.read_text(encoding="utf-8"))
            php = composer.get("require", {}).get("php")
            if isinstance(php, str) and php.strip():
                requirements.append({
                    "runtime": "PHP",
                    "constraint": php.strip(),
                    "source": "composer.json:require.php",
                })
        except (json.JSONDecodeError, UnicodeDecodeError, AttributeError, TypeError):
            warnings.append("composer.json is invalid; PHP constraints were skipped.")

    if not requirements:
        warnings.append("No explicit runtime constraints were found.")

    return {
        "path": str(root),
        "mode": "read-only",
        "requirements": requirements,
        "lockfiles": lockfiles,
        "runtime_manager_files": manager_files,
        "warnings": warnings + [
            "Constraints are read from project metadata only.",
            "No runtime versions were installed, invoked or validated."
        ],
    }
