# Coding rules

Read this file before writing code. New coding rules go only here.

## Python standards
Follow the official standards, the [PEPs](https://peps.python.org/). `ruff` and
`mypy --strict` check most of them, with the settings in `pyproject.toml`.

| Standard | Rule here |
| --- | --- |
| [PEP 8](https://peps.python.org/pep-0008/): style | Code lines up to 99 characters, which PEP 8 lets a team choose. Comments and docstrings up to 72 |
| [PEP 20](https://peps.python.org/pep-0020/): principles | Simple and explicit code |
| [PEP 257](https://peps.python.org/pep-0257/): docstrings | Every public module, class, function and method has one. First a summary on one line, then an empty line and the details |
| [PEP 484](https://peps.python.org/pep-0484/), [526](https://peps.python.org/pep-0526/): type hints | On all functions. `Any` only for JSON data and libraries without types |
| [PEP 585](https://peps.python.org/pep-0585/), [604](https://peps.python.org/pep-0604/), [695](https://peps.python.org/pep-0695/): modern types | `list[int]`, `int \| None`, `type Name = ...` |
| [PEP 561](https://peps.python.org/pep-0561/): typed package | Keep the file `py.typed`. It is empty on purpose: its presence tells type checkers to use our type hints |
| [PEP 517](https://peps.python.org/pep-0517/), [621](https://peps.python.org/pep-0621/), [639](https://peps.python.org/pep-0639/), [735](https://peps.python.org/pep-0735/): packaging | All project data is in `pyproject.toml` |

These points are not checked by the tools, so check them yourself:
- The header of each file says in plain words what the file does and what it is needed for.
- Keep `try` blocks short, so that they don't hide other errors.
- Comments are full sentences and are still true after a change.

Exceptions:
- Tests need type hints, but no docstrings for single tests. Their names explain them.
- `# noqa` and `# type: ignore` only for one named rule, with the reason if it is not
  obvious.

## Style
- Small functions with one job. Simple code over clever code.
- Names use the terms from `CLAUDE.md`: system, case, repeat, primary metric, MID.
- Comments explain why, not what.

## Structure
- Pydantic models at every border: config, API, HTTP contract, files, AI output.
- Only `storage` opens files. Only `ai` calls a provider. Only `systems` calls
  tested systems.
- `stats` and `scoring` are pure: same input and seed, same output.
- No global state. Pass the clock, the random generator and clients as arguments.
- Create every random generator from the run seed with `numpy.random.SeedSequence`.

## Errors and limits
- Raise specific exceptions. Never hide an error with a bare `except`.
- Every network call has a timeout, a size limit and a retry limit.
- Turn off automatic retries in client libraries. Our code retries, so that every
  attempt is counted in the budget.
- Money is stored as whole micro-dollars (`int`), never as `float`. Round up.
- Never put secrets, answer keys or full request headers in logs or exceptions.

## Tests
- Write tests together with the code and commit them together.
- Tests make no outside network calls and don't depend on the current time.
- Simulations use fixed seeds and state their expected range.
- Fix a found bug together with a test that fails without the fix.

## Dependencies
- Check the license before adding one, pin the exact version in the lock file and
  record it in `claude/legal/licenses.md`.
