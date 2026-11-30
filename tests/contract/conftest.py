"""Fixtures for the contract tests (rows in ARCHITECTURE.md).

The app runs with TESTING false so that real users can be told apart.
Users are identified by real signed tokens (`auth("alice")`): test
RSA key pairs, a JWKS file in a temporary directory served as a `file://`
URL (`AWS_COGNITO_JWKS_URL`), and Cognito-shaped access tokens signed RS256
(fixtures `cognito`, `cognito_app`, `jwks_reads`). No network.
"""
import base64
import hashlib
import hmac
import json
import time
import urllib.request
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from vocabulary_srv import create_app
from vocabulary_srv.dbrepository import init_db


def base_config(**overrides):
    config = {
        "TESTING": False,
        "DEBUG": False,
        "SECRET_KEY": "contract-test-secret",
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "SHARED_WORKBOOKS_PATH": "tests/testdata/shared_collections",
        "SHARED_WORKBOOKS_METADATA": "tests/testdata/shared_collections_metadata.yml",
    }
    config.update(overrides)
    return config


@pytest.fixture
def config():
    """base_config as a fixture: config(**overrides) -> configuration dict."""
    return base_config


@pytest.fixture
def make_app(cognito):
    """Create an app from base_config(**overrides) plus the Cognito test keys
    (so that `auth(name)` tokens are accepted) with freshly created tables."""
    def _make(**overrides):
        app = create_app(cognito_config(cognito, **overrides))
        with app.app_context():
            init_db()
        return app
    return _make


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def auth(cognito):
    """Headers that identify the named user, e.g. auth("alice"): a signed
    Cognito access token as in SRV-AUTH-2."""
    def _headers(name):
        return {"Authorization": f"Bearer {cognito.token(name)}"}
    return _headers


# --- Cognito test keys and tokens (Step 8 rows) -----------------------------

COGNITO_ISSUER = "https://cognito-idp.eu-test-1.amazonaws.com/eu-test-1_ContractTest"
COGNITO_CLIENT_ID = "contract-test-client-id"
COGNITO_KID = "test-key-1"


def _b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_json(obj):
    return _b64url(json.dumps(obj, separators=(",", ":")).encode("utf-8"))


class CognitoKeys:
    """Test key pairs and the JWKS file that `AWS_COGNITO_JWKS_URL` points at.

    Keys are created with `add_key(kid, publish=...)`; only published keys are
    written to the key file. Tokens are Cognito-shaped access tokens.
    """

    def __init__(self, path):
        self.path = path
        self.url = path.as_uri()
        self._private = {}
        self._published = []

    def add_key(self, kid, publish=True):
        self._private[kid] = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        if publish:
            self._published.append(kid)
            self._write()
        return kid

    def _write(self):
        keys = []
        for kid in self._published:
            jwk = json.loads(RSAAlgorithm.to_jwk(self._private[kid].public_key()))
            jwk.update({"kid": kid, "alg": "RS256", "use": "sig"})
            keys.append(jwk)
        self.path.write_text(json.dumps({"keys": keys}), encoding="utf-8")

    def private_key(self, kid=COGNITO_KID):
        return self._private[kid]

    def public_pem(self, kid):
        return self._private[kid].public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)

    @staticmethod
    def claims(username="alice", **overrides):
        """The claims of a valid access token (SRV-AUTH-2), with overrides."""
        now = int(time.time())
        claims = {
            "iss": COGNITO_ISSUER,
            "token_use": "access",
            "client_id": COGNITO_CLIENT_ID,
            "username": username,
            "iat": now,
            "exp": now + 3600,
        }
        claims.update(overrides)
        return claims

    def token(self, username="alice", kid=COGNITO_KID, signing_kid=None, **overrides):
        """RS256 token whose header names `kid`, signed with the private key of
        `signing_kid` (default: `kid`)."""
        return jwt.encode(self.claims(username, **overrides),
                          self._private[signing_kid or kid],
                          algorithm="RS256", headers={"kid": kid})

    def hs256_token_with_public_key(self, kid=COGNITO_KID, **overrides):
        """HS256 token with the user pool's public key (PEM) as HMAC secret.
        Built by hand because PyJWT refuses a PEM key as HMAC secret."""
        signing_input = (_b64url_json({"alg": "HS256", "typ": "JWT", "kid": kid}) + "."
                         + _b64url_json(self.claims(**overrides)))
        signature = hmac.new(self.public_pem(kid), signing_input.encode("ascii"),
                             hashlib.sha256).digest()
        return signing_input + "." + _b64url(signature)

    def unsigned_token(self, kid=COGNITO_KID, **overrides):
        """`alg: none` token without signature, built by hand."""
        return (_b64url_json({"alg": "none", "typ": "JWT", "kid": kid}) + "."
                + _b64url_json(self.claims(**overrides)) + ".")


