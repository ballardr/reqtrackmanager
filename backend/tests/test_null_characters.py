"""Tests that a null character in a text a caller sends is refused with a 422 and stores nothing: in an address, a query
parameter, a text column and a JSON column, signed in or not."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import literal, select

from app.database import NullCharacterError, SessionLocal
from app.models.organization import Organization
from tests.conftest import auth_headers

REFUSAL = {"detail": "Text cannot contain a null character."}


@pytest.mark.parametrize("path", [
    "/api/v1/announcements/login?organization_slug=%00",
    "/api/v1/orgs/by-slug/a%00b/login-info",
])
def test_an_address_with_a_null_character_is_refused_without_sign_in(client, path: str) -> None:
    resp = client.get(path)

    assert resp.status_code == 422 and resp.json() == REFUSAL


def test_a_text_column_refuses_it_and_nothing_is_stored(client, admin_token) -> None:
    name = f"Null {uuid.uuid4().hex[:8]}"

    resp = client.post("/api/v1/orgs", json={"name": f"{name}\x00"}, headers=auth_headers(admin_token))

    assert resp.status_code == 422 and resp.json() == REFUSAL
    with SessionLocal() as db:
        assert db.scalar(select(Organization.id).where(Organization.name.startswith(name))) is None


def test_a_json_column_refuses_it(client, admin_token) -> None:
    resp = client.patch(
        "/api/v1/auth/me/preferences", json={"ui_preferences": {"note": "a\x00b"}}, headers=auth_headers(admin_token),
    )

    assert resp.status_code == 422 and resp.json() == REFUSAL


def test_the_session_is_usable_after_a_rollback() -> None:
    with SessionLocal() as db:
        with pytest.raises(NullCharacterError):
            db.scalar(select(literal("a\x00b")))
        db.rollback()
        assert db.scalar(select(literal("a"))) == "a"
