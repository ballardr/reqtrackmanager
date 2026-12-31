"""
Links between records of every module travel in a project bundle, an organisation bundle and a template copy
(`services.bundle_record_links`).

One record of every linkable type that has a scaling probe, plus a compliance assessment, its required action and the
standard clause behind it, is linked in a chain, so each type is the source of one link and the target of another. The
links are then compared by the two records' names, because every copy numbers its records afresh.
"""

# module-ownership-ok: bundles carry the links of every linkable type; a compliance record is one link in the chain

from __future__ import annotations

import io
import json
import re
import uuid
import zipfile
from pathlib import Path

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models.change_request import ChangeRequest
from app.models.enums import OrgRole
from app.models.organization import UserOrgRole
from app.models.project import Project
from app.models.relationship import ArtefactLink
from app.models.requirement import Requirement, RequirementVersion
from app.models.requirement_action import RequirementAction
from app.models.user import User
from app.modules.compliance.tests.test_project_compliance_api import (
    _assign_standard_to_project,
    _project_base,
    _setup_published_standard_with_tree,
)
from app.modules.registry import (
    get_linkable_artefact_types,
    get_scaling_probes,
    list_artefact_summaries,
)
from app.services import bundle_record_links
from app.services.bundle_common import BundleImportWarnings, UserResolver
from app.services.relationships import create_link
from tests.conftest import auth_headers, create_org_admin_in, create_project
from tests.test_scaling_shapes import _Api, _enable_every_module

_CODE = re.compile(r"\b(?:[A-Z][A-Z0-9]*-)+\d+\b\s*")
#: Types the project does not number per record, or that a template does not copy.
_NOT_COPIED_BY_A_TEMPLATE = {"change_request", "requirement_action"}


def _name(label: str) -> str:
    return _CODE.sub("", label).strip()


def _admin(db) -> User:
    return db.scalars(select(User).where(User.email == "admin@example.com")).one()


def _compliance_records(client, token: str, org_id: str, project_id: str) -> list[tuple[str, uuid.UUID]]:
    """A standard assigned to the project: `(type, id)` of one clause, one assessment and one required action."""
    standard, version, _parent, child, _pa, _ca = _setup_published_standard_with_tree(client, token, org_id)
    assignment = _assign_standard_to_project(client, token, org_id, project_id, standard["id"], version["id"])
    base = f"{_project_base(project_id)}/project-compliance/{assignment['id']}/requirements"
    rows = client.get(base, headers=auth_headers(token)).json()
    row = next(r for r in rows if r["requirement_id"] == child["id"])
    actions = client.get(f"{base}/{row['id']}/required-action-assessments", headers=auth_headers(token)).json()
    return [
        ("compliance_requirement", uuid.UUID(child["id"])),
        ("project_compliance_requirement", uuid.UUID(row["id"])),
        ("compliance_required_action_assessment", uuid.UUID(actions[0]["id"])),
    ]


def _one_of_each(client, token: str, org_id: str, project_id: str) -> list[tuple[str, uuid.UUID]]:
    """`(type, id)` of one record of every linkable type."""
    api = _Api(client, token)
    linkable = get_linkable_artefact_types()
    records = [
        (artefact_type, uuid.UUID(probe.create(api, project_id, 0, 1)[0]))
        for artefact_type, probe in sorted(get_scaling_probes().items())
        if artefact_type in linkable
    ]
    records += _compliance_records(client, token, org_id, project_id)
    assert {t for t, _ in records} == set(linkable), "every linkable type is covered"
    return records


def _link_chain(project_id: str, records: list[tuple[str, uuid.UUID]]) -> None:
    """Links each record to the next, and the last to the first."""
    with SessionLocal() as db:
        creator = _admin(db).id
        existing = {
            (row.source_id, row.target_id) for row in db.scalars(select(ArtefactLink).order_by(ArtefactLink.id))
        }
        for (source_type, source_id), (target_type, target_id) in zip(records, records[1:] + records[:1], strict=True):
            if (source_id, target_id) in existing or {source_type, target_type} == {"requirement"}:
                continue
            link = create_link(
                db, source_type=source_type, source_id=source_id, target_type=target_type, target_id=target_id,
                link_type_id=None, created_by=creator, project_id=uuid.UUID(project_id), enforce_rules=False,
            )
            link.note = f"{source_type} to {target_type}"
        db.commit()


