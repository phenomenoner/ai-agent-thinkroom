# Local operations

## Know what is running

The production process speaks MCP over stdin and stdout and exits with its client. It opens no listener, queues no background work and asks for no provider key. The production requirements can contain HTTP libraries pulled in by the MCP SDK. The product's module inventory, entry points and exercised behavior define the boundary.

Run `thinkroom local` to list commands without touching storage. Run `thinkroom local --directory "$HOME/.thinkroom-local" capabilities` to check the selected notebook. The caller chooses which documents to share. There is no automatic retention schedule or cloud sync.

## Storage and recovery

The trusted owner controls the notebook directory, `agent-rooms.sqlite3` and its journals. Keep the directory private and separate from the runtime. Every mutation runs under a directory lock with transactional persistence. Reads can require temporary space for a recovery copy. Use a native Linux filesystem with reliable locks or a fixed local NTFS drive. On Windows the directory identity selects a named mutex shared by local clients. The notebook directory and its ancestors stay open without delete sharing for the operation. Never copy one file from a running SQLite family or manually remove journals.

For an unknown write outcome, resume by ID or recover the same creation request using the original idempotency key and unchanged payload. Repeated branch, critique and decision writes must reproduce the entire committed payload. A conflict is a cue to inspect the existing state. Never replace it silently.

If the folder is busy, check for an active client. For a custody or format error preserve the whole directory with its permissions. Stop writers, check ownership, identities and disk space, and test any recovery on a disposable copy. Unrecognized or ambiguous journal data does not authorize a reset. The checks cannot reconstruct lost data. Keep mismatched copies isolated.

## Build and verify

Use the release builder from a clean checkout with the pinned uv 0.12.3 binary for Linux x86-64 or Windows x64. Use Python 3.12+ on Linux and 3.13 on Windows. Follow the [repository gates](../AGENTS.md). Supply an empty directory outside the tree.

```bash
python3 scripts/build_release.py --out-dir /absolute/external/empty/dist
```

The builder checks the frontend digest, build constraints and exported production requirements. It checks archive metadata, module inventories and wheel RECORD entries. The release includes both archives, the checksum file, hash-locked production requirements, uv.lock and the standalone verifier. Follow the [installation instructions](INSTALLATION.md) to install the wheel without resolving dependencies again.

```bash
.venv/bin/python verify_locked_runtime.py uv.lock --write-manifest installed.json
.venv/bin/python verify_locked_runtime.py uv.lock --manifest installed.json
.venv/bin/thinkroom verify package
.venv/bin/thinkroom verify process
.venv/bin/thinkroom verify agent
```

The verifier checks installed distribution names and versions against the lock and optional inventory. It is not an independent provenance signature. The process check starts default stdio in a temporary home and validates tool annotations and readiness. The agent check uses synthetic reports, restart and changed evidence. Neither proves better decisions on real requests.

Thinkroom does not certify the operator's Docker bridge or any container-specific persistence setup. The [earlier service operations](legacy-service.md) apply only to their original release.

The network container recipe is preserved as a historical test fixture. The Docker, proxy and provider scripts in the repository exercise the retired service contract. They do not run against the local distribution. Use the [matching v0.3.0 checkout](https://github.com/phenomenoner/ai-agent-thinkroom/tree/v0.3.0) for that operator-owned integration. There is no network container entry point in the current release.
