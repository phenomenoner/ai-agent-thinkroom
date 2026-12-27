---
name: thinkroom-compare-options-and-test-hypotheses
description: Use proactively to compare consequential options or test rival causes when evidence could change the decision. Look for rollout or rollback choices, architecture tradeoffs, recurring incidents and conflicting observations, including mid-task. Skip routine execution and questions one check settles.
license: MIT
metadata:
  version: "0.5.0"
  author: "CK, Martin (Hermes Agent)"
  platforms: "linux, windows"
  tags: "thinkroom, decision-support, tradeoffs, diagnosis"
---

# Compare options and test hypotheses

Use this judgment at intake and whenever new evidence changes the problem. The user need not mention Thinkroom. Respect requests to skip tools or storage.

## Choose the smallest useful response

- **Use now** when choosing wrong has a material cost, at least two credible options or causes imply different actions, and comparing predictions against evidence could change the choice. For example, a release passes replay but fails in the field, and both a traffic change and a code regression fit. Compare what each predicts before recommending rollback. Do this within existing authority without asking the user to pick a tool.
- **Check first** when one permitted, inexpensive observation could settle it. If a rollout depends on a single flag, inspect the flag. If the flag and the running system disagree, reassess the decision. Repetition alone is a cue to reconsider, never a quota.
- **Answer directly** for a lookup, calculation, rewrite, requested edit with a known fix, low-cost preference, or a choice already determined by a binding rule. If only a personal preference is missing, ask for that preference. Do not open a room for a comparison table alone.

## Start or continue locally

State what action is at stake and what observation would reverse it. For a useful comparison, check `thinkroom_capabilities` first. Require `mode=local`, `ready=true`, `provider_requests=false` and, for a new framed decision, `decision_frame=true`. If unavailable or storage is outside scope, keep the comparison in the reply and disclose the limitation. Never switch to a service or install anything.

Follow `thinkroom-operate`. For a known decision, read `thinkroom_brief` first. Continue pending work. For a completed decision use `thinkroom_revisit` only with relevant new evidence. A status request needs no new room. For a new decision use `thinkroom_research` with two distinct predictions, a rule for choosing and a fallback when evidence is insufficient. Include only permitted, necessary excerpts.

One agent comparing two hypotheses is one author. This Skill grants no authority for other agents, paid calls or external actions. Report the recommendation, decisive evidence, unresolved disagreement, and the next check that could change it. Include the decision ID when available.
