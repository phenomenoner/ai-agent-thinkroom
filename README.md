# Thinkroom

[繁體中文](README.zh-TW.md) · [Release files](https://github.com/phenomenoner/ai-agent-thinkroom/releases/tag/v0.4.0) · [Agent workflow](docs/agent-workflows.md) · [Decision evaluation](docs/evaluation.md)

**A local decision process for AI agents.** Before choosing an action, specify what observation would change it. Compare competing predictions, account for contradictory evidence and revisit the decision when the facts change.

A pilot import takes 1.4 seconds at p95. The release requires peak p95 below two seconds. What should the agent do?

| What the agent has seen | Defensible action |
| --- | --- |
| Only the off-peak pilot | Request a peak replay. |
| A second report quoting the same pilot | Keep the request open. |
| A fresh peak replay at 6.1 seconds | Hold the release and fix the regression. |
| Alternatively, a qualifying replay at 1.8 seconds | Approve under the stated rule. |

Each update is a separate possible continuation. The decision record links actions to the observations available at that moment. A repeated claim is not another experiment.

## Run locally

Thinkroom is a stdio MCP server and JSON CLI for one trusted Linux or WSL user. Your agent supplies the analysis. No model key, router, HTTP listener, background worker, child agent or project workspace is required. Your agent's own model and tools may still use a network and incur charges.

From the source tree, try an isolated two-round example with Python 3.12+ and uv.

```bash
uv sync --locked --all-extras --dev
uv run thinkroom verify agent
```

For a release install, download **all six assets** from the same release into an empty directory. Check the hashes against the release and use a fresh virtual environment. The verifier records and checks installed distribution names and versions.

```bash
sha256sum -c SHA256SUMS
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python --require-hashes -r requirements-production.txt
uv pip install --python .venv/bin/python --no-deps thinkroom-0.4.0-py3-none-any.whl
.venv/bin/python verify_locked_runtime.py uv.lock --write-manifest installed.json
.venv/bin/python verify_locked_runtime.py uv.lock --manifest installed.json
. .venv/bin/activate
thinkroom verify package
thinkroom verify process
thinkroom verify agent
```

Register a single MCP server. Use the absolute path to the installed executable and a private directory on a native Linux filesystem. Running `thinkroom mcp` without arguments uses `~/.thinkroom-local`.

```toml
[mcp_servers.thinkroom]
command = "/absolute/path/to/.venv/bin/thinkroom"
args = ["mcp", "--local", "/absolute/private/decisions"]
```

Restart the MCP connection. Ask for `thinkroom_capabilities` and check `version=0.4.0`, `mode=local`, `ready=true`, `decision_frame=true` and `provider_requests=false`. The [installation guide](docs/INSTALLATION.md) covers WSL, Skills, upgrades and rollback.

## Make the decision testable

1. Open a question with options, a rule, an uncertain option, a test and two to six predictions. Read each assignment in isolation. Label single-agent work honestly.
2. Submit evidence and falsifiers. The tool withholds reports until every assignment has a result or an explicit failure. Review each successful branch once.
3. Choose an action. Cite or explain the exclusion of every marked contradiction. A framed decision needs two successful branches and a source-linked basis to commit to a substantive action.
4. Reassess when fresh evidence arrives. Account for each addition. The prior choice is available for comparison after the new decision.

A quote match establishes attribution only. Thinkroom cannot prove an author's independence or determine whether the inference is true. The calling agent must still check sources and authority. See [the command examples](docs/agent-workflows.md).

## Test whether it helps

From a checkout with the CLI installed, run the **synthetic scoring example**.

```bash
cd docs/local-decision-process/examples
thinkroom evaluate --key answer-key.jsonl --runs scoring-demo.jsonl
```

The scorer compares matched decisions, counts both repairs and regressions, and weights each case family equally. The example exercises the arithmetic. To measure actual improvement, use fresh cases, the same agent and budget, separate contexts, a hidden answer key and the [paired evaluation protocol](docs/evaluation.md).

## Upgrading from v0.3.0

The local commands and existing notebook records remain readable. Use a copy for upgrades and keep the old notebook with the old environment. The default MCP command now runs locally. The provider service, Web UI, REST client, hosted jobs and server SDK are outside the new distribution. Their [historical service notes](docs/legacy-service.md) and the v0.3.0 release remain available. Local notebooks do not import service databases.

See [operations](docs/OPERATIONS.md), [security](SECURITY.md) and [release changes](CHANGELOG.md). Thinkroom is open source under the [MIT License](LICENSE).
