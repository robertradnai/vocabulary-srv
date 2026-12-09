# .env is optional; it may override VOCABULARY_LIB, ...
-include .env

SHELL := /bin/bash

# Interpreter version comes from requires-python in pyproject.toml (single source of truth).
PY_VERSION := $(shell sed -n 's/^requires-python *= *"==\([0-9]*\.[0-9]*\).*/\1/p' pyproject.toml)
$(if $(PY_VERSION),,$(error requires-python not found in pyproject.toml))
PYTHON ?= python$(PY_VERSION)
VENV ?= venv
BIN = $(VENV)/bin
# The lib is found through PYTHONPATH and copied into the Docker image.
VOCABULARY_LIB ?= ../vocabulary-lib
export PYTHONPATH := $(abspath $(VOCABULARY_LIB))

.PHONY: default setup check test run build requirements clean

default: run

setup: $(BIN)/activate

$(BIN)/activate: pyproject.toml requirements.txt
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install --upgrade pip
	$(BIN)/pip install -r requirements.txt
	$(BIN)/pip install -e ".[dev]"
	touch $(BIN)/activate

check: setup
	# stop on syntax errors and undefined names
	cd vocabulary_srv && ../$(BIN)/flake8 . --count --select=E9,F63,F7,F82 --show-source --statistics
	# other findings are warnings only. The GitHub editor is 127 chars wide
	cd vocabulary_srv && ../$(BIN)/flake8 . --count --exit-zero --max-complexity=10 --max-line-length=127 --statistics
	$(BIN)/pytest

# Single tests: make test ARGS=tests/test_srv_demo.py::test_demo_quiz
test: setup
	$(BIN)/pytest $(ARGS)

# Runs the app against Postgres on localhost; start it first with `make -C ../vocabulary-config up-db`.
run: setup
	$(BIN)/python scripts/live_test.py

# pip-compile runs in its own environment (see TECHNICAL_DEBT.md).
requirements:
	$(PYTHON) -m venv venv-tools
	venv-tools/bin/pip install --upgrade pip pip-tools
	PIP_CONSTRAINT=requirements.txt venv-tools/bin/pip-compile --strip-extras --output-file=requirements.txt pyproject.toml

build:
	rm -rf tmp
	mkdir tmp
	cp -r $(VOCABULARY_LIB)/vocabulary tmp/vocabulary
	docker build --build-arg PYTHON_VERSION=$(PY_VERSION) -t vocabulary_srv:snapshot -f Dockerfile .

clean:
	rm -rf venv venv-tools tmp build *.egg-info .pytest_cache instance
	find . -type f -name '*.pyc' -delete
