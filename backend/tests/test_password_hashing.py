"""
Tests of password hashing (`app.security`): stored hashes keep verifying, only the first 72 bytes count, and a NUL
character is refused.
"""

import pytest

from app.security import BCRYPT_MAX_BYTES, hash_password, verify_password
from app.services.password_policy import password_problem

#: Hashes stored by passlib 1.7.4, which existing accounts hold: the password and its `$2b$` hash at cost 12.
STORED = (
    ("Correct horse battery", "$2b$12$7Syro7HGsEbkZopasLxeTOVjAdtPRZbMq7JX/tIlSG/xE4A0qG.Nq"),
    ("x" * 80, "$2b$12$gqVQckOQdg1EqM4slay6qeHbOHOOCkHZamjn11aJxmPX4sNd19J4G"),
    ("é" * 40, "$2b$12$VTCGPkVlwJrXVfGj4KjYbuuDEgXMH72W8HZIQ3FaH6sdTHsT8ugpK"),
)


@pytest.mark.parametrize(("password", "stored"), STORED)
def test_a_stored_hash_still_verifies(password, stored):
    assert verify_password(password, stored)
    assert not verify_password("y" + password[1:], stored)


def test_only_the_first_bytes_bcrypt_reads_count():
    hashed = hash_password("a" * BCRYPT_MAX_BYTES + "one")
    assert hashed.startswith("$2b$")
    assert verify_password("a" * BCRYPT_MAX_BYTES + "two", hashed)


def test_a_nul_character_is_refused():
    hashed = hash_password("Correct horse battery")
    assert not verify_password("Correct horse battery\x00", hashed)
    with pytest.raises(ValueError, match="NUL"):
        hash_password("Correct\x00horse")
    assert password_problem("Correct\x00horse") is not None
