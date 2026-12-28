# Diagram

```mermaid
flowchart LR
    user[User] -->|HTTP with API key| api
    cli[Command line] -->|HTTP: write commands| api
    cli -->|files: read only| runs

    subgraph evaluator[Evaluation service, folder src/evaluator/]
        api[API] --> engine[Run engine]
        engine --> scoring[Automatic scoring]
        engine --> judge[Judge]
        scoring --> stats[Statistics and verdict]
        judge --> stats
        stats --> report[Reports]
        judge --> ai[AI connector and budget]
        endpoint[Internal AI endpoint] --> ai
    end

    dataset[(dataset)] --> engine
    answers[(evaluation)] --> scoring
    report --> runs[(runs)]
    ai --> runs

    subgraph demo[Demo systems, folder demo/]
        subgraph real[Pair for the real comparison]
            baseline[System A: baseline<br>demo/baseline]
            agent[System B: AI agent<br>demo/ai]
        end
        subgraph fakes[Pair for testing the statistics]
            fakeA[System A: fake-a<br>demo/fake]
            fakeB[System B: fake-b<br>demo/fake]
        end
    end

    engine -->|HTTP: same case| demo
    agent -->|HTTP: asks for AI answers| endpoint
    ai -->|HTTPS: real AI on| provider[Claude API]
    ai -.->|real AI off| fakeAI[Fake AI]

    classDef fake stroke-dasharray: 5 5
    class fakeA,fakeB,fakeAI fake
```

The evaluation service and each demo system run in their own container. The demo systems are
only examples: you can compare your own systems instead. One run uses one pair, A and B.

Arrows marked HTTP or HTTPS go over a network. Arrows without this mark are function calls in
the same program, or files. An external judge or an external system is also called over HTTP or
HTTPS, depending on its address in the run config. On the internet, only HTTPS is accepted.

Fake parts have a dashed border. There are two kinds:

| Fake part | What it replaces | When it is used |
| --- | --- | --- |
| **Fake systems** `fake-a`, `fake-b` | Both tested systems | When the run config names them, as `config/runs/fake-systems.yaml` does. They add numbers and are wrong on purpose in a known share of cases |
| **Fake AI** | Only the AI model behind the AI agent and the judge | When real AI calls are off, which is the default. The baseline and the AI agent themselves still run |

The local checks use both kinds: complete runs with the fake systems, and complete runs of the
baseline against the AI agent with fake AI. They never call a real model.

# Classes of the service

These diagrams show the public classes in `src/evaluator/`. File paths are relative to this
folder. A test compares the class names and paths with the code.

- Boxes with double sides are functions, not classes. They are shown where they connect classes.
- Errors have their own table at the end.

## 1. Who calls whom

A solid arrow means "uses". A dotted arrow means "implements" or "extends". The function
`open_service` in `service.py` creates these objects and connects them. Many
parts use `Settings`, but only one arrow is shown.

```mermaid
flowchart LR
    cli[["Command line<br>cli.py"]]
    api[["API<br>api.py"]]
    judge[["Judge functions<br>judge.py"]]

    Settings["Settings<br>config.py"]
    Service["Service<br>service.py"]
    KeyGuard["KeyGuard<br>access.py"]
    Engine["Engine<br>engine.py"]
    Gateway["Gateway<br>gateway.py"]
    JsonClient["JsonClient<br>systems.py"]

    subgraph files[Files]
        CaseStore["CaseStore<br>storage/cases.py"]
        RunReader["RunReader<br>storage/runs.py"]
        RunWriter["RunWriter<br>storage/runs.py"]
    end

    subgraph aiPart[AI and budget]
        Connector["Connector<br>ai/connector.py"]
        CallLimits["CallLimits<br>ai/connector.py"]
        Budget["Budget<br>budget.py"]
        MoneyLimits["MoneyLimits<br>budget.py"]
        CostLog["CostLog<br>budget.py"]
        Adapter["Adapter<br>ai/types.py"]
        AnthropicAdapter["AnthropicAdapter<br>ai/providers.py"]
        OpenAICompatibleAdapter["OpenAICompatibleAdapter<br>ai/providers.py"]
        FakeAdapter["FakeAdapter<br>ai/fake.py"]
    end

    cli -->|write commands over HTTP| api
    cli -->|read only| RunReader
    cli --> Settings
    api --> Service
    api --> KeyGuard
    Service --> Engine
    Service --> Gateway
    Engine --> CaseStore
    Engine --> RunWriter
    Engine --> JsonClient
    Engine --> Gateway
    Engine --> judge
    Engine --> Budget
    judge -->|built-in judge| Connector
    judge -->|external judge| JsonClient
    Gateway --> Connector
    Connector --> CallLimits
    Connector --> Budget
    Connector --> Adapter
    Budget --> MoneyLimits
    Budget --> CostLog
    RunWriter -.->|extends| RunReader
    RunWriter -.->|implements| CostLog
    AnthropicAdapter -.->|implements| Adapter
    OpenAICompatibleAdapter -.->|implements| Adapter
    FakeAdapter -.->|implements| Adapter
```

