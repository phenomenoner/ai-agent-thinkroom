# Thinkroom 0.5 local decision protocol

## Product boundary and change of scope

The product serves a calling agent on native Linux or Windows x64. It makes the steps between a question and a revisable decision explicit. Its only production entry points are local stdio MCP, JSON CLI, offline scoring, Skill management and verification. This version deliberately supersedes the hosted-service P0 in the [v0.3 specification](specification-service-v03.md). It preserves the [original research loop](../thinkroom_ai_think_tank_product_concept.md). The source for that concept in Git has SHA-256 `68ed62fe0af4c62f48bf15c684ee5528f84d96629b6cb78be85191651055852f`.

| Previous commitment | Current release contract |
| --- | --- |
| Frame, fork, investigate, record, critique, synthesize and revisit | Keep the ordered local state machine, 2-6 assignments, branch failures, structured evidence, dissent, uncertainties and reassessment. |
| Independent rollouts | Seal assignments and withhold submitted outputs until every branch has reported. The host chooses who performs the work. Separate authorship cannot be certified by this tool. |
| General, coding and trading domains | Keep all three guidance packs. No domain action is authorized by a recommendation. |
| Provider selection, scripted and external backends, queue and provider retry controls | The agent owns execution and budget. No provider adapter, dispatcher, credential, server queue or hosted SDK in the distribution. Retain historical source regression tests. |
| API, Web UI, CLI, SDK and MCP | Keep local CLI, stdio MCP, the three existing Skill entry points and a task-named comparison Skill. Retire the network and service interfaces from this distribution. |
| Durable jobs, recovery, cancellation, liveness and input limits | Keep the single-owner notebook, directory locking, journal recovery, idempotency, cancellation, bounded views, input validation and local capability check. |
| Native production process, installed-wheel and dependency gates | Test the default stdio process, a complete restart and an evidence update from the installed build. Keep the clean build, isolated dependency checks, production manifest and archive checks. |

A local installation neither needs nor acquires execution authority. The host supplies excerpts and makes any permitted retrieval requests. Local operation does not imply that the host model runs on the same machine. There is no workspace provisioning, remote model selection, hidden background research or multi-user isolation.

## Decision contract

- The agent can recognize a decision without a product mention, even during execution. Give a names-only host a descriptive comparison entry. Only the comparison and operation Skills allow implicit selection in Codex. Retain the explicit trigger alias and require explicit installation. The MCP server should also expose selection guidance before any write.
- Check for a single sufficient observation first. Open a local comparison only when a material decision has credible alternatives and evidence can change the action. Respect tool and storage restrictions. Resume known work before reassessing it. Verify discovery and voluntary use separately from decision quality.

- A simple question can be answered without creating a room. A consequential choice with competing explanations should use a frame. The host states the options, a decision rule, a discriminating test and a fallback option for insufficient evidence. It commits two to six distinct hypotheses with distinct observable predictions. This is a structural uniqueness check, not a test of semantic diversity.
- The frame is included in idempotency. A conflicting replay fails. An assignment includes the shared criterion, test, options and its own prediction. Sibling results are sealed, even on restart. A single caller may know its own previous answers. No access-control claim follows from the seal.
- Every branch submits a report or an explicit failure. Each successful report must include findings, assumptions, uncertainty, a potential falsifier and a next check. Exact excerpt checks preserve whitespace and offsets. No caller-provided assertion promotes evidence to factually verified.
- Only after all branches report can critique begin. Cover each successful branch exactly once, identify the most discriminating evidence and leave genuinely empty categories empty. Total branch failure is terminal. Cancellation prevents further writes.
- The final decision references actual branch and evidence pairs. Each finding marked as contradictory in a framed study must be selected or dismissed individually with a reason. A reference cannot be both selected and dismissed. A substantive choice must have at least two successful branches and at least one exact source-linked basis item. The uncertain option is equivalent to `NEED_MORE_EVIDENCE`. The checks do not establish truth, rule satisfaction or independent support.
- A revisit creates a separate child with the same decision frame and shared materials, plus new sources. It inherits no answers. Each added source must be accounted for once. A source is marked used exactly when it appears in the selected decision basis. Otherwise it can be duplicate, irrelevant or unresolved. The earlier decision remains unchanged. Release the choice comparison only after the new decision.
- Older unframed requests and receipts keep their original format and replay identities. Do not add framed guarantees to legacy studies. Upgrade with a copy. No downgrade support for new framed data or automatic conversion of the service database.

## Acceptance

Run the clean checkout commands in [the repository instructions](../AGENTS.md), including format, lint, type checking, the complete suite, building and testing the install. Run the full source suite on Linux, including legacy service tests. On Windows, exercise the released local paths on NTFS, including ACL changes, simultaneous creation, recovery, Skill upgrades and interrupted writes. Validate the runtime module inventory in both archives. Install the production requirements by hash and the wheel with `--no-deps`. Ship `requirements-production.txt`, `uv.lock` and the flat verifier `verify_locked_runtime.py`. Check actual installed distribution membership and the recorded manifest. Verify the same wheel on Linux and native Windows x64. Legacy HTTP tests are regressions only. The native stdio process defines the local release contract. Docker is an operator-owned reference integration outside this distribution's runtime claim.

A successful release warrants the documented process and artifact behavior. [Paired evaluation](evaluation.md) is a separate empirical question. A scripted workflow, a passing suite, an agent following the protocol or an illustrative score never establishes an improvement in decision quality.