@pytest.fixture
def cognito(tmp_path):
    """Test keys with one published key `COGNITO_KID` in a JWKS file."""
    keys = CognitoKeys(tmp_path / "jwks.json")
    keys.add_key(COGNITO_KID)
    return keys


def cognito_config(cognito, **overrides):
    """base_config plus the Cognito keys; an override of None removes the key."""
    config = base_config(
        AWS_COGNITO_ISSUER=COGNITO_ISSUER,
        AWS_COGNITO_USER_POOL_CLIENT_ID=COGNITO_CLIENT_ID,
        AWS_COGNITO_JWKS_URL=cognito.url,
    )
    config.update(overrides)
    return {key: value for key, value in config.items() if value is not None}


@pytest.fixture
def make_cognito_app(cognito, jwks_reads):
    """Create an app configured with the Cognito test keys, with fresh tables.
    Depends on jwks_reads so that the read spy is in place before the app exists."""
    def _make(**overrides):
        app = create_app(cognito_config(cognito, **overrides))
        with app.app_context():
            init_db()
        return app
    return _make


@pytest.fixture
def cognito_app(make_cognito_app):
    return make_cognito_app()


@pytest.fixture
def cognito_client(cognito_app):
    return cognito_app.test_client()


@pytest.fixture
def bearer():
    """Authorization header carrying the given token."""
    def _headers(token):
        return {"Authorization": f"Bearer {token}"}
    return _headers


class _ReadCounter:
    def __init__(self):
        self.count = 0


@pytest.fixture
def jwks_reads(monkeypatch, cognito):
    """Counts reads of `AWS_COGNITO_JWKS_URL`.

    Boundary: `urllib.request.urlopen` (the standard-library function for
    reading a URL) is wrapped with a spy that counts calls for the key-file
    URL and then calls the original, so the file is really read.
    """
    counter = _ReadCounter()
    original = urllib.request.urlopen

    def counting_urlopen(url, *args, **kwargs):
        full_url = url.full_url if isinstance(url, urllib.request.Request) else url
        if full_url == cognito.url:
            counter.count += 1
        return original(url, *args, **kwargs)

    monkeypatch.setattr(urllib.request, "urlopen", counting_urlopen)
    return counter


# --- Guest tokens (Step 8a rows) --------------------------------------------

GUEST_ISSUER = "vocabulary-srv"
GUEST_TOKEN_LIFETIME_SECONDS = 3 * 60 * 60


def guest_claims(**overrides):
    """The claims of a valid guest token (trusted-issuer table), with overrides."""
    now = int(time.time())
    claims = {
        "iss": GUEST_ISSUER,
        "sub": f"guest:{uuid.uuid4()}",
        "iat": now,
        "exp": now + GUEST_TOKEN_LIFETIME_SECONDS,
    }
    claims.update(overrides)
    return claims


@pytest.fixture
def guest_token():
    """A guest-shaped token signed by the test: guest_token(key=..., algorithm=...,
    headers=..., **claim_overrides). Default: HS256 with base_config's SECRET_KEY."""
    def _token(key=None, algorithm="HS256", headers=None, **overrides):
        if key is None:
            key = base_config()["SECRET_KEY"]
        return jwt.encode(guest_claims(**overrides), key, algorithm=algorithm, headers=headers)
    return _token


@pytest.fixture
def register_guest():
    """register_guest(client) -> the token returned by `POST /auth/register-guest`
    (checks 200 and the response shape `{"token": str}`)."""
    def _register(client):
        response = client.post("/auth/register-guest")
        assert response.status_code == 200
        token = response.json["token"]
        assert isinstance(token, str) and token
        return token
    return _register
