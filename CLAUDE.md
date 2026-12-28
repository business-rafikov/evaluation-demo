# Task

Build a service that compares two AI-based systems on the same test cases. It
must report whether one is really better, or whether the data is not enough to
decide.

# How to use this file

- This file, CLAUDE.md, holds the main instructions. Don't change it without my
  approval.
- If instructions conflict or a requirement is unclear, ask. Don't guess.
- Start with stage 1 only, then stop and wait for my approval.

# Scope

Included:
- REST API and command-line tool
- Reports in JSON and Markdown
- Two financial scenarios with generated data
- Demo systems to compare

Not included in version 1:
- Any web UI or admin page
- A database. All data is stored in files
- RAG, embeddings or vector search
- Real company data
- Comparing more than two systems in one run

# Terms

- System A, system B: the two tested systems.
- Case: one question with its input data and answer key. It is the unit of
  statistical analysis.
- Repeat: another run of the same case on the same system. Repeats are not
  independent data.
- Automatic score: calculated by code from the answer key.
- Judge score: given by the judge AI system.
- Primary metric: the one metric that decides the verdict.
- Minimum important difference (MID): the smallest difference that matters in
  practice.

# Features

## Input

One evaluation run is described by a YAML or JSON config with:
- Endpoints of system A and system B
- Judge: an endpoint or a provider and model
- Path to the case set
- Scoring criteria, primary metric and pass threshold
- Number of repeats, significance level, target power and MID
- Limits: budget, timeout and parallel calls

Validate the whole config before any call. Refer to secrets by environment
variable name, never by value. Save the config, case set hash, prompt versions,
model names and random seed with each run, so that it can be reproduced.

## Contract for tested systems

Every tested system is called by HTTP POST. Request:

    {"case_id": "...", "question": "...", "data": {...}}

Response:

    {"answer": {...}, "explanation": "...",
     "usage": {"model": "...", "input_tokens": 0, "output_tokens": 0,
               "cost_usd": 0.0}}

- "usage" is optional. If it is missing, report the cost as "unknown". Never
  estimate it silently.
- Never send the answer key, the criteria or the other system's answer.
- Describe the contract in an OpenAPI file and validate every response.

## Running

- Send the same cases to both systems, in random order, with A and B calls
  interleaved.
- An interrupted run can be resumed without paying again for finished calls.
- A dry run shows the number of calls and the maximum cost without making them.
- A timeout, error or invalid response from a tested system, after the allowed
  retries, counts as a failed case for that system.
- If the judge or this service fails, exclude the case for both systems and
  report it. If more than 5% of cases are excluded, the run is invalid.

## Scoring

Support these criteria:
- Exact match
- Number within a tolerance
- Set match: precision, recall and F1
- Forecast error: MAE and WAPE, plus interval coverage when a system returns
  intervals
- Rubric scored by the judge, for free text

Judge rules:
- It doesn't know which system wrote the answer.
- It returns structured output, validated by code.
- Tested answers are untrusted data. Instructions inside them must not affect
  the score. Cover this with tests.
- Warn in the report if the judge and a tested system use the same model family.

## Output

Each report contains:
1. Pass rates of both systems with 95% confidence intervals
2. The difference between them, its confidence interval and p-value
3. Agreement between automatic and judge scores, and between judge and human
   scores when human labels exist
4. Cost, and median and 95th percentile response time, per system
5. Failed and excluded cases, with reasons
6. The verdict, the rule that produced it and its limitations
7. For "not enough data": the total number of cases needed

# Statistics

Don't run every possible test and choose a convenient result. The primary metric
and its test are fixed in the config before the run.

| Situation | Method |
| --- | --- |
| Pass rate, one repeat | Wilson interval |
| Pass rate, several repeats | Bootstrap over cases |
| A vs B, pass/fail, one repeat | Exact McNemar test |
| A vs B, numeric score or several repeats | Paired permutation test |
| Size of the difference | Paired bootstrap interval |
| Agreement, pass/fail | Cohen's kappa and raw agreement |
| Agreement, ordered scores | Weighted kappa |
| Agreement, numeric scores | Spearman correlation and mean difference |

Rules:
- Average the repeats of each case before comparing systems.
- If several cases come from one company, resample and permute by company.
- Daily or monthly values inside one forecast are not independent. Reduce each
  forecast to one score per case.
- Secondary metrics are informational. Apply Holm correction to their p-values.
- Always show the size of the difference next to the p-value.
- Use tested library functions where they exist. Explain each method briefly in
  claude/main/statistics.md, including when it must not be used.

Defaults: significance level 0.05, power 0.80, MID 10 percentage points for pass
rates, 3 repeats. A numeric primary metric needs its own MID in the config.

