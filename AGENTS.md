# Agent instructions: vocabulary-srv

FastAPI REST API of the vocabulary app: shared and user word lists, quizzes, auth, Postgres storage. Read the workspace rules in `../AGENTS.md` first. Working branch: `develop`. Known shortcuts: `TECHNICAL_DEBT.md`.

## Commands

- `make setup`: create `venv/` (Python version from `requires-python` in `pyproject.toml`, 3.12), install `requirements.txt` and this package with dev tools. The lib is not installed: every target puts `$(VOCABULARY_LIB)` (default `../vocabulary-lib`) on `PYTHONPATH`. No `.env` needed; `.env` may override variables such as `VOCABULARY_LIB`.
- `make check`: runs flake8 (syntax errors/undefined names fail, other findings are warnings) and pytest; exit code 0 = pass.
- Dependency rules are the allow-list table "Dependency rules" in `ARCHITECTURE.md`. There is no automatic check, so check imports you add against the table; a change of the table is a contract change.
- `make test ARGS=<pytest args>`: run single tests, e.g. `make test ARGS=tests/test_srv_demo.py::test_demo_quiz`. Use it instead of calling pytest directly, so `PYTHONPATH` is set.
- `make run`: run the app with uvicorn on localhost:5000 against Postgres on localhost (`scripts/live_test.py`, config `scripts/testconfig.py` with `DEBUG = True`, which accepts Cognito tokens of the development user pool, like the front end's default build). Start the database first with `make -C ../vocabulary-config up-db` (Postgres from the config repo's compose stack; `make -C ../vocabulary-config down` removes it).
- `make build`: (passes the Python version from `pyproject.toml` as build argument) copy `$(VOCABULARY_LIB)/vocabulary` into `tmp/vocabulary` and build the Docker image `vocabulary_srv:snapshot`. The image runs uvicorn with 4 worker processes on `$PORT`. The compose stack lives in `vocabulary-config`.
- CI (`.github/workflows/ci.yml`): job `check` runs `make check` on every push and pull request; on pushes to `develop` and `main`, after a passing check, job `publish` runs `make build` and pushes `robertradnai/vocabulary_srv` as `sha-<short commit>` and, if the commit is still the branch head, `snapshot-<branch>` (`snapshot-develop`, `snapshot-main`). Images are published only by CI.
- `make requirements`: regenerate `requirements.txt` from `pyproject.toml` with pip-compile (own `venv-tools/`, existing pins act as constraints).

## Layout

- `vocabulary_srv/__init__.py`: `create_app` (returns the FastAPI app; reads `config.py`, creates the database tables that don't exist yet), error handling, `/info` (health check, returns `{}`).
- `vocabulary_srv/routesforquiz.py`: quiz and word-list routes (`APIRouter`), request body models, the per-request repository dependency.
- `vocabulary_srv/user.py`: auth routes, guest tokens, trusted-issuer token check (guest and Cognito), the `require_user` dependency of the "auth" endpoints.
- `vocabulary_srv/wordcollections.py`: shared word lists read from the metadata YAML and CSV files.
- `vocabulary_srv/models.py`, `dbmodels.py`, `dbrepository.py`: data classes, SQLAlchemy tables, DB access (one session per request, `open_repository`).
- `scripts/live_test.py` (`make run`), `scripts/testconfig.py` (local config).
- `tests/`: pytest with FastAPI's `TestClient` (`test_srv_demo.py`, `conftest.py` with `TESTING=True`); data in `tests/testdata/`. Each test app gets its own SQLite database file in `tmp/test-db/` (`tests/testdb.py`), which is emptied at the start of each test run, so a failed run's databases can be inspected until the next run. A contract test is identified by its row ID in the test name; the existing ones are in `tests/contract/`, new ones may go into any test file (name `test_<row_id>` or `test_<row_id>_<suffix>`; `tests/contract/test_coverage.py` checks one test per row across `tests/`). Agents may change their code (fixtures, helpers, adjustments) as long as every test still checks everything its row in `ARCHITECTURE.md` says, and report each change (see root `AGENTS.md`).

## Configuration

`config.py` in the working directory (its upper-case names; paths in it are relative to the working directory). Keys: `SQLALCHEMY_DATABASE_URI`, `SECRET_KEY`, optional `AWS_COGNITO_ISSUER` (without it Cognito tokens are anonymous), `AWS_COGNITO_USER_POOL_CLIENT_ID`, optional `AWS_COGNITO_JWKS_URL` (default `<AWS_COGNITO_ISSUER>/.well-known/jwks.json`), optional `SHARED_WORKBOOKS_PATH` (default `shared_collections`) and `SHARED_WORKBOOKS_METADATA` (default `shared_collections_metadata.yml`), `TESTING`, `DEBUG` (both: random `SECRET_KEY` if none is set; `DEBUG` also debug-level logging of the app, never the framework's debug mode).

## The lib

Locally the lib is found through `PYTHONPATH` (set by the Makefile), not pip-installed, so the pins in `requirements.txt` decide (the lib's own ranges are newer). The Docker image gets the lib as copied source (`tmp/vocabulary`), not via pip; therefore `pyproject.toml` lists the lib's runtime dependencies itself. Version mismatch: see `TECHNICAL_DEBT.md`.

## Conventions

- PEP 8; keep pure logic separate from I/O. Dependencies: edit `pyproject.toml`, then `make requirements`.
