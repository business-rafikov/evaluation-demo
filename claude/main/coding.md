# Coding rules

Read this file before writing code. New coding rules go only here.

## Style
- Python 3.12. `ruff` for formatting and linting, `mypy --strict` for types.
- Small functions with one job. Simple code over clever code.
- Names use the terms from `CLAUDE.md`: system, case, repeat, primary metric, MID.
- Comments explain why, not what. Every public function has a short docstring.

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
