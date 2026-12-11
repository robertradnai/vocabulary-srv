Introduction


# User guide
## Installation
Requires Python 3.12 and a checkout of `vocabulary-lib` next to this repository (`../vocabulary-lib`, or set `VOCABULARY_LIB`).
```shell script
make setup
```

## Configuration and example run
The app looks for `config.py` in the current working directory (keys: see `AGENTS.md`;
example: `scripts/testconfig.py`, without `SECRET_KEY` but with `DEBUG = True`, so the app generates one;
it accepts Cognito tokens of the development user pool, which the front end's `ng serve` logs in against).
```shell script
make -C ../vocabulary-config up-db   # Postgres in docker (config repo), then:
make run      # app (uvicorn) on localhost:5000
```

## Developer guide
- `make check`: lint and tests
- `make test ARGS=<pytest args>`: run single tests
- `make build`: build the Docker image
- Dependencies: edit `pyproject.toml`, then `make requirements`

Python 3.12 (deadsnakes PPA: `python3.12`, `python3.12-venv`, `python3.12-dev`).
