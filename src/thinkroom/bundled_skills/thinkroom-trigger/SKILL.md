---
name: thinkroom-trigger
description: Compatibility entry for explicit thinkroom-trigger requests. Use the comparison Skill for new decisions.
license: MIT
metadata:
  version: "0.5.0"
  author: "CK, Martin (Hermes Agent)"
  platforms: "linux, windows"
  tags: "thinkroom, research, decision-support"
---

# Choose when to deliberate

For existing prompts and host rules that name this Skill, follow `thinkroom-compare-options-and-test-hypotheses`. It handles the choice to compare, check one fact first, or answer directly. Keep the user's local storage and tool restrictions. Never start a provider or a service.

If the comparison Skill is unavailable, answer routine tasks directly. For material choices where competing predictions could change the action, follow `thinkroom-operate` only after confirming the local capabilities and authority to record the decision.
