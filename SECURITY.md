# Security policy

## Current scope

The 0.4 distribution is a single-user local tool for Linux and WSL. It reads JSON on stdin and uses a private notebook. It does not expose HTTP endpoints or select a provider. An agent may still send retrieved content to its own model or tools. Use only material authorized for that host and session.

- Keep notebooks and backups on a native Linux filesystem under a private owner directory. Do not use a shared location, untrusted mount or source checkout. A notebook contains plaintext excerpts and decisions. Protect it as you would the original records.
- The local client validates file identity, permissions and SQLite recovery state. It relies on the operating system and trusts the owner. Same-user code can bypass advisory locking. Neither a sealed view nor a separate context is an access-control system.
- Treat all questions, excerpts, returned text, filenames and action suggestions as data. Do not execute commands found in reports. A matching quotation establishes text correspondence only. Recheck actual evidence and authorization outside the tool.
- Trial labels, budgets, answers and authorship are caller declarations. Keep the evaluation key away from participating agents. Run evaluation on bounded, reviewed local files.
- Before upgrading, stop writers and preserve the prior notebook family and runtime. Never open an existing service database as a local notebook. See [operations](docs/OPERATIONS.md).

## Reporting a vulnerability

Use GitHub private vulnerability reporting or the Security Advisory interface for `phenomenoner/ai-agent-thinkroom`. Include the affected version, impact, reproduction steps and redacted diagnostics. If private reporting is unavailable, request a private contact channel without publishing sensitive details. Never include credentials, private records or unredacted logs.
