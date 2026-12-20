"""Phase 1 unit tests for crypto helpers (tokens, HMAC state, PKCE, Fernet cipher)."""

import base64
import hashlib

import pytest
from app.core.crypto import (
    CredentialCipher,
    canonical_payload_hash,
    generate_pkce_pair,
    hash_token,
    sign_state_payload,
    verify_state_payload,
)
from app.core.errors import ConfigurationError, ValidationFailedError
from cryptography.fernet import Fernet


@pytest.mark.unit
def test_canonical_payload_hash_is_key_order_independent() -> None:
    a = {"b": 2, "a": {"y": True, "x": [1, 2]}}
    b = {"a": {"x": [1, 2], "y": True}, "b": 2}
    assert canonical_payload_hash(a) == canonical_payload_hash(b)
    assert canonical_payload_hash(a) != canonical_payload_hash(
        {"b": 3, "a": {"y": True, "x": [1, 2]}}
    )


@pytest.mark.unit
def test_pkce_pair_matches_rfc7636_s256() -> None:
    verifier, challenge = generate_pkce_pair()
    expected = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    assert challenge == expected
    assert len(verifier) >= 43


@pytest.mark.unit
def test_signed_state_roundtrip_and_tamper_rejection() -> None:
    secret = "test-secret-" * 4
    token = sign_state_payload({"p": "google", "exp": 9999999999}, secret)
    assert verify_state_payload(token, secret)["p"] == "google"

    # Tampered signature rejected
    tampered = token[:-2] + ("aa" if not token.endswith("aa") else "bb")
    with pytest.raises(ValidationFailedError, match="signature"):
        verify_state_payload(tampered, secret)

    # Wrong secret rejected
    with pytest.raises(ValidationFailedError):
        verify_state_payload(token, "wrong-secret")


@pytest.mark.unit
def test_credential_cipher_encrypt_decrypt_and_bad_key() -> None:
    key = Fernet.generate_key().decode()
    cipher = CredentialCipher(key, key_id="v1")
    secret_payload = {"access_token": "gho_super_secret", "refresh_token": "ghr_123"}
    encrypted = cipher.encrypt_json(secret_payload)
    assert "gho_super_secret" not in encrypted
    assert cipher.decrypt_json(encrypted) == secret_payload

    other_cipher = CredentialCipher(Fernet.generate_key().decode(), key_id="v2")
    with pytest.raises(ConfigurationError, match="decrypt"):
        other_cipher.decrypt_json(encrypted)


@pytest.mark.unit
def test_hash_token_is_sha256_hex() -> None:
    digest = hash_token("opaque-session-token")
    assert len(digest) == 64
    assert digest == hash_token("opaque-session-token")
