"""Interactive terminal interface for safe project inspection."""
from __future__ import annotations

import json

from textual.app import App, ComposeResult
from textual.containers import Vertical
from textual.widgets import Button, Footer, Header, Input, Static

from bamdeploy.runtime import inspect_runtime
from bamdeploy.scanner import scan_project


class BamDeployApp(App):
    TITLE = "BamDeploy Ultimate"
    SUB_TITLE = "Read-only project inspector"
    CSS = """
    Screen { padding: 1 2; }
    #panel { height: auto; border: round $accent; padding: 1 2; }
    #project-path { margin: 1 0; }
    #actions { height: auto; layout: horizontal; }
    #actions Button { margin-right: 1; }
    #result { height: 1fr; overflow-y: auto; border: round $surface; padding: 1; }
    """

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="panel"):
            yield Static("Enter a project directory. Inspection never executes project code.")
            yield Input(placeholder="/var/www/my-project", id="project-path")
            with Vertical(id="actions"):
                yield Button("Scan project", id="scan", variant="primary")
                yield Button("Runtime requirements", id="runtime")
        yield Static("Waiting for a project path.", id="result")
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        raw_path = self.query_one("#project-path", Input).value.strip()
        output = self.query_one("#result", Static)
        if not raw_path:
            output.update("Please enter a project directory.")
            return
        try:
            data = scan_project(raw_path) if event.button.id == "scan" else inspect_runtime(raw_path)
            output.update(json.dumps(data, indent=2, ensure_ascii=False))
        except (OSError, ValueError) as exc:
            output.update(f"Inspection failed: {exc}")


def main() -> None:
    BamDeployApp().run()
