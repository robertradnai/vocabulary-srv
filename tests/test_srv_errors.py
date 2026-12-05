"""Unit tests for request validation of the quiz routes."""


def _guest_headers(client):
    token = client.post("/auth/register-guest").json["token"]
    return {"Authorization": f"Bearer {token}"}


def _clone(client, headers):
    response = client.post("/user-lists", headers=headers, json={"sharedListId": 1})
    return response.json["userWordListId"]


def test_answers_with_unknown_row_key_record_nothing(client):
    headers = _guest_headers(client)
    list_id = _clone(client, headers)

    response = client.post(f"/user-lists/{list_id}/answers",
                           headers=headers, json={"answers": {"0": True, "999": True}})
    assert response.status_code == 400

    round_json = client.get(f"/user-lists/{list_id}/quiz",
                            headers=headers).json
    assert round_json["learningProgress"] == 0.0


def test_non_integer_ids(client):
    headers = _guest_headers(client)
    assert client.post("/user-lists", headers=headers,
                       json={"sharedListId": "x"}).status_code == 400
    assert client.get("/user-lists/x/quiz", headers=headers).status_code == 404
    assert client.post("/user-lists/x/answers", headers=headers,
                       json={"answers": {"0": True}}).status_code == 404


def test_method_not_allowed_keeps_allow_header_and_has_no_body(client):
    response = client.delete("/shared-lists")
    assert response.status_code == 405
    assert "GET" in response.headers["Allow"]
    assert response.data == b""


def test_answers_without_json_body_give_400(client):
    headers = _guest_headers(client)
    list_id = _clone(client, headers)
    url = f"/user-lists/{list_id}/answers"

    assert client.post(url, headers=headers).status_code == 400
    assert client.post(url, headers=headers, data={"answers": "x"}).status_code == 400
    assert client.post(url, headers=headers, data='{"answers": {}}',
                       content_type="text/plain").status_code == 400
