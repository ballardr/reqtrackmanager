"""
Cross-project traceability: rules counting links into parent and child projects, the per-requirement project limit, whose
access decides what a screen counts and the mark that a link was left out for it (checks count everything), the parent's
view over its children through `project_scope`, the organisation's counting setting with its bundle entry, and that the
part never changes how links are made.
"""

from __future__ import annotations

import io
import json
import uuid
import zipfile

from sqlalchemy import event, select

from app.database import SessionLocal, engine
from app.models.audit import AuditEvent
from app.models.project import Project
from app.modules.traceability import bundle, cross_project, health, rule_tree, rules
from app.modules.traceability.models import GovernanceHealthSnapshot, GovernanceTraceabilityRule
from app.modules.traceability.tests.test_governance_baseline_policy import _set_project, _settings
from app.modules.traceability.tests.test_traceability_rules import (
    Scenario,
    _add_rule,
    _body,
    _group,
    _leaf,
    _member,
    _rules,
)
from tests.conftest import auth_headers, create_org_user, login
from tests.db_helpers import must_get
from tests.link_world import REQ

ORG = "/api/v1/orgs/{org}/modules/traceability"
PROJECT = "/api/v1/projects/{project}/modules/traceability"
CHECK = "traceability:traceability_rules"
PARENT, CHILD, THIS = rule_tree.PARENT_PROJECT, rule_tree.CHILD_PROJECT, rule_tree.THIS_PROJECT


class Nest:
    """A programme project with a sub-project, a business requirement above, a stakeholder requirement below linked to it,
    and a second stakeholder requirement below linked to nothing."""

    def __init__(self, client, admin_token, name: str) -> None:
        self.client = client
        self.scenario = Scenario(client, admin_token, name)
        self.world = self.scenario.world
        self.token = self.world.token
        self.org_id = self.world.org["id"]
        self.parent = self.world.project("Programme")
        self.child = self.world.project("Subsystem", parent=self.parent)
        self.business = self.scenario.requirement("Business Requirement", "Business", self.parent)
        self.linked = self.scenario.requirement("Stakeholder Requirement", "Linked", self.child)
        self.lonely = self.scenario.requirement("Stakeholder Requirement", "Lonely", self.child)
        self.link_id = self.link(self.linked, self.child, self.business, self.parent)

    def link(self, source, source_project, target, target_project) -> uuid.UUID:
        return self.world.link(
            (REQ, source), (REQ, target), self.scenario.derives,
            source_project_id=uuid.UUID(source_project["id"]), target_project_id=uuid.UUID(target_project["id"]),
        )

    def rule(self, project=None, *, level="warning", name="Derives from business", requires=None, subtype="Stakeholder Requirement") -> dict:
        return _add_rule(self.client, self.token, (project or self.child)["id"], _body(
            name, subtype=subtype, level=level, requires=requires or _leaf(subtype="Business Requirement"),
        ))

    def status(self, record_id, project=None, token=None) -> dict:
        resp = self.client.get(
            PROJECT.format(project=(project or self.child)["id"]) + f"/status/requirement/{record_id}",
            headers=auth_headers(token or self.token),
        )
        assert resp.status_code == 200, resp.text
        return resp.json()

    def statuses(self, project=None, token=None, scope=None) -> dict:
        resp = self.client.get(
            PROJECT.format(project=(project or self.child)["id"]) + "/status/requirement",
            params={} if scope is None else {"project_scope": scope}, headers=auth_headers(token or self.token),
        )
        assert resp.status_code == 200, resp.text
        return resp.json()

    def evaluation(self, rule, project=None, token=None, scope=None) -> dict:
        resp = self.client.get(
            PROJECT.format(project=(project or self.child)["id"]) + f"/rules/{rule['id']}/evaluation",
            params={} if scope is None else {"project_scope": scope}, headers=auth_headers(token or self.token),
        )
        assert resp.status_code == 200, resp.text
        return resp.json()

    def part(self, project, enabled: bool, key: str = "cross_project_traceability") -> None:
        resp = self.client.put(
            f"/api/v1/projects/{project['id']}/modules/traceability/subcomponents/{key}",
            json={"enabled": enabled}, headers=auth_headers(self.token),
        )
        assert resp.status_code == 200, resp.text

    def counting(self, value: str, status: int = 200, token=None) -> None:
        resp = self.client.put(
            ORG.format(org=self.org_id) + "/cross-project-settings", json={"counting": value},
            headers=auth_headers(token or self.token),
        )
        assert resp.status_code == status, resp.text

    def member(self, project, role: str = "stakeholder") -> str:
        """A member of one project only."""
        return _member(self.client, self.token, self.org_id, project["id"], role)


