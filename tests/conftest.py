import pytest
from fastapi.testclient import TestClient

from vocabulary_srv import create_app

from testdb import empty_test_db_dir, new_test_db_uri


def pytest_sessionstart(session):
    empty_test_db_dir()


@pytest.fixture
def app_config():
    yield {
        'TESTING': True,
        'SHARED_WORKBOOKS_PATH': "tests/testdata/shared_collections",
        "SHARED_WORKBOOKS_METADATA": "tests/testdata/shared_collections_metadata.yml",
        "SQLALCHEMY_DATABASE_URI": new_test_db_uri()
    }


@pytest.fixture
def app(app_config):
    yield create_app(app_config)


@pytest.fixture
def client(app):
    return TestClient(app)

