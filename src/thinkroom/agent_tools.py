"""One typed command vocabulary for stdio MCP and JSON-stdin agent clients."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Annotated, Any, Literal

from pydantic import Field, StrictInt, StringConstraints

from . import __version__
from .agent_views import Relationship, Row, Section
from .decision import DecisionFrame
from .local import LocalResearch
from .rooms import BranchReport, Critique, Decision, Failure
from .schemas import Source, StrictModel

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


class OpenRoom(SharedInputs):
    frame: DecisionFrame | None = None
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


def catalog(client: LocalResearch | None = None) -> dict[str, AgentTool]:
    """Omit the client for storage-free discovery of tool metadata."""
    capabilities = partial(local_capabilities, client) if client is not None else None
    tools = {
        "thinkroom_capabilities": AgentTool(
            "Check local readiness before comparing consequential options or rival causes. "
            "Skip routine work and questions one check settles. No model requests, network service or child agents.",
            StrictModel,
            capabilities,
            read_only=True,
        ),
        "thinkroom_research": AgentTool(
            "Open a new private local decision when competing predictions could change the action. "
            "Resume a known decision with thinkroom_brief. Prefer frame with options, decision_rule, "
            "uncertain_option, test and 2–6 hypotheses (claim, prediction). Otherwise supply lenses. "
            "You supply the analysis.",
            OpenRoom,
            client.research if client is not None else None,
            creates=True,
        ),
        "thinkroom_brief": AgentTool(
            "Resume a local decision. Read the next step, pending branches, counterevidence, warnings, and any final choice.",
            Job,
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
                "Cite branch/evidence pairs after critique. With a frame, choose an option, cite or dismiss each contradiction with a reason, and account for each new source in updates. Use NEED_MORE_EVIDENCE for the uncertain option.",
                Resolve,
                client.decide if client is not None else None,
            ),
        }
    )
    return tools


def local_capabilities(client: LocalResearch) -> Row:
    return {
        "mode": "local",
        "ready": client.ready(),
        "version": __version__,
        "provider_requests": False,
        "local_only": True,
        "decision_frame": True,
        "counterevidence_accounting": True,
        "source_impacts": True,
        "authorship": "caller_supplied",
        "verification": "exact excerpts only; factual claims remain unverified",
        "branch_count": {"min": 2, "max": 6},
        "domains": ["generic", "coding", "trading"],
        "max_sources": 12,
        "max_source_characters": 24000,
        "max_shared_characters": 100000,
        "retention": "owner_managed",
    }
