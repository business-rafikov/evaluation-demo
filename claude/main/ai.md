# AI

- Default model for the AI demo system and the judge: `claude-haiku-5-5`. Name and
  prices are in configuration. Prices checked on 2026-12-26 on the
  [official page](https://platform.claude.com/docs/en/about-claude/pricing).

| Per million tokens | Input | Output |
| --- | --- | --- |
| Prompt up to 100,000 tokens | $0.10 | $0.50 |
| Longer prompt (blocked by our input limit) | $0.50 | $2.50 |

## Rules for this model
- Don't send temperature or other sampling settings: custom values are rejected.
- Thinking is on by default and counts as output tokens. Set the effort level
  explicitly. It is tuned on development cases.
- Ask for structured output and validate it again in code.
- The model can refuse to answer. A refusal by a tested system is a failed case. A
  refusal by the judge is a judge failure.
- AI answers can't be reproduced exactly, even with the same config and seed.

## Judge
- It uses the same model family as the AI demo system, so reports show the
  warning. The owner accepted this in [approvals.md](approvals.md).
