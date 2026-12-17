"""Command-line interface."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from bamdeploy.archive import UnsafeArchiveError, inspect_zip
from bamdeploy.deployment import DeploymentPlanError, create_deployment_plan
from bamdeploy.runtime import inspect_runtime
from bamdeploy.scanner import scan_project


def write_report(data: dict, output: str | None) -> None:
    rendered = json.dumps(data, indent=2, ensure_ascii=False)
    if output:
        Path(output).write_text(rendered + "\n", encoding="utf-8")
        print(f"Report written: {output}")
    else:
        print(rendered)


def main() -> int:
    parser = argparse.ArgumentParser(prog="bamdeploy", description="Safety-first project inspection")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_text in [
        ("scan", "Read-only project stack scan"),
        ("runtime", "Inspect declared runtime constraints without executing commands"),
    ]:
        command = sub.add_parser(name, help=help_text)
        command.add_argument("path")
        command.add_argument("--json", dest="output")
    plan = sub.add_parser("plan", help="Create a non-mutating deployment plan")
    plan.add_argument("source")
    plan.add_argument("target")
    plan.add_argument("--release-id", required=True)
    plan.add_argument("--json", dest="output")
    sub.add_parser("tui", help="Launch the interactive terminal inspector")
    archive = sub.add_parser("inspect-zip", help="Inspect ZIP without extracting")
    archive.add_argument("path")
    archive.add_argument("--json", dest="output")
    args = parser.parse_args()

    if args.command == "tui":
        from bamdeploy.tui import main as tui_main
        tui_main()
        return 0

    try:
        if args.command == "scan":
            write_report(scan_project(args.path), args.output)
        elif args.command == "runtime":
            write_report(inspect_runtime(args.path), args.output)
        elif args.command == "plan":
            write_report(create_deployment_plan(args.source, args.target, args.release_id), args.output)
        else:
            write_report(inspect_zip(args.path), args.output)
    except (OSError, ValueError, UnsafeArchiveError, DeploymentPlanError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
