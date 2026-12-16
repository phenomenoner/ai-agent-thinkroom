"""One typed command vocabulary for stdio MCP and JSON-stdin agent clients."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Annotated, Any, Literal

from pydantic import Field, StrictInt, StringConstraints

from . import __version__
from .agent_views import Relationship, Row, Section
from .local import LocalResearch
from .rooms import BranchReport, Critique, Decision, Failure
from .schemas import Source, StrictModel
from .sdk import ThinkroomClient

Key = Annotated[
    str,
    StringConstraints(strip_whitespace=False, min_length=1, max_length=128, pattern=r"^[!-~]+$"),
]
Count = Annotated[StrictInt, Field(ge=2, le=6)]


class SharedInputs(StrictModel):
    question: str = Field(min_length=10, max_length=10000)
    context: str | None = Field(default=None, max_length=100000)
    domain: Literal["generic", "coding", "trading"] = "generic"
    sources: list[Source] = Field(default_factory=list, max_length=12)
    idempotency_key: Key | None = None


class Start(SharedInputs):
    branch_count: Count = 3


class OpenRoom(SharedInputs):
    branch_count: Count | None = None
    lenses: list[Annotated[str, Field(min_length=1, max_length=240)]] | None = Field(
        default=None, min_length=2, max_length=6
    )


class Job(StrictModel):
    job_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")


class Page(Job):
    section: Section
    branch_id: str | None = Field(default=None, min_length=1, max_length=128)
    evidence_id: str | None = Field(default=None, min_length=1, max_length=64)
    source_id: str | None = Field(default=None, min_length=1, max_length=64)
    relationship: Relationship | None = None
    offset: StrictInt = Field(default=0, ge=0)
    limit: StrictInt = Field(default=5, ge=1, le=20)


class Wait(Job):
    wait_seconds: StrictInt = Field(default=0, ge=0, le=20)


class Submit(Job):
    branch_id: str = Field(pattern=r"^b[1-6]$")
    report: BranchReport | Failure


class Challenge(Job):
    review: Critique


class Resolve(Job):
    proposal: Decision


class Reassess(Job):
    sources: list[Source] = Field(min_length=1, max_length=12)
    idempotency_key: Key | None = None


class ListJobs(StrictModel):
    limit: StrictInt = Field(default=20, ge=1, le=100)
    cursor: str | None = Field(default=None, max_length=512)


@dataclass(frozen=True)
class AgentTool:
    description: str
    inputs: type[StrictModel]
    operation: Callable[..., Row] | None
    read_only: bool = False
    destructive: bool = False
    creates: bool = False

    def invoke(self, arguments: dict[str, Any], *, local: bool) -> Row:
        if self.operation is None:
            raise RuntimeError("tool metadata cannot execute a request")
        parsed = self.inputs.model_validate(arguments)
        if local:
            return self.operation(**dict(parsed))
        # Omit unused optional fields so basic submissions still work on older services.
        return self.operation(**parsed.model_dump(mode="json", exclude_unset=True))


def catalog(client: ThinkroomClient | LocalResearch | None = None) -> dict[str, AgentTool]:
    """Omit the client for storage-free discovery of local tool metadata."""
    local = not isinstance(client, ThinkroomClient)
    capabilities: Callable[[], Row] | None = None
    if isinstance(client, ThinkroomClient):
        capabilities = client.capabilities
    elif client is not None:
        capabilities = partial(local_capabilities, client)
    tools = {
        "thinkroom_capabilities": AgentTool(
            "Check mode, readiness and limits before research. Scripted results are demonstrations.",
            StrictModel,
            capabilities,
            read_only=True,
        ),
        "thinkroom_research": AgentTool(
            (
                "Open a private room. Supply 2–6 distinct lenses or use domain defaults. The caller supplies analysis. No model is invoked."
                if local
                else "Submit a provider research job. Reuse one stable idempotency key for the same request. Read the returned job_id with thinkroom_brief."
            ),
            OpenRoom if local else Start,
            client.research if client is not None else None,
            creates=True,
        ),
        "thinkroom_brief": AgentTool(
            (
                "Resume by job_id. Read pending branches, phase, evidence coverage, decision, dissent and next checks."
                if local
                else "Read compact status or decision, including omissions, dissent and evidence counts. Wait up to 20 seconds for completion without cancelling."
            ),
            Job if local else Wait,
            client.brief if client is not None else None,
            read_only=True,
        ),
        "thinkroom_inspect": AgentTool(
            "Read one page. assignment requires branch_id and omits sibling work. For source text use sources with source_id. Follow next_offset. Match evidence by (branch_id, evidence_id). A quote match does not verify a claim.",
            Page,
            client.inspect if client is not None else None,
            read_only=True,
        ),
        "thinkroom_revisit": AgentTool(
            "Start a new assessment of a finished decision with additional excerpts under new source IDs. Preserves the original. Compare changes after completion.",
            Reassess,
            client.revisit if client is not None else None,
            creates=True,
        ),
        "thinkroom_list_research": AgentTool(
            "List recent jobs, newest first. Resume with job_id or page with next_cursor.",
            ListJobs,
            client.list if client is not None else None,
            read_only=True,
        ),
        "thinkroom_cancel_research": AgentTool(
            "Stop further work on one job. A terminal result is unchanged.",
            Job,
            client.cancel if client is not None else None,
            destructive=True,
        ),
    }
    if not isinstance(client, ThinkroomClient):
        tools.update(
            {
                "thinkroom_submit_branch": AgentTool(
                    "Commit one assigned analysis or an explicit error. With source_id, evidence must be an exact excerpt. Results stay sealed until every branch reports.",
                    Submit,
                    client.branch if client is not None else None,
                ),
                "thinkroom_critique": AgentTool(
                    "After all branches report, compare their claims, name dissent and missing tests, and assess each successful branch exactly once.",
                    Challenge,
                    client.critique if client is not None else None,
                ),
                "thinkroom_decide": AgentTool(
                    "After critique, record a decision and its actual branch/evidence pairs. Preserve uncertainty. Choose NEED_MORE_EVIDENCE when appropriate.",
                    Resolve,
                    client.decide if client is not None else None,
                ),
            }
        )
    else:
        tools["thinkroom_get_research"] = AgentTool(
            "Retrieve the entire service job including original inputs. Prefer brief or inspect for bounded reads.",
            Job,
            client.get,
            read_only=True,
        )
    return tools


def local_capabilities(client: LocalResearch) -> Row:
    return {
        "mode": "local",
        "ready": client.ready(),
        "version": __version__,
        "provider_requests": False,
        "authorship": "caller_supplied",
        "verification": "exact excerpts only; factual claims remain unverified",
        "branch_count": {"min": 2, "max": 6},
        "domains": ["generic", "coding", "trading"],
        "max_sources": 12,
        "max_source_characters": 24000,
        "max_shared_characters": 100000,
        "retention": "owner_managed",
    }
