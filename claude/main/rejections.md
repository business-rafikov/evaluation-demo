# Rejected options

What we decided not to do, and why. Some of these options are already excluded by the rules
in `CLAUDE.md`. The methods that we do use are in [statistics.md](statistics.md).

## Statistics

A wrong method usually doesn't fail with an error. It gives a convincing but wrong verdict.
With our methods, two equally good systems get a wrong "better" verdict in about 5% of runs
or less.

| Rejected option | Why it looks attractive | Why we rejected it |
| --- | --- | --- |
| **Count every repeat as a separate case** | 450 cases with 3 repeats look like 1,350 results | The same question asked three times is not three questions. If a system gives the same answer each time, the repeats add nothing, but the test believes it has three times more data. Wrong "better" verdicts rise from 4% to **25%**. We average the repeats of each case first |
| **McNemar test with several repeats** | It is the standard test for pass/fail | It counts the cases that only one system passed, so each case must be a clear pass or fail. A case passed in 2 of 3 repeats is neither. Rounding it to "pass" would hide that the system is unstable. We use the permutation test, which accepts values such as 0.67 |
| **Compare the systems as two separate groups** | It is the simplest test | Some cases are difficult for both systems. We compare A and B on the same case, so this difficulty cancels out. With 132 cases and partly shared errors, our test finds a real 10-point difference in 82% of runs, and a test for separate groups only in **44%** |
| **Add cases until the result is significant** | It seems to save money: stop as soon as there is a winner | Every extra look at the data is another chance to be fooled by luck. With a look after every 50 cases, up to 450, wrong "better" verdicts rise from 4% to **15%**. We fix the number of cases before the run |
| **Calculate the needed cases from the observed difference** | The run has just measured it | The observed difference is partly luck. For one real difference of 10 points, runs with 100 cases often gave results from about 100 to 2,700 needed cases. We use the MID, which is chosen before the run, and get about 380 |
| **Say "equivalent" when the difference is not significant** | "No difference found" sounds like "no difference" | A small run finds almost nothing. With 50 cases, a real 10-point difference was missed in **88%** of runs. For EQUIVALENT, we demand that the whole 90% interval is within the MID. Otherwise the verdict is NOT ENOUGH DATA |
| **Try several tests or metrics and report the best one** | One of them may show a clear winner | With 13 independent metrics and two equal systems, the chance that at least one looks significant is **49%**. One primary metric and its test are fixed before the run. The other metrics are only information, with corrected p-values |
| **The simple formula for the interval of a pass rate** (normal approximation) | It is in every textbook | It fails near 0% and 100%. If 20 of 20 cases pass, it says "between 100% and 100%", as if no failure were possible. The Wilson interval says 84% to 100% |
| **One score that combines quality, cost and speed** | One number is easy to compare | Somebody must decide how much quality a dollar is worth, and this choice would decide the winner without being visible. The verdict covers quality only. Cost and speed are shown next to it |

The numbers come from one simulation with 20,000 runs per row, made for this page on
2026-12-28. It used pass rates of 50% for equal systems, 50% and 60% for a 10-point
difference, and 70% and 80% for the comparison as separate groups. They show the size of the
problem, not exact values for every run.

## Runs and data

| Rejected option | Why we rejected it |
| --- | --- |
| **Try excluded cases again in a finished run** | The verdict is already known. Trying again could change it, and people do this mostly when they don't like the result. A new run is the honest way |
| **Resume runs automatically after a restart** | Resuming can cost money. The owner should first see why the run stopped, for example because of a used budget or an error that would happen again. Finished calls are not lost or paid again |
| **Change files of a run by hand** | Only the service writes them, and a lock stops a second writer. A change by hand goes around the lock, can damage a running evaluation and makes the report impossible to trust |
| **Estimate a missing cost of an external system** | An estimate looks like a measured value in the report. "Unknown" is less convenient but true |

## Technology

| Rejected option | Why we rejected it |
| --- | --- |
| **Temperature 0 for repeatable AI answers** | The default model rejects custom temperatures. Instead, we repeat each case and measure how much the answers vary |
| **YAML in the API** | One format is enough and means less code to test. The command-line tool reads YAML files and converts them to JSON |
| **`httpx`** | `httpx2` is its successor, and the Anthropic library already needs it. Using both would mean two libraries for the same job |
