# Approvals

Decisions made by the project owner. They add to `CLAUDE.md`, which holds the
main instructions.

## 2026-12-26, before stage 1

| # | Topic | Decision |
| --- | --- | --- |
| 1 | Branch | Work in `main` and push to it directly. |
| 2 | Commits before stage 2 | Documents may be committed before the local check command exists. This doesn't cover code. |
| 3 | Commit signature | Keep the co-author line, the model version in it and the session link. |
| 4 | GitHub Actions | May be planned for stage 8. This doesn't allow creating a workflow file or starting a run. |
| 5 | Judge | Use a Claude model. The "same model family" warning in reports is accepted. |
| 6 | Companies | Every generated case has its own fictional company. |
| 7 | Budget for real AI calls | The owner sets it by stage 8. |
| 8 | CC0 license | Allowed, for example for the CC0 code included in NumPy. |
| 9 | Model parameters | Don't use temperature in testing. Send only parameters and values that the Haiku model accepts. |
| 10 | Number of cases | May be increased as necessary above the numbers in `CLAUDE.md`. |

Notes:
- Decision 10 follows the rule in `CLAUDE.md`: the number is calculated and
  fixed before a run, never increased to make a result significant.

## 2026-12-26, stage 1

The owner approved:

| # | Topic | Decision |
| --- | --- | --- |
| 11 | Architecture | As described in [architecture.md](architecture.md). |
| 12 | Number of cases | 450 final and 200 development cases per scenario. |
| 13 | EQUIVALENT verdict | Needs at least 100 cases. With fewer, the verdict is NOT ENOUGH DATA. |
| 14 | Pass rate when all cases have the same result | Wilson interval instead of the bootstrap, mentioned in the report. |
| 15 | Technical limits | As listed in [costs.md](costs.md). Money limits stay at 0 until the owner sets them. |
| 16 | HTTP library | `httpx2`, the successor of `httpx`, for the whole service. |
| 17 | Review | The owner reviews stages 3-7 together, at the end of stage 7. |
| 18 | Documentation folders | No `features` folder. Its documents are in `claude/main`. |
| 19 | Documentation lists in `CLAUDE.md` | Changes of the documentation structure (files and folders in `claude/`) are updated there without asking. Any other change of `CLAUDE.md` still needs approval. |
