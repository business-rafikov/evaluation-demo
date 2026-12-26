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

    engine -->|same case| sysA[System A: baseline]
    engine -->|same case| sysB[System B: AI system]
    sysB --> endpoint
    ai --> provider[Claude API or fake adapter]
```