## 2. Run config and cases

An arrow means "contains", if it has no label.

```mermaid
flowchart LR
    RunConfig["RunConfig<br>run_config.py"]

    subgraph parts[Parts of the config]
        SystemConfig["SystemConfig<br>run_config.py"]
        InternalAI["InternalAI<br>run_config.py"]
        JudgeConfig["JudgeConfig<br>run_config.py"]
        RunLimits["RunLimits<br>run_config.py"]
    end

    subgraph criteria[Criteria: one or more per run]
        ExactMatch["ExactMatch<br>scoring/criteria.py"]
        NumberMatch["NumberMatch<br>scoring/criteria.py"]
        SetMatch["SetMatch<br>scoring/criteria.py"]
        Forecast["Forecast<br>scoring/criteria.py"]
        Rubric["Rubric<br>scoring/criteria.py"]
    end

    subgraph made[Made from the config]
        Metric["Metric<br>run_config.py"]
        CallPlan["CallPlan<br>engine.py"]
        RunManifest["RunManifest<br>records.py"]
    end

    subgraph cases[Cases]
        CaseSet["CaseSet<br>storage/cases.py"]
        Case["Case<br>storage/cases.py"]
        CaseInput["CaseInput<br>storage/cases.py"]
        CaseKey["CaseKey<br>storage/cases.py"]
    end

    RunConfig --> parts
    RunConfig --> criteria
    RunConfig -->|gives| made
    RunConfig -->|names the case set| cases
    SystemConfig --> InternalAI
    CaseSet --> Case
    Case --> CaseInput
    Case --> CaseKey
```

- `InternalAI` is only set for the AI agent: its model and prompt version.
- `Metric` is one number that a criterion gives. `CallPlan` is the result of a dry run.
  `RunManifest` is the copy of the config that is saved with the run.
- `CaseKey` holds the question and the correct answer. Only the question is sent to a system.

## 3. Data of one case during a run

The arrows follow the data. Every finished call ends in a `CallRecord`.

```mermaid
flowchart LR
    client[["JsonClient<br>calls system A or B"]]
    connector[["Connector<br>calls the AI model"]]
    judge[["Judge functions"]]

    SystemRequest["SystemRequest<br>contract.py"]
    Endpoint["Endpoint<br>systems.py"]
    Posted["Posted<br>systems.py"]
    SystemResponse["SystemResponse<br>contract.py"]
    Usage["Usage<br>contract.py"]
    CallRecord["CallRecord<br>records.py"]
    CostRecord["CostRecord<br>records.py"]

    subgraph agent[AI answers for the AI agent]
        OpenCall["OpenCall<br>gateway.py"]
        GatewayRequest["GatewayRequest<br>gateway.py"]
    end

    subgraph aiData[AI call]
        AIRequest["AIRequest<br>ai/types.py"]
        Message["Message<br>ai/types.py"]
        ModelConfig["ModelConfig<br>ai/types.py"]
        RawReply["RawReply<br>ai/types.py"]
        AIReply["AIReply<br>ai/types.py"]
        Spent["Spent<br>ai/types.py"]
    end

    subgraph judgeData[Judge call]
        JudgeInput["JudgeInput<br>judge.py"]
        JudgeScore["JudgeScore<br>judge.py"]
        Judged["Judged<br>judge.py"]
    end

    SystemRequest --> client
    Endpoint --> client
    client --> Posted
    Posted -->|contains| SystemResponse
    SystemResponse -->|contains| Usage
    SystemResponse --> CallRecord
    SystemResponse -->|answer and explanation| JudgeInput

    OpenCall -->|allows| GatewayRequest
    GatewayRequest -->|contains| AIRequest
    JudgeInput --> judge
    judge -->|built-in judge| AIRequest
    AIRequest -->|contains| Message
    AIRequest --> connector
    ModelConfig --> connector
    connector -->|from the provider| RawReply
    RawReply -->|checked| AIReply
    AIReply -->|contains| Spent
    AIReply --> CallRecord
    connector -->|reserved and real cost| CostRecord

    AIReply -->|answer of the judge| JudgeScore
    JudgeScore -->|in| Judged
    Judged --> CallRecord
```

