# Technical debt

- Version mismatch with the lib: the lib's `pyproject.toml` declares `openpyxl>=3.1` and `dataclasses-json>=0.6`, but `requirements.txt` pins `openpyxl==3.0.5` and `dataclasses-json==0.5.4`; the lib is not pip-installed but found through `PYTHONPATH` (`Makefile`), as in the Docker image. Resolve in the Python 3.12 upgrade step.
- Very old pins (Flask 1.1.2, Werkzeug 1.0.1, Jinja2 2.11.3, SQLAlchemy 1.4.4, ...) kept to leave behaviour unchanged (`pyproject.toml`).
- `requirements.txt` no longer contains dev tools; `pytest==9.0.2` and `flake8==7.3.0` are pinned in the `dev` extra in `pyproject.toml`, their dependencies are not pinned.
- pip-compile cannot run in `venv/` (pinned click 7.1.2 is too old for current pip-tools), so `make requirements` uses a separate `venv-tools/` (`Makefile`).
- Unused packages were dropped from `requirements.txt` (Flask-Cors, Flask-Login, Flask-Principal, Flask-SQLAlchemy, Flask-WTF, passlib, blinker, six): nothing imports them. Check the Docker image once.
- `scripts/live_test.py` deletes and recreates `instance/` on each run and leaves a TODO about the reloader.
- `scripts/live_test.py` runs in development mode so that `scripts/testconfig.py` needs no committed `SECRET_KEY` (SRV-11); guest tokens do not survive a restart.
- `make run` does not start Postgres itself; start it with `make -C ../vocabulary-config up-db` first.
- `make run` and `make build` were not verified here: Docker was not accessible to the user in the build environment (`Makefile`).
- No automatic dependency check (user decision Q46, 2026-11-30); the allow-list table in ARCHITECTURE.md is checked by the reviewer. Can be automated later (e.g. a small grimp-based check reading the table, or import-linter).
- `handle_exception` in `vocabulary_srv/__init__.py` recognises Werkzeug HTTP errors by duck typing (`hasattr(e, "get_response")`, uses `get_headers()`) because `app` may not import Werkzeug. Clean fix: allow Werkzeug for `app` in a contract change, then `isinstance(e, HTTPException)`.
- `clone_shared` returns 404 (not 500) when a shared list's metadata entry exists but its CSV file is missing; that is really a server configuration error (`vocabulary_srv/routesforquiz.py`).
- Cognito keys (`vocabulary_srv/user.py`): the token check runs for every request that carries an `Authorization` header, also on public endpoints, so a Cognito outage costs each such request a download attempt (10 s timeout) until the keys are loaded for the first time; only re-downloads for unknown key ids are rate-limited. The download holds a lock, so concurrent requests wait. Fine for the current load.
- Guest login (`vocabulary_srv/user.py`, `/auth/register-guest`): the endpoint has no rate limit (Q51), so anyone can create guests without limit; guest data (users' word lists) is never cleaned up after the tokens expire (Q50).
