"""Every name a request stores is trimmed, not blank and no longer than its column (`schemas.names`), the refusal reads as a
sentence, and a value too long for any other column answers 422 without quoting it.

The guard reads the request bodies of every route, so a new endpoint's name field is covered when it is added."""

from __future__ import annotations

import inspect
import logging
import typing
from collections.abc import Iterator

import pytest
from annotated_types import MaxLen
from fastapi.routing import APIRoute
from pydantic import BaseModel, StringConstraints, TypeAdapter, ValidationError
from pydantic.fields import FieldInfo

from app.database import Base
from app.main import app
from tests.conftest import auth_headers, create_component_and_category, create_project

NAMES = {
    "name", "title", "forward_name", "reverse_name", "label", "display_name", "proposed_name", "proposed_action_title", "name_override",
}
_SERVICE = "its service trims, bounds and refuses a blank one with its own sentence"
_OPTIONAL = "the record may have none"
_DEFAULT = "a blank one takes a default the service makes"
_TAXONOMY = "a validator calls `services.taxonomy.clean_name`"
_NOT_STORED = "never stored as a record's name"
#: Fields with a rule of another kind, and why.
EXEMPT = {
    "ConnectionCreate.name": _OPTIONAL, "ConnectionUpdate.name": _OPTIONAL, "NoteIn.title": _OPTIONAL, "StateCreate.label": _OPTIONAL,
    "StateUpdate.label": _OPTIONAL, "FlowCreate.label": _OPTIONAL, "FlowUpdate.label": _OPTIONAL, "StepConnectionCreate.label": _OPTIONAL,
    "MatrixLevelModel.label": _OPTIONAL, "RuleNodeModel.label": _OPTIONAL, "OverviewWidget.title": _OPTIONAL,
    "ExceptionCreate.title": _DEFAULT, "ExceptionUpdate.title": _DEFAULT, "RecordCopyIn.title": _DEFAULT,
    "ReportDuplicateRequest.name": _DEFAULT,
    "MatrixCreate.name": _SERVICE, "MatrixUpdate.name": _SERVICE, "RuleCreate.name": _SERVICE, "RuleUpdate.name": _SERVICE,
    "DashboardCreate.name": _SERVICE, "DashboardCopy.name": _SERVICE, "DashboardUpdate.name": _SERVICE,
    "OrgPolicyIn.title": _SERVICE, "PolicyIn.title": _SERVICE, "PhaseWrite.name": _SERVICE, "WorkflowWrite.name": _SERVICE,
    "RecordTagAdd.name": _SERVICE, "TagCreate.name": _SERVICE, "TagUpdate.name": _SERVICE, "ReportFolderRename.name": _SERVICE,
    "ReportColourIn.name": _SERVICE,
    "ComponentCreate.name": _TAXONOMY, "ComponentUpdate.name": _TAXONOMY, "CategoryCreate.name": _TAXONOMY, "CategoryUpdate.name": _TAXONOMY,
    "ReportLayoutPreviewRequest.name": _NOT_STORED, "ReportLayoutPreviewDownloadRequest.name": _NOT_STORED,
}


def _walk(annotation: typing.Any) -> Iterator[typing.Any]:
    yield annotation
    for arg in typing.get_args(annotation):
        yield from _walk(arg)


def _routes(items: typing.Any) -> Iterator[APIRoute]:
    for item in items:
        if isinstance(item, APIRoute):
            yield item
        elif hasattr(item, "routes"):
            yield from _routes(item.routes)


def _models(annotations: typing.Iterable[typing.Any]) -> set[type[BaseModel]]:
    """Every model reachable from the annotations."""
    found: set[type[BaseModel]] = set()
    waiting = list(annotations)
    while waiting:
        for part in _walk(waiting.pop()):
            if inspect.isclass(part) and issubclass(part, BaseModel) and part not in found:
                found.add(part)
                waiting.extend(field.annotation for field in part.model_fields.values())
    return found


def _rule(field: FieldInfo) -> StringConstraints | None:
    """The field's name rule, or `None`."""
    metadata = [*field.metadata, *(m for part in _walk(field.annotation) for m in getattr(part, "__metadata__", ()))]
    for each in metadata:
        if isinstance(each, StringConstraints) and each.strip_whitespace and each.min_length == 1 and each.max_length:
            return each
    return None


def _name_fields() -> dict[str, FieldInfo]:
    bodies = _models(p.field_info.annotation for route in _routes(app.routes) for p in route.dependant.body_params)
    return {
        f"{model.__name__}.{name}": field for model in bodies for name, field in model.model_fields.items()
        if name in NAMES and str in _walk(field.annotation)
    }


FIELDS = _name_fields()
RULED = {key: rule.max_length for key, field in FIELDS.items() if (rule := _rule(field)) is not None}


