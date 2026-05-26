"""Tests for password hashing and verification."""

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.auth.password import fake_verify, hash_password, verify_password


def test_hash_and_verify_correct_password():
    hashed = hash_password("correct-horse-battery-staple")
    assert isinstance(hashed, str)
    assert hashed.startswith("$2")
    assert verify_password("correct-horse-battery-staple", hashed) is True


def test_verify_wrong_password():
    hashed = hash_password("my-secret")
    assert verify_password("wrong-secret", hashed) is False


def test_verify_empty_password():
    hashed = hash_password("secret")
    assert verify_password("", hashed) is False


def test_hash_is_salted():
    """Same password twice should produce different hashes."""
    a = hash_password("password")
    b = hash_password("password")
    assert a != b
    assert verify_password("password", a)
    assert verify_password("password", b)


def test_verify_with_invalid_hash():
    assert verify_password("anything", "not-a-valid-bcrypt-hash") is False
    assert verify_password("anything", "") is False


def test_fake_verify_does_not_raise():
    """fake_verify() should never raise — it's a timing defence."""
    for _ in range(5):
        fake_verify()  # must not raise
