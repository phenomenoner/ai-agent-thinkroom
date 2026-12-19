"""Source-only v0.3 service adapter for compatibility tests. Not distributed."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, TypeVar, cast

import typer
import uvicorn
from pydantic import ValidationError

from .agent_views import Section
from .api import create_app
from .cli import _read_json
from .config import Settings
from .schemas import Revisit
from .sdk import ThinkroomClient, ThinkroomError
from .service import ThinkroomService

app = typer.Typer(help="Thinkroom AI research")
_T = TypeVar("_T")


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
def mcp() -> None:
    """Exercise the historical service transport."""
    from .legacy_mcp import run_stdio

    run_stdio()


if __name__ == "__main__":
    app()