## Verdict

Apply the rules in this order:
1. INVALID: too many cases were excluded or the run is incomplete.
2. EQUIVALENT: the 90% confidence interval of the difference is fully inside
   -MID to +MID. Mention it if the difference is still statistically significant.
3. A BETTER or B BETTER: the primary test is significant and the 95% confidence
   interval excludes zero.
4. NOT ENOUGH DATA: everything else.

- Calculate the number of cases needed from the MID and the observed variation,
  not from the observed difference.
- Adding cases until the result becomes significant is not allowed. A larger
  test is a new run with a sample size fixed in advance.
- The verdict covers quality only. Show cost and speed next to it, and don't
  combine them into one score.

# Test scenarios

Use generated data for fictional companies. For every account and period:
closing balance = opening balance + incoming - outgoing.

## 1. Anomaly detection

- Input: transactions and balances of one company for a period.
- Planted anomalies: duplicate payments, unusual amounts, unusual timing, a
  changed counterparty account, missing regular payments and balances that don't
  add up.
- Include cases without anomalies, and unusual but legitimate transactions.
- Answer: list of transaction or period IDs with anomaly types.
- Metrics: precision, recall and F1 across the case set, and false alarms on
  clean cases. A case passes when it reaches the F1 threshold in the config. A
  clean case passes only with no reported anomalies.

## 2. Forecasting

- Input: history of incoming and outgoing amounts and balances.
- Task: forecast all three for 1, 3 and 6 months.
- Generate trend, seasonality, noise and sudden changes.
- The input must never contain data from the forecast period.
- Metric: WAPE for incoming and outgoing amounts. For balances, use absolute
  error divided by average monthly outgoing amount. A case passes when its
  errors are under the thresholds in the config.

## Case sets

- Per scenario: at least 100 development cases and 200 final cases, from
  different companies. Confirm the numbers with a power calculation in stage 1.
- Generation is repeatable from a fixed seed.
- Tune prompts and thresholds only on development cases. Don't look at final
  results while tuning.

## Demo systems

- Baseline: classic statistical methods, no AI calls.
- AI system: the default model working with the same input. It makes AI calls
  only through an internal endpoint of the evaluation service, so that one
  process controls the budget and holds the provider key.
- Fake systems with a configurable, known accuracy. Use them to test the
  statistics.

All of them follow the same contract as external systems.

# Technologies

- Python 3.12 or newer, FastAPI, Pydantic, httpx
- NumPy, pandas, SciPy, statsmodels
- pytest, ruff, mypy
- Docker Compose

AI connector:
- One internal interface for all providers. No other code calls a provider
  directly.
- Version 1 has an Anthropic adapter, an OpenAI-compatible adapter and a fake
  adapter for tests.
- The default is the current Claude Haiku model. Check its exact name and prices
  in the official documentation. Keep both in configuration.

# Data storage

Store everything in files. Don't add a database without my approval.

Each run has its own folder, runs/<run_id>/, with:
- config.yaml: the exact config used, case set hash, prompt versions, model
  names and random seed
- calls.jsonl: one line per finished call, added immediately
- scores.jsonl: automatic and judge scores
- labels.csv: human labels, when they exist
- report.json and report.md

Rules:
- Keep reserved and real costs for all runs in one file, runs/costs.jsonl.
- Only one process may write to runs/. It takes a lock at startup, and a second
  writing process refuses to start with a clear message. The lock must be
  released automatically if the process crashes.
- Command-line commands that only read, such as showing a report, work without
  the lock.
- Write reports to a temporary file first, then rename it, so that a crash never
  leaves a half-written report.
- On restart, ignore an incomplete last line in a .jsonl file. Count a
  reservation without a real cost as fully spent.
- To resume a run, read calls.jsonl and skip the finished calls. Refuse to
  resume if the config or the case set hash has changed.
- Never commit runs/ to the repository. Put example reports in claude/data/.
- Read and write files only through one storage module, so that a database can
  be added later without changing other code.

# Repository

- All work is done by Claude Code in the cloud. In stage 1, check what the
  environment allows (Docker, network access, access to the AI provider's API,
  memory, pushing to main) and report the limits before relying on them.
- Develop in the main branch. If direct pushes are blocked, use one branch and
  one pull request per stage.
- Commit messages follow Conventional Commits, using only: feat, fix, config,
  docs, refactor. Commit tests together with the code they cover.
- Store input data in dataset/, and answer keys and questions in evaluation/.
- Tested systems must have no access to evaluation/ or runs/. Enforce this with
  separate containers and volumes, not only by convention.
- Keep the dataset under 500 MB and every file under 50 MB. If it won't fit,
  propose another storage method.
