# Diagram

```mermaid
flowchart LR
    user[User] -->|API key| api
    cli[Command line] -->|write commands| api
    cli -->|read only| runs

    subgraph evaluator[evaluator container]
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

    subgraph real[Real comparison]
        baseline[System A: baseline]
        agent[System B: AI agent]
    end

    subgraph fakes[Test of the statistics]
        fakeA[System A: fake-a]
        fakeB[System B: fake-b]
    end

    engine -->|same case| real
    engine -.->|or: same case| fakes
    agent --> endpoint
    ai -->|real AI on| provider[Claude API]
    ai -.->|real AI off| fakeAI[Fake AI]

    classDef fake stroke-dasharray: 5 5
    class fakeA,fakeB,fakeAI fake
```

Fake parts have a dashed border. There are two kinds:

| Fake part | What it replaces | When it is used |
| --- | --- | --- |
| **Fake systems** `fake-a`, `fake-b` | Both tested systems | When the run config names them, as `config/runs/fake-systems.yaml` does. They add numbers and are wrong on purpose in a known share of cases |
| **Fake AI** | Only the AI model behind the AI agent and the judge | When real AI calls are off, which is the default. The baseline and the AI agent themselves still run |

The local checks use both kinds: complete runs with the fake systems, and complete runs of the
baseline against the AI agent with fake AI. They never call a real model.
