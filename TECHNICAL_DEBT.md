# Technical debt

- `requirements.txt` no longer contains dev tools; `pytest==9.0.2` and `flake8==7.3.0` are pinned in the `dev` extra in `pyproject.toml`, their dependencies are not pinned.
- Unused packages were dropped from `requirements.txt` (Flask-Cors, Flask-Login, Flask-Principal, Flask-SQLAlchemy, Flask-WTF, passlib, blinker, six): nothing imports them. (blinker is back as a Flask 3 dependency; keep it.) Check the Docker image once.
- `scripts/live_test.py` deletes and recreates `instance/` on each run and leaves a TODO about the reloader.
- `scripts/live_test.py` runs in debug mode (`FLASK_DEBUG=1`) so that `scripts/testconfig.py` needs no committed `SECRET_KEY` (SRV-11); guest tokens do not survive a restart.
- `make run` does not start Postgres itself; start it with `make -C ../vocabulary-config up-db` first.
- `make run` and `make build` were not verified here: Docker was not accessible to the user in the build environment (`Makefile`).
- No automatic dependency check (user decision Q46, 2026-11-30); the allow-list table in ARCHITECTURE.md is checked by the reviewer. Can be automated later (e.g. a small grimp-based check reading the table, or import-linter).
- `handle_exception` in `vocabulary_srv/__init__.py` recognises Werkzeug HTTP errors by duck typing (`hasattr(e, "get_response")`, uses `get_headers()`) because `app` may not import Werkzeug. Clean fix: allow Werkzeug for `app` in a contract change, then `isinstance(e, HTTPException)`.
- `clone_shared_list` (`POST /user-lists`) returns 404 (not 500) when a shared list's metadata entry exists but its CSV file is missing; that is really a server configuration error (`vocabulary_srv/routesforquiz.py`).
- Cognito keys (`vocabulary_srv/user.py`): the token check runs for every request that carries an `Authorization` header, also on public endpoints, so a Cognito outage costs each such request a download attempt (10 s timeout) until the keys are loaded for the first time; only re-downloads for unknown key ids are rate-limited. The download holds a lock, so concurrent requests wait. Fine for the current load.
- Guest login (`vocabulary_srv/user.py`, `/auth/register-guest`): the endpoint has no rate limit (Q51), so anyone can create guests without limit; guest data (users' word lists) is never cleaned up after the tokens expire (Q50).
- `make requirements` still runs in its own `venv-tools/` (pip-tools was kept out of `venv/`); with click 8 it could share `venv/`. Also, the existing pins act as constraints (`PIP_CONSTRAINT`), so to upgrade a direct dependency, empty `requirements.txt` first (`Makefile`).
- SQLAlchemy is pinned to 2.0.58, not 2.1.x: 2.1 maps `postgresql://` to psycopg v3, while the srv uses psycopg2 and the `SQLALCHEMY_DATABASE_URI` format is part of the contract (`pyproject.toml`).
- The tests sign guest tokens with `SECRET_KEY`s shorter than 32 bytes; PyJWT 2.15 warns (`InsecureKeyLengthWarning`). Production keys come from the config (`tests/`).