def _core_names(db, project_id: uuid.UUID) -> dict[uuid.UUID, tuple[str, str]]:
    """The names of the record types the core holds, which no summary provider lists."""
    names: dict[uuid.UUID, tuple[str, str]] = {}
    for version in db.scalars(
        select(RequirementVersion).join(Requirement, Requirement.id == RequirementVersion.requirement_id)
        .where(Requirement.project_id == project_id).order_by(RequirementVersion.version_number)
    ):
        names[version.requirement_id] = ("requirement", version.name)
    for change in db.scalars(select(ChangeRequest).where(ChangeRequest.project_id == project_id).order_by(ChangeRequest.id)):
        names[change.id] = ("change_request", change.kind.value)
    for action in db.scalars(
        select(RequirementAction).where(RequirementAction.project_id == project_id).order_by(RequirementAction.id)
    ):
        names[action.id] = ("requirement_action", action.title)
    return names


def _records(db, project_id: str) -> dict[uuid.UUID, tuple[str, str]]:
    """`{id: (type, name)}` of every record of the project and its organisation."""
    names = _core_names(db, uuid.UUID(project_id))
    for artefact_type in sorted(get_linkable_artefact_types()):
        for summary in list_artefact_summaries(db, uuid.UUID(project_id), artefact_type):
            names[summary.id] = (artefact_type, _name(summary.label))
    return names


def _named_links(project_id: str) -> set[tuple[str, str, str, str, str]]:
    """`(source type, source name, target type, target name, note)` of every link among the project's records and its
    organisation's."""
    with SessionLocal() as db:
        names = _records(db, project_id)
        return {
            (*names[row.source_id], *names[row.target_id], row.note or "")
            for row in db.scalars(select(ArtefactLink).order_by(ArtefactLink.created_at, ArtefactLink.id))
            if row.source_id in names and row.target_id in names
        }


@pytest.fixture
def linked_project(client, admin_token):
    """`(organisation, token, project id, the chain's notes)` with one linked record of every type."""
    org, token = create_org_admin_in(client, admin_token, "Linked Co")
    _enable_every_module(client, token, org["id"])
    project_id = create_project(client, token, org["id"], "Linked Project")["id"]
    records = _one_of_each(client, token, org["id"], project_id)
    _link_chain(project_id, records)
    chain = {f"{s} to {t}" for (s, _), (t, _) in zip(records, records[1:] + records[:1], strict=True)}
    return org, token, project_id, chain


def _notes(links: set[tuple[str, str, str, str, str]]) -> set[str]:
    return {note for *_, note in links if note}


def test_a_project_bundle_carries_the_links_between_every_type(client, linked_project):
    org, token, project_id, chain = linked_project
    before = _named_links(project_id)
    assert chain <= _notes(before)

    bundle = client.get(f"/api/v1/projects/{project_id}/export", headers=auth_headers(token))
    assert bundle.status_code == 200, bundle.text
    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": org["id"], "name": "Linked Copy"},
        files={"file": ("bundle.zip", bundle.content, "application/zip")}, headers=auth_headers(token),
    )
    assert imported.status_code == 201, imported.text

    after = _named_links(imported.json()["project"]["id"])
    assert after == before, (sorted(before - after), sorted(after - before), imported.json().get("warnings"))
    assert _named_links(project_id) == before, "the source is unchanged"


