"""Test databases: one SQLite file per app, in tmp/test-db/ (emptied at the
start of each test run by tests/conftest.py, so a failed run's files can be
inspected until the next run)."""
import itertools
import os
import re
import shutil
from pathlib import Path

TEST_DB_DIR = Path(__file__).resolve().parent.parent / "tmp" / "test-db"

_counter = itertools.count(1)


def empty_test_db_dir():
    shutil.rmtree(TEST_DB_DIR, ignore_errors=True)
    TEST_DB_DIR.mkdir(parents=True)


def new_test_db_uri() -> str:
    """URI of a new, not yet existing database file, named after the running test."""
    test = os.environ.get("PYTEST_CURRENT_TEST", "test").split(" ")[0]
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", test)[-150:]
    return f"sqlite:///{TEST_DB_DIR / f'{next(_counter):04d}-{name}.sqlite'}"
