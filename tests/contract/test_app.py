"""Contract tests for the app component (SRV-APP-*)."""
import logging
import re
import sqlite3
from pathlib import Path

import pytest

from conftest import cognito_config
from vocabulary_srv import create_app
from vocabulary_srv.dbmodels import Base

ARCHITECTURE_PATH = Path(__file__).resolve().parents[2] / "ARCHITECTURE.md"


def test_srv_app_1(client):
    """200, JSON `{}`"""
    response = client.get("/info")
    assert response.status_code == 200
    assert response.is_json
    assert response.json == {}


def test_srv_app_2(client):
    """404"""
    assert client.get("/does-not-exist").status_code == 404


def test_srv_app_3(client):
    """405"""
    assert client.delete("/shared-lists").status_code == 405


def test_srv_app_4(make_app, caplog):
    """500, empty body, the exception is logged"""
    app = make_app()

    # Registered before the app's first request, as Flask requires.
    @app.route("/contract-test/raise")
    def contract_test_raise():
        raise RuntimeError("raised on purpose by SRV-APP-4")

    with caplog.at_level(logging.ERROR):
        response = app.test_client().get("/contract-test/raise")
    assert response.status_code == 500
    assert response.data == b""
    assert any(record.exc_info is not None and record.levelno >= logging.ERROR
               and isinstance(record.exc_info[1], RuntimeError)
               and str(record.exc_info[1]) == "raised on purpose by SRV-APP-4"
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


def _table_names(db_file):
    with sqlite3.connect(db_file) as conn:
        return {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}


def test_srv_app_8(config, tmp_path):
    """all tables exist and are empty (Q189)"""
    db_file = tmp_path / "contract.db"
    sqlite3.connect(db_file).close()
    assert _table_names(db_file) == set()

    create_app(config(SQLALCHEMY_DATABASE_URI=f"sqlite:///{db_file}"))

    schema_tables = set(Base.metadata.tables)
    assert schema_tables, "the schema defines no tables"
    assert schema_tables <= _table_names(db_file)
    with sqlite3.connect(db_file) as conn:
        for table in schema_tables:
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table


def test_srv_app_11(make_app, cognito, auth, tmp_path):
    """alice's user list and its progress are unchanged (Q189)"""
    db_uri = f"sqlite:///{tmp_path / 'contract.db'}"
    # Setup: the first app, with tables, in which alice clones list 1 and answers once.
    client = make_app(SQLALCHEMY_DATABASE_URI=db_uri).test_client()
    cloned = client.post("/user-lists", headers=auth("alice"), json={"sharedListId": 1})
    assert cloned.status_code == 201
    list_id = cloned.json["userWordListId"]
    assert client.post(f"/user-lists/{list_id}/answers", headers=auth("alice"),
                       json={"answers": {"0": True}}).status_code == 200
    before = client.get("/user-lists", headers=auth("alice"))
    assert before.status_code == 200
    assert [entry["userWordListId"] for entry in before.json] == [list_id]
    # The answer must be visible, so that losing it would be caught.
    assert before.json[0]["progress"] > 0

    # The app is created again with the same database.
    again = create_app(cognito_config(cognito, SQLALCHEMY_DATABASE_URI=db_uri))

    after = again.test_client().get("/user-lists", headers=auth("alice"))
    assert after.status_code == 200
    assert after.json == before.json


def _flask_routes(app):
    routes = set()
    for rule in app.url_map.iter_rules():
        if rule.endpoint == "static":
            continue
        path = re.sub(r"<(?:[^:<>]+:)?([^<>]+)>", r"{\1}", rule.rule)
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            routes.add((path, method.lower()))
    return routes


ENDPOINT_TABLE_HEADER = ["Method", "Path", "Auth", "Request", "Responses", "Purpose"]


def _cells(line):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _table_routes(text):
    """(path, method) of every row of the endpoint table in `text`."""
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines)
              if line.lstrip().startswith("|") and _cells(line) == ENDPOINT_TABLE_HEADER]
    assert len(starts) == 1, \
        f"expected exactly one endpoint table in ARCHITECTURE.md, found {len(starts)}"
    routes = set()
    for line in lines[starts[0] + 2:]:
        if not line.lstrip().startswith("|"):
            break
        method, path = _cells(line)[:2]
        routes.add((path.strip("`"), method.lower()))
    return routes


def _format(routes):
    return ", ".join(f"{method.upper()} {path}" for path, method in sorted(routes))


def test_srv_app_9(app):
    """every route (except Flask's built-in `/static/…`) is a row with its method, and every row's method and path exists in the app"""
    flask_routes = _flask_routes(app)
    table_routes = _table_routes(ARCHITECTURE_PATH.read_text(encoding="utf-8"))
    missing_in_table = flask_routes - table_routes
    missing_in_app = table_routes - flask_routes
    assert not missing_in_table and not missing_in_app, (
        f"routes missing in the endpoint table: {_format(missing_in_table) or 'none'}; "
        f"table rows missing in the app: {_format(missing_in_app) or 'none'}")


def test_srv_app_10(make_app):
    """the app starts; 200 with a token"""
    app = make_app(DEBUG=True, TESTING=False, SECRET_KEY=None)
    response = app.test_client().post("/auth/register-guest")
    assert response.status_code == 200
    token = response.json["token"]
    assert isinstance(token, str) and token
