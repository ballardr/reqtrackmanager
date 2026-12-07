"""
Module: tests.test_org_bundle_attachments

An organisation bundle carries the files attached to organisation-owned records: Strategies, Future States, Guiding
Principles, Personas, Stakeholders and inbox requests. After an import into a new organisation each record has its file,
stored as an organisation shared resource every member can read. Also: a file attached to an organisation-owned record
is audited against the organisation.
"""

from __future__ import annotations

import uuid

import pytest

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.file import FileAsset
from app.modules.context_strategy.tests.test_context_strategy_relationships_api import (
    _create_org_future_state,
    _create_org_strategy,
)
from app.modules.context_strategy.tests.test_context_strategy_relationships_api import (
    _enable_module as _enable_context_strategy,
)
from app.modules.product_feedback.tests._helpers import create_inbox_request, set_org_inbox
from app.modules.product_feedback.tests._helpers import enable_module as _enable_feedback
from app.modules.stakeholders.tests.test_persona_api import _create_org_persona
from app.modules.stakeholders.tests.test_persona_api import _enable_module as _enable_stakeholders
from app.modules.stakeholders.tests.test_stakeholder_api import _create_org_stakeholder
from tests.conftest import auth_headers, create_org_admin_in

#: `(artefact type, module key, collection path)` of every organisation-owned type with attachments.
TYPES = (
    ("strategy", "context_strategy", "strategies"),
    ("future_state", "context_strategy", "future-states"),
    ("guiding_principle", "context_strategy", "guiding-principles"),
    ("persona", "stakeholders", "personas"),
    ("stakeholder", "stakeholders", "stakeholders"),
    ("enhancement_request", "product_feedback", "requests"),
)


def _principle(client, token, org_id) -> dict:
    resp = client.post(
        f"/api/v1/orgs/{org_id}/modules/context_strategy/guiding-principles",
        json={"name": "Be safe", "principle_statement": "Safety first"}, headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _file_of(organization_id: str, artefact_type: str) -> list[tuple[str, bool, str]]:
    """`(filename, is organisation resource, organisation id)` of the files attached to the organisation's records."""
    from app.modules.context_strategy.models import FutureState, GuidingPrinciple, Strategy
    from app.modules.product_feedback.models import EnhancementRequest, EnhancementRequestFile
    from app.modules.registry import get_record_attachment_providers
    from app.modules.stakeholders.models import Persona, Stakeholder, StakeholderFile

    models = {
        "strategy": Strategy, "future_state": FutureState, "guiding_principle": GuidingPrinciple, "persona": Persona,
        "stakeholder": Stakeholder, "enhancement_request": EnhancementRequest,
    }
    # Types whose files a report never prints name their link table here.
    unreported = {
        "stakeholder": (StakeholderFile, StakeholderFile.stakeholder_id),
        "enhancement_request": (EnhancementRequestFile, EnhancementRequestFile.request_id),
    }
    providers = get_record_attachment_providers()
    if artefact_type in providers:
        link, column = providers[artefact_type].link, providers[artefact_type].record_column
    else:
        link, column = unreported[artefact_type]
    model = models[artefact_type]
    db = SessionLocal()
    try:
        rows = (
            db.query(FileAsset)
            .join(link, link.file_id == FileAsset.id)
            .join(model, model.id == column)
            .filter(model.organization_id == uuid.UUID(organization_id))
            .order_by(FileAsset.filename, FileAsset.id)
        )
        return [(f.filename, f.is_org_resource, str(f.organization_id)) for f in rows]
    finally:
        db.close()


@pytest.fixture
def world(client, admin_token):
    """An organisation with one record of every type, each with one file attached."""
    org, token = create_org_admin_in(client, admin_token, f"Org Files {uuid.uuid4().hex[:6]}")
    _enable_context_strategy(client, token, org["id"])
    _enable_stakeholders(client, token, org["id"])
    _enable_feedback(client, token, org["id"])
    set_org_inbox(client, token, org["id"], True)
    records = {
        "strategy": _create_org_strategy(client, token, org["id"]),
        "future_state": _create_org_future_state(client, token, org["id"]),
        "guiding_principle": _principle(client, token, org["id"]),
        "persona": _create_org_persona(client, token, org["id"]),
        "stakeholder": _create_org_stakeholder(client, token, org["id"]),
        "enhancement_request": create_inbox_request(client, token, org["id"]),
    }
    for artefact_type, module_key, path in TYPES:
        resp = client.post(
            f"/api/v1/orgs/{org['id']}/modules/{module_key}/{path}/{records[artefact_type]['id']}/files",
            files={"file": (f"{artefact_type}.txt", artefact_type.encode(), "text/plain")}, headers=auth_headers(token),
        )
        assert resp.status_code == 201, f"{artefact_type}: {resp.text}"
    return {"org": org, "token": token, "records": records}


def test_an_attachment_to_an_organisation_record_is_audited_against_the_organisation(world):
    db = SessionLocal()
    try:
        for artefact_type, record in world["records"].items():
            event = db.query(AuditEvent).filter(
                AuditEvent.entity_id == record["id"], AuditEvent.action == "file_attached",
            ).one()
            assert str(event.organization_id) == world["org"]["id"], artefact_type
    finally:
        db.close()


def test_every_organisation_records_attachment_survives_an_organisation_export_and_import(client, admin_token, world):
    export = client.get(f"/api/v1/orgs/{world['org']['id']}/export", headers=auth_headers(world["token"]))
    assert export.status_code == 200, export.text
    resp = client.post(
        "/api/v1/orgs/import", data={"name": f"Org Files Copy {uuid.uuid4().hex[:6]}"},
        files={"file": ("bundle.zip", export.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert resp.status_code in (200, 201), resp.text
    body = resp.json()
    copy_id = body.get("organization", body)["id"]
    for artefact_type, _, _ in TYPES:
        assert _file_of(copy_id, artefact_type) == [(f"{artefact_type}.txt", True, copy_id)], artefact_type
