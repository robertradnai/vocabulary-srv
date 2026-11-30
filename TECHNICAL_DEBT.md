# Technical debt

- Version mismatch with the lib: the lib's `pyproject.toml` declares `openpyxl>=3.1` and `dataclasses-json>=0.6`, but `requirements.txt` pins `openpyxl==3.0.5` and `dataclasses-json==0.5.4`; the lib is installed with `--no-deps` (`Makefile`, target `setup`), as in the Docker image. Resolve in the Python 3.12 upgrade step.
- Very old pins (Flask 1.1.2, Werkzeug 1.0.1, Jinja2 2.11.3, SQLAlchemy 1.4.4, ...) kept to leave behaviour unchanged (`pyproject.toml`).
- `requirements.txt` no longer contains dev tools; `pytest==9.0.2` and `flake8==7.3.0` are pinned in the `dev` extra in `pyproject.toml`, their dependencies are not pinned.
- pip-compile cannot run in `venv/` (pinned click 7.1.2 is too old for current pip-tools), so `make requirements` uses a separate `venv-tools/` (`Makefile`).
- Unused packages were dropped from `requirements.txt` (Flask-Cors, Flask-Login, Flask-Principal, Flask-SQLAlchemy, Flask-WTF, passlib, blinker, six): nothing imports them. Check the Docker image once.
- `scripts/live_test.py` deletes and recreates `instance/` on each run and leaves a TODO about the reloader.
- `docker-compose.yml` still lives here; it moves to vocabulary-config later.
- `make run` does not start Postgres itself (`make run_db` blocks the terminal).
- `make run` and `make build` were not verified here: Docker was not accessible to the user in the build environment (`Makefile`).
- import-linter approximations of the ARCHITECTURE.md dependency rules: (a) "may use" is not enforced, only "must not use"; for dto "everything else" is a list: all srv modules (including `buildinfo`), all lib modules except `models`, and every direct runtime dependency in `pyproject.toml` except dataclasses-json (plus oauthlib). Transitive third-party packages are not listed. (b) The api rules (no `dbmodels`/SQLAlchemy, lib `wordlistquiz` only) and the persistence lib rule check direct imports only, because api legitimately reaches them through persistence and the lib modules import each other. (c) `vocabulary.models` cannot be narrowed to `WordList`, so persistence (which may use `WordList`) and dto may import any name from it; the same applies to the package root re-export. (d) The app component (`vocabulary_srv/__init__.py`) has no rule ("may use all"); the rule "nobody uses lib legacy" also covers it.
