"""
Password hashing for the local validation auth.

Pure-Python pbkdf2-sha256 (200k iterations) with a project-wide static salt.
Fine for a single-machine desktop tool — protects against casual DB dumps.
"""

from __future__ import annotations

import hashlib
import secrets

# Static salt is OK for this threat model (one DB, one machine, no remote use).
_SALT = b"iass_v1_static_salt"
_ITERATIONS = 200_000


def hash_password(password: str) -> str:
    if password is None:
        password = ""
    h = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), _SALT, _ITERATIONS
    )
    return h.hex()


def verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash:
        return False
    test = hash_password(password)
    return secrets.compare_digest(test, stored_hash)
