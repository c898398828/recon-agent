import pytest
import time
from recon_agent.shared.auth import (
    hash_password, verify_password, create_token, decode_token,
)


def test_hash_and_verify_password():
    h = hash_password("secret123")
    assert h != "secret123"
    assert h.startswith("$2b$")  # bcrypt
    assert verify_password("secret123", h) is True
    assert verify_password("wrong", h) is False


def test_create_and_decode_token():
    token = create_token(user_id="alice", role="accountant")
    assert isinstance(token, str)
    payload = decode_token(token)
    assert payload["sub"] == "alice"
    assert payload["role"] == "accountant"
    assert "exp" in payload


def test_decode_invalid_token():
    from jose.exceptions import JWTError
    with pytest.raises(JWTError):
        decode_token("not.a.valid.jwt")
