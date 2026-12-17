"""Read-only, evidence-based project stack detection."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class Finding:
    stack: str
    evidence: tuple[str, ...]
    confidence: str
    notes: str


def scan_project(path: str | Path) -> dict:
    root = Path(path).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(f"Project path is not a directory: {root}")

    findings: list[Finding] = []
    checks = [
        ("Node.js", ["package.json"], "high"),
        ("PHP", ["composer.json"], "high"),
        ("Python", ["pyproject.toml", "requirements.txt", "Pipfile", "setup.py"], "medium"),
        ("Ruby", ["Gemfile"], "high"),
        ("Java/Maven", ["pom.xml"], "high"),
        ("Java/Gradle", ["build.gradle", "build.gradle.kts"], "high"),
        ("Go", ["go.mod"], "high"),
        ("Rust", ["Cargo.toml"], "high"),
        ("Docker", ["Dockerfile", "compose.yaml", "docker-compose.yml"], "medium"),
    ]
    for stack, names, confidence in checks:
        evidence = [name for name in names if (root / name).is_file()]
        if evidence:
            findings.append(Finding(stack, tuple(evidence), confidence,
                "Manifest/configuration detected; build and runtime compatibility are not verified."))

    dotnet = sorted(p.name for pattern in ("*.csproj", "*.sln") for p in root.glob(pattern) if p.is_file())
    if dotnet:
        findings.append(Finding(".NET", tuple(dotnet), "medium", "Potential .NET project detected."))

    package_file = root / "package.json"
    if package_file.is_file():
        try:
            package = json.loads(package_file.read_text(encoding="utf-8"))
            deps = {**package.get("dependencies", {}), **package.get("devDependencies", {})}
            for label, key in [
                ("Next.js", "next"), ("React", "react"), ("Vue", "vue"),
                ("Nuxt", "nuxt"), ("Angular", "@angular/core"), ("Express", "express")
            ]:
                if key in deps:
                    findings.append(Finding(label, (f"package.json dependency: {key}",), "high",
                        "Framework dependency declared; build behavior is not verified."))
        except (json.JSONDecodeError, UnicodeDecodeError, AttributeError, TypeError):
            findings.append(Finding("Node.js manifest warning", ("package.json",), "low",
                "package.json is invalid or unreadable; framework inference was skipped."))

    composer_file = root / "composer.json"
    if composer_file.is_file():
        try:
            composer = json.loads(composer_file.read_text(encoding="utf-8"))
            deps = {**composer.get("require", {}), **composer.get("require-dev", {})}
            for label, key in [("Laravel", "laravel/framework"),
                               ("Symfony", "symfony/framework-bundle")]:
                if key in deps:
                    findings.append(Finding(label, (f"composer.json dependency: {key}",), "high",
                        "Framework dependency declared."))
        except (json.JSONDecodeError, UnicodeDecodeError, AttributeError, TypeError):
            findings.append(Finding("PHP manifest warning", ("composer.json",), "low",
                "composer.json is invalid or unreadable."))

    if not findings:
        findings.append(Finding("Unknown", (), "low",
            "No recognized project manifest found. Manual review is required."))

    return {
        "path": str(root),
        "mode": "read-only",
        "findings": [asdict(item) for item in findings],
        "warnings": [
            "Detection is evidence-based and does not guarantee build or runtime compatibility.",
            "No files were modified and no project commands were executed."
        ],
    }