def test_an_organisation_bundle_carries_the_links_between_every_type(client, admin_token, linked_project):
    org, token, project_id, chain = linked_project
    before = _named_links(project_id)

    bundle = client.get(f"/api/v1/orgs/{org['id']}/export", headers=auth_headers(token))
    assert bundle.status_code == 200, bundle.text
    imported = client.post(
        "/api/v1/orgs/import", data={"name": "Linked Co Copy"},
        files={"file": ("bundle.zip", bundle.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert imported.status_code == 201, imported.text
    copy_org_id = imported.json()["organization"]["id"]
    # A new organisation starts with the server's module defaults; the records of a module are listed once it is on.
    with SessionLocal() as db:
        db.add(UserOrgRole(user_id=_admin(db).id, organization_id=uuid.UUID(copy_org_id), role=OrgRole.ORG_ADMIN))
        db.commit()
    _enable_every_module(client, admin_token, copy_org_id)
    with SessionLocal() as db:
        copy_id = str(db.scalars(
            select(Project.id).where(Project.organization_id == uuid.UUID(copy_org_id))
            .order_by(Project.created_at, Project.id)
        ).one())

    after = _named_links(copy_id)
    # The copy's clause is the copy organisation's own, restored from the organisation's part of the bundle.
    assert after == before, (sorted(before - after), sorted(after - before), imported.json().get("warnings"))


def test_a_template_copy_carries_the_links_between_the_records_it_copies(client, linked_project):
    org, token, project_id, _chain = linked_project
    headers = auth_headers(token)
    assert client.patch(f"/api/v1/projects/{project_id}", json={"is_template": True}, headers=headers).status_code == 200
    created = client.post(
        "/api/v1/projects",
        json={"organization_id": org["id"], "name": "From Linked", "summary": "", "template_project_id": project_id},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    copy_id = created.json()["id"]

    with SessionLocal() as db:
        copied = {key for key in _records(db, copy_id).values() if key[0] not in _NOT_COPIED_BY_A_TEMPLATE}
    expected = {
        link for link in _named_links(project_id) if (link[0], link[1]) in copied and (link[2], link[3]) in copied
    }
    assert expected, "the template copies linked records"
    after = _named_links(copy_id)
    assert expected <= after, sorted(expected - after)


def test_a_link_end_is_never_resolved_to_a_record_the_import_did_not_create(client, admin_token):
    """A bundle is untrusted: a key naming an existing record, or claiming another organisation's record is this one's,
    makes no link."""
    org, token = create_org_admin_in(client, admin_token, "Target Co")
    other, other_token = create_org_admin_in(client, admin_token, "Other Co")
    for organization, org_token in ((org, token), (other, other_token)):
        _enable_every_module(client, org_token, organization["id"])
    project_id = create_project(client, token, org["id"], "Target")["id"]
    neighbour_id = create_project(client, token, org["id"], "Neighbour")["id"]
    probe = get_scaling_probes()["decision"]
    mine = uuid.UUID(probe.create(_Api(client, token), project_id, 0, 1)[0])
    neighbour = str(probe.create(_Api(client, token), neighbour_id, 1, 1)[0])
    foreign_clause = str(_setup_published_standard_with_tree(client, other_token, other["id"])[3]["id"])

    def end(artefact_type: str, key: str, **extra: bool) -> dict:
        return {"type": artefact_type, "key": key, **extra}

    entries = [
        {"source": end("decision", "mine"), "target": end("decision", neighbour)},
        {"source": end("decision", "mine"), "target": end("decision", neighbour, organization=True)},
        {"source": end("decision", "mine"), "target": end("compliance_requirement", foreign_clause, organization=True)},
        {"source": end("decision", "mine"), "target": end("no_such_type", "x")},
        {"source": end("decision", "mine"), "target": {"type": "decision", "key": 7}},
        "not an entry",
    ]
    warnings = BundleImportWarnings()
    with SessionLocal() as db, bundle_record_links.restoring() as restored:
        project = db.get(Project, uuid.UUID(project_id))
        assert project is not None
        bundle_record_links.restored_record("decision", {"link_key": "mine"}, mine)
        user = _admin(db)
        bundle_record_links.import_record_links(
            db, restored, entries, organization_id=project.organization_id, project=project, current_user=user,
            users=UserResolver(db, user, warnings, organization_id=project.organization_id), warnings=warnings,
        )
        links = list(db.scalars(select(ArtefactLink).where(ArtefactLink.source_id == mine).order_by(ArtefactLink.id)))
    assert links == []
    assert warnings.messages == ["3 links were not restored: a record at one end did not arrive here."]


def test_a_bundle_does_not_name_records_it_does_not_carry(client, linked_project):
    """Every end in the exported section is a record of the bundle, or one marked as the organisation's."""
    _org, token, project_id, _chain = linked_project
    bundle = client.get(f"/api/v1/projects/{project_id}/export", headers=auth_headers(token))
    data = json.loads(zipfile.ZipFile(io.BytesIO(bundle.content)).read("project.json"))
    keys: set[str] = set()

    def walk(value: object) -> None:
        if isinstance(value, dict):
            key = value.get("link_key")
            if isinstance(key, str):
                keys.add(key)
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(data)
    ends = [end for link in data["record_links"] for end in (link["source"], link["target"])]
    assert ends
    assert all(end["key"] in keys or end.get("organization") for end in ends)


def test_every_file_that_bundles_tags_also_names_its_records_for_links():
    """A record type that travels in a bundle with its tags travels with its links: wherever a bundle row is written it
    is given a link key, and wherever it is read the new record is reported."""
    root = Path(__file__).resolve().parent.parent / "app"
    gaps = []
    for path in sorted(root.rglob("*.py")):
        if "tests" in path.parts or path.name in {"tags.py", "bundle_record_links.py"} or "triage" in path.name:
            continue
        text = path.read_text()
        for tags_call, links_call in (("restore_record_tags(", "restored_record("), ("record_tag_names(", "link_key(")):
            tags_n = len(re.findall(rf"(?<![\w.]){re.escape(tags_call)}", text))
            links_n = len(re.findall(rf"(?<![\w]){re.escape(links_call)}", text))
            if links_n < tags_n:
                gaps.append(f"{path.relative_to(root)}: {tags_call} x{tags_n} but {links_call} x{links_n}")
    assert not gaps, gaps
