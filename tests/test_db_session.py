"""Unit test: every request has its own database session (Q195).

FastAPI runs sync endpoints on a thread pool that reuses its threads (the
most recently idle one first). A session kept per thread would keep the
transaction of an earlier request on that thread open, and a later request
on that thread would read in that old transaction.

pysqlite starts no transaction for reads, so the test makes SQLite behave
like a transactional database: every transaction starts with BEGIN and, in
WAL mode, reads a snapshot taken at its first read (like Postgres in
REPEATABLE READ). A transaction left open thus shows stale progress.
"""
import threading

from fastapi.testclient import TestClient
from sqlalchemy import event

from vocabulary_srv import create_app


def _transactional_sqlite(engine):
    @event.listens_for(engine, "connect")
    def connect(dbapi_connection, connection_record):
        dbapi_connection.isolation_level = None  # pysqlite's own BEGIN handling off
        dbapi_connection.execute("PRAGMA journal_mode=WAL")

    @event.listens_for(engine, "begin")
    def begin(connection):
        connection.exec_driver_sql("BEGIN")

    engine.dispose()  # connections made before the listeners existed


def test_request_on_another_thread_sees_committed_progress(app_config, tmp_path):
    app = create_app({**app_config, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'db.sqlite'}"})
    _transactional_sqlite(app.state.engine)
    held = threading.Event()
    release = threading.Event()

    @app.get("/test/hold")
    def hold():
        # Keeps its pool thread busy, so the next request runs on another thread.
        held.set()
        assert release.wait(10)
        return {}

    # One event loop and one thread pool for all requests of the test.
    with TestClient(app) as client:
        token = client.post("/auth/register-guest").json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        list_id = client.post("/user-lists", headers=headers,
                              json={"sharedListId": 1}).json()["userWordListId"]

        def progress():
            lists = client.get("/user-lists", headers=headers).json()
            return next(e for e in lists if e["userWordListId"] == list_id)["progress"]

        # Thread B reads the progress.
        assert progress() == 0.0

        # Thread B is held; thread A records an answer.
        holder = threading.Thread(target=client.get, args=("/test/hold",))
        holder.start()
        assert held.wait(10)
        answered = client.post(f"/user-lists/{list_id}/answers", headers=headers,
                               json={"answers": {"0": True}})
        assert answered.status_code == 200
        new_progress = answered.json()["learningProgress"]
        assert new_progress > 0

        # Thread B is idle again last, so it serves the next request.
        release.set()
        holder.join(10)
        assert progress() == new_progress
