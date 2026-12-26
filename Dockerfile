# syntax=docker/dockerfile:1
FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS build
WORKDIR /app
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1
# build_ca is an optional extra certificate for networks with a proxy. It is not saved in the image.
RUN --mount=type=secret,id=build_ca,target=/run/build_ca \
    if [ -s /run/build_ca ]; then export PIP_CERT=/run/build_ca; fi; \
    pip install --no-cache-dir --root-user-action=ignore uv==0.11.32
COPY pyproject.toml uv.lock ./
RUN --mount=type=secret,id=build_ca,target=/run/build_ca \
    if [ -s /run/build_ca ]; then export SSL_CERT_FILE=/run/build_ca; fi; \
    uv sync --frozen --no-dev --no-install-project --no-cache

FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS base
WORKDIR /app
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN useradd --uid 10001 --no-create-home app
COPY --from=build /app/.venv .venv

FROM base AS evaluator
COPY src src
# dataset/, evaluation/ and config/ are mounted by Compose, read-only.
ENV PYTHONPATH=/app/src EVALUATOR_RUNS_DIR=/data/runs
# A new volume takes over the owner of this folder.
RUN mkdir -p /data/runs && chown app /data/runs
USER app
ENTRYPOINT ["python", "-m", "evaluator"]
CMD ["serve", "--host", "0.0.0.0"]

# Tested systems get their own image, without the evaluator code and without any data.
FROM base AS demo
COPY demo demo
USER app
ENTRYPOINT ["uvicorn", "--factory", "--host", "0.0.0.0", "--port", "8000"]
CMD ["demo.fake.app:create_app"]
