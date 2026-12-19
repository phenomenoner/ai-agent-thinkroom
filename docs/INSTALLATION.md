# Install and update Thinkroom locally

Use one trusted Linux user or a WSL distribution, Python 3.12+ and uv. The Windows desktop host can launch the WSL executable directly. A notebook must be in a native Linux directory under the user's control. Use mode 0700. Do not store it on a Windows mount, in a repository or inside the replaceable virtual environment.

## Install a release

Download the [six matching assets](https://github.com/phenomenoner/ai-agent-thinkroom/releases/tag/v0.4.0) into a new private directory. The archive and checksums are included. Verify the release identity separately before trusting any verifier.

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

Restart the affected server in the [host's MCP settings](https://developers.openai.com/codex/mcp/). Check a fresh conversation if it still shows a cached inventory. Confirm `thinkroom_capabilities` reports version 0.4.0, local mode, readiness, decision frames and no provider requests. Look for ten tools, including submit, critique and decide. Reopen the desktop application only if a fresh connection is still stale.

## Skills

On a Linux host run `thinkroom skills status --profile codex`, then `thinkroom skills install --profile codex` for the managed user directory. The Codex profile uses `~/.agents/skills`. Choose `--profile hermes` for a Hermes profile or `--target /absolute/skills/root` instead of a profile. The secure Linux installer checks receipts and file identity before replacing known versions. Preserve local customizations. Uninstall only the matching managed files with `thinkroom skills uninstall` and the same selector. An installation inside WSL does not install Skills into a Windows desktop profile. On a separate host, review and copy the three directories under [bundled_skills](../src/thinkroom/bundled_skills) into its own approved Skill location, keeping backups and avoiding duplicate providers.

## Upgrade and recover

1. Read the current capability response and identify the actual notebook location. Stop new writes and disconnect old clients. Keep the exact old executable, host settings, Skill files and notebook folder together with its journals.
2. Make a consistent separate copy under a private Linux parent. Never point the notebook at an HTTP service database. Service jobs remain with [v0.3.0](legacy-service.md).
3. Install the new wheel in a separate environment. Run all three verification commands. Open the copy, check a known study and compare its ID, state and evidence. Exercise a new framed decision on a temporary notebook.
4. Point the one active registration at the accepted executable and notebook. Disable duplicate registrations. Check the server version and a known study from a fresh host connection. Treat old conversations as stale until checked.
5. If validation fails, disconnect new writers and preserve their data. Restore the previous configuration, environment and matching old copy. Never run an older writer against upgraded data. Reconcile any new decisions before retrying.

See [operations](OPERATIONS.md) for recovery limits.
