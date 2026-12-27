"""Agent tools over an actual MCP stdio connection, with no network or configured provider."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from contextlib import asynccontextmanager

import httpx
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_agent_rooms import LENSES, QUESTION, SOURCE, decision, report, review
from typer.testing import CliRunner

from thinkroom.cli import app
from thinkroom.sdk import ThinkroomClient


@asynccontextmanager
async def session_at(root, *, greeting=None):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "thinkroom", "mcp", "--local", str(root)],
        env={
            **os.environ,
            "THINKROOM_ENDPOINT": "http://127.0.0.1:1",
            "THINKROOM_BACKEND": "invalid",
        },
    )
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            initialized = await session.initialize()
            if greeting is not None:
                greeting.append(initialized.instructions)
            yield session


async def call(session, name, **args):
    result = await session.call_tool("thinkroom_" + name, args)
    assert not result.isError, result.content
    assert result.structuredContent == json.loads(result.content[0].text)
    return result.structuredContent


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="Source-only POSIX service. The released local stdio path runs on both platforms.",
)
async def test_service_stdio_handles_scripted_queue_without_full_context_reads(tmp_path):
    from thinkroom.legacy_verification import _available_loopback_port, _stop_process, _wait_ready

    port = _available_loopback_port()
    endpoint = f"http://127.0.0.1:{port}"
    env = {
        **os.environ,
        "THINKROOM_BACKEND": "scripted",
        "THINKROOM_ENDPOINT": endpoint,
        "THINKROOM_DATABASE_URL": f"sqlite+aiosqlite:///{tmp_path / 'service.db'}",
    }
    server = subprocess.Popen(
        [sys.executable, "-m", "thinkroom.legacy_cli", "serve", "--port", str(port)],
        cwd=tmp_path,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_ready(port, server)
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "thinkroom.legacy_cli", "mcp"],
            env=env,
            cwd=tmp_path,
        )
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                caps = await call(client, "capabilities")
                assert caps["mode"] == "service" and caps["demonstration"] and caps["ready"]
                data = {
                    "question": QUESTION,
                    "context": "x" * 32000,
                    "sources": [SOURCE],
                    "idempotency_key": "service-client",
                }
                job = (await call(client, "research", **data))["job_id"]
                result = await call(client, "brief", job_id=job, wait_seconds=5)
                assert result["state"] == "succeeded" and "scripted_demo" in result["warnings"]
                assert (await call(client, "research", **data))["job_id"] == job
                detail = await call(client, "get_research", job_id=job)
                assert len(json.dumps(result)) < len(json.dumps(detail)) // 5
                assert detail["request"]["sources"] == [SOURCE]
                assert (await call(client, "inspect", job_id=job, section="evidence", limit=1))[
                    "next_offset"
                ] == 1
                child = await call(
                    client,
                    "revisit",
                    job_id=job,
                    sources=[{"id": "extra", "text": "Second observation"}],
                    idempotency_key="review-1",
                )
                updated = await call(client, "brief", job_id=child["job_id"], wait_seconds=5)
                assert updated["changes"]["uncited_new_source_ids"] == ["extra"]
                assert len((await call(client, "list_research"))["items"]) == 2
                assert (await call(client, "cancel_research", job_id=job))["state"] == "succeeded"
    finally:
        _stop_process(server)


async def test_mcp_discovery_names_a_read_only_entry_point_without_opening_a_room(tmp_path):
    greeting = []
    async with session_at(tmp_path / "local", greeting=greeting) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        # Clients may show only the first part of the server instructions at startup.
        assert "thinkroom_capabilities" in greeting[0][:160]
        assert tools["thinkroom_capabilities"].annotations.readOnlyHint
        assert (await call(client, "capabilities"))["mode"] == "local"
        assert (await call(client, "list_research"))["items"] == []


async def test_local_mcp_survives_host_restart_and_returns_joinable_evidence(tmp_path):
    root = tmp_path / "private"
    async with session_at(root) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        assert "thinkroom_get_research" not in tools
        assert tools["thinkroom_inspect"].annotations.readOnlyHint
        assert tools["thinkroom_submit_branch"].annotations.idempotentHint
        assert not tools["thinkroom_research"].annotations.openWorldHint
        assert tools["thinkroom_cancel_research"].annotations.destructiveHint
        caps = await call(client, "capabilities")
        assert caps["mode"] == "local" and not caps["provider_requests"]
        res = await call(client, "research", question=QUESTION, lenses=LENSES, sources=[SOURCE])
        job = res["job_id"]
        assert res["pending"] == ["b1", "b2"]
        res = await client.call_tool(
            "thinkroom_submit_branch",
            dict(job_id=job, branch_id="b1", report={"secret": "PRIVATE_MARKER"}),
        )
        assert res.isError and "PRIVATE_MARKER" not in str(res.content)
        data = await call(
            client,
            "submit_branch",
            job_id=job,
            branch_id="b1",
            report=report("hidden").model_dump(),
        )
        assert "hidden" not in str(data)
    async with session_at(root) as client:
        status = await call(client, "brief", job_id=job)
        assert status["pending"] == ["b2"]
        res = await client.call_tool("thinkroom_inspect", {"job_id": job, "section": "evidence"})
        assert res.isError and "SEALED" in str(res.content)
        assert "hidden" not in str(res.content)
        await call(
            client,
            "submit_branch",
            job_id=job,
            branch_id="b2",
            report=report("opposed").model_dump(),
        )
        items = await call(client, "inspect", job_id=job, section="claims", branch_id="b1")
        assert items["items"][0]["statement"] == "hidden"
        evidence = await call(
            client, "inspect", job_id=job, section="evidence", branch_id="b1", evidence_id="e1"
        )
        assert evidence["total"] == 1 and evidence["items"][0]["citation"]["match"] == "exact"
        await call(client, "critique", job_id=job, review=review().model_dump())
        final = await call(
            client, "decide", job_id=job, proposal=decision().model_dump(mode="json")
        )
        assert final["state"] == "succeeded" and final["decision"]["basis"][0]["branch_id"] == "b1"
        child = await call(
            client, "revisit", job_id=job, sources=[{"id": "b", "text": "Counterexample"}]
        )
        assert child["parent_job_id"] == job and child["decision"] is None
        assert (await call(client, "cancel_research", job_id=child["job_id"]))[
            "state"
        ] == "cancelled"
        listing = await call(client, "list_research", limit=1)
        next_page = await call(client, "list_research", cursor=listing["next_cursor"])
        assert next_page["items"][0]["job_id"] == job


def test_cli_uses_same_local_tools_and_does_not_accept_paths_as_tool_names(tmp_path):
    run = CliRunner()
    args = ["local", "--directory", str(tmp_path)]
    names = run.invoke(app, args)
    assert names.exit_code == 0 and "thinkroom_submit_branch" in names.stdout
    res = run.invoke(
        app,
        [*args, "research"],
        input=json.dumps(
            dict(question=QUESTION, domain="coding", branch_count=3, idempotency_key="case-15")
        ),
    )
    assert res.exit_code == 0, res.output
    job = json.loads(res.stdout)["job_id"]
    res = run.invoke(
        app,
        [*args, "inspect"],
        input=json.dumps(dict(job_id=job, branch_id="b2", section="assignment")),
    )
    assert "Modular refactor" in res.stdout
    assert run.invoke(app, [*args, "../../../secret"], input="{}").exit_code != 0
    res = run.invoke(
        app, [*args, "research"], input='{"question":"bad","context":"PRIVATE_MARKER"}'
    )
    assert res.exit_code != 0 and "PRIVATE_MARKER" not in res.output
    assert "INVALID_ARGUMENT" in res.output
    schema = run.invoke(app, [*args, "decide", "--schema"])
    assert schema.exit_code == 0 and "disposition" in schema.stdout


def test_service_sdk_and_cli_forward_typed_requests_without_retry(monkeypatch):
    calls = []

    def send(method, url, **kwargs):
        calls.append((method, url, kwargs))
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(httpx, "request", send)
    sdk = ThinkroomClient("http://127.0.0.1:12345")
    sdk.capabilities()
    sdk.brief("test", wait_seconds=9)
    sdk.inspect("test", "evidence", branch_id="one", relationship="contradicts")
    sdk.revisit("test", sources=[SOURCE], idempotency_key="same")
    assert len(calls) == 4
    assert calls[1][2]["params"] == {"wait_seconds": 9}
    assert calls[2][2]["params"]["relationship"] == "contradicts"
    assert calls[3][2]["headers"]["Idempotency-Key"] == "same"
    assert calls[3][2]["json"] == {"sources": [SOURCE]}
    run = CliRunner()
    for verb, args in [
        ("capabilities", []),
        ("brief", ["test", "--wait-seconds", "10"]),
        ("inspect", ["test", "--section", "claims", "--limit", "2"]),
        ("revisit", ["test", "--idempotency-key", "A"]),
    ]:
        from thinkroom.legacy_cli import app as service_app

        out = run.invoke(service_app, [verb, *args], input=json.dumps([SOURCE]))
        assert out.exit_code == 0, out.output
    assert len(calls) == 8
    assert calls[-1][2]["json"] == {"sources": [SOURCE]}
    assert calls[-1][2]["headers"]["Idempotency-Key"] == "A"


def test_bundled_agent_instructions_describe_the_installed_tools(tmp_path):
    from pathlib import Path

    from thinkroom import __version__
    from thinkroom.agent_tools import catalog
    from thinkroom.local import LocalResearch
    from thinkroom.skills import install

    target = tmp_path / "installed"
    install(target)
    guidance = (target / "thinkroom-operate/SKILL.md").read_text()
    for tool in catalog(LocalResearch(tmp_path / "agent")):
        assert tool in guidance
    assert "source_id" in guidance and "evidence_id" in guidance
    for name in (
        "thinkroom-install",
        "thinkroom-trigger",
        "thinkroom-operate",
        "thinkroom-compare-options-and-test-hypotheses",
    ):
        assert f'version: "{__version__}"' in (target / name / "SKILL.md").read_text()
    manifest = Path(__file__).parents[1] / "src/thinkroom/bundled_skills/manifest.json"
    assert json.loads(manifest.read_text())["product_version"] == __version__ == "0.5.0"


async def test_installed_skill_example_starts_one_resumable_comparison_after_discovery(tmp_path):
    from thinkroom.skills import install

    target = tmp_path / "installed"
    install(target)
    guide = (target / "thinkroom-operate/SKILL.md").read_text()
    request = json.loads(guide.split("```json", 1)[1].split("```", 1)[0])
    async with session_at(tmp_path / "local") as client:
        caps = await call(client, "capabilities")
        assert caps["ready"] and caps["mode"] == "local" and caps["decision_frame"]
        assert not caps["provider_requests"]
        opened = await call(client, "research", **request)
        assert opened["process"]["framed"]
        assert opened["pending"] == ["b1", "b2"]
        replay = await call(client, "research", **request)
        assert replay["job_id"] == opened["job_id"]
        resumed = await call(client, "brief", job_id=opened["job_id"])
        assert resumed["pending"] == opened["pending"]
        assert len((await call(client, "list_research"))["items"]) == 1


def test_implicit_skill_catalog_has_one_decision_entry_and_preserves_explicit_names(tmp_path):
    import yaml

    from thinkroom.skills import install

    target = tmp_path / "installed"
    install(target)
    decision = "thinkroom-compare-options-and-test-hypotheses"
    indexed = {}
    for file in target.glob("*/SKILL.md"):
        _, header, body = file.read_text().split("---", 2)
        metadata = yaml.safe_load(header)
        name = metadata["name"]
        assert name == file.parent.name and name not in indexed
        assert metadata["description"].strip()
        config = yaml.safe_load((file.parent / "agents/openai.yaml").read_text())
        assert "$" + name in config["interface"]["default_prompt"]
        indexed[name] = (config["policy"]["allow_implicit_invocation"], body)
    # A names-only prompt still has an actionable name. Installation and the
    # previous trigger remain available when explicitly selected.
    assert {name for name, (allowed, _) in indexed.items() if allowed is True} == {
        decision,
        "thinkroom-operate",
    }
    assert indexed["thinkroom-trigger"][0] is False
    assert indexed["thinkroom-install"][0] is False
    assert decision in indexed["thinkroom-trigger"][1]
    assert "thinkroom-operate" in indexed[decision][1]
    assert "thinkroom_capabilities" in indexed[decision][1]
    assert "thinkroom_brief" in indexed[decision][1]
    assert "thinkroom_revisit" in indexed[decision][1]


def test_local_environment_check_is_self_contained(tmp_path, monkeypatch):
    monkeypatch.setenv("THINKROOM_ENDPOINT", "http://127.0.0.1:1")
    monkeypatch.setenv("THINKROOM_BACKEND", "invalid")
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, ["verify", "agent"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert data["status"] == "ok" and data["mcp_restart_readback"]
    assert data["verified"] == 0 and data["provider_calls"] == 0
    assert data["disposition_changed"] and data["new_source_ids_in_basis"] == ["peak"]
    assert not list(tmp_path.iterdir())


def test_agent_creation_preserves_exact_idempotency_keys_and_cli_source_stdin(
    tmp_path, monkeypatch
):
    from mcp.server.fastmcp.exceptions import ToolError

    from thinkroom.agent_tools import catalog
    from thinkroom.local import LocalResearch
    from thinkroom.mcp import invoke_tool

    client = LocalResearch(tmp_path)
    with pytest.raises(ToolError, match="INVALID_ARGUMENT"):
        invoke_tool(
            catalog(client),
            "thinkroom_research",
            {"question": QUESTION, "idempotency_key": " key "},
            local=True,
        )
    assert client.list()["items"] == []
    captured = {}

    def submit(self, question, **data):
        captured.update(data)
        return {"job_id": "test"}

    monkeypatch.setattr(ThinkroomClient, "research", submit)
    from thinkroom.legacy_cli import app as service_app

    result = CliRunner().invoke(
        service_app,
        ["research", "--question", QUESTION, "--sources-stdin"],
        input=json.dumps([SOURCE]),
    )
    assert result.exit_code == 0, result.output
    assert captured["sources"] == [SOURCE]


def test_local_storage_refuses_foreign_metadata_or_loosened_permissions(tmp_path, non_private):
    import sqlite3

    from thinkroom.local import LocalResearch

    filename = tmp_path / "agent-rooms.sqlite3"
    db = sqlite3.connect(filename)
    db.execute("PRAGMA user_version=31")
    db.close()
    original = filename.read_bytes()
    with pytest.raises(ValueError, match="compatible"):
        LocalResearch(tmp_path)
    assert filename.read_bytes() == original
    private = tmp_path / "library"
    store = LocalResearch(private)
    with non_private(private), pytest.raises(ValueError, match="private"):
        store.research(QUESTION)


@pytest.mark.parametrize(
    "ddl",
    [
        "CREATE TABLE sqlitearchive (note TEXT)",
        "CREATE TABLE other (note TEXT); DROP TABLE other",
        "VACUUM",
        "PRAGMA application_id=800",
    ],
)
def test_notebook_does_not_adopt_an_existing_database(tmp_path, ddl):
    import sqlite3

    from thinkroom.local import LocalResearch

    db_path = tmp_path / "agent-rooms.sqlite3"
    db = sqlite3.connect(db_path)
    try:
        db.executescript(ddl)
    finally:
        db.close()
    before = db_path.read_bytes()
    with pytest.raises(ValueError, match="compatible"):
        LocalResearch(tmp_path)
    assert db_path.read_bytes() == before


def test_capabilities_rechecks_live_directory_and_database(tmp_path, non_private):
    from thinkroom.agent_tools import catalog
    from thinkroom.local import LocalResearch

    client = LocalResearch(tmp_path)
    check = catalog(client)["thinkroom_capabilities"]
    assert check.invoke({}, local=True)["ready"] is True
    with non_private(tmp_path):
        assert check.invoke({}, local=True)["ready"] is False
    assert check.invoke({}, local=True)["ready"] is True
    client.path.rename(tmp_path / "original.sqlite3")
    assert check.invoke({}, local=True)["ready"] is False
    assert not client.path.exists()


def test_local_tool_discovery_is_storage_free_and_accepts_cli_spelling(tmp_path):
    runner = CliRunner()
    folder = tmp_path / "new"
    listing = runner.invoke(app, ["local"])
    assert listing.exit_code == 0 and "thinkroom_submit_branch" in json.loads(listing.stdout)
    canonical = runner.invoke(app, ["local", "thinkroom_submit_branch", "--schema"])
    assert canonical.exit_code == 0
    options = ["local", "--directory", str(folder)]
    for verb in ("submit-branch", "submit_branch", "thinkroom-submit-branch"):
        schema = runner.invoke(app, [*options, verb, "--schema"])
        assert schema.exit_code == 0
        assert json.loads(schema.stdout) == json.loads(canonical.stdout)
    assert runner.invoke(app, [*options, "bogus"], input="{}").exit_code != 0
    missing = runner.invoke(app, ["local", "research"], input="{}")
    # Rich can style the two leading hyphens separately on CI terminals.
    message = re.sub(r"\x1b\[[0-9;]*m", "", missing.output)
    assert missing.exit_code != 0 and "--directory" in message
    assert not folder.exists()

    opened = runner.invoke(
        app,
        [*options, "research"],
        input=json.dumps(dict(question=QUESTION, lenses=LENSES, sources=[SOURCE])),
    )
    job = json.loads(opened.stdout)["job_id"]
    data = json.dumps(dict(job_id=job, branch_id="b1", report=report().model_dump()))
    one = runner.invoke(app, [*options, "submit-branch"], input=data)
    replay = runner.invoke(app, [*options, "submit_branch"], input=data)
    assert one.exit_code == replay.exit_code == 0
    assert json.loads(one.stdout) == json.loads(replay.stdout)
    assert json.loads(one.stdout)["pending"] == ["b2"]


@pytest.mark.parametrize("command", ["local", "mcp"])
def test_startup_explains_unavailable_notebook_without_printing_private_input(
    tmp_path, command, non_private
):
    shared = tmp_path / "PRIVATE_FOLDER"
    shared.mkdir()
    args = (
        ["mcp", "--local", str(shared)]
        if command == "mcp"
        else ["local", "--directory", str(shared), "research"]
    )
    with non_private(shared):
        res = CliRunner().invoke(app, args, input=json.dumps({"question": "PRIVATE_QUESTION"}))
    assert res.exit_code == 1
    assert "LOCAL_STORAGE_UNAVAILABLE" in res.output
    assert ("NTFS" if os.name == "nt" else "0700") in res.output
    assert "PRIVATE_" not in res.output and "Traceback" not in res.output
    assert not list(shared.iterdir())
