# Costs and limits

The owner sets the money limits by stage 8. Until then the AI switch is off and
all money limits are 0.

## Limits (`.env`)

| Limit | Value |
| --- | --- |
| Input per AI call | 20,000 tokens |
| Output per AI call, with thinking | 8,000 tokens |
| Agent steps per case | 4 |
| Response size of a tested system | 1 MB |
| Cases per run | 500 |
| Repeats | 5 |
| Parallel calls | 8 |
| Retries per call | 2 |
| Timeout of a tested system | 120 seconds |
| Requests per API key | 60 per minute |

| Money limit | Suggested value |
| --- | --- |
| Per AI call | $0.01 |
| Per run | $15 |
| Per day | $20 |
| Per month | $50 |

[`.env.ai.example`](../../.env.ai.example) contains all these values.

The highest possible cost of one call is $0.006: 20,000 input and 8,000 output
tokens at the prices in [ai.md](ai.md).

## Turn on real AI calls

Not before stage 8 is approved.

1. Set the limits in the provider's console, see below.
2. Copy the file with the suggested values. If you already have a `.env`, copy the values
   by hand instead.

   ```bash
   cp -i .env.ai.example .env
   ```

3. In `.env`, set `ANTHROPIC_API_KEY`, `EVALUATOR_API_KEYS` and `EVALUATOR_INTERNAL_KEY`.
   The file shows how to create the last two.
4. Compare the prices in `config/models.yaml` with the provider's price page.
5. Change `EVALUATOR_AI_ENABLED` to `true`.
6. Apply the settings:

   ```bash
   docker compose up --detach --wait
   ```

7. Check the number of calls and the highest cost before every run:

   ```bash
   docker compose exec evaluator python -m evaluator run config/runs/anomalies-development.yaml --dry-run
   ```

The budget of a run is the lower of two values: the limit per run in `.env` and
`budget_usd` in the run config.

To stop all real calls, change the switch back to `false` and repeat step 6. Fake AI
answers are then used again. A run started with real AI can't be resumed in this state.

## How spending is stopped

1. A token is never shorter than one byte, so the number of bytes plus 1,000 is a safe
   upper limit for input tokens. Longer requests are not sent.
2. Before every attempt, the maximum cost is reserved on disk under a lock.
3. Afterwards the real cost replaces it. If it is unknown, for example after a
   timeout, the full reservation stays.
4. Days and months are counted in UTC.

## Expected cost in stage 8

These are estimates. Real token numbers are not measured yet.

| Work | AI calls | Expected | Highest possible |
| --- | --- | --- | --- |
| Final run, AI system: 2 scenarios x 450 cases x 3 repeats | 5,400 (at most 10,800) | $10 | $65 |
| Final run, judge: 2 scenarios x 2 systems x 450 cases | 1,800 | $1.50 | $11 |
| Tuning: 6 rounds x 2 scenarios x 200 cases, no judge | 4,800 (at most 9,600) | $9 | $58 |
| **Total** | **12,000** | **about $21** | **$133** |

- Expected: 2 steps per case, 9,000 input and 2,000 output tokens per step. Judge:
  3,000 input and 1,000 output tokens.
- The highest possible cost doesn't include retries. The money limits stop
  spending long before it.
- When a limit is reached, the run pauses and can be resumed.

## Limits in the provider's console

Set these yourself before stage 8:
- a separate workspace and API key only for this project
- a monthly spending limit of $50 for that workspace
- prepaid credit with automatic reload turned off

Costs inside external tested systems can't be controlled here. Only the number of
calls to them is limited.
