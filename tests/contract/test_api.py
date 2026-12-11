"""Contract tests for the api component: word lists and quizzes (SRV-API-*)."""


def _create_user_list(client, headers, shared_id):
    return client.post("/user-lists", headers=headers, json={"sharedListId": shared_id})


def test_srv_api_1(client, auth):
    """200, `[]`"""
    response = client.get("/user-lists", headers=auth("alice"))
    assert response.status_code == 200
    assert response.json() == []


def test_srv_api_2(client, auth):
    """201, a user list with an integer `userWordListId`, `availableWordListId` 1, `isAddedToUserWordLists` true, `progress` 0.0, `csvFilename` null"""
    response = _create_user_list(client, auth("alice"), 1)
    assert response.status_code == 201
    body = response.json()
    assert type(body["userWordListId"]) is int
    assert body["availableWordListId"] == 1
    assert body["isAddedToUserWordLists"] is True
    assert body["progress"] == 0.0
    assert body["csvFilename"] is None


def test_srv_api_3(client, auth):
    """200, the same `userWordListId`; `GET /user-lists` still has 1 entry"""
    first = _create_user_list(client, auth("alice"), 1)
    assert first.status_code == 201
    second = _create_user_list(client, auth("alice"), 1)
    assert second.status_code == 200
    assert second.json()["userWordListId"] == first.json()["userWordListId"]
    lists = client.get("/user-lists", headers=auth("alice")).json()
    assert len(lists) == 1


def test_srv_api_4(client, auth):
    """200, 2 entries"""
    assert _create_user_list(client, auth("alice"), 1).status_code == 201
    assert _create_user_list(client, auth("alice"), 2).status_code == 201
    response = client.get("/user-lists", headers=auth("alice"))
    assert response.status_code == 200
    assert len(response.json()) == 2


def test_srv_api_5(client, auth):
    """bob's lists are `[]`; his clone gets 201 and a different `userWordListId`"""
    alice = _create_user_list(client, auth("alice"), 1)
    assert alice.status_code == 201
    alice_id = alice.json()["userWordListId"]
    bob_lists = client.get("/user-lists", headers=auth("bob"))
    assert bob_lists.status_code == 200
    assert bob_lists.json() == []
    bob_clone = _create_user_list(client, auth("bob"), 1)
    assert bob_clone.status_code == 201
    assert bob_clone.json()["userWordListId"] != alice_id


def test_srv_api_6(client, auth):
    """404"""
    assert _create_user_list(client, auth("alice"), 99).status_code == 404


def test_srv_api_7(client, auth):
    """422 each, and no user list is created"""
    headers = auth("alice")
    json_headers = {**headers, "Content-Type": "application/json"}
    text_headers = {**headers, "Content-Type": "text/plain"}
    statuses = {
        "no body": client.post("/user-lists", headers=headers).status_code,
        "{}": client.post("/user-lists", headers=headers, json={}).status_code,
        '"1"': client.post("/user-lists", headers=headers,
                           json={"sharedListId": "1"}).status_code,
        "true": client.post("/user-lists", headers=headers,
                            json={"sharedListId": True}).status_code,
        # Written by hand: a serializer could turn 1.0 into 1.
        "1.0": client.post("/user-lists", headers=json_headers,
                           content='{"sharedListId": 1.0}').status_code,
        "text/plain": client.post("/user-lists", headers=text_headers,
                                  content='{"sharedListId": 1}').status_code,
    }
    assert statuses == {case: 422 for case in statuses}
    lists = client.get("/user-lists", headers=headers)
    assert lists.status_code == 200
    assert lists.json() == []


def test_srv_api_11(client, auth):
    """404 each"""
    headers = auth("alice")
    # Alice owns user list 1, so a still-existing old route would answer 200, not 404.
    created = _create_user_list(client, headers, 1)
    assert created.status_code == 201
    assert created.json()["userWordListId"] == 1
    statuses = {
        "POST /clone-word-list": client.post(
            "/clone-word-list?availableWordListId=1", headers=headers).status_code,
        "GET /pick-question": client.get(
            "/pick-question?userWordListId=1", headers=headers).status_code,
        "POST /pick-question": client.post(
            "/pick-question?userWordListId=1", headers=headers).status_code,
        "POST /answer-question": client.post(
            "/answer-question?userWordListId=1", headers=headers,
            json={"answers": {"0": True}}).status_code,
        "POST /feedback-or-subscribe": client.post(
            "/feedback-or-subscribe", headers=headers, data={
                "name": "Alice", "email": "alice@example.com", "is_subscribe": "y",
                "subject": "Hello", "message": "Nice app"}).status_code,
        "GET /test/raise": client.get("/test/raise", headers=headers).status_code,
    }
    assert statuses == {request: 404 for request in statuses}
