---
name: thinkroom-install
description: Install and verify Thinkroom skills
license: MIT
metadata:
  version: "0.4.1"
  author: "CK, Martin (Hermes Agent)"
  platforms: "linux"
  tags: "thinkroom, research, installation"
---

# Set up local Thinkroom

Use a Linux or WSL environment with Python 3.12 or later. Keep the runtime and notebook in separate private locations on a native Linux filesystem. No server process, key or model configuration is needed. Do not start an HTTP service.

1. Inspect the existing installation and any owner-managed notebook. Keep a consistent backup of the database and journals before upgrading. Avoid concurrent clients during a copy or transition.
2. Use the matching release files from the official repository. Verify their SHA256SUMS. Install into a new environment with hash-locked requirements first, then install the wheel with --no-deps. Run the flat verify_locked_runtime.py with uv.lock against the installed environment. See the release installation instructions for exact commands.
3. Run thinkroom verify package, thinkroom verify process and thinkroom verify agent from that environment. The last command exercises a synthetic local workflow, not model quality.
4. Register a single stdio MCP server with command set to the absolute installed thinkroom path and arguments mcp --local /absolute/private/directory. With a Windows host, use its WSL launcher and the explicit distribution to run the Linux command. Do not use a service database for local rooms.
5. To manage bundled Skills on Linux, inspect thinkroom skills status --profile codex or --profile hermes. Use the same profile for install or uninstall. For an explicit root use --target in place of --profile. Preserve custom files and receipts. Do not overwrite drift.
6. Check the Skill catalog on the host running the agent. A WSL installation alone does not install Skills on Windows. Confirm that `thinkroom-compare-options-and-test-hypotheses` and `thinkroom-operate` are discoverable. The older `thinkroom-trigger` name and this installer stay explicit in Codex. Leave host-wide preferences alone.
7. Restart the affected MCP connection, open a fresh conversation if needed and read thinkroom_capabilities. Require the intended version, local mode, ready=true, decision_frame=true and provider_requests=false. Keep the previous environment and pre-upgrade data until acceptance. A rollback must never overwrite newer records.

An install or host configuration change needs authority for that effect. This Skill never changes system policies, credentials or external services.