## 4. From calls to the verdict

```mermaid
flowchart LR
    scoring[["score_answer<br>scoring/automatic.py"]]
    compare[["compare<br>stats/verdict.py"]]
    decide[["decide<br>stats/verdict.py"]]

    Calls["CallRecord<br>records.py"]
    Score["Score<br>scoring/automatic.py"]
    ScoreRecord["ScoreRecord<br>records.py"]
    PairedScores["PairedScores<br>stats/estimates.py"]
    Plan["Plan<br>stats/verdict.py"]
    Interval["Interval<br>stats/estimates.py"]
    Comparison["Comparison<br>stats/verdict.py"]
    Decision["Decision<br>stats/verdict.py"]
    Verdict["Verdict<br>stats/verdict.py"]

    Calls -->|answers| scoring
    scoring --> Score
    Score --> ScoreRecord
    Calls -->|judge scores| ScoreRecord
    ScoreRecord -->|repeats averaged| PairedScores
    PairedScores --> compare
    Plan -->|test, MID, level| compare
    compare --> Comparison
    Comparison -->|contains| Interval
    Comparison --> decide
    Plan --> decide
    decide --> Decision
    Decision -->|contains| Verdict
```

## 5. From results to the report

An arrow means "contains", if it has no label.

```mermaid
flowchart LR
    report[["build_report<br>report.py"]]
    labels[["parse<br>labels.py"]]

    LabelFile["LabelFile<br>api.py"]
    RunInfo["RunInfo<br>report.py"]
    Analysis["Analysis<br>analysis.py"]
    AgreementResult["AgreementResult<br>analysis.py"]
    PassAgreement["PassAgreement<br>stats/agreement.py"]
    NumericAgreement["NumericAgreement<br>stats/agreement.py"]
    MetricResult["MetricResult<br>analysis.py"]
    Compared["Comparison<br>stats/verdict.py"]
    Decided["Decision<br>stats/verdict.py"]
    Progress["Progress<br>analysis.py"]
    SetResult["SetResult<br>analysis.py"]
    SystemUse["SystemUse<br>analysis.py"]

    LabelFile -->|human scores| labels
    labels -->|compared with judge scores| AgreementResult
    RunInfo -->|state of the run| report
    Analysis -->|all results| report
    Analysis --> AgreementResult
    Analysis --> MetricResult
    Analysis --> Decided
    Analysis --> Progress
    Analysis --> SetResult
    Analysis --> SystemUse
    AgreementResult --> PassAgreement
    AgreementResult --> NumericAgreement
    MetricResult --> Compared
```

## Errors

| Class | File | Meaning |
| --- | --- | --- |
| `SettingsError` | `config.py` | A setting in `.env` is wrong |
| `ConfigError` | `run_config.py` | The run config can't be used |
| `EngineError` | `engine.py` | A command is not possible now, for example a second run |
| `BudgetExceededError` | `budget.py` | A money limit is reached. The run pauses |
| `CallFailedError` | `systems.py` | A tested system or external judge gave no valid response |
| `JudgeFailedError` | `judge.py` | The judge gave no valid score |
| `ProviderError` | `ai/types.py` | One attempt at the AI provider failed |
| `AIError` | `ai/types.py` | Base of the next two |
| `AIServiceError` | `ai/types.py` | The provider or this service failed |
| `AIAnswerError` | `ai/types.py` | The model refused or gave no usable answer |
| `NotAllowedError` | `gateway.py` | The AI agent asked for an answer that it may not get |
| `HostError` | `hosts.py` | The address is not on the list of allowed hosts |
| `AnswerError` | `scoring/automatic.py` | The answer has a wrong form, so it can't be scored |
| `LabelError` | `labels.py` | The file with human scores is not valid |
| `StorageError` | `storage/errors.py` | A file can't be read or written. Base of the next three |
| `RunNotFoundError` | `storage/errors.py` | There is no such run |
| `LockedError` | `storage/errors.py` | Another process already writes to `runs/` |
| `ResumeError` | `storage/errors.py` | The config or the cases changed, so the run can't continue |
| `ServiceError` | `cli.py` | The service refused a command or is not running |
