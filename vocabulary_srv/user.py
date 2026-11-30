import json
import threading
import time
import urllib.request
from typing import Optional

from flask import request, current_app, g, Response, Blueprint, jsonify
import jwt
from jwt.algorithms import RSAAlgorithm
import uuid
import datetime
import functools

COGNITO_ALGORITHM = "RS256"  # fixed per issuer, never taken from the token
GUEST_ISSUER = "vocabulary-srv"
GUEST_ALGORITHM = "HS256"
GUEST_PREFIX = "guest:"
GUEST_TOKEN_LIFETIME = datetime.timedelta(hours=3)
KEY_REFRESH_INTERVAL_SECONDS = 5 * 60

bp = Blueprint('auth', __name__, url_prefix='/auth')


@bp.record_once
def _create_cognito_keys(state):
    """Create the key cache once per app, before any request thread exists."""
    config = state.app.config
    issuer = config.get("AWS_COGNITO_ISSUER")
    if issuer:
        url = config.get("AWS_COGNITO_JWKS_URL") or f"{issuer}/.well-known/jwks.json"
        state.app.extensions["cognito_keys"] = CognitoKeys(url)


@bp.route('/register-guest', methods=('POST',))
def register_guest():
    now = datetime.datetime.now(datetime.timezone.utc)
    claims = {
        "iss": GUEST_ISSUER,
        "sub": f"{GUEST_PREFIX}{uuid.uuid4()}",
        "iat": now,
        "exp": now + GUEST_TOKEN_LIFETIME,
    }
    token = jwt.encode(claims, current_app.config["SECRET_KEY"], algorithm=GUEST_ALGORITHM)
    return jsonify({"token": token})


class User:
    def __init__(self, user_id: str):
        self._id: str = user_id

    @property
    def id(self) -> str:
        return self._id


def get_user() -> Optional[User]:
    return g.user


def set_user(user: Optional[User]):
    g.user = user


class KeysUnavailable(Exception):
    """The Cognito public keys needed to check a token can't be loaded."""


class CognitoKeys:
    """The user pool's public keys, downloaded on first use and kept in memory.

    An unknown key id causes a new download, at most one per
    `refresh_interval` seconds counted from the previous such download (the
    first-use download doesn't count), so a key rotation costs one download.
    """

    def __init__(self, url: str, refresh_interval: float = KEY_REFRESH_INTERVAL_SECONDS,
                 clock=time.monotonic):
        self._url = url
        self._refresh_interval = refresh_interval
        self._clock = clock
        self._keys: Optional[dict] = None
        self._last_refresh: Optional[float] = None
        self._lock = threading.Lock()

    def get(self, kid: str):
        """Return the public key for `kid`, or None if the pool has no such key.

        Raises KeysUnavailable if a needed download fails."""
        with self._lock:
            if self._keys is None:
                self._keys = self._download()
            elif kid not in self._keys and self._refresh_allowed():
                self._last_refresh = self._clock()  # also after a failure: no hammering
                self._keys = self._download()
            return self._keys.get(kid)

    def _refresh_allowed(self) -> bool:
        return (self._last_refresh is None
                or self._clock() - self._last_refresh >= self._refresh_interval)

    def _download(self) -> dict:
        try:
            with urllib.request.urlopen(self._url, timeout=10) as response:
                jwks = json.loads(response.read().decode("utf-8"))
            return {jwk["kid"]: RSAAlgorithm.from_jwk(json.dumps(jwk))
                    for jwk in jwks["keys"] if jwk.get("kty") == "RSA" and jwk.get("kid")}
        except Exception as e:
            current_app.logger.warning(f"Can't load the Cognito keys from {self._url}: {e}")
            raise KeysUnavailable() from e


def load_user():
    g.keys_unavailable = False
    authorization: Optional[str] = request.headers.get("Authorization")
    set_user(None if authorization is None else load_bearer_user(authorization))


def _trusted_issuers() -> dict:
    """The table of trusted issuers: `iss` -> function that checks a token of
    that issuer and returns its User (or None)."""
    issuers = {GUEST_ISSUER: _guest_user}
    cognito_issuer = current_app.config.get("AWS_COGNITO_ISSUER")
    if cognito_issuer:
        issuers.setdefault(cognito_issuer, _cognito_user)
    return issuers


def load_bearer_user(authorization_header: str) -> Optional[User]:
    """The user of a token from a trusted issuer, or None (anonymous) if the
    token isn't a valid one. Sets g.keys_unavailable if Cognito keys couldn't
    be loaded."""

    scheme, _, token = authorization_header.partition(" ")
    if scheme != "Bearer":
        return None

    try:
        # Unverified read only to choose the issuer's key and algorithm; the
        # signature is checked by the issuer's function before anything else
        # is trusted.
        issuer = jwt.decode(token, options={"verify_signature": False}).get("iss")
        check = _trusted_issuers().get(issuer) if isinstance(issuer, str) else None
        if check is None:
            return None
        return check(token)
    except KeysUnavailable:
        g.keys_unavailable = True
        return None
    except (jwt.PyJWTError, AttributeError):
        return None


def _guest_user(token: str) -> Optional[User]:
    claims = jwt.decode(token, current_app.config["SECRET_KEY"],
                        algorithms=[GUEST_ALGORITHM], issuer=GUEST_ISSUER,
                        options={"require": ["exp", "iss", "sub"]})
    subject = claims["sub"]
    if not isinstance(subject, str) or not subject.startswith(GUEST_PREFIX):
        return None
    return User(user_id=subject)


def _cognito_user(token: str) -> Optional[User]:
    keys: CognitoKeys = current_app.extensions["cognito_keys"]
    header = jwt.get_unverified_header(token)
    if header.get("alg") != COGNITO_ALGORITHM or not header.get("kid"):
        return None
    key = keys.get(header["kid"])
    if key is None:
        return None
    claims = jwt.decode(token, key, algorithms=[COGNITO_ALGORITHM],
                        issuer=current_app.config["AWS_COGNITO_ISSUER"],
                        options={"require": ["exp"]})

    client_id = current_app.config.get("AWS_COGNITO_USER_POOL_CLIENT_ID")
    username = claims.get("username")
    if (claims.get("token_use") != "access" or not client_id
            or claims.get("client_id") != client_id
            or not isinstance(username, str) or not username):
        return None
    return User(user_id=username)


def login_required(view):
    """Make sure that the user identity object is accessible
    by the wrapped function."""

    @functools.wraps(view)
    def wrapped_view(**kwargs):
        # TODO create a generic user object
        #assert type(get_user()) is User

        if get_user() is None:
            return Response(status=503 if g.get("keys_unavailable") else 401)
        else:
            return view(**kwargs)

    return wrapped_view


@bp.route("/profile", methods=("GET",))
@login_required
def user_profile():
    return jsonify({"username": get_user().id})
