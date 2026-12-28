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

## AI agent
The AI demo system (system B) is a small AI agent. A simple AI system asks the model once.
An agent works in steps, and the model decides what the next step is.

```mermaid
flowchart LR
    case[Question and data] --> model[Ask the model]
    model --> choice{What does it want?}
    choice -->|a calculation| tool[Our code calculates]
    tool -->|result| model
    choice -->|to answer| final[Final answer]
```

### What the model gets
1. **System prompt**, from `demo/ai/prompts.py`: how to work and which tools it can use. Only
   this text is tuned, on development cases.
2. **Question and data** of the case: what to do this time. Payments, balances and notes are
   written as short tables. Where the question comes from:
   [datasets.md](../data/datasets.md#questions).

### Tools and limits
**Tools.** The model can ask for these calculations. AI models can make mistakes in
arithmetic, so code does it exactly.

| Scenario | Tool | What it calculates |
| --- | --- | --- |
| Anomalies | `check_balances` | Whether the balances of each month add up |
| Anomalies | `list_payments` | All payments of one counterparty, by date |
| Forecasts | `yearly_change` | Change from the same month one year earlier |
| Forecasts | `season` | How each calendar month differs from the average |

**Example.** A case has balances for six months:
1. The model asks for `check_balances`.
2. The code answers that the closing balance of March differs by 500.00.
3. The model gives the final answer: `balance_mismatch` in March, with an explanation.

**Limits**
- At most 4 steps per answer. In the last step, only a final answer is allowed.
- The agent stops if the model asks for the same calculation twice, asks for an unknown
  one or answers in a wrong form. The case then counts as failed for this system.
- The tools use only the data of the current case. They can't open files, use the internet
  or change anything.
- The agent has no provider key. Every step goes through the evaluation service, which
  checks the budget and also counts the steps.

**Code** in `demo/ai/`: `prompts.py` describes the tools to the model, `tools.py` calculates,
and `agent.py` runs the steps. It is our own short code, without an agent framework.

**What is not an agent:** the judge scores one answer at a time and has no tools. The
baseline and the fake systems don't use AI. The evaluation service itself only sends cases,
scores answers and calculates statistics.

## Judge
The judge is a function inside the evaluation service, `src/evaluator/judge.py`. It turns one
explanation into a score with one request to the model:

1. A tested system gives a valid answer.
2. The code prepares the question, the answer key, the answer and the explanation.
3. The scoring rules from the run config go into the system prompt. The case data is sent
   separately, marked as untrusted.
4. The AI connector reserves the maximum cost, sends the request and records the real cost.
5. The code checks the returned `score` and `reason`, and saves them.

**Why it is not an agent:** one step scores every answer in the same way and has a predictable
cost. Without tools, hostile text in an answer can at worst cause a wrong score.

**Why it doesn't use the internal AI endpoint:** the endpoint is the door for the AI agent,
which runs in another container and is not trusted. The judge is already inside the service.
Both use the same AI connector, so the same budget and limits apply.

Details:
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