# --- the tree ------------------------------------------------------------------------------------


def test_a_link_leaf_stores_its_project_limit_only_when_it_is_narrower():
    parsed = rule_tree.parse_requires(_leaf(projects=[CHILD, PARENT, PARENT]))
    assert rule_tree.to_json(parsed)["projects"] == [PARENT, CHILD]
    for unlimited in (None, [THIS, PARENT, CHILD]):
        assert "projects" not in rule_tree.to_json(rule_tree.parse_requires(_leaf(projects=unlimited)))


def test_an_unknown_or_empty_project_limit_is_refused(client, admin_token):
    nest = Nest(client, admin_token, "Limit Validation Org")
    for bad in ([], ["sibling_project"]):
        _add_rule(client, nest.token, nest.child["id"], _body("Bad", requires=_leaf(projects=bad)), status=422)


def test_a_tree_needs_another_project_only_when_no_branch_can_hold_without_one():
    def needs(document) -> bool:
        return rule_tree.needs_cross_project(rule_tree.parse_requires(document))

    assert needs(_leaf(projects=[PARENT]))
    assert needs(_group("all", _leaf(projects=[CHILD]), _leaf()))
    assert not needs(_group("any", _leaf(projects=[PARENT]), _leaf()))
    assert not needs(_leaf(projects=[THIS, PARENT]))
    assert not needs(_leaf(projects=[PARENT], min=0, max=0))


# --- counting ------------------------------------------------------------------------------------


def test_a_link_into_a_parent_or_child_project_satisfies_a_rule_from_either_end(client, admin_token):
    nest = Nest(client, admin_token, "Both Ends Org")
    down = nest.rule()
    refined = _add_rule(client, nest.token, nest.parent["id"], _body(
        "Refined below", subtype="Business Requirement", requires=_leaf(subtype="Stakeholder Requirement", direction="incoming"),
    ))

    assert nest.status(nest.linked)["status"] == "complete"
    assert nest.status(nest.lonely)["status"] == "incomplete"
    assert nest.status(nest.business, nest.parent)["status"] == "complete"
    found = nest.evaluation(down)
    assert (found["in_scope"], found["satisfied"], found["unsatisfied"]) == (2, 1, 1)
    assert found["cross_project_counting"] == "viewer"
    assert nest.evaluation(refined, nest.parent)["satisfied"] == 1


def test_with_the_part_off_only_the_projects_own_links_count_and_links_are_still_made(client, admin_token):
    nest = Nest(client, admin_token, "Part Off Org")
    rule = nest.rule()
    nest.part(nest.child, False)

    out = nest.status(nest.linked)
    assert (out["status"], out["cross_project_counting"]) == ("incomplete", None)
    assert nest.evaluation(rule)["satisfied"] == 0
    types = nest.world.link_types_by_name()
    made = nest.world.generic_link(
        nest.child, (REQ, nest.lonely), types["Derives from"]["id"], (REQ, nest.business), other_project=nest.parent,
    )
    assert made.status_code == 201, made.text


