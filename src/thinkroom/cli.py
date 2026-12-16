from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, TypeVar, cast

import typer
import uvicorn
from pydantic import ValidationError

from .agent_views import Section
from .api import create_app
from .config import Settings
from .schemas import Revisit
from .sdk import ThinkroomClient, ThinkroomError
from .service import ThinkroomService

app = typer.Typer(help="Thinkroom AI research")
skills_app = typer.Typer(help="Manage Agent Skills")
verify_app = typer.Typer(help="Verify an installed Thinkroom runtime")
app.add_typer(skills_app, name="skills")
app.add_typer(verify_app, name="verify")
_T = TypeVar("_T")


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


def _remote(operation: Callable[[], _T]) -> _T:  # noqa: UP047
    try:
        return operation()
    except ThinkroomError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from None


@app.command()
def research(
    question: str = typer.Option(..., "--question"),
    context: str | None = None,
    domain: str = "generic",
    branch_count: int = 3,
    idempotency_key: str | None = None,
    endpoint: str | None = None,
    sources_stdin: bool = typer.Option(
        False, "--sources-stdin", help="Read an array of source excerpts from standard input."
    ),
) -> None:
    extra = {"sources": _read_sources()} if sources_stdin else {}
    print(
        json.dumps(
            _remote(
                lambda: ThinkroomClient(endpoint).research(
                    question,
                    context=context,
                    domain=domain,
                    branch_count=branch_count,
                    **extra,
                    idempotency_key=idempotency_key,
                )
            ),
            indent=2,
        )
    )


@app.command("get")
def get(job_id: str, endpoint: str | None = None) -> None:
    print(json.dumps(_remote(lambda: ThinkroomClient(endpoint).get(job_id)), indent=2))


@app.command("list")
def list_jobs(endpoint: str | None = None, limit: int = 20, cursor: str | None = None) -> None:
    print(
        json.dumps(
            _remote(lambda: ThinkroomClient(endpoint).list(limit=limit, cursor=cursor)), indent=2
        )
    )


@app.command()
def cancel(job_id: str, endpoint: str | None = None) -> None:
    print(json.dumps(_remote(lambda: ThinkroomClient(endpoint).cancel(job_id)), indent=2))


@app.command()
def serve(host: str | None = None, port: int | None = None) -> None:
    overrides: dict[str, object] = {}
    if host is not None:
        overrides["host"] = host
    if port is not None:
        overrides["port"] = port
    settings = Settings.from_env(**overrides)
    uvicorn.run(create_app(ThinkroomService(settings)), host=settings.host, port=settings.port)


@app.command()
def capabilities(endpoint: str | None = None) -> None:
    """Check the service mode and limits without spending a model call."""
    print(json.dumps(_remote(ThinkroomClient(endpoint).capabilities), ensure_ascii=False))


@app.command()
def brief(
    job_id: str, wait_seconds: int = typer.Option(0, min=0, max=20), endpoint: str | None = None
) -> None:
    """Read a compact brief. Waiting never cancels the job."""
    print(
        json.dumps(
            _remote(lambda: ThinkroomClient(endpoint).brief(job_id, wait_seconds)),
            ensure_ascii=False,
        )
    )


@app.command("inspect")
def inspect_job(
    job_id: str,
    section: str = typer.Option(...),
    branch_id: str | None = None,
    evidence_id: str | None = None,
    source_id: str | None = None,
    relationship: str | None = None,
    offset: int = 0,
    limit: int = 5,
    endpoint: str | None = None,
) -> None:
    """Read one page of branches, evidence, checks, critique, decision or changes."""
    print(
        json.dumps(
            _remote(
                lambda: ThinkroomClient(endpoint).inspect(
                    job_id,
                    cast(Section, section),
                    branch_id=branch_id,
                    evidence_id=evidence_id,
                    source_id=source_id,
                    relationship=relationship,
                    offset=offset,
                    limit=limit,
                )
            ),
            ensure_ascii=False,
        )
    )


def _read_json() -> Any:
    data = sys.stdin.buffer.read(1_000_001)
    if len(data) > 1_000_000:
        raise typer.BadParameter("PAYLOAD_TOO_LARGE")
    try:
        return json.loads(data)
    except (ValueError, RecursionError):
        raise typer.BadParameter("INVALID_ARGUMENT: expected JSON on stdin") from None


def _read_sources() -> list[dict[str, Any]]:
    try:
        return Revisit(sources=_read_json()).model_dump(mode="json")["sources"]
    except ValidationError:
        raise typer.BadParameter("INVALID_ARGUMENT: invalid source list") from None


@app.command()
def revisit(job_id: str, idempotency_key: str | None = None, endpoint: str | None = None) -> None:
    """Start a fresh assessment with an array of additional sources on stdin."""
    sources = _read_sources()
    print(
        json.dumps(
            _remote(
                lambda: ThinkroomClient(endpoint).revisit(
                    job_id, sources, idempotency_key=idempotency_key
                )
            ),
            ensure_ascii=False,
        )
    )


@app.command()
def local(
    directory: Annotated[Path | None, typer.Option("--directory")] = None,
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
        result = invoke_tool(catalog(open_notebook(directory)), name, payload, local=True)
    except (NotebookOpenError, ToolError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from None
    print(json.dumps(result, ensure_ascii=False))


@app.command()
def mcp(
    local: Annotated[
        Path | None,
        typer.Option(
            "--local",
            help="Caller-operated research in a private directory, without a provider or service.",
        ),
    ] = None,
) -> None:
    """Run the stdio server. By default it connects to the configured research service."""
    from .local import NotebookOpenError
    from .mcp import run_stdio

    try:
        run_stdio(local)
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
