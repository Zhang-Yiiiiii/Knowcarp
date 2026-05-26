"""Password hashing and verification — bcrypt + timing-safe comparison.

Security practices adapted from:
  - fastapi/full-stack-fastapi-template: secrets.compare_digest + fake-hash for user enumeration prevention
  - calchiwo/auth-system-from-scratch: bcrypt cost factor tuning
"""

import secrets

# bcrypt 4.x uses password.encode() / gensalt() / checkpw() API
from bcrypt import checkpw, gensalt, hashpw


def hash_password(password: str) -> str:
    """Hash a plaintext password with bcrypt (cost=12)."""
    return hashpw(password.encode("utf-8"), gensalt(rounds=12)).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Timing-safe password verification.

    Uses secrets.compare_digest to prevent timing side-channel attacks.
    Ref: fastapi/full-stack-fastapi-template security.py
    """
    try:
        new_hash = hashpw(
            plain_password.encode("utf-8"), hashed_password.encode("utf-8")
        )
        return secrets.compare_digest(new_hash, hashed_password.encode("utf-8"))
    except (ValueError, TypeError):
        return False


# Pre-computed fake hash for user-enumeration defence.
# When a login targets a non-existent username we still run a full
# bcrypt compare against this hash so the response time is
# indistinguishable from a genuine failed-login.
# Ref: fastapi/full-stack-fastapi-template authenticate()
_FAKE_HASH = hash_password("__knowcarp_fake_hash_for_timing__")


def fake_verify() -> None:
    """Run a full bcrypt comparison against a dummy hash.

    Call this when a login lookup returns no user, to prevent
    attackers from measuring response-time differences and
    enumerating valid usernames.
    """
    verify_password("__dummy_input__", _FAKE_HASH)
