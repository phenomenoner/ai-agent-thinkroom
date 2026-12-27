# Install and update Thinkroom locally

Use one trusted account. Choose native Windows x64 with Python 3.13 or Linux with Python 3.12+. Keep uv available for installation. Store notebooks separately from code and replaceable environments. On Linux, including WSL, use mode 0700 on a native Linux filesystem. On Windows, use a private folder on a local fixed NTFS drive.

## Install a release

Download the [six matching assets](https://github.com/phenomenoner/ai-agent-thinkroom/releases/tag/v0.5.0) into a new private directory. The archive and checksums are included. Verify the release identity separately before trusting any verifier.

### Linux

```bash
sha256sum -c SHA256SUMS
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python --require-hashes -r requirements-production.txt
uv pip install --python .venv/bin/python --no-deps thinkroom-0.5.0-py3-none-any.whl
.venv/bin/python verify_locked_runtime.py uv.lock --write-manifest installed.json
.venv/bin/python verify_locked_runtime.py uv.lock --manifest installed.json
. .venv/bin/activate
thinkroom verify package
thinkroom verify process
thinkroom verify agent
```

### Windows PowerShell

Use 64-bit Python 3.13 on a fixed local NTFS drive. From the folder containing only the six release files, run the following in PowerShell 7.3 or later. If the location already contains a virtual environment, choose a new folder.

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$assets = @('thinkroom-0.5.0-py3-none-any.whl', 'thinkroom-0.5.0.tar.gz',
            'requirements-production.txt', 'uv.lock', 'verify_locked_runtime.py')
$hashes = @(Get-Content -LiteralPath .\SHA256SUMS)
if ($hashes.Count -ne $assets.Count) { throw 'Check the release files' }
foreach ($name in $assets) {
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $name).Hash
    if ($hashes -notcontains "$hash  $name") { throw "Checksum mismatch for $name" }
}
uv venv --python 3.13 .venv
$python = '.\.venv\Scripts\python.exe'
uv pip install --python $python --require-hashes -r requirements-production.txt
uv pip install --python $python --no-deps thinkroom-0.5.0-py3-none-any.whl
& $python verify_locked_runtime.py uv.lock --write-manifest installed.json
& $python verify_locked_runtime.py uv.lock --manifest installed.json
foreach ($check in 'package','process','agent') {
    & $python -I -B -X utf8 -m thinkroom verify $check
}
```

Keep the notebook outside the environment. Avoid network drives, synced folders, junctions and symbolic links. Use an existing trusted parent and let Thinkroom create the last directory. A folder created by Explorer can inherit extra readers. If startup reports `LOCAL_STORAGE_UNAVAILABLE`, check ownership, access rules and the notebook format before retrying. Never discard an existing notebook just to initialize a new one.

If you use the source checkout, run `uv sync --locked --all-extras --dev` and prefix the CLI with `uv run`. Source-only dependencies support historical compatibility tests. They are unnecessary for a production install.

## Connect an agent

Choose one registration. Replace the example paths and account with the actual values. The parent directory must exist. The notebook may be created on first use. A plain `thinkroom mcp` uses `~/.thinkroom-local`.

On Linux, register the installed command directly.

```toml
[mcp_servers.thinkroom]
command = "/absolute/path/to/.venv/bin/thinkroom"
args = ["mcp", "--local", "/absolute/private/decisions"]
startup_timeout_sec = 60
```

On Windows, point the host directly at the installed Python interpreter. Use forward slashes in these TOML strings. The application provides the model through the calling agent. Thinkroom neither reads a model key nor launches its own model.

```toml
[mcp_servers.thinkroom]
command = "C:/Users/example/Thinkroom/.venv/Scripts/python.exe"
args = ["-I", "-B", "-X", "utf8", "-m", "thinkroom", "mcp", "--local", "C:/Users/example/Decisions"]
startup_timeout_sec = 60
```

Restart the affected server in the [host's MCP settings](https://developers.openai.com/codex/mcp/). Check a fresh conversation if it still shows a cached inventory. Confirm `thinkroom_capabilities` reports version 0.5.0, local mode, readiness, decision frames and no provider requests. Look for ten tools, including submit, critique and decide. Reopen the desktop application only if a fresh connection is still stale.

## Skills

MCP registration exposes tools. Skill installation gives an agent the decision policy. The host chooses which Skills to load. There is no background listener, forced activation or automatic permission to store data.

On either platform, check the target before installing. On Windows use `.venv/Scripts/thinkroom.exe` in place of `thinkroom` if the environment is inactive. Use the CLI from the release you intend to install.

```bash
thinkroom skills status --profile codex
thinkroom skills install --profile codex
thinkroom skills status --profile codex
```

The Codex profile uses `~/.agents/skills`. Choose `--profile hermes` for a Hermes profile or `--target /absolute/skills/root` instead of a profile. The installer updates recognized, unmodified versions including 0.4.0 and 0.4.1. Preserve custom changes if status reports `DIVERGED`. A successful install reports `EXACT` on the next status check. Uninstall with `thinkroom skills uninstall` and the same selector. Keep the new installer available for removal before restoring an older bundle and its receipt.

On Windows a Skill root may grant other users read and execute access. Only the owner and trusted system principals may modify managed files. Keep one copy of each Skill on the host. Manually copied files have no installer receipt. Review and preserve those files before switching to a managed installation.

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
2. Make a consistent separate copy under a private parent on the same supported filesystem. Preserve ownership and access controls. Never point the notebook at an HTTP service database. Service jobs remain with [v0.3.0](legacy-service.md).
3. Install the new wheel in a separate environment. Run all three verification commands. Open the copy, check a known study and compare its ID, state and evidence. Exercise a new framed decision on a temporary notebook.
4. Point the one active registration at the accepted executable and notebook. Disable duplicate registrations. Check the server version and a known study from a fresh host connection. Treat old conversations as stale until checked.
5. If validation fails, disconnect new writers and preserve their data. Restore the previous configuration, environment and matching old copy. Never run an older writer against upgraded data. Reconcile any new decisions before retrying.

See [operations](OPERATIONS.md) for recovery limits.
