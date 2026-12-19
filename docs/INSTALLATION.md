# Install and update Thinkroom locally

Use one trusted Linux user or a WSL distribution, Python 3.12+ and uv. The Windows desktop host can launch the WSL executable directly. A notebook must be in a native Linux directory under the user's control. Use mode 0700. Do not store it on a Windows mount, in a repository or inside the replaceable virtual environment.

## Install a release

For the 0.4.1 commands below, use a build of 0.4.1 or download the [six matching assets](https://github.com/phenomenoner/ai-agent-thinkroom/releases) into a new private directory. The archive and checksums are included. Verify the release identity separately before trusting any verifier.

```bash
sha256sum -c SHA256SUMS
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python --require-hashes -r requirements-production.txt
uv pip install --python .venv/bin/python --no-deps thinkroom-0.4.1-py3-none-any.whl
.venv/bin/python verify_locked_runtime.py uv.lock --write-manifest installed.json
.venv/bin/python verify_locked_runtime.py uv.lock --manifest installed.json
. .venv/bin/activate
thinkroom verify package
thinkroom verify process
thinkroom verify agent
```

If you use the source checkout, run `uv sync --locked --all-extras --dev` and prefix the CLI with `uv run`. Source-only dependencies support historical compatibility tests. They are unnecessary for a production install.

## Connect an agent

Choose one registration. Replace the example paths, distribution and account with the actual values. The parent directory must exist. The notebook may be created on first use. A plain `thinkroom mcp` uses `~/.thinkroom-local`.

On Linux, register the installed command directly.

```toml
[mcp_servers.thinkroom]
command = "/absolute/path/to/.venv/bin/thinkroom"
args = ["mcp", "--local", "/absolute/private/decisions"]
startup_timeout_sec = 60
```

On Windows, launch the same command through WSL.

```toml
[mcp_servers.thinkroom]
command = "wsl.exe"
args = ["-d", "Ubuntu-24.04", "--exec", "/home/example/thinkroom/.venv/bin/thinkroom", "mcp", "--local", "/home/example/decisions"]
startup_timeout_sec = 60
```

Restart the affected server in the [host's MCP settings](https://developers.openai.com/codex/mcp/). Check a fresh conversation if it still shows a cached inventory. Confirm `thinkroom_capabilities` reports version 0.4.1, local mode, readiness, decision frames and no provider requests. Look for ten tools, including submit, critique and decide. Reopen the desktop application only if a fresh connection is still stale.

## Skills

MCP registration exposes tools. Skill installation gives an agent the decision policy. The host chooses which Skills to load. There is no background listener, forced activation or automatic permission to store data.

On Linux, check the target before installing. Use the CLI from the release you intend to install.

```bash
thinkroom skills status --profile codex
thinkroom skills install --profile codex
thinkroom skills status --profile codex
```

The Codex profile uses `~/.agents/skills`. Choose `--profile hermes` for a Hermes profile or `--target /absolute/skills/root` instead of a profile. The installer updates recognized, unmodified versions including 0.4.0. Preserve custom changes if status reports `DIVERGED`. A successful install reports `EXACT` on the next status check. Uninstall with `thinkroom skills uninstall` and the same selector. Keep the new installer available for removal before restoring an older bundle and its receipt.

For the Windows Codex app with a WSL runtime, install the Skills on Windows too. Copy the four directories in the matching [bundle](../src/thinkroom/bundled_skills) into a single Skill root the agent can read. Keep backups and preserve local edits. Avoid duplicate copies across roots. The Linux installer manages its own root only.

| Codex Skill | Selection |
| --- | --- |
| `thinkroom-compare-options-and-test-hypotheses` | Can be selected for a consequential choice with competing predictions. |
| `thinkroom-operate` | Can run a selected comparison or pick up a previous decision. |
| `thinkroom-trigger` | Explicit compatibility entry for older prompts. |
| `thinkroom-install` | Explicit setup and maintenance only. |

[Codex can present only Skill names and locations](https://learn.chatgpt.com/docs/build-skills). In a new conversation, check the name of the comparison Skill and the local server's capabilities. With a recent Codex CLI, `codex debug prompt-input` can show the initial list without running inference. Inspect the relevant entries locally since a full prompt can contain private context. An enabled entry in a picker alone does not establish automatic use.

For agents that do not load Skills, an owner can put this instruction in the appropriate project policy. Check for older rules that require a remote research service before enabling the local workflow.

> When a consequential decision has competing explanations or options and evidence could change the action, proactively compare them using local Thinkroom. Reassess when new evidence changes the task. Check one decisive fact first when possible. Skip routine work. Require local readiness and authority to store inputs. Resume a known decision before opening another. If unavailable, explain the limitation and compare directly.

[Try an unprompted selection check](agent-workflows.md#test-selection-without-naming-the-tool) before drawing conclusions about your agent.

## Upgrade and recover

1. Read the current capability response and identify the actual notebook location. Stop new writes and disconnect old clients. Keep the exact old executable, host settings, Skill files and notebook folder together with its journals.
2. Make a consistent separate copy under a private Linux parent. Never point the notebook at an HTTP service database. Service jobs remain with [v0.3.0](legacy-service.md).
3. Install the new wheel in a separate environment. Run all three verification commands. Open the copy, check a known study and compare its ID, state and evidence. Exercise a new framed decision on a temporary notebook.
4. Point the one active registration at the accepted executable and notebook. Disable duplicate registrations. Check the server version and a known study from a fresh host connection. Treat old conversations as stale until checked.
5. If validation fails, disconnect new writers and preserve their data. Restore the previous configuration, environment and matching old copy. Never run an older writer against upgraded data. Reconcile any new decisions before retrying.

See [operations](OPERATIONS.md) for recovery limits.