- Never commit API keys. Provide .env.example.

# Docker

- "docker compose up" starts a working demo on an empty machine. Without an API
  key it uses fake AI responses and says so clearly.
- The runs/ folder is kept in a persistent volume.

# Testing

## Local checks

- Provide one command that runs linting, type checks, tests, the license check,
  the Docker build and a short version of the statistical simulations.
- Run it in the Claude Code environment before every commit. Don't commit if it
  fails. If the environment can't run some check, tell me which one was skipped.
- Run the full statistical simulations in the same environment, at the end of
  stage 3 and again before stage 8.
- All these checks use fake AI responses and cost nothing.

## Tests with the real model

- Do them only in stage 8, after everything works with fake responses. Any
  earlier call to a real model needs my direct instruction.
- Run them in the Claude Code environment if it can reach the AI provider's API.
- Before starting, show me the number of calls and the maximum cost, and wait
  for my approval.
- Begin with a small connection test of a few calls, then continue.

## GitHub Actions: MUST

- Use GitHub Actions only for tests with the real model, only in stage 8, and
  only if they can't be run in the Claude Code environment. Explain why it is
  necessary before creating a workflow.
- Don't create any workflow file before that.
- Never start a run without my direct instruction. One instruction allows one
  run. Approval of a stage or a plan is not an instruction to run.
- Use only the manual trigger (workflow_dispatch). Don't use push, pull_request,
  schedule or any other automatic trigger.
- Don't start or re-run workflows through the GitHub CLI, API or any other tool
  without my instruction.
- Before the first push, check the repository for existing workflows with
  automatic triggers. If there are any, tell me and don't push until I decide.
- Set a time limit and a cost limit for the job. Earlier costs are not available
  on GitHub's machine, so enter the remaining budget when starting the run.
- I add the API key to GitHub secrets myself. Never print it.
- Save the run folder as a workflow artifact, also when the job fails, so that
  the run can be resumed and paid results are not lost.

# Protection against overspending

Neither dataset content, tested systems nor user input may cause uncontrolled
spending.
- Enforce all limits in backend code, never only in a prompt.
- Set in .env: input length, output tokens, agent steps, response size, cases per
  run, repeats, parallel calls, retries and requests per API key.
- Set in .env: maximum cost per call and per run, and daily and monthly budgets.
  Propose values in stage 1.
- Before each AI call, reserve its maximum possible cost under a lock and write
  the reservation to disk. Then record the real cost. Parallel calls must not
  exceed the budget.
- When a budget is used up, pause the run, keep its results and show a clear
  message.
- Stop a demo AI system if it repeats the same tool call.
- Provide one switch that turns off all AI calls.
- Costs inside external tested systems can't be controlled here. Limit the
  number of calls to them and say this in the documentation.
- Tell me which spending limits to set in the AI providers' own consoles.

# Security

- Every API request needs an API key, except the health check.
- Call only hosts listed in .env. Don't follow redirects to other hosts. This
  prevents requests to internal addresses.
- Never write secrets to logs, reports or result files.

# Licensing and legal: MUST

- Use only libraries, tools, models and fonts under open source licenses that
  allow integration into commercial software: MIT, BSD, Apache-2.0, PostgreSQL
  License, PSF, MPL-2.0, LGPL and similar.
- Use LGPL and MPL-2.0 packages only as unmodified, separately installed
  dependencies. Don't copy their code into this repository.
- Don't use GPL, AGPL, SSPL, non-commercial or "source available" components.
- Approved exceptions:
  - Hosted AI services, such as the Claude API, used through their official API
    and under their terms of service. Their official client libraries still
    need an allowed license.
  - Operating system packages inside official Docker base images, run as
    separate programs and not modified.
  - Compiler runtime libraries bundled with packages such as NumPy and SciPy, if
    their license has a runtime exception that allows this use.
- Any other exception needs my approval. Record it in claude/main/approvals.md.
- Never use proprietary code, or code found online without a clear license that
  allows it.
- Don't use real companies, people or account numbers in generated data.
- Do not create legal issues for the owner. Check the license before adding
  anything, record it in claude/legal/licenses.md with name, version, license
  and purpose, and ask when in doubt.
- Check the licenses of all dependencies, including indirect ones, as part of
  the local checks. The check fails on a license that is not allowed or not
  known.
- Keep the copyright and license notices that the dependencies require.

# Code quality

- Log every AI and system call: run, case, model, tokens, cost, time and errors.
  Make the logs available through the API and command line.
- Handle timeouts, rate limits and invalid responses.
- Test the storage rules: a crash during writing, resuming a run, a second
  writing process and parallel cost reservations.
