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
KEY_REFRESH_INTERVAL_SECONDS = 5 * 60

bp = Blueprint('auth', __name__, url_prefix='/auth')


@bp.route('/register-guest', methods=('POST',))
def register_guest():

    guest_user = GuestUserFactory.generate()
    res = {
        "guestJwt": guest_user.get_jwt(current_app.config["SECRET_KEY"]),
        "guestJwtBody": guest_user.get_jwt_body()
    }
    current_app.logger.debug(f"JWT token created: {res['guestJwt']}")

    return jsonify(res)


class User:
    def __init__(self, user_id: str):
        self._id: str = user_id

    @property
    def id(self) -> str:
        return self._id


class GuestUser(User):
    def __init__(self, id: str, expires: str):
        super().__init__(id)

        self.expires = expires

    def get_jwt(self, secret_key) -> str:
        return jwt.encode(self.get_jwt_body(), secret_key, algorithm='HS256')

    def get_jwt_body(self) -> dict:
        return {"guestUserId": self.id, "expires": self.expires}


class GuestUserFactory:
    @staticmethod
    def generate() -> GuestUser:
        expires_at = (datetime.datetime.now().replace(microsecond=0)
                      + datetime.timedelta(hours=2))
        return GuestUser(str(uuid.uuid1()), expires_at.isoformat())

    @staticmethod
    def from_jwt(jwt_string: str, secret_key: str) -> GuestUser:
        decoded_body = jwt.decode(jwt_string, secret_key, algorithms=['HS256'])
        return GuestUser(decoded_body["guestUserId"], decoded_body["expires"])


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
                    for jwk in jwks["keys"] if jwk.get("kty") == "RSA"}
        except Exception as e:
            current_app.logger.warning(f"Can't load the Cognito keys from {self._url}: {e}")
            raise KeysUnavailable() from e


def _cognito_keys() -> Optional[CognitoKeys]:
    """The app's key cache; None if no AWS_COGNITO_ISSUER is configured."""
    issuer = current_app.config.get("AWS_COGNITO_ISSUER")
    if not issuer:
        return None
    if "cognito_keys" not in current_app.extensions:
        url = current_app.config.get("AWS_COGNITO_JWKS_URL") or f"{issuer}/.well-known/jwks.json"
        current_app.extensions["cognito_keys"] = CognitoKeys(url)
    return current_app.extensions["cognito_keys"]


def load_user():

    guest_token: Optional[str] = request.headers.get("Guest-Authentication-Token")
    authorization: Optional[str] = request.headers.get("Authorization")

    g.keys_unavailable = False
    if authorization is not None:
        set_user(load_cognito_user(authorization))
    elif guest_token is not None and guest_token != "null":
        current_app.logger.debug(f"Validating received guest-JWT: {guest_token}")
        set_user(GuestUserFactory.from_jwt(guest_token, current_app.config["SECRET_KEY"]))
        current_app.logger.debug(f"Request received from user ID {get_user().id}")
    else:
        set_user(None)


def load_cognito_user(authorization_header: str) -> Optional[User]:
    """The user of a Cognito access token, or None (anonymous) if the token
    isn't a valid one. Sets g.keys_unavailable if the keys couldn't be loaded."""

    scheme, _, token = authorization_header.partition(" ")
    keys = _cognito_keys()
    if scheme != "Bearer" or keys is None:
        return None

    try:
        # Unverified reads only to choose the issuer's key and algorithm; the
        # signature is checked below before anything else is trusted.
        header = jwt.get_unverified_header(token)
        unverified = jwt.decode(token, options={"verify_signature": False})
        if (unverified.get("iss") != current_app.config["AWS_COGNITO_ISSUER"]
                or header.get("alg") != COGNITO_ALGORITHM or not header.get("kid")):
            return None
        key = keys.get(header["kid"])
        if key is None:
            return None
        claims = jwt.decode(token, key, algorithms=[COGNITO_ALGORITHM],
                            options={"require": ["exp"]})
    except KeysUnavailable:
        g.keys_unavailable = True
        return None
    except (jwt.PyJWTError, AttributeError):
        return None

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
