"""Contract tests for the api component: word lists and feedback (SRV-API-*)."""

import pytest

from vocabulary_srv.dbrepository import FeedbackRepository


def _clone(client, headers, available_id):
    return client.post(f"/clone-word-list?availableWordListId={available_id}", headers=headers)


def _create_user_list(client, headers, shared_id):
    return client.post("/user-lists", headers=headers, json={"sharedListId": shared_id})


def _assert_quiz_round(round_json):
    assert isinstance(round_json["quizList"], list) and round_json["quizList"]
    for entry in round_json["quizList"]:
        assert (entry["question"] is None) != (entry["flashcard"] is None)
    assert 0.0 <= round_json["learningProgress"] <= 1.0


def _feedback_count(app):
    with app.app_context():
        return FeedbackRepository.get_count()


def test_srv_api_1(client, auth):
    """200, `[]`"""
    response = client.get("/user-lists", headers=auth("alice"))
    assert response.status_code == 200
    assert response.json == []


def test_srv_api_2(client, auth):
    """201, a user list with an integer `userWordListId`, `availableWordListId` 1, `isAddedToUserWordLists` true, `progress` 0.0, `csvFilename` null"""
    response = _create_user_list(client, auth("alice"), 1)
    assert response.status_code == 201
    body = response.json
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
    assert second.json["userWordListId"] == first.json["userWordListId"]
    lists = client.get("/user-lists", headers=auth("alice")).json
    assert len(lists) == 1


def test_srv_api_4(client, auth):
    """200, 2 entries"""
    assert _create_user_list(client, auth("alice"), 1).status_code == 201
    assert _create_user_list(client, auth("alice"), 2).status_code == 201
    response = client.get("/user-lists", headers=auth("alice"))
    assert response.status_code == 200
    assert len(response.json) == 2


def test_srv_api_5(client, auth):
    """bob's lists are `[]`; his clone gets 201 and a different `userWordListId`"""
    alice = _create_user_list(client, auth("alice"), 1)
    assert alice.status_code == 201
    alice_id = alice.json["userWordListId"]
    bob_lists = client.get("/user-lists", headers=auth("bob"))
    assert bob_lists.status_code == 200
    assert bob_lists.json == []
    bob_clone = _create_user_list(client, auth("bob"), 1)
    assert bob_clone.status_code == 201
    assert bob_clone.json["userWordListId"] != alice_id


def test_srv_api_6(client, auth):
    """404"""
    assert _create_user_list(client, auth("alice"), 99).status_code == 404


def test_srv_api_7(client, auth):
    """400 each, and no user list is created"""
    headers = auth("alice")
    statuses = {
        "no body": client.post("/user-lists", headers=headers).status_code,
        "{}": client.post("/user-lists", headers=headers, json={}).status_code,
        '"1"': client.post("/user-lists", headers=headers,
                           json={"sharedListId": "1"}).status_code,
        "true": client.post("/user-lists", headers=headers,
                            json={"sharedListId": True}).status_code,
        "1.0": client.post("/user-lists", headers=headers,
                           data='{"sharedListId": 1.0}',
                           content_type="application/json").status_code,
        "text/plain": client.post("/user-lists", headers=headers,
                                  data='{"sharedListId": 1}',
                                  content_type="text/plain").status_code,
    }
    assert statuses == {case: 400 for case in statuses}
    lists = client.get("/user-lists", headers=headers)
    assert lists.status_code == 200
    assert lists.json == []


def test_srv_api_8(app, client):
    """200; one more feedback entry is stored"""
    before = _feedback_count(app)
    response = client.post("/feedback-or-subscribe", data={
        "name": "Alice", "email": "alice@example.com", "is_subscribe": "y",
        "subject": "Hello", "message": "Nice app"})
    assert response.status_code == 200
    assert _feedback_count(app) == before + 1


def test_srv_api_9(app, client):
    """400; nothing is stored"""
    before = _feedback_count(app)
    invalid_email = client.post("/feedback-or-subscribe", data={
        "name": "Alice", "email": "not-an-email", "subject": "Hello", "message": "Hi"})
    assert invalid_email.status_code == 400
    empty_name = client.post("/feedback-or-subscribe", data={
        "name": "", "email": "alice@example.com", "subject": "Hello", "message": "Hi"})
    assert empty_name.status_code == 400
    assert _feedback_count(app) == before


def test_srv_api_10(client, auth):
    """200 each; the same user list as `POST /user-lists` returns for list 1; a quiz round; `learningProgress` ≈ 0.0333"""
    headers = auth("alice")
    clone = _clone(client, headers, 1)
    assert clone.status_code == 200
    list_id = clone.json["userWordListId"]
    assert _create_user_list(client, headers, 1).json == clone.json

    get_round = client.get(f"/pick-question?userWordListId={list_id}", headers=headers)
    assert get_round.status_code == 200
    _assert_quiz_round(get_round.json)
    post_round = client.post(f"/pick-question?userWordListId={list_id}", headers=headers)
    assert post_round.status_code == 200
    _assert_quiz_round(post_round.json)

    answer = client.post(f"/answer-question?userWordListId={list_id}", headers=headers,
                         json={"answers": {"0": True}})
    assert answer.status_code == 200
    assert answer.json["learningProgress"] == pytest.approx(1 * 0.5 / 15)
