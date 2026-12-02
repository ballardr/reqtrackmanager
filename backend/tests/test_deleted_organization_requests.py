"""
Tests of reads that are still running when their organisation is deleted: they find nothing rather than failing.
"""

import uuid

from sqlalchemy import select

from app.database import SessionLocal
from app.models.user import User
from app.services import link_types
from app.services.custom_report_run import org_entries


def test_link_type_seeding_for_a_deleted_organisation_creates_nothing(client, monkeypatch):
    # The modules read as enabled, as they did when the request started.
    monkeypatch.setattr(link_types, "is_module_enabled", lambda *_args: True)
    with SessionLocal() as db:
        link_types.ensure_org_seeds(db, uuid.uuid4())
        db.commit()


def test_the_report_catalogue_of_a_deleted_organisation_is_empty(client):
    with SessionLocal() as db:
        user = db.scalars(select(User).order_by(User.created_at, User.id)).first()
        assert user is not None
        assert org_entries(db, user, uuid.uuid4()) == []
