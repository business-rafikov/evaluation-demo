# Development

Needs Python 3.12, [`uv`](https://docs.astral.sh/uv/) and Docker.

| Command | Job |
| --- | --- |
| `uv sync` | Install everything |
| `scripts/check.sh` | All local checks |
| `uv run python -m scripts.simulate` | Full statistical simulations, about 15 minutes |
| `uv run python -m generator` | Write `dataset/` and `evaluation/` again |
| `uv run python -m scripts.write_contract` | Write `contract/openapi.yaml` again |

What each folder contains: [architecture.md](../main/architecture.md#folders). The rules are
in [coding.md](../main/coding.md) and [workflow.md](../main/workflow.md).

To test another system, write an HTTP service that follows
[`contract/openapi.yaml`](../../contract/openapi.yaml), add its host to
`EVALUATOR_ALLOWED_HOSTS` and its address to a run config. `demo/contract.py` is a small
example.
