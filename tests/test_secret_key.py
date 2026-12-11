"""Unit tests: an empty SECRET_KEY is treated like a missing one."""
import pytest

from vocabulary_srv import create_app

from testdb import new_test_db_uri


def _config(**overrides):
    config = {
        "SECRET_KEY": "",
        "SQLALCHEMY_DATABASE_URI": new_test_db_uri(),
        "SHARED_WORKBOOKS_PATH": "tests/testdata/shared_collections",
        "SHARED_WORKBOOKS_METADATA": "tests/testdata/shared_collections_metadata.yml",
    }
    config.update(overrides)
    return config


def test_empty_secret_key_is_rejected_in_production():
    with pytest.raises(ValueError):
        create_app(_config())


def test_empty_secret_key_is_replaced_in_testing_mode():
    app = create_app(_config(TESTING=True))
    assert app.state.config["SECRET_KEY"]
