"""Password hashing (Argon2id) and JWT access tokens."""

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import settings


MIN_SECRET_LENGTH = 32

_hasher = PasswordHasher()

# Verified against when the user does not exist, so a failed login
# takes about the same time whether or not the username is valid.
_DUMMY_HASH = _hasher.hash("nexora-dummy-password-for-timing")


class TokenError(ValueError):
    """The token is missing, malformed, expired or not ours."""


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Check a password. Always does the hashing work, even with no hash."""

    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and (
            password_hash is not None
        )
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """True when the hash uses older Argon2 parameters."""

    return _hasher.check_needs_rehash(password_hash)


def validate_new_password(password: str) -> None:
    """Basic password policy. Raises ValueError with the reason."""

    if len(password) < settings.PASSWORD_MIN_LENGTH:
        raise ValueError(
            "Password must be at least "
            f"{settings.PASSWORD_MIN_LENGTH} characters."
        )

    if password.strip() != password:
        raise ValueError("Password must not start or end with spaces.")


def _secret() -> str:
    secret = settings.JWT_SECRET_KEY

    if len(secret) < MIN_SECRET_LENGTH:
        raise RuntimeError(
            "JWT_SECRET_KEY is missing or too short. Set it in .env to "
            f"at least {MIN_SECRET_LENGTH} random characters."
        )

    return secret


def check_auth_configuration() -> None:
    """Fail at startup, not at first login, if the secret is unusable."""

    _secret()


def create_access_token(
    user_id: str,
    password_changed_at: datetime,
    session_id: str,
) -> tuple[str, int]:
    """Return (token, lifetime in seconds).

    The token carries only who the user is. Role and permissions are
    read from the database on every request, so a role change or a
    deactivated account takes effect immediately.
    """

    now = datetime.now(timezone.utc)
    lifetime = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    claims = {
        "sub": user_id,
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "iat": now,
        "nbf": now,
        "exp": now + lifetime,
        "jti": str(uuid.uuid4()),
        # Password version: tokens issued before a password change
        # stop working.
        "pwv": int(password_changed_at.timestamp()),
        # Sign-in session: revoking it (logout) rejects this token at
        # once, before it expires.
        "sid": session_id,
    }

    token = jwt.encode(claims, _secret(), algorithm=settings.JWT_ALGORITHM)

    return token, int(lifetime.total_seconds())


def decode_access_token(token: str) -> dict[str, Any]:
    """Verify signature, expiry, issuer and audience. Raises TokenError."""

    try:
        return jwt.decode(
            token,
            _secret(),
            # Pin the algorithm: never trust the token's own header.
            algorithms=[settings.JWT_ALGORITHM],
            audience=settings.JWT_AUDIENCE,
            issuer=settings.JWT_ISSUER,
            options={
                "require": ["sub", "exp", "iat", "iss", "aud", "pwv", "sid"]
            },
        )
    except jwt.PyJWTError as exc:
        raise TokenError(str(exc)) from exc


def new_refresh_token() -> tuple[str, str]:
    """Return (token for the client, hash to store).

    256 random bits, so a fast hash is enough: unlike a password the
    token cannot be guessed, and storing only the hash means a database
    leak does not leak usable tokens.
    """

    token = secrets.token_urlsafe(32)
    return token, hash_refresh_token(token)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