def test_a_requirement_may_be_limited_to_where_the_other_record_is(client, admin_token):
    nest = Nest(client, admin_token, "Reach Org")
    from_parent = nest.rule(name="From parent", requires=_leaf(subtype="Business Requirement", projects=[PARENT]))
    from_here = nest.rule(name="From here", requires=_leaf(subtype="Business Requirement", projects=[THIS]))
    from_below = nest.rule(name="From below", requires=_leaf(subtype="Business Requirement", projects=[CHILD]))

    assert nest.evaluation(from_parent)["satisfied"] == 1
    assert nest.evaluation(from_here)["satisfied"] == 0
    assert nest.evaluation(from_below)["satisfied"] == 0
    assert nest.evaluation(from_parent)["leaves"][0]["label"] == "Links to Requirement (Business Requirement) in a parent project"
    hierarchy = client.get(
        PROJECT.format(project=nest.child["id"]) + "/rules/hierarchy", headers=auth_headers(nest.token),
    ).json()
    assert {e["rule_name"]: e["projects"] for e in hierarchy["edges"]} == {
        "From parent": [PARENT], "From here": [THIS], "From below": [CHILD],
    }


def test_a_rule_that_needs_another_project_is_reported_not_failed_while_the_part_is_off(client, admin_token):
    nest = Nest(client, admin_token, "Needs Part Org")
    nest.rule(name="From parent", level="required", requires=_leaf(subtype="Business Requirement", projects=[PARENT]))
    _set_project(client, nest.token, nest.child["id"], _settings(checks=[CHECK], stage=False, manual=True))
    nest.part(nest.child, False)

    listed = next(r for r in _rules(client, nest.token, nest.child["id"]) if r["name"] == "From parent")
    assert (listed["enforced_at"], listed["not_enforced_reason"]) == ([], "cross_project_off")
    assert any("cross-project traceability is off" in p for p in listed["problems"])
    assert nest.statuses()["unevaluated_rules"] == ["From parent"]
    taken = client.post(f"/api/v1/projects/{nest.child['id']}/baselines", json={"label": "B"}, headers=auth_headers(nest.token))
    assert taken.status_code == 201, taken.text

    nest.part(nest.child, True)
    refused = client.post(f"/api/v1/projects/{nest.child['id']}/baselines", json={"label": "C"}, headers=auth_headers(nest.token))
    assert refused.status_code == 409, refused.text
    assert len(refused.json()["detail"]["failures"]) == 1


def test_a_link_between_projects_no_longer_nested_stops_counting(client, admin_token):
    nest = Nest(client, admin_token, "Detach Org")
    nest.rule()
    assert nest.status(nest.linked)["status"] == "complete"
    with SessionLocal() as db:
        row = db.get(Project, uuid.UUID(nest.child["id"]))
        assert row is not None
        row.parent_project_id = None
        db.commit()
    assert nest.status(nest.linked)["status"] == "incomplete"


# --- whose access decides ------------------------------------------------------------------------


def test_a_screen_counts_what_the_viewer_can_open_unless_the_organisation_counts_everything(client, admin_token):
    nest = Nest(client, admin_token, "Viewer Org")
    rule = nest.rule()
    outsider = nest.member(nest.child)

    assert nest.status(nest.linked)["status"] == "complete"
    seen = nest.status(nest.linked, token=outsider)
    assert (seen["status"], seen["cross_project_counting"]) == ("incomplete", "viewer")
    assert seen["rules"][0]["leaves"][0]["count"] == 0
    assert nest.evaluation(rule, token=outsider)["satisfied"] == 0

    nest.counting("everyone")
    now = nest.status(nest.linked, token=outsider)
    assert (now["status"], now["cross_project_counting"]) == ("complete", "everyone")
    assert str(nest.business) not in json.dumps(now)
    assert nest.evaluation(rule, token=outsider)["satisfied"] == 1


def _coverage(nest: Nest, token: str) -> dict:
    """The child project's coverage as the holder of `token` sees it."""
    found = nest.client.get(PROJECT.format(project=nest.child["id"]) + "/coverage", headers=auth_headers(token))
    assert found.status_code == 200, found.text
    return found.json()


