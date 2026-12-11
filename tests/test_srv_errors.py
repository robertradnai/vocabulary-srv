"""Unit tests for request validation and error handling."""
import logging

from fastapi.testclient import TestClient

from vocabulary_srv import create_app


def _guest_headers(client):
    token = client.post("/auth/register-guest").json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _clone(client, headers):
    response = client.post("/user-lists", headers=headers, json={"sharedListId": 1})
    return response.json()["userWordListId"]


def test_answers_with_unknown_row_key_record_nothing(client):
    headers = _guest_headers(client)
    list_id = _clone(client, headers)

    response = client.post(f"/user-lists/{list_id}/answers",
                           headers=headers, json={"answers": {"0": True, "999": True}})
    assert response.status_code == 422

    round_json = client.get(f"/user-lists/{list_id}/quiz",
                            headers=headers).json()
    assert round_json["learningProgress"] == 0.0


def test_non_integer_ids(client):
    headers = _guest_headers(client)
    assert client.post("/user-lists", headers=headers,
                       json={"sharedListId": "x"}).status_code == 422
    assert client.get("/user-lists/x/quiz", headers=headers).status_code == 422
    assert client.post("/user-lists/x/answers", headers=headers,
                       json={"answers": {"0": True}}).status_code == 422


def test_method_not_allowed(client):
    assert client.delete("/shared-lists").status_code == 405


def test_answers_with_invalid_body_give_422(client):
    headers = _guest_headers(client)
    list_id = _clone(client, headers)
    url = f"/user-lists/{list_id}/answers"

    json_headers = {**headers, "Content-Type": "application/json"}
    assert client.post(url, headers=headers).status_code == 422
    assert client.post(url, headers=headers, data={"answers": "x"}).status_code == 422
    assert client.post(url, headers={**headers, "Content-Type": "text/plain"},
                       content='{"answers": {}}').status_code == 422
    assert client.post(url, headers=json_headers, content='{"answers":').status_code == 422
    assert client.post(url, headers=headers, json={"answers": []}).status_code == 422
    assert client.post(url, headers=headers, json={"answers": {"x": True}}).status_code == 422


def test_empty_answers_change_nothing(client):
    headers = _guest_headers(client)
    list_id = _clone(client, headers)

    response = client.post(f"/user-lists/{list_id}/answers", headers=headers,
                           json={"answers": {}})
    assert response.status_code == 200
    assert response.json() == {"learningProgress": 0.0}


def test_debug_doesnt_turn_on_framework_debug_mode(app_config, caplog):
    """DEBUG only sets the log level and the random key: a 500 is no traceback page (Q191)."""
    app = create_app({**app_config, "TESTING": False, "DEBUG": True})
    assert app.debug is False

    @app.get("/test/raise")
    def raise_error():
        raise RuntimeError("secret detail")

    with caplog.at_level(logging.ERROR):
        response = TestClient(app, raise_server_exceptions=False).get("/test/raise")
    assert response.status_code == 500
    assert "secret detail" not in response.text
    assert "Traceback" not in response.text
    assert "text/html" not in response.headers["content-type"]


def test_documentation_pages_are_off(client):
    for path in ("/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404, path


def test_repeated_slashes_are_merged(client):
    """The front end's nginx forwards `/api/vocabulary/auth/x` as `//auth/x`."""
    # A full URL: httpx would read "//auth/..." as host "auth".
    base = "http://testserver/"
    assert client.post(base + "/auth/register-guest").status_code == 200
    assert client.get(base + "/shared-lists").status_code == 200
    assert client.get(base + "/user-lists").status_code == 401
