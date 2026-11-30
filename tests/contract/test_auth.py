"""Contract tests for the auth component (SRV-AUTH-*)."""
import time


def test_srv_auth_1(client):
    """401 each"""
    assert client.get("/user-lists").status_code == 401
    assert client.post("/clone-word-list?availableWordListId=1").status_code == 401
    assert client.get("/pick-question?userWordListId=1&wordPickStrategy=dummy").status_code == 401
    assert client.post("/answer-question?userWordListId=1",
                       json={"answers": {"0": True}}).status_code == 401


def test_srv_auth_2(cognito_client, cognito, bearer):
    """200, `{"username": "alice"}`"""
    response = cognito_client.get("/auth/profile", headers=bearer(cognito.token("alice")))
    assert response.status_code == 200
    assert response.json == {"username": "alice"}


def test_srv_auth_3(cognito_client, cognito, bearer):
    """401 each"""
    now = int(time.time())
    cognito.add_key("other-key", publish=False)
    variants = {
        "expired": cognito.token(iat=now - 7200, exp=now - 60),
        "signed with another key": cognito.token(signing_kid="other-key"),
        "token_use = id": cognito.token(token_use="id"),
        "another client_id": cognito.token(client_id="another-client-id"),
        "another iss": cognito.token(
            iss="https://cognito-idp.eu-test-1.amazonaws.com/eu-test-1_Other"),
    }
    statuses = {name: cognito_client.get("/user-lists", headers=bearer(token)).status_code
                for name, token in variants.items()}
    assert statuses == {name: 401 for name in variants}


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


def test_srv_auth_7(cognito_client, cognito, bearer):
    """401"""
    token = cognito.hs256_token_with_public_key()
    response = cognito_client.get("/user-lists", headers=bearer(token))
    assert response.status_code == 401


def test_srv_auth_8(cognito_client):
    """401"""
    response = cognito_client.get("/user-lists", headers={"Authorization": "Bearer other"})
    assert response.status_code == 401


def test_srv_auth_9(make_cognito_app, cognito, bearer, tmp_path):
    """503"""
    missing = (tmp_path / "does-not-exist" / "jwks.json").as_uri()
    client = make_cognito_app(AWS_COGNITO_JWKS_URL=missing).test_client()
    response = client.get("/user-lists", headers=bearer(cognito.token("alice")))
    assert response.status_code == 503


def test_srv_auth_10(cognito_client, cognito, bearer, jwks_reads):
    """`AWS_COGNITO_JWKS_URL` is read at most once more; both 401"""
    # Key-file reads are counted at urllib.request.urlopen (see jwks_reads).
    # Given: keys already loaded.
    loaded = cognito_client.get("/user-lists", headers=bearer(cognito.token("alice")))
    assert loaded.status_code == 200
    reads_before = jwks_reads.count
    # Two tokens naming key ids that aren't in the key file, sent immediately
    # one after the other (well within 5 minutes).
    cognito.add_key("unknown-key-1", publish=False)
    cognito.add_key("unknown-key-2", publish=False)
    first = cognito_client.get("/user-lists", headers=bearer(cognito.token(kid="unknown-key-1")))
    second = cognito_client.get("/user-lists", headers=bearer(cognito.token(kid="unknown-key-2")))
    assert (first.status_code, second.status_code) == (401, 401)
    assert jwks_reads.count - reads_before <= 1


def test_srv_auth_11(make_cognito_app, cognito, bearer):
    """401"""
    client = make_cognito_app(AWS_COGNITO_ISSUER=None).test_client()
    response = client.get("/user-lists", headers=bearer(cognito.token("alice")))
    assert response.status_code == 401


def test_srv_auth_12(cognito_client):
    """404 each"""
    assert cognito_client.get("/auth/sign_in").status_code == 404
    assert cognito_client.get("/auth/aws_cognito_redirect").status_code == 404


def test_srv_auth_13(cognito_client, cognito, bearer, jwks_reads):
    """`AWS_COGNITO_JWKS_URL` is read once more; 200"""
    # Key-file reads are counted at urllib.request.urlopen (see jwks_reads).
    # Given: keys already loaded.
    loaded = cognito_client.get("/user-lists", headers=bearer(cognito.token("alice")))
    assert loaded.status_code == 200
    reads_before = jwks_reads.count
    # Key rotation: a new key is added to the same key file.
    cognito.add_key("rotated-key")
    response = cognito_client.get("/user-lists",
                                  headers=bearer(cognito.token("alice", kid="rotated-key")))
    assert jwks_reads.count - reads_before == 1
    assert response.status_code == 200


def test_srv_auth_14(cognito_client, cognito, bearer):
    """401"""
    response = cognito_client.get("/user-lists", headers=bearer(cognito.unsigned_token()))
    assert response.status_code == 401