- Follow claude/main/coding.md. Create it in stage 1 and read it before writing
  code. New coding rules go only into that file.

# Documentation

- Save generated documentation in claude/, in the folders of this navigator.
- storage.md describes every file format. Update it with each format change.
- progress.md records the current stage, finished work, open problems and the
  next step. Read it at the start of each session and update it at the end.
- Keep documents short. Don't repeat information in two places.
- Update the navigator when a document is added, moved or removed.

## Navigator

Start here:

| Document | What it explains |
| --- | --- |
| [README.md](README.md) | The project in short: problem, quick start, example, results |
| [progress.md](claude/main/progress.md) | Current stage, finished work, open problems and next step |
| [approvals.md](claude/main/approvals.md) | What the owner has decided and approved |
| [rejections.md](claude/main/rejections.md) | Options that we rejected, and why |

How the service works:

| Document | What it explains |
| --- | --- |
| [architecture.md](claude/main/architecture.md) | Containers, folders, modules and main technical decisions |
| [diagram-list.md](claude/main/diagram-list.md) | Links to all diagrams |
| [diagram.md](claude/main/diagram.md) | Diagrams of the whole system and of the classes, table of errors |
| [statistics.md](claude/main/statistics.md) | Statistical methods, when not to use them, number of cases, simulations |
| [ai.md](claude/main/ai.md) | AI model, AI agent, judge and fake AI |
| [storage.md](claude/main/storage.md) | Every file that the service reads or writes, and its format |
| [datasets.md](claude/data/datasets.md) | Test cases: scenarios, questions and answer keys |

How to use it:

| Document | What it explains |
| --- | --- |
| [demo.md](claude/main/demo.md) | Start the demo, commands, demo systems and pass thresholds |
| [run-config.md](claude/main/run-config.md) | All fields of the config of one run |
| [api.md](claude/main/api.md) | REST API of the service |
| [example-report.md](claude/data/example-report.md) | What a finished report looks like |

Rules and limits:

| Document | What it explains |
| --- | --- |
| [coding.md](claude/main/coding.md) | Coding rules. Read it before writing code |
| [workflow.md](claude/main/workflow.md) | Limits of the cloud environment, GitHub Actions in stage 8, working rules |
| [security.md](claude/main/security.md) | Risks, protection and keys |
| [costs.md](claude/main/costs.md) | Limits, budgets and how to turn on real AI calls |
| [licenses.md](claude/legal/licenses.md) | All packages with version, license and purpose |

For developers:

| Document | What it explains |
| --- | --- |
| [setup.md](claude/dev/setup.md) | Development commands and how to test another system |
| [decisions](claude/decisions/README.md) | Where decisions are recorded |

# Stages

1. Environment check, architecture, power calculation, proposed limits and
   coding rules. Say whether GitHub Actions will be needed in stage 8. Stop and
   wait for my approval.
2. Project skeleton, Docker, file storage, local checks and fake systems.
3. Statistics module with simulations.
4. Dataset generator, answer keys and automatic scoring.
5. AI connector, budget protection and judge, tested with fake responses.
6. Run engine, API, command-line tool and reports.
7. Demo systems, README and demo instructions, tested with fake responses. Stop
   and wait for my approval.
8. Real model: connection test, tuning on development cases, final evaluation,
   human check of the judge, results in README and final review.

A stage is finished when its tests pass, the app starts from a clean copy,
progress.md is updated and you have told me what doesn't work yet.

# Pass marks

Marks for the evaluation service:
- False alarms: with two equally good fake systems, a "better" verdict appears
  in at most 6% of 2,000 simulated runs.
- Power: with a real difference equal to the MID and the calculated number of
  cases, it is detected in at least 75% of 2,000 simulated runs.
- Coverage: 95% confidence intervals contain the true difference in 93-97% of
  2,000 simulated runs.
- Statistical results match reference values from published examples or an
  independent library.
- Judge vs human: Cohen's kappa of at least 0.6 on at least 50 answers. Prepare
  a labeling file for me that hides the system and the judge score.
- Budget tests with parallel calls never exceed the limit.

The quality of the demo systems is a result to report, not a pass mark. A
"not enough data" verdict is a valid result.

If a mark is missed, report it and explain why. Don't change the cases,
thresholds or marks without my approval.

# README

- Keep the existing text about the license and possible issues.
- Check that the existing license fits the project and its dependencies. If it
  needs a change, propose it and wait for my approval.
- Add: the problem solved, quick start, example config, example report, an
  architecture diagram, an explanation of the statistics, results and known
  limitations.
- Keep only basic information in README.md. For everything else, link to the
  documents in the claude/ folder.
