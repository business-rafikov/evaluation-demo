# Progress

- **Current stage:** 7, finished. Waiting for the owner's review of stages 3-7.
- **Next step:** stage 8 with the real model, after the owner's approval.

## Finished

- Stages 1-2: architecture, storage, Docker, contract, fake systems, local checks.
- Stage 3: statistics module and simulations. All three pass marks are met
  ([statistics.md](statistics.md)).
- Stage 4: generated data, answer keys, automatic scoring
  ([../data/datasets.md](../data/datasets.md)).
- Stage 5: AI connector, budget protection and judge, tested with fake responses.
- Stage 6: run engine, API, command-line tool, reports, human labels.
- Stage 7: baseline, AI demo system, README, demo instructions ([demo.md](demo.md)).

## Pass marks

| Mark | Result |
| --- | --- |
| False alarms at most 6% | Met: at most 5.0% |
| Power at least 75% | Met: at least 79.2% |
| Coverage 93-97% | Met: 94.0-95.9% |
| Reference values | Met: published examples and SciPy |
| Parallel budget tests | Met |
| Judge and human, kappa at least 0.6 | Not measured. Needs stage 8 and at least 50 human scores |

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
