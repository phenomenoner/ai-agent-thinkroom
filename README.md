![Thinkroom — three sets of research notes converge on a shared finding](docs/assets/thinkroom-research.jpg)

**English** · [繁體中文](README.zh-TW.md) · [Download v0.3.0](https://github.com/phenomenoner/ai-agent-thinkroom/releases/tag/v0.3.0) · [Agent guide](docs/agent-workflows.md) · [Installation](docs/INSTALLATION.md)

# Keep the evidence when the chat ends

**Thinkroom is an open-source research notebook and Model Context Protocol (MCP) server for Codex and other AI agents.** It keeps a decision together with the source passages, objections and open questions behind it. Give the next agent a job ID and access to the same notebook. It can pick up the investigation and show what changed.

## One new measurement can change the call

Should we open bulk import to everyone if 95% of requests must finish in under two seconds?

| What the agent knows | What the agent records |
| --- | --- |
| The pilot measured a p95 of **1.4 seconds**. Peak traffic was excluded. | **Need more evidence.** Run a peak-load test before expanding access. |
| A new session adds a peak p95 of **6.1 seconds**. | **Hold the rollout.** Fix peak latency first. The original decision is still available. |

### Run the example without a model key

On Linux or WSL, use Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/phenomenoner/ai-agent-thinkroom.git
cd ai-agent-thinkroom
uv sync --locked --all-extras --dev
uv run thinkroom verify agent
```

The [executable example](src/thinkroom/verify_agent.py) uses synthetic measurements and scripted submissions in a temporary notebook. It restarts the MCP connection, reads back the first decision and adds a source to a linked reassessment. Look for these fields in the JSON result.

```json
{
  "initial": "NEED_MORE_EVIDENCE",
  "revised": "REJECT_ALL",
  "new_source_ids_in_basis": ["peak"],
  "mcp_restart_readback": true,
  "provider_calls": 0
}
```

This exercise checks persistence, citations and the change in decision. The timing figures belong to the fictional import service. Model accuracy and Thinkroom throughput need separate evaluation.

## Connect Codex to a private notebook

Run this from the checkout above in the Linux environment where Codex CLI runs.

```bash
codex mcp add thinkroom_local -- "$PWD/.venv/bin/thinkroom" mcp --local "$HOME/.thinkroom-local"
codex mcp get thinkroom_local
```

Start a fresh session. In another MCP host, use the absolute path to the same `thinkroom` executable and the arguments `mcp --local /absolute/private/directory`. For the Windows Codex app, follow the [Windows and WSL instructions](docs/INSTALLATION.md) to connect the correct profile.

**Try this prompt**

> Use Thinkroom to assess a bulk import rollout. Our target is a p95 below two seconds. The pilot report says “Pilot p95 was 1.4 seconds. The run excluded peak traffic.” Examine performance and sample coverage separately. Cite the passages, record any disagreement, and give me the next test and job ID.

**In a new chat**

> Reopen job `<job_id>`. Add this result as a new source, “Peak p95 was 6.1 seconds.” Reassess the rollout. Show the previous and current decisions, which source changed the recommendation, and what still needs checking.

## How agents use Thinkroom

| Task | MCP tool | What to keep |
| --- | --- | --- |
| Choose a mode and start | `thinkroom_capabilities` → `thinkroom_research` | Connection name and `job_id` |
| Resume after a handoff | `thinkroom_brief` | Current stage, missing checks and `next_read` |
| Trace a claim | `thinkroom_inspect` | Source passage, branch ID and evidence ID |
| Compare new evidence | `thinkroom_revisit` | New job ID linked to the original decision |

In local mode the caller submits two to six perspectives with `thinkroom_submit_branch`. The notebook withholds reports until each branch has reported or failed. The caller uses `thinkroom_critique` to challenge the surviving reports and `thinkroom_decide` to record a conclusion with citations. [See a complete request and the evidence format](docs/agent-workflows.md#a-first-call).

No MCP host? Run `uv run thinkroom local` to discover the CLI tools and `uv run thinkroom local submit-branch --schema` for a JSON input schema. Both commands leave storage untouched.

## Which mode should I use?

| | Local notebook | Provider service |
| --- | --- | --- |
| Best for | An agent that already has the research material | Queued work run by a configured backend |
| Start MCP | `thinkroom mcp --local /absolute/private/directory` | `thinkroom mcp` with a running service |
| Who does the analysis? | The calling agent | A configured provider, or the scripted demo |
| Where does it live? | A private SQLite notebook on the Linux filesystem | A single service database with a retention policy |
| Interfaces | 10 MCP tools and JSON CLI | 8 MCP tools, REST API, CLI and Python SDK |

## Frequently asked questions

### Can I use Thinkroom without another API key?

Yes. In local mode Thinkroom makes no provider calls and starts no HTTP listener or child agents. The agent you connect still uses its own model and data policy. The provider service can incur charges when configured with a live model.

### Can a new agent resume without the original conversation?

Yes. Connect to the same notebook or service, then call `thinkroom_brief` with the job ID. If you lost the ID, use `thinkroom_list_research`. A revisit creates a linked study so the earlier decision remains available while its record is retained.

### What does a citation prove?

An exact match locates a passage in the text you supplied. The source can still be wrong. [Evidence records](docs/agent-workflows.md#evidence) keep text matching and factual verification separate. Several perspectives from one agent also share an author. Independent review requires separate reviewers.

### When is a research notebook useful?

Use it when a decision has plausible alternatives and a new observation could change the outcome. Examples include choosing a database migration strategy, comparing incident hypotheses and deciding whether to expand a pilot. A direct lookup or calculation usually needs no notebook.

## Installation and integrations

<details>
<summary><strong>Install the locked Linux or WSL release</strong></summary>

Download all six files from the [v0.3.0 release](https://github.com/phenomenoner/ai-agent-thinkroom/releases/tag/v0.3.0) into one directory. `SHA256SUMS` covers the wheel, source archive, `requirements-production.txt`, `uv.lock` and `verify_locked_runtime.py`. Run the commands there.

```bash
sha256sum -c SHA256SUMS
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python --require-hashes -r requirements-production.txt
uv pip install --python .venv/bin/python --no-deps thinkroom-0.3.0-py3-none-any.whl
.venv/bin/python verify_locked_runtime.py uv.lock --write-manifest runtime-lock-manifest.json
.venv/bin/python verify_locked_runtime.py uv.lock --manifest runtime-lock-manifest.json
.venv/bin/thinkroom verify package
.venv/bin/thinkroom verify agent
.venv/bin/thinkroom verify process
```

</details>

<details>
<summary><strong>Install Agent Skills for Codex or Hermes Agent</strong></summary>

`thinkroom-trigger` helps an agent decide when a research workflow is useful. `thinkroom-operate` covers running and interpreting studies. `thinkroom-install` manages the skill files. Choose the commands for your host in the source checkout.

```bash
# Codex App / CLI / IDE
uv run thinkroom skills install --profile codex
uv run thinkroom skills status --profile codex

# Hermes Agent default profile
unset HERMES_HOME
uv run thinkroom skills install --profile hermes
uv run thinkroom skills status --profile hermes
```

The Codex profile uses `$HOME/.agents/skills`. Hermes uses `$HERMES_HOME/skills`, defaulting to `~/.hermes/skills`. Use `--target <absolute-skill-root>` for a custom profile. The installer preserves unmanaged or modified files. [Profile configuration](docs/INSTALLATION.md)

</details>

<details>
<summary><strong>Start a provider service and connect it through MCP</strong></summary>

The default service runs the deterministic `scripted` backend at `127.0.0.1:8787`. Start it in your checkout.

```bash
uv lock --check
uv sync --locked --all-extras --dev
install -d -m 0700 .data
uv run thinkroom serve
```

In a second terminal, submit a sample job.

```bash
uv run thinkroom research \
  --question "Should we adopt this design?" \
  --idempotency-key demo-001
```

Register the service with the appropriate host. For Codex, use the following command.

```bash
codex mcp add thinkroom \
  --env THINKROOM_ENDPOINT=http://127.0.0.1:8787 \
  -- /absolute/path/to/thinkroom mcp
codex mcp list
```

For the default Hermes Agent profile, use these commands.

```bash
hermes --profile default mcp add thinkroom \
  --command /absolute/path/to/thinkroom \
  --env THINKROOM_ENDPOINT=http://127.0.0.1:8787 \
  --args mcp
hermes --profile default mcp test thinkroom
```

Reuse the same request and idempotency key after an interrupted submission. A different request with the same key returns `IDEMPOTENCY_CONFLICT`. Use `Idempotency-Key` for REST, `--idempotency-key` for CLI, or `idempotency_key` with the MCP tool or Python SDK.

</details>

<details>
<summary><strong>Configure a provider, fallback and timeouts</strong></summary>

For OpenAI, set `THINKROOM_BACKEND=openai` and provide `THINKROOM_OPENAI_API_KEY` through a private service environment file with mode `0600`. For [Prime Agent](https://github.com/PrimeIntellect-ai/prime-agent), authenticate in that installation with `/login`. Prime Agent manages its own credentials. Choose models available to your account.

```bash
export THINKROOM_BACKEND=prime_agent
export THINKROOM_PRIME_AGENT_EXECUTABLE=/absolute/path/to/prime-agent
export THINKROOM_PRIME_AGENT_PROVIDER=openai-codex
export THINKROOM_PRIME_AGENT_MODEL=gpt-5.6-luna
export THINKROOM_PRIME_AGENT_THINKING=max
export THINKROOM_MAX_CONCURRENCY=1
export THINKROOM_ROLLOUT_PROVIDER_CONCURRENCY=1
export THINKROOM_JOB_SOFT_TIMEOUT_SECONDS=900
export THINKROOM_BACKEND_TIMEOUT_SECONDS=180
export THINKROOM_JOB_TIMEOUT_SECONDS=1200
```

For a sequential fallback, configure both routes before starting the service.

```bash
export THINKROOM_BACKEND=prime_agent_failover
export THINKROOM_PRIME_AGENT_EXECUTABLE=/absolute/path/to/prime-agent
export THINKROOM_PRIME_AGENT_PROVIDER=openrouter
export THINKROOM_PRIME_AGENT_MODEL=z-ai/glm-5.3-flash
export THINKROOM_PRIME_AGENT_THINKING=high
export THINKROOM_PRIME_AGENT_FALLBACK_PROVIDER=openai-codex
export THINKROOM_PRIME_AGENT_FALLBACK_MODEL=gpt-5.6-terra
export THINKROOM_PRIME_AGENT_FALLBACK_THINKING=high
export THINKROOM_FAILOVER_PRIMARY_TIMEOUT_SECONDS=90
export THINKROOM_BACKEND_TIMEOUT_SECONDS=180
export THINKROOM_JOB_SOFT_TIMEOUT_SECONDS=900
export THINKROOM_JOB_TIMEOUT_SECONDS=1200
```

Each phase has a shared three-call budget covering retries, fallback and schema repair. A timeout skips the same-route retry. [Provider resilience](docs/provider-resilience-v0.2.6.md) describes circuit behavior and transport limits.

Each Prime RPC invocation requests a native RLM child. The adapter checks a matching legacy child message or a completed Prime 0.8.1 child lifecycle with an explicit reply. For lifecycle validation the admission handle, streamed snapshot, current registry entry and cleanup receipt must identify the same child.

</details>

## Data and deployment

Local records and source text are stored in plaintext. Use a private Linux directory owned by the calling user. Keep credentials out of research inputs. Treat text returned by the tools as untrusted data.

The service supports one SQLite-backed instance on loopback. The database parent must already exist, be owned by the service user or root and deny group and world writes. The service has no built-in authentication or tenant isolation. Docker is an optional operator-managed example. See [Operations](docs/OPERATIONS.md) and [Security](SECURITY.md).

## Project resources

[Product concept](thinkroom_ai_think_tank_product_concept.md) · [Specification](docs/specification.md) · [Changelog](CHANGELOG.md) · [Contributor checks](AGENTS.md) · [Report an issue](https://github.com/phenomenoner/ai-agent-thinkroom/issues)

Thinkroom is open source under the [MIT License](LICENSE).
