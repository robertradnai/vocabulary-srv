"""Contract tests for the app component (SRV-APP-*)."""
import logging
import re
import sqlite3
from pathlib import Path

import pytest
import yaml

from vocabulary_srv import create_app

OPENAPI_PATH = Path(__file__).resolve().parents[2] / "openapi.yaml"
HTTP_METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}


def test_srv_app_1(client):
    """200, JSON with `version` and `build_date`"""
    response = client.get("/info")
    assert response.status_code == 200
    assert "version" in response.json
    assert "build_date" in response.json


@pytest.mark.xfail(strict=True, reason="SRV-DEV-1: unknown URL returns 500")
def test_srv_app_2(client):
    """404"""
    assert client.get("/does-not-exist").status_code == 404


@pytest.mark.xfail(strict=True, reason="SRV-DEV-1: wrong method returns 500")
def test_srv_app_3(client):
    """405"""
    assert client.delete("/shared-lists").status_code == 405


def test_srv_app_4(client, caplog):
    """500, empty body, the exception is logged"""
    with caplog.at_level(logging.ERROR):
        response = client.get("/test/raise")
    assert response.status_code == 500
    assert response.data == b""
    assert any(record.exc_info is not None and record.levelno >= logging.ERROR
               for record in caplog.records)


def test_srv_app_5(config):
    """`ValueError`"""
    cfg = config()
    del cfg["SQLALCHEMY_DATABASE_URI"]
    with pytest.raises(ValueError):
        create_app(cfg)


def test_srv_app_6(config):
    """`ValueError`"""
    cfg = config(TESTING=False, DEBUG=False)
    del cfg["SECRET_KEY"]
    with pytest.raises(ValueError):
        create_app(cfg)


def test_srv_app_7(config):
    """`FileNotFoundError`"""
    cfg = config(SHARED_WORKBOOKS_METADATA="tests/testdata/does_not_exist.yml")
    with pytest.raises(FileNotFoundError):
        create_app(cfg)


def test_srv_app_8(make_app, auth, tmp_path):
    """all tables exist and are empty (existing data is deleted)"""
    db_file = tmp_path / "contract.db"
    app = make_app(SQLALCHEMY_DATABASE_URI=f"sqlite:///{db_file}")
    client = app.test_client()
    assert client.post("/clone-word-list?availableWordListId=1",
                       headers=auth("alice")).status_code == 200
    assert client.post("/feedback-or-subscribe",
                       data={"name": "Alice", "email": "alice@example.com"}).status_code == 200

    def count(table):
        with sqlite3.connect(db_file) as conn:
            return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    assert count("word_lists_table") == 1
    assert count("feedback") == 1

    result = app.test_cli_runner().invoke(args=["init-db"])
    assert result.exit_code == 0, result.output

    assert count("word_lists_table") == 0
    assert count("feedback") == 0


def _flask_routes(app):
    routes = set()
    for rule in app.url_map.iter_rules():
        if rule.endpoint == "static":
            continue
        path = re.sub(r"<(?:[^:<>]+:)?([^<>]+)>", r"{\1}", rule.rule)
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            routes.add((path, method.lower()))
    return routes


def _documented_routes():
    spec = yaml.safe_load(OPENAPI_PATH.read_text())
    return {(path, method)
            for path, item in spec["paths"].items()
            for method in item
            if method in HTTP_METHODS and method not in {"head", "options"}}


def test_srv_app_9(app):
    """every route (except Flask's built-in `/static/…`) is documented with its methods, and every documented path and method exists"""
    flask_routes = _flask_routes(app)
    documented = _documented_routes()
    assert flask_routes - documented == set(), "routes missing in openapi.yaml"
    assert documented - flask_routes == set(), "documented routes missing in the app"
