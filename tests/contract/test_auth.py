"""Contract tests for the auth component (SRV-AUTH-*)."""
import pytest


def test_srv_auth_1(client):
    """401 each"""
    assert client.get("/user-lists").status_code == 401
    assert client.post("/clone-word-list?availableWordListId=1").status_code == 401
    assert client.get("/pick-question?userWordListId=1&wordPickStrategy=dummy").status_code == 401
    assert client.post("/answer-question?userWordListId=1",
                       json={"answers": {"0": True}}).status_code == 401


def test_srv_auth_2(client, auth):
    """200, `{"username": "alice"}`"""
    response = client.get("/auth/profile", headers=auth("alice"))
    assert response.status_code == 200
    assert response.json == {"username": "alice"}


def test_srv_auth_3(client):
    """401"""
    # The Cognito stub answers 401 to anything that isn't "Bearer <name>".
    response = client.get("/user-lists", headers={"Authorization": "invalid-token"})
    assert response.status_code == 401


@pytest.mark.xfail(strict=True, reason="SRV-DEV-2: /auth/profile without auth returns 500")
def test_srv_auth_4(client):
    """401"""
    assert client.get("/auth/profile").status_code == 401


def test_srv_auth_5(client):
    """200, `[]`"""
    register = client.post("/auth/register-guest")
    assert register.status_code == 200
    token = register.json["guestJwt"]
    response = client.get("/user-lists", headers={"Guest-Authentication-Token": token})
    assert response.status_code == 200
    assert response.json == []


def test_srv_auth_6(client):
    """401"""
    response = client.get("/user-lists", headers={"Guest-Authentication-Token": "null"})
    assert response.status_code == 401
