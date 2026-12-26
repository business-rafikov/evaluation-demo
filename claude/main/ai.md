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
- It sees the question, the answer key, the answer and the explanation, as one JSON
  object. It doesn't see the system name, the case id or the cost. Long answers and
  explanations are cut at 3,000 and 4,000 characters, visibly.
- Its output must be a whole number on the scale and a reason. Anything else is a
  judge failure, and the case is excluded for both systems.
- An external judge gets the same fields by HTTP POST, plus `instructions` and
  `scale`, and returns `score` and `reason`.
- Limitation: tests prove that hostile text can't leave its data field and that only
  the judge's validated output becomes a score. They can't prove that a real model
  is never influenced. Stage 8 checks this with the real model.

## Models file
`config/models.yaml` lists the models with their provider, prices, address and the
name of the key variable. The host must also be in `EVALUATOR_ALLOWED_HOSTS`.

## Fake AI
With `EVALUATOR_AI_ENABLED=false`, every model is replaced by a fake one that returns
valid but meaningless answers and costs nothing.
