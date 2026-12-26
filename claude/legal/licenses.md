# Licenses

`scripts/check_licenses.py` compares this file with the lock file and the installed
packages. Allowed licenses are listed in that script and follow `CLAUDE.md`.

All packages are unmodified and installed separately. Their copyright and license
notices stay in the installed packages, also inside the Docker images.

## Python packages

| Name | Version | License | Purpose |
| --- | --- | --- | --- |
| annotated-doc | 0.0.7 | MIT | Needed by fastapi |
| annotated-types | 0.8.0 | MIT | Needed by pydantic |
| anyio | 4.16.0 | MIT | Needed by fastapi, httpx2, starlette |
| ast-serialize | 0.13.1 | MIT | Needed by mypy |
| click | 8.5.1 | BSD-3-Clause | Needed by uvicorn |
| colorama | 0.4.6 | BSD-3-Clause | Needed by click and pytest, only on Windows |
| fastapi | 0.168.5 | MIT | API |
| h11 | 0.16.0 | MIT | Needed by httpcore2, uvicorn |
| httpcore2 | 2.18.2 | BSD-3-Clause | Needed by httpx2 |
| httpx2 | 2.18.2 | BSD-3-Clause | Tests: API client |
| httpx2-jsfetch | 1.0 | BSD-3-Clause | Needed by httpx2, only in browsers |
| idna | 3.22 | BSD-3-Clause | Needed by anyio, httpx2 |
| iniconfig | 2.3.1 | MIT | Needed by pytest |
| librt | 0.17.0 | MIT | Needed by mypy |
| mypy | 2.5.0 | MIT | Development: type checks |
| mypy-extensions | 1.2.0 | MIT | Needed by librt, mypy |
| opentelemetry-api | 1.46.2 | Apache-2.0 | Needed by fastapi |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | Needed by pytest |
| pathspec | 1.1.1 | MPL-2.0 | Needed by mypy |
| pluggy | 1.7.0 | MIT | Needed by pytest |
| pydantic | 2.14.4 | MIT | Data validation |
| pydantic-core | 2.50.5 | MIT | Needed by pydantic |
| pygments | 2.21.1 | BSD-2-Clause | Needed by pytest |
| pytest | 9.2.0 | MIT | Development: tests |
| pyyaml | 6.0.5 | MIT | Config files |
| ruff | 0.17.8 | MIT | Development: linting |
| starlette | 1.11.2 | BSD-3-Clause | Needed by fastapi |
| truststore | 0.10.5 | MIT | Needed by httpcore2, httpx2 |
| types-pyyaml | 6.0.12.20261226 | Apache-2.0 | Development: types for PyYAML |
| typing-extensions | 4.16.0 | PSF-2.0 | Needed by anyio, fastapi, httpx2, mypy, opentelemetry-api, pydantic, pydantic-core, starlette, typing-inspection |
| typing-inspection | 0.4.5 | MIT | Needed by fastapi, pydantic |
| uvicorn | 0.58.0 | BSD-3-Clause | Web server |

## Tools and images

| Name | Version | License | Purpose |
| --- | --- | --- | --- |
| Python | 3.12 | PSF-2.0 | Language |
| uv | 0.11.32 | MIT OR Apache-2.0 | Installs packages. Not in the final images |
| hatchling | 1.33.0 | MIT | Builds the local package. Not in the images |
| python:3.12-slim | pinned by digest | PSF-2.0, and Debian packages under their own licenses | Base image |

The Debian packages in the base image are covered by the approved exception in
`CLAUDE.md`: run as separate programs and not modified.
