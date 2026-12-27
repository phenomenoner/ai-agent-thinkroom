from __future__ import annotations

import json
import os
import sys
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import typer

app = typer.Typer(help="Local decisions for AI agents")
skills_app = typer.Typer(help="Manage Agent Skills")
verify_app = typer.Typer(help="Verify an installed Thinkroom runtime")
app.add_typer(skills_app, name="skills")
app.add_typer(verify_app, name="verify")


class AgentProfile(StrEnum):
    CODEX = "codex"
    HERMES = "hermes"


def _skills_target(target: str | None, profile: AgentProfile | None) -> str:
    if (target is None) == (profile is None):
        raise typer.BadParameter("choose exactly one of --target or --profile")
    if target is not None:
        return target
    assert profile is not None
    if profile is AgentProfile.CODEX:
        return str(Path.home() / ".agents" / "skills")
    configured_hermes_home = os.environ.get("HERMES_HOME")
    if configured_hermes_home is None:
        hermes_home = Path.home() / ".hermes"
    else:
        if not configured_hermes_home:
            raise typer.BadParameter("HERMES_HOME may not be empty")
        hermes_home = Path(configured_hermes_home)
        if not hermes_home.is_absolute():
            raise typer.BadParameter("HERMES_HOME must be an absolute path")
    return str(hermes_home / "skills")


def _read_json() -> Any:
    data = sys.stdin.buffer.read(1_000_001)
    if len(data) > 1_000_000:
        raise typer.BadParameter("PAYLOAD_TOO_LARGE")
    try:
        return json.loads(data)
    except (ValueError, RecursionError):
        raise typer.BadParameter("INVALID_ARGUMENT: expected JSON on stdin") from None


@app.command()
def local(
    # Accept strings so the CLI parser cannot stat an unadmitted notebook path.
    directory: Annotated[str | None, typer.Option("--directory")] = None,
    tool: Annotated[str | None, typer.Argument()] = None,
    schema: bool = False,
) -> None:
    """List tools or inspect TOOL --schema without opening a notebook.

    To run a tool, pass --directory DIR and JSON on stdin. Both submit-branch
    and submit_branch refer to the MCP tool thinkroom_submit_branch.
    """
    from mcp.server.fastmcp.exceptions import ToolError

    from .agent_tools import catalog
    from .local import NotebookOpenError, open_notebook
    from .mcp import invoke_tool

    tools = catalog()
    if not tool:
        print(json.dumps({name: spec.description for name, spec in tools.items()}, indent=2))
        return
    verb = tool.replace("-", "_")
    name = verb if verb.startswith("thinkroom_") else "thinkroom_" + verb
    if name not in tools:
        raise typer.BadParameter("UNKNOWN_TOOL. Run thinkroom local to list available tools.")
    if schema:
        print(json.dumps(tools[name].inputs.model_json_schema(), indent=2))
        return
    if directory is None:
        raise typer.BadParameter("Provide --directory DIR to run a local tool.")
    payload = {} if name == "thinkroom_capabilities" else _read_json()
    if not isinstance(payload, dict):
        raise typer.BadParameter("INVALID_ARGUMENT: expected an object")
    try:
        result = invoke_tool(catalog(open_notebook(Path(directory))), name, payload, local=True)
    except (NotebookOpenError, ToolError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from None
    print(json.dumps(result, ensure_ascii=False))


@app.command()
def mcp(
    local: Annotated[
        str | None,
        typer.Option(
            "--local",
            help="Caller-operated research in a private directory, without a provider or service.",
        ),
    ] = None,
) -> None:
    """Run a local stdio server. The default directory is ~/.thinkroom-local."""
    from .local import NotebookOpenError
    from .mcp import run_stdio

    try:
        run_stdio(Path(local) if local is not None else Path.home() / ".thinkroom-local")
    except NotebookOpenError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from None


@skills_app.command("install")
def skills_install(
    target: Annotated[str | None, typer.Option("--target")] = None,
    profile: Annotated[AgentProfile | None, typer.Option("--profile", case_sensitive=False)] = None,
) -> None:
    from .skills import install

    print(json.dumps(install(_skills_target(target, profile)), indent=2))


@skills_app.command("status")
def skills_status(
    target: Annotated[str | None, typer.Option("--target")] = None,
    profile: Annotated[AgentProfile | None, typer.Option("--profile", case_sensitive=False)] = None,
) -> None:
    from .skills import status

    print(json.dumps(status(_skills_target(target, profile)), indent=2))


@skills_app.command("uninstall")
def skills_uninstall(
    target: Annotated[str | None, typer.Option("--target")] = None,
    profile: Annotated[AgentProfile | None, typer.Option("--profile", case_sensitive=False)] = None,
) -> None:
    from .skills import uninstall

    uninstall(_skills_target(target, profile))
    print("uninstalled")


@app.command()
def evaluate(
    key: Annotated[Path, typer.Option("--key", help="Sealed answer key (JSONL).")],
    runs: Annotated[Path, typer.Option("--runs", help="One row per case, update, repeat and arm.")],
    baseline: str = "direct",
    candidate: str = "thinkroom",
    repeats: Annotated[int, typer.Option(min=1, max=100)] = 1,
) -> None:
    """Compare two matched sets of decisions offline. Never starts an agent."""
    from .evaluation import Episode, Trial, compare, parse_rows

    try:
        with key.open(encoding="utf-8-sig") as source:
            answers = parse_rows(source, Episode)
        with runs.open(encoding="utf-8-sig") as source:
            trials = parse_rows(source, Trial)
        report = compare(answers, trials, baseline, candidate, repeats)
    except (ValueError, OSError, RecursionError):
        typer.echo(
            "EVALUATION_INVALID: check the schemas, arms, conditions and complete paired coverage.",
            err=True,
        )
        raise typer.Exit(code=1) from None
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))


@verify_app.command("agent")
def verify_agent_command() -> None:
    """Exercise local MCP, restart and reassessment with temporary synthetic data."""
    from .verify_agent import verify_agent

    print(json.dumps(verify_agent(), sort_keys=True))


@verify_app.command("package")
def verify_package_command() -> None:
    from .verification import verify_package

    print(json.dumps(verify_package(), sort_keys=True))


@verify_app.command("process")
def verify_process_command() -> None:
    from .verification import verify_process

    print(json.dumps(verify_process(), sort_keys=True))


if __name__ == "__main__":
    app()
