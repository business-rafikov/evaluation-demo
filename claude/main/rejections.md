# Rejected options

| Option | Reason |
| --- | --- |
| McNemar test on averaged repeats | It needs one pass/fail result per case |
| Retrying excluded cases in a finished run | It would change a result that is already known |
| Accepting YAML in the API | JSON is enough. The command-line tool converts YAML files |
| Estimating a missing cost of an external system | Not allowed by `CLAUDE.md`. It is shown as "unknown" |
| Temperature 0 for repeatable AI answers | The default model rejects it |
| Automatic resume after a restart | The owner should see why a run stopped before more money is spent |
| Changing files of a run by hand | Only the service writes, so that the lock protects all data |
| `httpx` | `httpx2` is its successor and is needed by other packages anyway |