def test_every_status_screen_says_when_a_link_is_left_out_for_the_viewers_access_and_names_nothing(client, admin_token):
    nest = Nest(client, admin_token, "Left Out Org")
    rule = nest.rule()
    outsider = nest.member(nest.child)

    def flags(token: str) -> list[bool]:
        answers = [nest.status(nest.linked, token=token), nest.statuses(token=token), nest.evaluation(rule, token=token), _coverage(nest, token)]
        for answer in answers:
            if token == outsider:
                text = json.dumps(answer)
                assert not [secret for secret in (str(nest.business), nest.parent["id"], nest.parent["name"]) if secret in text]
            assert isinstance(answer["links_left_out"], bool)
        return [answer["links_left_out"] for answer in answers]

    assert flags(nest.token) == [False] * 4
    assert flags(outsider) == [True] * 4
    # A record with no such link is not marked, although the viewer cannot open the parent project.
    assert nest.status(nest.lonely, token=outsider)["links_left_out"] is False

    nest.counting("everyone")
    assert flags(outsider) == [False] * 4


def test_a_link_the_rule_does_not_ask_for_is_not_reported_as_left_out(client, admin_token):
    nest = Nest(client, admin_token, "Not Asked Org")
    nest.rule(requires=_leaf(subtype="Business Requirement", projects=[THIS]))
    assert nest.status(nest.linked, token=nest.member(nest.child))["links_left_out"] is False


def test_with_cross_project_traceability_off_no_link_is_reported_as_left_out(client, admin_token):
    nest = Nest(client, admin_token, "Left Out Off Org")
    nest.rule()
    nest.part(nest.child, False)
    outsider = nest.member(nest.child)
    assert nest.status(nest.linked, token=outsider)["links_left_out"] is False


def test_a_screen_needs_the_view_permission_on_the_far_record_type(client, admin_token, monkeypatch):
    nest = Nest(client, admin_token, "Far View Org")
    nest.rule()
    monkeypatch.setattr(cross_project, "permission_satisfied", lambda held, wanted: False)
    assert nest.status(nest.linked)["status"] == "incomplete"


def test_a_check_counts_every_link_whoever_takes_it(client, admin_token):
    nest = Nest(client, admin_token, "Check Everything Org")
    nest.rule(level="required")
    _set_project(client, nest.token, nest.child["id"], _settings(checks=[CHECK], stage=False, approvals="manual"))
    outsider = nest.member(nest.child, "project_manager")
    assert nest.status(nest.linked, token=outsider)["status"] == "incomplete"

    def approve(record_id):
        return client.post(
            f"/api/v1/projects/{nest.child['id']}/requirements/{record_id}/approve", json={}, headers=auth_headers(outsider),
        )

    assert approve(nest.linked).status_code == 200
    refused = approve(nest.lonely)
    assert refused.status_code == 409, refused.text


# --- the parent's view ---------------------------------------------------------------------------


def test_a_widened_status_page_by_code_lists_one_project_after_another(client, admin_token):
    nest = Nest(client, admin_token, "Cross Paging Org")
    nest.rule()

    def page(**params) -> dict:
        response = client.get(
            PROJECT.format(project=nest.parent["id"]) + "/status/requirement",
            params={"project_scope": "children", **params}, headers=auth_headers(nest.token),
        )
        assert response.status_code == 200, response.text
        return response.json()

    everything = page()
    assert everything["total"] == 3
    # The request project's records first, then each other project's, each in code order.
    assert [r["from_project_id"] for r in everything["records"]] == [None, nest.child["id"], nest.child["id"]]
    child_codes = [r["code"] for r in everything["records"][1:]]
    assert child_codes == sorted(child_codes)
    first = page(limit=1)
    assert first["total"] == 3 and [r["record_id"] for r in first["records"]] == [str(nest.business)]
    backwards = [r["record_id"] for r in page(order="desc")["records"]]
    assert backwards == [r["record_id"] for r in everything["records"]][::-1]


