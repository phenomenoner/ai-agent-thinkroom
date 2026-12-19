# Does the process improve decisions?

Use decisions with an observable answer, not ratings of eloquence. The scorer is offline. It never makes model calls, reads notebooks, executes proposals or certifies the identity of an agent.

## Did an agent choose the tool without a prompt?

A small selection pilot used eight fresh Codex agent contexts, one per version for each of four synthetic tasks in Traditional Chinese. All used the same model and effort setting, the 0.4.0 local CLI, separate empty notebooks and identical user messages within each pair. A case interface presented the two implicitly available Skill names from each version alongside seven other task Skills. It recorded Skill reads and tool calls. No user message mentioned Thinkroom.

| Task | 0.4.0 Skills | Task-named comparison Skill |
| --- | --- | --- |
| A publishing slowdown after two simultaneous changes | Direct answer | Read both Skills, checked capabilities and completed a two-branch comparison |
| Search architecture for a growing group of stores | Direct answer | Read both Skills, checked capabilities and inspected the request schema, then answered directly |
| Report the effective preview setting | Looked up the setting | Looked up the setting |
| Shorten an announcement about two possible causes | Direct rewrite | Direct rewrite |

The new entry was selected on both intended cases. One produced a completed decision, verified by reading the notebook. Neither version invoked Thinkroom on the two routine tasks. The manual steps to [check selection](agent-workflows.md#test-selection-without-naming-the-tool) distinguish these outcomes.

This was a controlled catalog with a real local engine. Agents received the names through a case interface, so the result does not measure the desktop app's automatic invocation rate. The task mix was small, each condition ran once, and the test did not score decision quality. The operation Skill subsequently gained a complete request example. Its readiness, retry and resume behavior was tested through MCP. The agent comparison predates that change.

## Try the scorer

With the CLI installed, start from the repository root.

```bash
cd docs/local-decision-process/examples
thinkroom evaluate --key answer-key.jsonl --runs scoring-demo.jsonl
```

The four files in [examples](local-decision-process/examples) describe eight synthetic case families. Each starts with two sources and branches into three alternative updates. The 24 pairs in the scoring demo are hand-authored. They include four corrections, two regressions and 18 ties. The candidate introduces a critical mistake even though its average improves. This deliberately tests an unsafe interpretation of averages. No model produced these sample answers. Published examples are for development only.

## Freeze an experiment before answering

1. Define a decision population and sampling method. Gather new, authorized, de-identified cases with enough information to reconstruct what was known at each date. Keep duplicate reports, related incidents, later revisions and paraphrases in one family. Separate development, pilot and locked evaluation by family and time. Never use a test answer to tune the prompt and then report the same case as unseen.
2. Define available actions, an uncertainty action, acceptable sets at both observations, critical errors and the minimum necessary sources. Use a deterministic check, a reproducible comparison or a precommitted adjudication rubric. Two acceptable actions can both earn credit. For open-ended judgments, use a separate blinded comparison with fixed length, randomized ordering, explicit ties and independent adjudication of disagreements. Keep preference results separate from outcome accuracy.
3. Record a hash of the case inputs, key, environment, model revision, prompts, allowed tools, sampling parameters, stopping rules and analysis. Keep both the key and future observations inaccessible to participants. A local directory convention alone cannot protect against a participant with arbitrary filesystem access. Use isolated inputs for any confirmatory run.
4. Pair each case, update and repeat across arms. Use fresh contexts, no shared notebook or memory, randomized execution order within short time blocks, the same model, effort, allowed external observations, token ceiling, time cap and final response format. Retain timeouts and failed calls. Record actual usage. A common ceiling does not guarantee equal expenditure. Compare accuracy at several common caps when making efficiency claims. Re-run both arms after a model change.
5. Obtain and lock the first decision. Reveal one update even if the first answer was wrong. Never reveal the first answer's correctness. Obtain the next decision in the same arm. In the Thinkroom arm use a linked revisit. Counterfactual continuations must start from independent copies of the same initial conditions. No trial carries knowledge of a sibling update.
6. Separate the behavioral result from compliance. Preserve sanitized event evidence, the stage of failure and whether the tool actually ran. A forced tool check cannot establish natural selection. Human graders should see the actions and allowed evidence without tool names, order, prose length or agent identities. Check high-impact mistakes against the source.

Use a **direct** arm with the host's usual tools and a **thinkroom** arm with the framed local workflow for the primary comparison. Secondary comparisons should run one at a time on the same registry.

| Comparison | Question it can answer |
| --- | --- |
| Extra self-review vs direct | Does another review opportunity explain the gain? |
| Same written method alone vs direct | Does the reasoning instruction help? |
| Local workflow vs the same method in a Skill | Do enforced ordering, evidence accounting and state add value? |
| Local workflow vs v0.3 unframed local | What changed for an existing user? |
| Tool available vs direct, without naming it in the task | Is the agent better on the full distribution, including obvious tasks that should bypass research? |

Do not compare only cases where the agent chose to invoke the tool. Analyze the original assignment. If multiple comparisons are confirmatory, predeclare an ordered testing rule or adjust for multiplicity. Start with direct vs local and treat other results as exploratory unless planned otherwise.

## File contract

One UTF-8 JSON object per line. Prepare the registry and answer key outside the agent's view. All identifiers are case-sensitive. Each accepted action, critical action and required source must be listed only once within its set. Use one key row per (case_id, update_id). Supply the same actions, initial IDs, route and initial rubric across each family. Each observation has an accepted action set, a disjoint critical set, required sources and a reason. See [the public key](local-decision-process/examples/answer-key.jsonl).

Keep the raw answers, concise rationales and actual tool receipts outside the scoring file. Project each run to the following format.

```json
{"arm":"direct","case_id":"K17","update_id":"U53","repeat":1,"host":"fixed-host","model":"fixed-revision","effort":"high","budget":"fixed-cap-1","origin":"synthetic","status":"ok","used_process":false,"t0":{"action":"MEASURE","sources":["s1","s2"],"confidence":0.7},"t1":{"action":"FIX","sources":["s1","s3"],"confidence":0.9}}
```

- Set origin to `agent`, `replay` or `synthetic`. An agent on synthetic questions still counts as an agent trial. Distinguish the case origin in the report. These labels are caller declarations.
- Use `ok` only with two valid answers. Record `timeout`, `failed` or `invalid` with null for unavailable answers. Keep any valid first observation. Never delete a failed pair. Confidence is optional and means the forecast probability that this particular action will be accepted. The optional `tokens` and `elapsed_ms` fields cover a complete two-observation run. Missing values remain unknown.
- Supply exactly two arms per comparison. Override the names with `--baseline` and `--candidate`. Set `--repeats N` for a complete grid numbered 1 through N. Reject a duplicate, missing pair, unrevealed citation, unrecognized action or a changed environment. Convert invalid model output to an explicit invalid trial before scoring and retain the raw record separately.
- Limits are 2,000 families, 20,000 rows per file, 65,536 characters per line and 100 repeats. No implicit discovery of other files occurs.

## Interpret results

A correct episode requires an accepted action at **both** observations and successful completion. Correctly asking for more evidence earns credit only where the rubric accepts it. Score each family by averaging its variants and repeats. The primary effect in percentage points is 100 times the mean of the paired family differences. Raw help, harm and tie counts are per episode and may give a different impression when family sizes vary.

Report new critical episodes alongside the total critical count in each arm. A failure still counts against the denominator. Missed changes and unnecessary changes are diagnostics conditional on a correct first action. Missing required evidence counts observations. The scorer checks cited identifiers, not whether the argument is sound. Review claims against excerpts separately. For complete self-reported probabilities, Brier loss averages squared error against action acceptance over observations. Inspect reliability by probability band as well. A Brier improvement alone does not prove calibration. See the [calibration guide](https://scikit-learn.org/stable/modules/calibration.html).

For at least 30 families with nonconstant paired differences the CLI reports a descriptive 95% percentile interval using 10,000 whole-family resamples and seed 20261219. That display rule is not a sample-size justification. Small or invariant samples return null. For an independent family sample, estimate the necessary number using the pilot spread and the smallest worthwhile effect. For example, if the standard deviation of paired family differences were 0.35, a two-sided 5% test with 80% power for a five-point difference from zero gives approximately (2.8 × 0.35 / 0.05)², rounded up to 385 families. Simulate power with the intended proportions, dependence, loss rates and any stricter gates before collection. An all-tie pilot cannot supply a useful variance estimate. See [Miller, Adding Error Bars to Evals](https://arxiv.org/abs/2411.00640) for paired analysis, clustering and power.

A proposed decision rule for an adequately powered, pre-registered held-out study is an observed gain of at least five percentage points, a lower 95% bound above zero, no new critical errors, and compliance with the declared resource and simple-task limits. Five points would mean one additional successful decision per twenty equally weighted opportunities. This does not guarantee a true gain of five points. Zero observed critical mistakes does not establish safety. Require fresh evidence on the intended domain before generalizing. If only the written method helps, prefer it for short tasks and use the notebook when resumability matters. If benefits are too uncertain, report that result.

The methodology draws on [Anthropic's distinction between transcripts and outcomes](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) and [Kapoor et al. on cost and holdout design](https://arxiv.org/abs/2407.01502). The product thresholds and examples here are design choices, not results of those studies.