def test_every_name_a_request_stores_has_the_rule():
    assert len(RULED) > 90
    missing = sorted(set(FIELDS) - set(RULED) - set(EXEMPT))
    assert not missing, f"Declare these with `name_of(<column>)` (schemas/names.py), or give a reason in EXEMPT: {missing}"
    assert not (stale := sorted(set(EXEMPT) - (set(FIELDS) - set(RULED)))), f"Remove from EXEMPT: {stale}"


def test_the_shared_type_name_rule_fits_every_type_list():
    lists = [m.local_table for m in Base.registry.mappers if "name_override" in m.columns]
    assert lists and {t.columns["name_override"].type.length for t in lists} == {RULED["OrgTypeCreate.name"]}


def test_every_other_name_has_a_maximum():
    checked_by_validator = {key for key, reason in EXEMPT.items() if reason == _TAXONOMY}
    in_service = {"RecordTagAdd.name", "TagCreate.name", "TagUpdate.name", "RuleNodeModel.label"}
    unbounded = {
        key for key in EXEMPT
        if not any(isinstance(m, MaxLen) for m in [*FIELDS[key].metadata, *(
            x for part in _walk(FIELDS[key].annotation) for x in getattr(part, "__metadata__", ()))])
    }
    assert unbounded <= checked_by_validator | in_service


@pytest.mark.parametrize("key", sorted(RULED))
def test_a_name_field_trims_and_refuses_a_blank_or_overlong_value(key):
    limit = RULED[key]
    assert limit is not None
    field = FIELDS[key]
    adapter: TypeAdapter[typing.Any] = TypeAdapter(
        typing.Annotated[field.annotation, *field.metadata] if field.metadata else field.annotation
    )
    assert adapter.validate_python(f"  {'x' * limit} ") == "x" * limit
    for refused in ("", "   ", "\t\n", "x" * (limit + 1)):
        with pytest.raises(ValidationError):
            adapter.validate_python(refused)


def test_no_response_model_applies_the_rule_so_a_stored_blank_name_stays_readable():
    responses = _models(route.response_model for route in _routes(app.routes) if route.response_model)
    assert not [f"{m.__name__}.{n}" for m in responses for n, f in m.model_fields.items() if _rule(f) is not None]


def enable_modules(client, token, org_id, *modules: str) -> None:
    for module in modules:
        response = client.put(f"/api/v1/orgs/{org_id}/modules/{module}", json={"enabled": True}, headers=auth_headers(token))
        assert response.status_code == 200, response.text


@pytest.fixture
def world(client, admin_token, org_id):
    enable_modules(client, admin_token, org_id, "decisions", "context_strategy", "compliance", "risk_management")
    project = create_project(client, admin_token, org_id, "Names")
    component, category = create_component_and_category(client, admin_token, project["id"])
    h = auth_headers(admin_token)
    p, o = f"/api/v1/projects/{project['id']}", f"/api/v1/orgs/{org_id}"

    def first(url: str) -> str:
        rows = client.get(url, headers=h).json()
        return rows[0]["id"]

    return {"client": client, "h": h, "p": p, "o": o, "org": org_id, "component": component, "category": category, "first": first}


#: `(what, url, body without the name, name field, limit)`; a callable body is built from the world.
CASES: list[tuple[str, str, typing.Any, str, int]] = [
    ("requirement", "{p}/requirements", lambda w: {"component_id": w["component"], "category_id": w["category"]}, "name", 500),
    ("change request", "{p}/change-requests", lambda w: {
        "kind": "new_requirement", "reason": "r", "proposed_component_id": w["component"], "proposed_category_id": w["category"],
    }, "proposed_name", 500),
    ("project", "/api/v1/projects", lambda w: {"organization_id": w["org"], "summary": ""}, "name", 255),
    ("project group", "{p}/groups", {}, "name", 255),
    ("organisation group", "{o}/groups", {}, "name", 255),
    ("project status", "{o}/project-statuses", {}, "name", 100),
    ("stage", "{p}/stages", {}, "name", 255),
    ("link type", "{o}/link-types", {"reverse_name": "is reversed by"}, "forward_name", 100),
    ("link type reverse", "{o}/link-types", {"forward_name": "reverses"}, "reverse_name", 100),
    ("action", "{p}/actions", lambda w: {"action_type_id": w["first"](w["p"] + "/action-types")}, "title", 500),
    ("action type", "{p}/action-types", {}, "name", 100),
    ("custom field", "{p}/custom-fields", {"entity_kind": "requirement", "field_type": "short_text"}, "name", 255),
    ("user", "{o}/users", {"email": "named@example.com", "password": "Password123!", "role": "member"}, "display_name", 255),
    ("access token", "/api/v1/me/pats", lambda w: {"allowed_organization_ids": [w["org"]]}, "name", 255),
    ("organisation", "/api/v1/orgs", {}, "name", 255),
    ("decision", "{p}/modules/decisions", lambda w: {
        "decision_statement": "s", "decision_type_id": w["first"](w["p"] + "/modules/decisions/decision-types")}, "title", 300),
    ("decision template", "{o}/modules/decisions/templates", {}, "name", 200),
    ("strategy", "{p}/modules/context_strategy/strategies", {}, "title", 300),
    ("pain point", "{p}/modules/context_strategy/pain-points", lambda w: {
        "pain_point_type_id": w["first"](w["p"] + "/modules/context_strategy/pain-point-types")}, "title", 300),
    ("pain point type", "{o}/modules/context_strategy/pain-point-types", {}, "name", 100),
    ("project pain point type", "{p}/modules/context_strategy/pain-point-types", {}, "name", 100),
    ("guiding principle", "{o}/modules/context_strategy/guiding-principles", {"principle_statement": "s"}, "name", 300),
    ("compliance standard", "{o}/modules/compliance/standards", {"reference": "ISO 1", "initial_version_label": "1"}, "name", 255),
    ("compliance action type", "{o}/modules/compliance/action-types", {}, "name", 100),
    ("mapping relationship type", "{o}/modules/compliance/mapping-relationship-types", {}, "name", 100),
]


