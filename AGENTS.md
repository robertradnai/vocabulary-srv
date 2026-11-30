# Agent instructions: vocabulary-srv

Flask REST API of the vocabulary app: shared and user word lists, quizzes, auth, Postgres storage. Read the workspace rules in `../AGENTS.md` first. Working branch: `develop`. Known shortcuts: `TECHNICAL_DEBT.md`.

## Commands

- `make setup`: create `venv/` (Python from `.python-version`, 3.10), install `requirements.txt`, the lib from `$(VOCABULARY_LIB)` (default `../vocabulary-lib`, editable, `--no-deps`) and this package with dev tools. No `.env` needed; `.env` may override variables such as `VOCABULARY_LIB`.
- `make check`: generates `vocabulary_srv/buildinfo.py`, runs flake8 (syntax errors/undefined names fail, other findings are warnings), `lint-imports` (import-linter, dependency rules) and pytest; exit code 0 = pass.
- `venv/bin/lint-imports`: only the dependency rules. The contracts in `pyproject.toml` (`[tool.importlinter]`) mirror the "Dependency rules" table in `ARCHITECTURE.md` and change only together with it (contract change). import-linter coexists with the pinned click 7.1.2, so it runs from `venv/`.
- `make run`: run the app on localhost:5000 against Postgres on localhost (`scripts/live_test.py`, config `scripts/testconfig.py`). Start the database first with `make run_db` (docker compose, in another terminal).
- `make build`: copy `$(VOCABULARY_LIB)/vocabulary` into `tmp/vocabulary` and build the Docker image `vocabulary_srv:snapshot`. `make live_test_docker` also starts the compose stack; `make publish` (CI only) tags and pushes the image.
- `make requirements`: regenerate `requirements.txt` from `pyproject.toml` with pip-compile (own `venv-tools/`, existing pins act as constraints).

## Layout

- `vocabulary_srv/__init__.py`: `create_app`, error handling, CLI command `flask init-db`; imports the generated, gitignored `buildinfo.py`.
- `vocabulary_srv/routesforquiz.py`: quiz and word-list routes (blueprint).
- `vocabulary_srv/user.py`: auth routes, guest and Cognito users, `login_required`.
- `vocabulary_srv/wordcollections.py`: shared word lists read from the metadata YAML and CSV files.
- `vocabulary_srv/models.py`, `dbmodels.py`, `dbrepository.py`: data classes, SQLAlchemy tables, DB access.
- `scripts/live_test.py` (`make run`), `scripts/testconfig.py` (local config), `scripts/dockerconfig.py` (config for compose).
- `tests/`: pytest (`test_srv_demo.py`, `conftest.py` with in-memory SQLite and `TESTING=True`, which mocks the Cognito userinfo call); data in `tests/testdata/`. `tests/contract/` will hold contract tests later; it is protected, do not edit.

## Configuration

`config.py` in the working directory (Flask instance path = cwd). Keys: `SQLALCHEMY_DATABASE_URI`, `SECRET_KEY`, `AWS_COGNITO_DOMAIN`, `AWS_COGNITO_USER_POOL_CLIENT_ID`, `AWS_COGNITO_USER_POOL_CLIENT_SECRET`, `AWS_COGNITO_REDIRECT_URL`, optional `SHARED_WORKBOOKS_PATH` (default `shared_collections`) and `SHARED_WORKBOOKS_METADATA` (default `shared_collections_metadata.yml`).

## The lib

Locally the lib is pip-installed editable with `--no-deps`, so the pins in `requirements.txt` decide (the lib's own ranges are newer). The Docker image gets the lib as copied source (`tmp/vocabulary`), not via pip; therefore `pyproject.toml` lists the lib's runtime dependencies itself. Version mismatch: see `TECHNICAL_DEBT.md`.

## Conventions

- PEP 8; keep pure logic separate from I/O. Dependencies: edit `pyproject.toml`, then `make requirements`.

## Known defects (fixed in a later step, do not fix ad hoc)

- Unknown URL returns 500 instead of 404 (`HTTPException` imported from `http.client`).
- `/auth/profile` has `@login_required` above `@bp.route`, so it is not protected.
- Guest login still exists.
