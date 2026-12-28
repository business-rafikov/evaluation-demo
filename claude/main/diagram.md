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
HTTPS, depending on its address in the run config.

Fake parts have a dashed border. There are two kinds:

| Fake part | What it replaces | When it is used |
| --- | --- | --- |
| **Fake systems** `fake-a`, `fake-b` | Both tested systems | When the run config names them, as `config/runs/fake-systems.yaml` does. They add numbers and are wrong on purpose in a known share of cases |
| **Fake AI** | Only the AI model behind the AI agent and the judge | When real AI calls are off, which is the default. The baseline and the AI agent themselves still run |

The local checks use both kinds: complete runs with the fake systems, and complete runs of the
baseline against the AI agent with fake AI. They never call a real model.