@pytest.mark.parametrize(("what", "url", "body", "field", "limit"), CASES, ids=[c[0] for c in CASES])
def test_a_route_refuses_a_blank_or_overlong_name_and_stores_one_at_the_limit(world, what, url, body, field, limit):
    client, h = world["client"], world["h"]
    address = url.format(p=world["p"], o=world["o"])
    rest = body(world) if callable(body) else body
    words = field.replace("_", " ").capitalize()

    for blank in ("", "   "):
        refused = client.post(address, json={**rest, field: blank}, headers=h)
        assert refused.status_code == 422, refused.text
        assert f"{words} must not be blank." in refused.json()["message"]
    long = client.post(address, json={**rest, field: "x" * (limit + 1)}, headers=h)
    assert long.status_code == 422 and long.json()["message"] == f"{words} can have at most {limit} characters."

    stored = client.post(address, json={**rest, field: f" {'x' * limit} "}, headers=h)
    assert stored.status_code in (200, 201), stored.text
    assert f'"{"x" * limit}"' in stored.text


def test_a_name_that_differs_only_by_spaces_is_the_same_name(world):
    client, h = world["client"], world["h"]
    assert client.post(world["p"] + "/action-types", json={"name": "Walkthrough"}, headers=h).status_code == 201
    assert client.post(world["p"] + "/action-types", json={"name": " Walkthrough "}, headers=h).status_code in (400, 409)


def test_a_value_too_long_for_a_column_without_a_schema_limit_answers_422_and_is_not_logged(world, caplog):
    client, h = world["client"], world["h"]
    secret = "confidential " * 40
    with caplog.at_level(logging.WARNING):
        refused = client.post(
            world["o"] + "/modules/compliance/standards", json={"reference": "R", "name": "N", "initial_version_label": secret}, headers=h,
        )
    assert refused.status_code == 422
    assert refused.json() == {"detail": "A value is longer than its field allows. Shorten it and try again."}
    assert "confidential" not in caplog.text and "too long" in caplog.text


def test_a_record_stored_with_a_blank_name_is_readable_and_needs_a_name_at_its_next_edit(world):
    from app.database import SessionLocal
    from app.models.requirement import RequirementVersion

    client, h = world["client"], world["h"]
    created = client.post(
        world["p"] + "/requirements", json={"name": "Old", "component_id": world["component"], "category_id": world["category"]}, headers=h,
    ).json()
    with SessionLocal() as db:
        db.query(RequirementVersion).filter(RequirementVersion.requirement_id == created["id"]).update({"name": "   "})
        db.commit()
    url = f"{world['p']}/requirements/{created['id']}"
    read = client.get(url, headers=h)
    assert read.status_code == 200 and read.json()["name"] == "   "
    assert client.get(world["p"] + "/requirements", headers=h).status_code == 200
    edit = {k: read.json().get(k) for k in ("name", "reasoning", "clarification", "description", "status", "target_stage_id", "level", "version")}
    refused = client.put(url, json={**edit, "change_note": "n"}, headers=h)
    assert refused.status_code == 422 and "Name must not be blank." in refused.json()["message"]


def test_a_csv_import_reports_a_name_the_payload_refuses_as_a_row_error(world):
    """The risk table builds the endpoint's payload from the cells, so the payload's refusal is a row error."""
    client, h = world["client"], world["h"]
    response = client.post(
        world["p"] + "/records/risk/import", data={"apply": "true"}, headers=h,
        files={"file": ("r.csv", f"code,title\n,{'x' * 301}\n,Good\n".encode(), "text/csv")},
    )
    assert response.status_code == 200, response.text
    rows = response.json()["rows"]
    assert "Title can have at most 300 characters." in str(rows[0]) and rows[1]["action"] == "create"
