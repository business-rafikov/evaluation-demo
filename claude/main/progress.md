# Progress

- **Current stage:** 7, finished. Waiting for the owner's review of stages 3-7.
- **Next step:** stage 8 with the real model, after the owner's approval.

## Finished

- Stages 1-2: architecture, storage, Docker, contract, fake systems, local checks.
- Stage 3: statistics module and simulations. It reaches all three pass marks
  ([statistics.md](statistics.md)).
- Stage 4: generated data, answer keys, automatic scoring
  ([../data/datasets.md](../data/datasets.md)).
- Stage 5: AI connector, budget protection and judge, tested with fake responses.
- Stage 6: run engine, API, command-line tool, reports, human labels.
- Stage 7: baseline, AI demo system, README, demo instructions ([demo.md](demo.md)).

## Pass marks

The marks are the requirements for the evaluation service from `CLAUDE.md`. The first three
were checked with 2,000 simulated runs per setting. The result is the worst setting, or the
range of all settings.

| What is checked | Required | Result | Status |
| --- | --- | --- | --- |
| **False alarms:** two equally good systems, but the verdict says that one is better | In at most 6% of runs | At most 5.0% | Passed |
| **Power:** a real difference as large as the MID is found | In at least 75% of runs | At least 79.2% | Passed |
| **Coverage:** the 95% confidence interval contains the true difference | In 93-97% of runs | 94.0-95.9% | Passed |
| **Correct calculations:** results are the same as in published examples and SciPy | Same results | Same results | Passed |
| **Budget:** many AI calls at the same time never spend more than the limit | Never over the limit | Never over the limit | Passed |
| **Judge:** the AI judge agrees with a person (Cohen's kappa) | At least 0.6 on at least 50 answers | No result yet | Not measured: needs stage 8 and human scores |

## What doesn't work yet

- Nothing was tested with a real AI model. Real calls are only checked against simulated
  provider answers.
- The OpenAI-compatible adapter was never used with a real provider.

## Known gaps

- If the service stops during an answer of the AI system, the AI steps of that answer are
  paid again after a resume. Finished calls are never repeated.
- If the AI provider is slow, a timeout counts against the AI system, although the
  provider caused it. The report lists every failed answer with its reason.
- The judge can guess a system from its writing style.

## Needed from the owner before stage 8

1. Approval of stages 3-7.
2. Money limits ([costs.md](costs.md)) and the limits in the provider's console.
3. An API key. The cloud environment probably refuses it, so GitHub Actions is probably
   needed ([workflow.md](workflow.md)).
4. Later: scores for at least 50 answers in the label file.
