"""Fixtures for the contract tests (rows in ARCHITECTURE.md).

The app runs with TESTING false so that real users can be told apart; the
Cognito userinfo call is stubbed at the HTTP boundary (`requests.request`):
`Authorization: Bearer <name>` identifies user <name>, anything else gets 401.
"""
import pytest
import requests

from vocabulary_srv import create_app
from vocabulary_srv.dbrepository import init_db

COGNITO_DOMAIN = "https://cognito.example"
USERINFO_URL = f"{COGNITO_DOMAIN}/oauth2/userInfo"


def base_config(**overrides):
    config = {
        "TESTING": False,
        "DEBUG": False,
        "SECRET_KEY": "contract-test-secret",
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "AWS_COGNITO_DOMAIN": COGNITO_DOMAIN,
        "SHARED_WORKBOOKS_PATH": "tests/testdata/shared_collections",
        "SHARED_WORKBOOKS_METADATA": "tests/testdata/shared_collections_metadata.yml",
    }
    config.update(overrides)
    return config


class _UserinfoResponse:
    def __init__(self, status_code, body=None):
        self.status_code = status_code
        self._body = body

    def json(self):
        return self._body


def _stub_request(method, url, headers=None, **kwargs):
    authorization = (headers or {}).get("Authorization", "")
    if method == "GET" and url == USERINFO_URL and authorization.startswith("Bearer "):
        return _UserinfoResponse(200, {"username": authorization[len("Bearer "):]})
    return _UserinfoResponse(401)


@pytest.fixture(autouse=True)
def cognito_stub(monkeypatch):
    monkeypatch.setattr(requests, "request", _stub_request)


@pytest.fixture
def config():
    """base_config as a fixture: config(**overrides) -> configuration dict."""
    return base_config


@pytest.fixture
def make_app():
    """Create an app from base_config(**overrides) with freshly created tables."""
    def _make(**overrides):
        app = create_app(base_config(**overrides))
        with app.app_context():
            init_db()
        return app
    return _make


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def auth():
    """Headers that identify the named user, e.g. auth("alice")."""
    def _headers(name):
        return {"Authorization": f"Bearer {name}"}
    return _headers