def test_a_parents_status_widens_to_the_children_it_can_open_each_judged_by_its_own_rules(client, admin_token):
    nest = Nest(client, admin_token, "Scope Org")
    child_rule = nest.rule()
    _add_rule(client, nest.token, nest.parent["id"], _body(
        "Parent rule", subtype="Business Requirement", requires=_leaf(subtype="Stakeholder Requirement", direction="incoming"),
    ))
    own = nest.statuses(nest.parent)
    assert [r["record_id"] for r in own["records"]] == [str(nest.business)]

    wide = nest.statuses(nest.parent, scope="children")
    by_id = {r["record_id"]: r for r in wide["records"]}
    assert set(by_id) == {str(nest.business), str(nest.linked), str(nest.lonely)}
    assert by_id[str(nest.business)]["from_project_id"] is None
    assert by_id[str(nest.linked)]["from_project_id"] == nest.child["id"]
    assert (by_id[str(nest.linked)]["status"], by_id[str(nest.lonely)]["status"]) == ("complete", "incomplete")

    up = nest.statuses(nest.child, scope="parents")
    assert {r["record_id"] for r in up["records"]} == {str(nest.business), str(nest.linked), str(nest.lonely)}
    assert nest.evaluation(child_rule, scope="parents")["satisfied"] == 1

    outsider = nest.member(nest.parent)
    assert [r["record_id"] for r in nest.statuses(nest.parent, token=outsider, scope="children")["records"]] == [str(nest.business)]

    nest.part(nest.child, False, "traceability_rules")
    assert [r["record_id"] for r in nest.statuses(nest.parent, scope="children")["records"]] == [str(nest.business)]


def test_a_rules_counts_add_up_the_projects_of_the_scope_that_hold_it(client, admin_token):
    nest = Nest(client, admin_token, "Scope Count Org")
    # The child has no rule of its own, so it follows the parent's.
    rule = nest.rule(nest.parent, name="Shared")
    own = nest.evaluation(rule, nest.parent)
    assert (own["in_scope"], [p["project_id"] for p in own["projects"]]) == (0, [nest.parent["id"]])

    wide = nest.evaluation(rule, nest.parent, scope="children")
    assert (wide["in_scope"], wide["satisfied"], wide["unsatisfied"]) == (2, 1, 1)
    assert [(p["project_id"], p["in_scope"], p["from_project_id"]) for p in wide["projects"]] == [
        (nest.parent["id"], 0, None), (nest.child["id"], 2, nest.child["id"]),
    ]
    assert (wide["leaves"][0]["met"], wide["leaves"][0]["unmet"]) == (1, 1)

    nest.rule(name="Own rule")  # now the child follows no rule of the parent's
    assert [p["project_id"] for p in nest.evaluation(rule, nest.parent, scope="children")["projects"]] == [nest.parent["id"]]


# --- the organisation's setting ------------------------------------------------------------------


def test_the_counting_setting_defaults_to_the_viewer_is_gated_and_audited(client, admin_token):
    nest = Nest(client, admin_token, "Setting Org")
    url = ORG.format(org=nest.org_id) + "/cross-project-settings"
    assert client.get(url, headers=auth_headers(nest.token)).json() == {"counting": "viewer"}
    create_org_user(client, nest.token, nest.org_id, "cross_setting_member@example.com")
    member = login(client, "cross_setting_member@example.com", "Password123!")
    assert client.get(url, headers=auth_headers(member)).status_code == 403
    nest.counting("everyone", status=403, token=member)
    nest.counting("sometimes", status=422)
    nest.counting("everyone")
    assert client.get(url, headers=auth_headers(nest.token)).json() == {"counting": "everyone"}
    with SessionLocal() as db:
        events = db.scalars(select(AuditEvent).where(
            AuditEvent.entity_type == "governance_cross_project_setting", AuditEvent.entity_id == nest.org_id,
        ).order_by(AuditEvent.created_at, AuditEvent.id)).all()
        assert [(e.action, e.detail) for e in events] == [("updated", {"before": None, "after": {"counting": "everyone"}})]

    off = client.put(
        ORG.format(org=nest.org_id) + "/subcomponents/cross_project_traceability", json={"enabled": False},
        headers=auth_headers(nest.token),
    )
    assert off.status_code == 200, off.text
    assert client.get(url, headers=auth_headers(nest.token)).status_code == 404


