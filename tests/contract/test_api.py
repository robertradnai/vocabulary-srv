"""Contract tests for the api component: word lists and feedback (SRV-API-*)."""
import pytest

from vocabulary_srv.dbrepository import FeedbackRepository


def _clone(client, headers, available_id):
    return client.post(f"/clone-word-list?availableWordListId={available_id}", headers=headers)


def _feedback_count(app):
    with app.app_context():
        return FeedbackRepository.get_count()


def test_srv_api_1(client, auth):
    """200, `[]`"""
    response = client.get("/user-lists", headers=auth("alice"))
    assert response.status_code == 200
    assert response.json == []


def test_srv_api_2(client, auth):
    """200, a user list with an integer `userWordListId`, `availableWordListId` 1, `isAddedToUserWordLists` true, `progress` 0.0, `csvFilename` null"""
    response = _clone(client, auth("alice"), 1)
    assert response.status_code == 200
    body = response.json
    assert type(body["userWordListId"]) is int
    assert body["availableWordListId"] == 1
    assert body["isAddedToUserWordLists"] is True
    assert body["progress"] == 0.0
    assert body["csvFilename"] is None


def test_srv_api_3(client, auth):
    """200, the same `userWordListId`; `GET /user-lists` still has 1 entry"""
    first = _clone(client, auth("alice"), 1)
    second = _clone(client, auth("alice"), 1)
    assert second.status_code == 200
    assert second.json["userWordListId"] == first.json["userWordListId"]
    lists = client.get("/user-lists", headers=auth("alice")).json
    assert len(lists) == 1


def test_srv_api_4(client, auth):
    """200, 2 entries"""
    _clone(client, auth("alice"), 1)
    _clone(client, auth("alice"), 2)
    response = client.get("/user-lists", headers=auth("alice"))
    assert response.status_code == 200
    assert len(response.json) == 2


def test_srv_api_5(client, auth):
    """bob's lists are `[]`; his clone gets a different `userWordListId`"""
    alice_id = _clone(client, auth("alice"), 1).json["userWordListId"]
    bob_lists = client.get("/user-lists", headers=auth("bob"))
    assert bob_lists.status_code == 200
    assert bob_lists.json == []
    bob_clone = _clone(client, auth("bob"), 1)
    assert bob_clone.status_code == 200
    assert bob_clone.json["userWordListId"] != alice_id


@pytest.mark.xfail(strict=True, reason="SRV-DEV-3: unknown availableWordListId returns 500")
def test_srv_api_6(client, auth):
    """404"""
    assert _clone(client, auth("alice"), 99).status_code == 404


@pytest.mark.xfail(strict=True, reason="SRV-DEV-4: missing parameter returns 500")
def test_srv_api_7(client, auth):
    """400"""
    assert client.post("/clone-word-list", headers=auth("alice")).status_code == 400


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
