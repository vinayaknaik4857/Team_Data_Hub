"""Cryptographic helpers: token hashing, HMAC signing, PKCE, and credential envelope encryption."""

import base64
import hashlib
import hmac
import json
import secrets
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.core.errors import ConfigurationError, ValidationFailedError


def generate_opaque_token(nbytes: int = 32) -> str:
    """Generate a URL-safe cryptographically strong random token."""
    return secrets.token_urlsafe(nbytes)


def hash_token(raw_token: str) -> str:
    """Return hex SHA-256 digest for storing opaque session/CSRF tokens safely."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    """Timing-safe string comparison."""
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def canonical_payload_hash(payload: dict[str, Any]) -> str:
    """Deterministic SHA-256 hash of a JSON payload for idempotent raw record storage."""
    serialised = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(serialised.encode("utf-8")).hexdigest()


def generate_pkce_pair() -> tuple[str, str]:
    """Generate RFC 7636 PKCE (code_verifier, code_challenge) pair using S256."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def sign_state_payload(payload: dict[str, Any], secret: str) -> str:
    """Sign an OAuth state dictionary with HMAC-SHA256 to prevent CSRF/replay tampering."""
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    encoded = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    sig = hmac.new(secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{encoded}.{sig}"


def verify_state_payload(state: str, secret: str) -> dict[str, Any]:
    """Verify HMAC-SHA256 signed OAuth state token and return decoded dict."""
    parts = state.split(".")
    if len(parts) != 2:
        raise ValidationFailedError("Malformed OAuth state parameter.")
    encoded, provided_sig = parts
    expected_sig = hmac.new(
        secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256
    ).hexdigest()
    if not constant_time_equals(provided_sig, expected_sig):
        raise ValidationFailedError("Invalid OAuth state signature.")
    padded = encoded + "=" * (-len(encoded) % 4)
    try:
        decoded = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValidationFailedError("Corrupt OAuth state payload.") from exc
    if not isinstance(decoded, dict):
        raise ValidationFailedError("OAuth state payload must be an object.")
    return decoded


class CredentialCipher:
    """Encrypts/decrypts provider OAuth credentials using Fernet (AES-128-CBC + HMAC-SHA256)."""

    def __init__(self, key: str, key_id: str = "v1") -> None:
        if not key:
            raise ConfigurationError(
                "CREDENTIAL_ENCRYPTION_KEY is not configured; cannot encrypt provider secrets."
            )
        try:
            self._fernet = Fernet(key.encode("utf-8"))
        except Exception as exc:
            raise ConfigurationError("Invalid CREDENTIAL_ENCRYPTION_KEY format.") from exc
        self.key_id = key_id

    def encrypt_json(self, data: dict[str, Any]) -> str:
        raw = json.dumps(data, separators=(",", ":")).encode("utf-8")
        return self._fernet.encrypt(raw).decode("ascii")

    def decrypt_json(self, ciphertext: str) -> dict[str, Any]:
        try:
            raw = self._fernet.decrypt(ciphertext.encode("ascii"))
            result = json.loads(raw.decode("utf-8"))
        except (InvalidToken, ValueError, UnicodeDecodeError) as exc:
            raise ConfigurationError("Failed to decrypt stored provider credentials.") from exc
        if not isinstance(result, dict):
            raise ConfigurationError("Decrypted provider credentials payload is invalid.")
        return result