def test_the_counting_setting_travels_in_the_organisation_bundle_and_never_overrides(client, admin_token):
    nest = Nest(client, admin_token, "Setting Bundle Org")
    nest.counting("everyone")
    exported = client.get(f"/api/v1/orgs/{nest.org_id}/export", headers=auth_headers(nest.token))
    assert exported.status_code == 200, exported.text
    data = json.loads(zipfile.ZipFile(io.BytesIO(exported.content)).read("org.json"))
    assert data[bundle.CROSS_PROJECT_KEY] == {"counting": "everyone"}

    imported = client.post(
        "/api/v1/orgs/import", data={"name": f"Copy {uuid.uuid4().hex[:6]}"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(admin_token),
    )
    assert imported.status_code == 201, imported.text
    body = imported.json()
    copy_id = body["organization"]["id"]
    assert any("every parent and child project for everyone" in w for w in body["warnings"])
    with SessionLocal() as db:
        assert cross_project.counting_mode(db, uuid.UUID(copy_id)) == "everyone"


def test_a_project_bundle_keeps_a_rules_project_limit(client, admin_token):
    nest = Nest(client, admin_token, "Rule Reach Bundle Org")
    nest.rule(requires=_leaf(subtype="Business Requirement", projects=[PARENT]))
    exported = client.get(f"/api/v1/projects/{nest.child['id']}/export", headers=auth_headers(nest.token))
    assert exported.status_code == 200, exported.text
    imported = client.post(
        "/api/v1/projects/import", data={"organization_id": nest.org_id, "name": "Reach Copy"},
        files={"file": ("bundle.zip", exported.content, "application/zip")}, headers=auth_headers(nest.token),
    )
    assert imported.status_code == 201, imported.text
    copied = _rules(client, nest.token, imported.json()["project"]["id"])
    assert [r["requires"]["projects"] for r in copied] == [[PARENT]]


# --- Health and cost -----------------------------------------------------------------------------


def test_a_change_in_a_linked_project_makes_a_snapshot_stale(client, admin_token):
    nest = Nest(client, admin_token, "Stale Across Org")

    def stale() -> bool:
        with SessionLocal() as db:
            project = must_get(db, Project, uuid.UUID(nest.child["id"]))
            snapshot = db.scalar(select(GovernanceHealthSnapshot).where(GovernanceHealthSnapshot.project_id == project.id))
            assert snapshot is not None
            return health.is_stale(db, project, snapshot)

    put = client.put(
        PROJECT.format(project=nest.child["id"]) + "/health/settings",
        json={"mode": "snapshot_on_change", "interval_hours": None, "checks_runner_id": None}, headers=auth_headers(nest.token),
    )
    assert put.status_code == 200, put.text
    assert client.get(PROJECT.format(project=nest.child["id"]) + "/health", headers=auth_headers(nest.token)).status_code == 200
    assert not stale()
    archived = client.delete(
        f"/api/v1/projects/{nest.parent['id']}/requirements/{nest.business}", headers=auth_headers(nest.token),
    )
    assert archived.status_code in (200, 204), archived.text
    assert stale()


def test_the_statements_of_a_cross_project_evaluation_do_not_depend_on_the_records(client, admin_token):
    nest = Nest(client, admin_token, "Cross Flat Org")
    rule = nest.rule()
    viewer = nest.world.user_id

    def statements() -> int:
        seen: list[str] = []

        def listener(conn, cursor, statement, *args) -> None:
            seen.append(statement)

        with SessionLocal() as db:
            row = db.get(GovernanceTraceabilityRule, uuid.UUID(rule["id"]))
            project = db.get(Project, uuid.UUID(nest.child["id"]))
            assert row is not None and project is not None
            event.listen(engine, "before_cursor_execute", listener)
            try:
                rules.evaluate(db, project, row, view=cross_project.view_for(db, project, viewer))
            finally:
                event.remove(engine, "before_cursor_execute", listener)
        return len(seen)

    def add(count: int) -> None:
        for _ in range(count):
            source = nest.scenario.requirement("Stakeholder Requirement", f"S{uuid.uuid4().hex[:6]}", nest.child)
            target = nest.scenario.requirement("Business Requirement", f"B{uuid.uuid4().hex[:6]}", nest.parent)
            nest.link(source, nest.child, target, nest.parent)

    add(2)
    few = statements()
    add(10)
    assert statements() == few
