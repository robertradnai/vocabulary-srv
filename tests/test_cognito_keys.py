import json

import pytest
from flask import Flask
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from vocabulary_srv.user import CognitoKeys, KeysUnavailable


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def key_file(tmp_path):
    path = tmp_path / "jwks.json"

    def publish(*kids):
        keys = []
        for kid in kids:
            jwk = json.loads(RSAAlgorithm.to_jwk(
                rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key()))
            jwk.update({"kid": kid, "alg": "RS256", "use": "sig"})
            keys.append(jwk)
        path.write_text(json.dumps({"keys": keys}), encoding="utf-8")
        return path.as_uri()
    publish.path = path
    return publish


@pytest.fixture
def in_app():
    with Flask(__name__).app_context():
        yield


def test_unknown_key_id_downloads_at_most_once_per_interval(in_app, key_file):
    clock = Clock()
    keys = CognitoKeys(key_file("a"), refresh_interval=300, clock=clock)
    assert keys.get("a") is not None
    key_file("a", "b")
    assert keys.get("b") is not None  # rotation: one more download
    key_file("a", "b", "c")
    assert keys.get("c") is None  # within 5 minutes of the previous download
    clock.now += 299
    assert keys.get("c") is None
    clock.now += 1
    assert keys.get("c") is not None


def test_failed_first_download_is_retried(in_app, key_file):
    url = key_file("a")
    key_file.path.unlink()
    keys = CognitoKeys(url)
    with pytest.raises(KeysUnavailable):
        keys.get("a")
    key_file("a")
    assert keys.get("a") is not None


def test_entry_without_kid_is_skipped(key_file, in_app):
    url = key_file("a", "b")
    data = json.loads(key_file.path.read_text(encoding="utf-8"))
    del data["keys"][0]["kid"]
    key_file.path.write_text(json.dumps(data), encoding="utf-8")

    keys = CognitoKeys(url)

    assert keys.get("a") is None
    assert keys.get("b") is not None
