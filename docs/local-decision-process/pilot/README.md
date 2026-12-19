# Four paired decisions on synthetic inputs

On 19 December 2026, eight fresh Codex agent contexts answered four synthetic cases. Each case had a direct context and a local workflow context at the same native model setting and high reasoning effort. The public run file uses a constant model label. It supports replaying the scoring, not reproducing a particular model build. The questions, expected actions and updates were frozen before answers were collected. Neither arm received a reference answer. The second source packet was withheld until all eight initial answers were recorded.

Each arm had the same evidence and output fields and could use one arithmetic operation session per observation. The direct arm used its usual reasoning without Thinkroom. The workflow arm was required to operate the local CLI. A client supplied the common input and room ID, while the agent supplied its hypotheses, reports, critique and choices. The limit was 12 workflow operations per observation. No network retrieval was permitted. The caller checked both persisted decisions, two completed branches per decision, parent links and the new source assessment for all four workflow contexts.

| Decision | Expected sequence | Direct | Local process |
| --- | --- | --- | --- |
| Weighted delivery rate | Keep, then change | B → A | B → A |
| Export and checker independence | Verify, then switch | B → C | B → C |
| Paired load test | Keep testing both times | C → C | C → C |
| Effective date of a queue rule | Blue both times | C → C | C → C |

Both arms were correct at both observations in all four cases. The measured difference is zero percentage points. No new critical error occurred. There were two correct changes and two correct decisions to stay in each arm. All initial decisions were already correct. These cases cannot show a positive accuracy gain over that ceiling. Four cases cannot establish equivalence or general effectiveness.

This was a forced-use pilot with one trial per case. The inputs were separated by instruction and staged delivery, not an adversarial filesystem sandbox. Separate contexts do not guarantee statistical independence. Actual tokens and comparable elapsed times are unavailable. No efficiency, natural-routing or cross-model claim follows. These published cases are no longer a blind test set.

Run the following in this directory with the installed 0.4 CLI.

```bash
thinkroom evaluate --key answer-key.jsonl --runs runs.jsonl
```

See [the evaluation protocol](../../evaluation.md) for the larger, held-out comparison.
