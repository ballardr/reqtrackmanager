"""Tests for hierarchical (parent/child) projects: cycle prevention,
cross-org rejection, forward-inheritance modes (MIRROR_ALL/MIRROR_ROLE/
MEMBER_ONLY, chain-breaking), the member-source (reverse) mechanism and its
authorization asymmetry, C-U-08 interaction, and the `parent_required`
bypass guard — see docs/decisions.md's "Hierarchical projects" entry for the
full design and the security corrections made during planning that these
tests specifically pin down."""

from uuid import UUID

from sqlalchemy import select

from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.enums import ProjectRole
from app.models.project import UserProjectRole
from app.services.rbac import get_project_users_by_role
from tests.conftest import auth_headers, create_org_admin_in, create_org_user, create_project, login


def _set_parent(client, token, project_id, **kwargs):
    return client.patch(f"/api/v1/projects/{project_id}", json=kwargs, headers=auth_headers(token))


def _assign_role(client, token, project_id, user_id, role):
    return client.post(
        f"/api/v1/projects/{project_id}/roles", json={"user_id": user_id, "role": role}, headers=auth_headers(token)
    )


def _revoke_role(client, token, project_id, user_id, role):
    return client.delete(f"/api/v1/projects/{project_id}/roles/{user_id}/{role}", headers=auth_headers(token))


# --- Cycle prevention / cross-org --------------------------------------------


def test_project_cannot_be_its_own_parent(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Self Parent", can_be_parent=True)
    resp = _set_parent(client, admin_token, project["id"], parent_project_id=project["id"])
    assert resp.status_code == 400


def test_deep_cycle_is_rejected(client, admin_token, org_id):
    a = create_project(client, admin_token, org_id, "Cycle A", can_be_parent=True)
    b = create_project(client, admin_token, org_id, "Cycle B", parent_project_id=a["id"], can_be_parent=True)
    c = create_project(client, admin_token, org_id, "Cycle C", parent_project_id=b["id"], can_be_parent=True)
    resp = _set_parent(client, admin_token, a["id"], parent_project_id=c["id"])
    assert resp.status_code == 400


def test_cannot_parent_project_from_another_organization(client, admin_token, org_id):
    other_org, other_admin_token = create_org_admin_in(client, admin_token, "Hierarchy Other Org")
    other_project = create_project(client, other_admin_token, other_org["id"], "Foreign Parent")
    my_project = create_project(client, admin_token, org_id, "My Project")

    resp = _set_parent(client, admin_token, my_project["id"], parent_project_id=other_project["id"])
    assert resp.status_code in (400, 403)


def test_attach_requires_managing_the_target_parent_not_just_viewing_it(client, admin_token, org_id):
    """A caller who can view but not manage the intended parent must not be
    able to attach a project to it (decision 12)."""
    parent = create_project(client, admin_token, org_id, "Unmanaged Parent")
    viewer_id = create_org_user(client, admin_token, org_id, "hier_viewer@example.com", role="member")
    assert _assign_role(client, admin_token, parent["id"], viewer_id, "stakeholder").status_code == 204
    other_project = create_project(client, admin_token, org_id, "Other Project")
    assert _assign_role(client, admin_token, other_project["id"], viewer_id, "project_manager").status_code == 204

    viewer_token = login(client, "hier_viewer@example.com", "Password123!")
    resp = _set_parent(client, viewer_token, other_project["id"], parent_project_id=parent["id"])
    assert resp.status_code == 403


# --- can_be_parent eligibility gate -------------------------------------------


def test_cannot_create_a_child_under_a_parent_that_has_not_opted_in(client, admin_token, org_id):
    """`can_be_parent` defaults to False — a project isn't eligible to be a
    parent just because the caller manages it (requested directly: the
    "Parent project" field was showing up with nothing eligible to select,
    and any managed project could be attached to sight-unseen)."""
    parent = create_project(client, admin_token, org_id, "Not Yet Eligible Parent")
    resp = client.post(
        "/api/v1/projects",
        json={"organization_id": org_id, "name": "Should Fail", "summary": "", "parent_project_id": parent["id"]},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 400


def test_cannot_reparent_onto_a_parent_that_has_not_opted_in(client, admin_token, org_id):
    parent = create_project(client, admin_token, org_id, "Reparent Not Eligible")
    other_project = create_project(client, admin_token, org_id, "Reparent Source")
    resp = _set_parent(client, admin_token, other_project["id"], parent_project_id=parent["id"])
    assert resp.status_code == 400


def test_can_be_parent_can_be_enabled_after_creation_then_used(client, admin_token, org_id):
    parent = create_project(client, admin_token, org_id, "Opt In Later Parent")
    assert _set_parent(client, admin_token, parent["id"], can_be_parent=True).status_code == 200
    child = create_project(client, admin_token, org_id, "Opt In Later Child", parent_project_id=parent["id"])
    assert child["parent_project_id"] == parent["id"]


def test_can_be_parent_is_reported_correctly_by_list_projects_and_children(client, admin_token, org_id):
    """Regression test: `GET /projects` and `GET /{id}/children` both build
    `ProjectListItemOut` field-by-field rather than via `model_validate`, so
    a field added to the schema without also being added to those explicit
    constructor calls silently falls back to the schema's own default
    (`can_be_parent: bool = False`) instead of erroring — found via this
    branch's own Playwright verification, where every project reported
    `can_be_parent: false` through these two endpoints regardless of its
    real value in the database (confirmed directly via the DB), while
    `GET /{id}` — built via `ProjectOut.model_validate` — reported it
    correctly the whole time."""
    grandparent = create_project(client, admin_token, org_id, "Reporting Grandparent", can_be_parent=True)
    parent = create_project(
        client, admin_token, org_id, "Reporting Parent", parent_project_id=grandparent["id"], can_be_parent=True,
    )

    listed = {p["id"]: p for p in client.get(f"/api/v1/projects?organization_id={org_id}", headers=auth_headers(admin_token)).json()}
    assert listed[grandparent["id"]]["can_be_parent"] is True
    assert listed[parent["id"]]["can_be_parent"] is True

    children = client.get(f"/api/v1/projects/{grandparent['id']}/children", headers=auth_headers(admin_token)).json()
    assert next(c for c in children if c["id"] == parent["id"])["can_be_parent"] is True


def test_disabling_can_be_parent_does_not_detach_existing_children(client, admin_token, org_id):
    """Same "changes apply going forward, not retroactively" principle
    role_inheritance_mode already follows — turning eligibility back off
    must not silently sever an already-established relationship."""
    parent = create_project(client, admin_token, org_id, "Revoke Eligibility Parent", can_be_parent=True)
    child = create_project(client, admin_token, org_id, "Revoke Eligibility Child", parent_project_id=parent["id"])

    assert _set_parent(client, admin_token, parent["id"], can_be_parent=False).status_code == 200
    still_attached = client.get(f"/api/v1/projects/{child['id']}", headers=auth_headers(admin_token)).json()
    assert still_attached["parent_project_id"] == parent["id"]

    # But a *new* attachment attempt is now blocked.
    other_project = create_project(client, admin_token, org_id, "Revoke Eligibility Other")
    resp = _set_parent(client, admin_token, other_project["id"], parent_project_id=parent["id"])
    assert resp.status_code == 400


# --- Forward inheritance modes -----------------------------------------------


def test_mirror_all_mirrors_every_role(client, admin_token, org_id):
    parent = create_project(client, admin_token, org_id, "MirrorAll Parent", can_be_parent=True)
    stakeholder_id = create_org_user(client, admin_token, org_id, "mirror_all_sh@example.com", role="member")
    assert _assign_role(client, admin_token, parent["id"], stakeholder_id, "stakeholder").status_code == 204

    child = create_project(
        client, admin_token, org_id, "MirrorAll Child",
        parent_project_id=parent["id"], role_inheritance_mode="mirror_all",
    )

    token = login(client, "mirror_all_sh@example.com", "Password123!")
    resp = client.get(f"/api/v1/projects/{child['id']}", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text


def test_mirror_role_only_mirrors_the_filtered_role(client, admin_token, org_id):
    parent = create_project(client, admin_token, org_id, "MirrorRole Parent", can_be_parent=True)
    pm_id = create_org_user(client, admin_token, org_id, "mirror_role_pm@example.com", role="member")
    sh_id = create_org_user(client, admin_token, org_id, "mirror_role_sh@example.com", role="member")
    assert _assign_role(client, admin_token, parent["id"], pm_id, "project_manager").status_code == 204
    assert _assign_role(client, admin_token, parent["id"], sh_id, "stakeholder").status_code == 204

    child = create_project(
        client, admin_token, org_id, "MirrorRole Child",
        parent_project_id=parent["id"], role_inheritance_mode="mirror_role",
        role_inheritance_filter_role="project_manager",
    )

    pm_token = login(client, "mirror_role_pm@example.com", "Password123!")
    assert client.get(f"/api/v1/projects/{child['id']}", headers=auth_headers(pm_token)).status_code == 200

    sh_token = login(client, "mirror_role_sh@example.com", "Password123!")
    assert client.get(f"/api/v1/projects/{child['id']}", headers=auth_headers(sh_token)).status_code == 403


def test_member_only_grants_baseline_regardless_of_parent_role(client, admin_token, org_id):
    parent = create_project(client, admin_token, org_id, "MemberOnly Parent", can_be_parent=True)
    pm_id = create_org_user(client, admin_token, org_id, "member_only_pm@example.com", role="member")
    assert _assign_role(client, admin_token, parent["id"], pm_id, "project_manager").status_code == 204

    child = create_project(
        client, admin_token, org_id, "MemberOnly Child",
        parent_project_id=parent["id"], role_inheritance_mode="member_only",
    )

    token = login(client, "member_only_pm@example.com", "Password123!")
    assert client.get(f"/api/v1/projects/{child['id']}", headers=auth_headers(token)).status_code == 200
    # Baseline MEMBER only — updating child settings requires manage rights,
    # which a MEMBER_ONLY-derived MEMBER role must not confer.
    resp = client.patch(f"/api/v1/projects/{child['id']}", json={"summary": "nope"}, headers=auth_headers(token))
    assert resp.status_code == 403


def test_chain_breaks_at_first_none_ancestor(client, admin_token, org_id):
    """grandparent -> parent (mode=none) -> child (mode=mirror_all): the
    grandparent's manager must NOT reach the child, since the chain breaks
    at the parent's own NONE mode."""
    grandparent = create_project(client, admin_token, org_id, "Chain Grandparent", can_be_parent=True)
    gp_manager_id = create_org_user(client, admin_token, org_id, "chain_break_gp@example.com", role="member")
    assert _assign_role(client, admin_token, grandparent["id"], gp_manager_id, "project_manager").status_code == 204

    parent = create_project(
        client, admin_token, org_id, "Chain Parent", parent_project_id=grandparent["id"],
        role_inheritance_mode="none", can_be_parent=True,
    )
    child = create_project(
        client, admin_token, org_id, "Chain Child", parent_project_id=parent["id"],
        role_inheritance_mode="mirror_all",
    )

    token = login(client, "chain_break_gp@example.com", "Password123!")
    assert client.get(f"/api/v1/projects/{child['id']}", headers=auth_headers(token)).status_code == 403


# --- C-U-08 --------------------------------------------------------------


def test_cannot_disable_inheritance_when_only_manager_is_inherited(client, admin_token, org_id):
    parent = create_project(client, admin_token, org_id, "CU08 Parent", can_be_parent=True)
    pm_id = create_org_user(client, admin_token, org_id, "cu08_pm@example.com", role="member")
    assert _assign_role(client, admin_token, parent["id"], pm_id, "project_manager").status_code == 204

    child = create_project(
        client, admin_token, org_id, "CU08 Child", parent_project_id=parent["id"],
        role_inheritance_mode="mirror_all",
    )
    # A manually-created project's creator is a manager via a direct
    # PROJECT_MANAGER UserProjectRole (C-U-10); revoking it leaves child with
    # no direct managers of its own. admin_token remains an inherited manager
    # of child through their direct manager role on parent.
    creator_id = _get_project_creator_id(client, admin_token)
    revoke = client.delete(
        f"/api/v1/projects/{child['id']}/roles/{creator_id}/project_manager",
        headers=auth_headers(admin_token),
    )
    assert revoke.status_code == 204, revoke.text

    # Now switching child's mode away from mirror_all would leave it with
    # zero effective managers (its only ones were inherited) — blocked.
    resp = _set_parent(client, admin_token, child["id"], role_inheritance_mode="none")
    assert resp.status_code == 400


def test_cu08_unaffected_by_switching_to_member_only(client, admin_token, org_id):
    parent = create_project(client, admin_token, org_id, "CU08 MemberOnly Parent", can_be_parent=True)
    child = create_project(
        client, admin_token, org_id, "CU08 MemberOnly Child", parent_project_id=parent["id"],
        role_inheritance_mode="mirror_all",
    )
    # admin is child's own direct manager regardless of inheritance, so
    # switching away from a manager-contributing mode is always safe here.
    resp = _set_parent(client, admin_token, child["id"], role_inheritance_mode="member_only")
    assert resp.status_code == 200, resp.text


def _get_project_creator_id(client, admin_token):
    resp = client.get("/api/v1/auth/me", headers=auth_headers(admin_token))
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


# --- Member-source mechanism -------------------------------------------------


def test_member_source_grants_baseline_member_on_the_parent(client, admin_token, org_id):
    parent = create_project(client, admin_token, org_id, "MemberSource Parent", can_be_parent=True)
    child = create_project(client, admin_token, org_id, "MemberSource Child", parent_project_id=parent["id"])
    child_only_user = create_org_user(client, admin_token, org_id, "member_source_child_user@example.com", role="member")
    assert _assign_role(client, admin_token, child["id"], child_only_user, "stakeholder").status_code == 204

    add = client.post(
        f"/api/v1/projects/{parent['id']}/member-sources",
        json={"source_project_id": child["id"]}, headers=auth_headers(admin_token),
    )
    assert add.status_code == 201, add.text

    token = login(client, "member_source_child_user@example.com", "Password123!")
    resp = client.get(f"/api/v1/projects/{parent['id']}", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    # Baseline only — must not be able to manage the parent.
    manage_resp = client.patch(f"/api/v1/projects/{parent['id']}", json={"summary": "nope"}, headers=auth_headers(token))
    assert manage_resp.status_code == 403


def test_member_source_does_not_leak_org_wide_visibility_as_membership(client, admin_token, org_id):
    """Regression test for a real RBAC-escalation bug found in this
    branch's own hardening pass: `_has_member_source_access` used to check
    `_direct_effective_project_roles` (which includes the `ORG_WIDE`
    baseline grant) instead of `_direct_project_member_ids` (which
    deliberately excludes it, per that helper's own docstring). Listing an
    `ORG_WIDE`-visible child as a member source used to grant every user in
    the organisation real `MEMBER` access to the parent — not just a read
    grant on the child, but actual access to a potentially far more
    sensitive parent — regardless of whether they held any concrete role on
    the child at all."""
    parent = create_project(client, admin_token, org_id, "MS OrgWide Parent", can_be_parent=True)
    child = create_project(client, admin_token, org_id, "MS OrgWide Child", parent_project_id=parent["id"])
    assert _set_parent(client, admin_token, child["id"], visibility="org_wide").status_code == 200
    assert client.post(
        f"/api/v1/projects/{parent['id']}/member-sources",
        json={"source_project_id": child["id"]}, headers=auth_headers(admin_token),
    ).status_code == 201

    # A user with no direct/group role on either project, only baseline
    # org membership (which grants ORG_WIDE view of the child alone) must
    # not gain access to the parent through the member-source mechanism.
    create_org_user(client, admin_token, org_id, "ms_org_wide_bystander@example.com", role="member")
    token = login(client, "ms_org_wide_bystander@example.com", "Password123!")
    assert client.get(f"/api/v1/projects/{child['id']}", headers=auth_headers(token)).status_code == 200
    resp = client.get(f"/api/v1/projects/{parent['id']}", headers=auth_headers(token))
    assert resp.status_code == 403, resp.text


def test_member_source_multilevel_requires_both_hops(client, admin_token, org_id):
    grandparent = create_project(client, admin_token, org_id, "MS Grandparent", can_be_parent=True)
    parent = create_project(
        client, admin_token, org_id, "MS Parent", parent_project_id=grandparent["id"], can_be_parent=True,
    )
    child = create_project(client, admin_token, org_id, "MS Child", parent_project_id=parent["id"])
    grandchild_user = create_org_user(client, admin_token, org_id, "ms_grandchild_user@example.com", role="member")
    assert _assign_role(client, admin_token, child["id"], grandchild_user, "stakeholder").status_code == 204

    # Only parent -> child listed so far; grandparent has not listed parent.
    assert client.post(
        f"/api/v1/projects/{parent['id']}/member-sources",
        json={"source_project_id": child["id"]}, headers=auth_headers(admin_token),
    ).status_code == 201

    token = login(client, "ms_grandchild_user@example.com", "Password123!")
    # Reaches parent (one hop) but not grandparent yet (second hop missing).
    assert client.get(f"/api/v1/projects/{parent['id']}", headers=auth_headers(token)).status_code == 200
    assert client.get(f"/api/v1/projects/{grandparent['id']}", headers=auth_headers(token)).status_code == 403

    # Add the second hop.
    assert client.post(
        f"/api/v1/projects/{grandparent['id']}/member-sources",
        json={"source_project_id": parent["id"]}, headers=auth_headers(admin_token),
    ).status_code == 201
    assert client.get(f"/api/v1/projects/{grandparent['id']}", headers=auth_headers(token)).status_code == 200


def test_child_manager_cannot_add_itself_as_a_member_source(client, admin_token, org_id):
    """The key regression test for the caught-and-fixed authorization
    issue: a user who manages a child but holds no role on the parent must
    not be able to add that child to the parent's member-source list —
    only someone who manages the *parent* can."""
    parent = create_project(client, admin_token, org_id, "MS Auth Parent", can_be_parent=True)
    child_manager_id = create_org_user(client, admin_token, org_id, "ms_child_manager@example.com", role="member")
    child = create_project(client, admin_token, org_id, "MS Auth Child", parent_project_id=parent["id"])
    assert _assign_role(client, admin_token, child["id"], child_manager_id, "project_manager").status_code == 204

    token = login(client, "ms_child_manager@example.com", "Password123!")
    resp = client.post(
        f"/api/v1/projects/{parent['id']}/member-sources",
        json={"source_project_id": child["id"]}, headers=auth_headers(token),
    )
    assert resp.status_code == 403


def test_parent_manager_can_add_a_child_with_zero_access_to_it(client, admin_token, org_id):
    """The parent's own manager can add a child as a member source even
    with no role on the child themselves — authorization lives entirely on
    the parent side."""
    parent = create_project(client, admin_token, org_id, "MS Parent Only Auth", can_be_parent=True)
    child = create_project(client, admin_token, org_id, "MS Child No Parent Access")
    # Reparent child under parent (admin manages both here; simulate a
    # parent-only-manager scenario by using a fresh parent-only admin).
    other_admin_id = create_org_user(client, admin_token, org_id, "ms_parent_only_admin@example.com", role="member")
    assert _assign_role(client, admin_token, parent["id"], other_admin_id, "project_manager").status_code == 204
    assert _set_parent(client, admin_token, child["id"], parent_project_id=parent["id"]).status_code == 200

    token = login(client, "ms_parent_only_admin@example.com", "Password123!")
    resp = client.post(
        f"/api/v1/projects/{parent['id']}/member-sources",
        json={"source_project_id": child["id"]}, headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text


def test_member_source_can_be_any_same_org_project_not_just_a_child(client, admin_token, org_id):
    """Member-source is not restricted to a direct child (docs/decisions.md): any project
    in the same organisation is a valid source."""
    receiving = create_project(client, admin_token, org_id, "MS Any-Project Receiving")
    unrelated = create_project(client, admin_token, org_id, "MS Any-Project Unrelated")
    resp = client.post(
        f"/api/v1/projects/{receiving['id']}/member-sources",
        json={"source_project_id": unrelated["id"]}, headers=auth_headers(admin_token),
    )
    assert resp.status_code == 201, resp.text

    unrelated_user = create_org_user(client, admin_token, org_id, "ms_any_project_user@example.com", role="member")
    assert _assign_role(client, admin_token, unrelated["id"], unrelated_user, "stakeholder").status_code == 204
    token = login(client, "ms_any_project_user@example.com", "Password123!")
    assert client.get(f"/api/v1/projects/{receiving['id']}", headers=auth_headers(token)).status_code == 200


def test_member_source_rejects_cross_org_source(client, admin_token, org_id):
    """The generalized constraint is same-organisation, not "any project
    at all" — this is the actual security boundary that replaces the
    removed strict-parent/child requirement."""
    receiving = create_project(client, admin_token, org_id, "MS Cross-Org Receiving")
    _other_org_admin, other_admin_token = create_org_admin_in(client, admin_token, "MS Cross-Org Other Org")
    other_org_project = create_project(client, other_admin_token, _other_org_admin["id"], "MS Cross-Org Source")
    resp = client.post(
        f"/api/v1/projects/{receiving['id']}/member-sources",
        json={"source_project_id": other_org_project["id"]}, headers=auth_headers(admin_token),
    )
    assert resp.status_code == 400


def test_member_source_rejects_self_reference(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "MS Self Reference")
    resp = client.post(
        f"/api/v1/projects/{project['id']}/member-sources",
        json={"source_project_id": project["id"]}, headers=auth_headers(admin_token),
    )
    assert resp.status_code == 400


def test_member_source_survives_reparenting_within_same_org(client, admin_token, org_id):
    """Reparenting does not invalidate a member-source grant: the constraint (same
    organisation) is unaffected by structural reparenting (see docs/decisions.md)."""
    parent = create_project(client, admin_token, org_id, "MS Reparent Survives Parent", can_be_parent=True)
    other_parent = create_project(client, admin_token, org_id, "MS Reparent Survives Other Parent", can_be_parent=True)
    child = create_project(client, admin_token, org_id, "MS Reparent Survives Child", parent_project_id=parent["id"])
    child_user = create_org_user(client, admin_token, org_id, "ms_reparent_survives_user@example.com", role="member")
    assert _assign_role(client, admin_token, child["id"], child_user, "stakeholder").status_code == 204
    assert client.post(
        f"/api/v1/projects/{parent['id']}/member-sources",
        json={"source_project_id": child["id"]}, headers=auth_headers(admin_token),
    ).status_code == 201

    token = login(client, "ms_reparent_survives_user@example.com", "Password123!")
    assert client.get(f"/api/v1/projects/{parent['id']}", headers=auth_headers(token)).status_code == 200

    # Reparent within the same org: no longer breaks the grant, since the
    # live-revalidated constraint is same-org, not structural parent/child.
    assert _set_parent(client, admin_token, child["id"], parent_project_id=other_parent["id"]).status_code == 200
    assert client.get(f"/api/v1/projects/{parent['id']}", headers=auth_headers(token)).status_code == 200


def test_member_source_stale_after_cross_org_move(client, admin_token, org_id):
    """The live-revalidation this mechanism relies on (`models.project.
    ProjectMemberSource`'s docstring) is exercised directly, since there is
    no product feature to move a project between organisations today — the
    check exists defensively for if one is ever added."""
    other_org_admin, _other_admin_token = create_org_admin_in(client, admin_token, "MS Stale Cross-Org Dest")
    receiving = create_project(client, admin_token, org_id, "MS Stale Cross-Org Receiving")
    source = create_project(client, admin_token, org_id, "MS Stale Cross-Org Source")
    source_user = create_org_user(client, admin_token, org_id, "ms_stale_cross_org_user@example.com", role="member")
    assert _assign_role(client, admin_token, source["id"], source_user, "stakeholder").status_code == 204
    assert client.post(
        f"/api/v1/projects/{receiving['id']}/member-sources",
        json={"source_project_id": source["id"]}, headers=auth_headers(admin_token),
    ).status_code == 201

    token = login(client, "ms_stale_cross_org_user@example.com", "Password123!")
    assert client.get(f"/api/v1/projects/{receiving['id']}", headers=auth_headers(token)).status_code == 200

    # Simulate the source project moving to a different organisation
    # (no API for this today; write directly, matching how this test
    # documents a defensive check with no product path to trigger it yet).
    db = SessionLocal()
    try:
        from app.models.project import Project as ProjectModel
        row = db.get(ProjectModel, UUID(source["id"]))
        row.organization_id = UUID(other_org_admin["id"])
        db.commit()
    finally:
        db.close()

    assert client.get(f"/api/v1/projects/{receiving['id']}", headers=auth_headers(token)).status_code == 403


def test_member_source_mirror_all_mirrors_actual_roles(client, admin_token, org_id):
    receiving = create_project(client, admin_token, org_id, "MS MirrorAll Receiving")
    source = create_project(client, admin_token, org_id, "MS MirrorAll Source")
    user_id = create_org_user(client, admin_token, org_id, "ms_mirror_all_user@example.com", role="member")
    assert _assign_role(client, admin_token, source["id"], user_id, "project_manager").status_code == 204
    assert client.post(
        f"/api/v1/projects/{receiving['id']}/member-sources",
        json={"source_project_id": source["id"], "mirror_mode": "mirror_all"}, headers=auth_headers(admin_token),
    ).status_code == 201

    token = login(client, "ms_mirror_all_user@example.com", "Password123!")
    # A real PROJECT_MANAGER on the source mirrors as PROJECT_MANAGER on
    # the receiving project — not just baseline MEMBER.
    resp = client.patch(f"/api/v1/projects/{receiving['id']}", json={"summary": "mirrored manager"}, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text


def test_member_source_mirror_role_only_mirrors_the_filtered_role(client, admin_token, org_id):
    receiving = create_project(client, admin_token, org_id, "MS MirrorRole Receiving")
    source = create_project(client, admin_token, org_id, "MS MirrorRole Source")
    manager_id = create_org_user(client, admin_token, org_id, "ms_mirror_role_manager@example.com", role="member")
    stakeholder_id = create_org_user(client, admin_token, org_id, "ms_mirror_role_stakeholder@example.com", role="member")
    assert _assign_role(client, admin_token, source["id"], manager_id, "project_manager").status_code == 204
    assert _assign_role(client, admin_token, source["id"], stakeholder_id, "stakeholder").status_code == 204
    assert client.post(
        f"/api/v1/projects/{receiving['id']}/member-sources",
        json={"source_project_id": source["id"], "mirror_mode": "mirror_role", "mirror_filter_role": "project_manager"},
        headers=auth_headers(admin_token),
    ).status_code == 201

    manager_token = login(client, "ms_mirror_role_manager@example.com", "Password123!")
    stakeholder_token = login(client, "ms_mirror_role_stakeholder@example.com", "Password123!")
    # The manager (holds the filtered role directly) reaches the receiving project...
    assert client.get(f"/api/v1/projects/{receiving['id']}", headers=auth_headers(manager_token)).status_code == 200
    # ...but the stakeholder (holds a real role, just not the filtered one) does not.
    assert client.get(f"/api/v1/projects/{receiving['id']}", headers=auth_headers(stakeholder_token)).status_code == 403


def test_member_source_default_mode_matches_original_member_only_behavior(client, admin_token, org_id):
    """Backward-compatibility pin: omitting `mirror_mode` (as every row
    created before this generalization did) must grant exactly the
    original behavior — baseline MEMBER regardless of the source's actual
    role, never more."""
    receiving = create_project(client, admin_token, org_id, "MS Default Mode Receiving")
    source = create_project(client, admin_token, org_id, "MS Default Mode Source")
    manager_id = create_org_user(client, admin_token, org_id, "ms_default_mode_manager@example.com", role="member")
    assert _assign_role(client, admin_token, source["id"], manager_id, "project_manager").status_code == 204
    add = client.post(
        f"/api/v1/projects/{receiving['id']}/member-sources",
        json={"source_project_id": source["id"]}, headers=auth_headers(admin_token),
    )
    assert add.status_code == 201
    assert add.json()["mirror_mode"] == "member_only"

    token = login(client, "ms_default_mode_manager@example.com", "Password123!")
    assert client.get(f"/api/v1/projects/{receiving['id']}", headers=auth_headers(token)).status_code == 200
    # Baseline only, even though this user is a real PROJECT_MANAGER on
    # the source — member_only never elevates.
    manage_resp = client.patch(f"/api/v1/projects/{receiving['id']}", json={"summary": "nope"}, headers=auth_headers(token))
    assert manage_resp.status_code == 403


# --- Project-referencing group members (ProjectGroupMember.source_project_id) -----


def test_project_group_can_reference_another_projects_members(client, admin_token, org_id):
    source = create_project(client, admin_token, org_id, "PG Ref Source")
    receiving = create_project(client, admin_token, org_id, "PG Ref Receiving")
    user_id = create_org_user(client, admin_token, org_id, "pg_ref_user@example.com", role="member")
    assert _assign_role(client, admin_token, source["id"], user_id, "stakeholder").status_code == 204

    group = client.post(
        f"/api/v1/projects/{receiving['id']}/groups", json={"name": "Ref Group"},
        headers=auth_headers(admin_token),
    )
    assert group.status_code == 201, group.text
    group_id = group.json()["id"]
    grant_role = client.post(
        f"/api/v1/projects/{receiving['id']}/groups/{group_id}/roles", json={"role": "stakeholder"},
        headers=auth_headers(admin_token),
    )
    assert grant_role.status_code == 204, grant_role.text
    add_member = client.post(
        f"/api/v1/projects/{receiving['id']}/groups/{group_id}/members",
        json={"source_project_id": source["id"]}, headers=auth_headers(admin_token),
    )
    assert add_member.status_code == 204, add_member.text

    token = login(client, "pg_ref_user@example.com", "Password123!")
    assert client.get(f"/api/v1/projects/{receiving['id']}", headers=auth_headers(token)).status_code == 200


def test_project_group_source_reference_rejects_cross_org(client, admin_token, org_id):
    receiving = create_project(client, admin_token, org_id, "PG Ref CrossOrg Receiving")
    other_org_admin, other_admin_token = create_org_admin_in(client, admin_token, "PG Ref CrossOrg Other Org")
    other_org_project = create_project(client, other_admin_token, other_org_admin["id"], "PG Ref CrossOrg Source")
    group = client.post(
        f"/api/v1/projects/{receiving['id']}/groups", json={"name": "CrossOrg Ref Group"},
        headers=auth_headers(admin_token),
    )
    group_id = group.json()["id"]
    resp = client.post(
        f"/api/v1/projects/{receiving['id']}/groups/{group_id}/members",
        json={"source_project_id": other_org_project["id"]}, headers=auth_headers(admin_token),
    )
    assert resp.status_code == 400


def test_project_group_source_reference_rejects_self_reference(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "PG Ref Self")
    group = client.post(
        f"/api/v1/projects/{project['id']}/groups", json={"name": "Self Ref Group"},
        headers=auth_headers(admin_token),
    )
    group_id = group.json()["id"]
    resp = client.post(
        f"/api/v1/projects/{project['id']}/groups/{group_id}/members",
        json={"source_project_id": project["id"]}, headers=auth_headers(admin_token),
    )
    assert resp.status_code == 400


def test_project_group_source_reference_is_one_hop_only(client, admin_token, org_id):
    """Non-recursion pin (docs/decisions.md security review): a chained
    X -> Y -> Z reference must not transitively leak Z's members into a
    group referencing Y — "members of Y" means Y's own direct members
    only, never Y's own project-referenced members."""
    z = create_project(client, admin_token, org_id, "PG Ref Chain Z")
    y = create_project(client, admin_token, org_id, "PG Ref Chain Y")
    x = create_project(client, admin_token, org_id, "PG Ref Chain X")
    z_user = create_org_user(client, admin_token, org_id, "pg_ref_chain_z_user@example.com", role="member")
    assert _assign_role(client, admin_token, z["id"], z_user, "stakeholder").status_code == 204

    # Y's group references Z's members.
    y_group = client.post(
        f"/api/v1/projects/{y['id']}/groups", json={"name": "Y refs Z"},
        headers=auth_headers(admin_token),
    ).json()
    assert client.post(
        f"/api/v1/projects/{y['id']}/groups/{y_group['id']}/roles", json={"role": "stakeholder"},
        headers=auth_headers(admin_token),
    ).status_code == 204
    assert client.post(
        f"/api/v1/projects/{y['id']}/groups/{y_group['id']}/members",
        json={"source_project_id": z["id"]}, headers=auth_headers(admin_token),
    ).status_code == 204

    # X's group references Y's members (not Z directly).
    x_group = client.post(
        f"/api/v1/projects/{x['id']}/groups", json={"name": "X refs Y"},
        headers=auth_headers(admin_token),
    ).json()
    assert client.post(
        f"/api/v1/projects/{x['id']}/groups/{x_group['id']}/roles", json={"role": "stakeholder"},
        headers=auth_headers(admin_token),
    ).status_code == 204
    assert client.post(
        f"/api/v1/projects/{x['id']}/groups/{x_group['id']}/members",
        json={"source_project_id": y["id"]}, headers=auth_headers(admin_token),
    ).status_code == 204

    token = login(client, "pg_ref_chain_z_user@example.com", "Password123!")
    # z_user reaches Y (Y directly references Z)...
    assert client.get(f"/api/v1/projects/{y['id']}", headers=auth_headers(token)).status_code == 200
    # ...but must NOT reach X (X references Y's *direct* members only,
    # and z_user is not one of Y's direct members, only Z's).
    assert client.get(f"/api/v1/projects/{x['id']}", headers=auth_headers(token)).status_code == 403


# --- parent_required bypass guard --------------------------------------------


def test_parent_required_bypass_is_closed(client, admin_token, org_id):
    """The specific scenario that motivated `parent_required` (decision
    11): an actor with no org-level role creates a child under a project
    they manage via the relaxed path, then must not be able to detach it
    into an unrestricted root project."""
    parent = create_project(client, admin_token, org_id, "ParentRequired Parent", can_be_parent=True)
    plain_manager_id = create_org_user(client, admin_token, org_id, "parent_required_pm@example.com", role="member")
    assert _assign_role(client, admin_token, parent["id"], plain_manager_id, "project_manager").status_code == 204

    token = login(client, "parent_required_pm@example.com", "Password123!")
    create_resp = client.post(
        "/api/v1/projects",
        json={"organization_id": org_id, "name": "Relaxed Child", "summary": "", "parent_project_id": parent["id"]},
        headers=auth_headers(token),
    )
    assert create_resp.status_code == 201, create_resp.text
    child = create_resp.json()

    # Attempt to detach via the child's own PATCH — must be blocked.
    resp = _set_parent(client, token, child["id"], parent_project_id=None)
    assert resp.status_code == 403

    # Attempt to detach via the parent-initiated endpoint — also blocked,
    # even though this same actor manages the parent too.
    resp2 = client.delete(f"/api/v1/projects/{parent['id']}/children/{child['id']}", headers=auth_headers(token))
    assert resp2.status_code == 403

    # An actual org admin can still detach it.
    resp3 = _set_parent(client, admin_token, child["id"], parent_project_id=None)
    assert resp3.status_code == 200, resp3.text


def test_relaxed_path_rejected_without_a_parent(client, admin_token, org_id):
    """A caller with no org-level role and no parent_project_id must still
    be rejected outright — the relaxed path only ever applies to children."""
    create_org_user(client, admin_token, org_id, "no_org_role_creator@example.com", role="member")
    token = login(client, "no_org_role_creator@example.com", "Password123!")
    resp = client.post(
        "/api/v1/projects", json={"organization_id": org_id, "name": "Should Fail", "summary": ""},
        headers=auth_headers(token),
    )
    assert resp.status_code == 403


def test_org_toggle_disables_the_relaxed_path(client, admin_token, org_id):
    parent = create_project(client, admin_token, org_id, "Toggle Off Parent", can_be_parent=True)
    manager_id = create_org_user(client, admin_token, org_id, "toggle_off_pm@example.com", role="member")
    assert _assign_role(client, admin_token, parent["id"], manager_id, "project_manager").status_code == 204

    settings = client.get(f"/api/v1/orgs/{org_id}/advanced-settings", headers=auth_headers(admin_token)).json()
    settings["allow_relaxed_child_project_creation"] = False
    assert client.put(
        f"/api/v1/orgs/{org_id}/advanced-settings", json=settings, headers=auth_headers(admin_token)
    ).status_code == 200

    token = login(client, "toggle_off_pm@example.com", "Password123!")
    resp = client.post(
        "/api/v1/projects",
        json={"organization_id": org_id, "name": "Should Fail Too", "summary": "", "parent_project_id": parent["id"]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 403


# --- SOC2 review findings: regression tests -------------------------------


def test_get_project_redacts_parent_for_a_viewer_without_parent_access(client, admin_token, org_id):
    """GET /{project_id} is require_project_view-gated (any role), not
    manage-gated — a plain viewer of the child must not learn a hidden
    parent's identity just by fetching the project directly, the same rule
    list_projects already applies (SOC 2 access control)."""
    parent = create_project(client, admin_token, org_id, "Redact Parent", can_be_parent=True)
    child = create_project(client, admin_token, org_id, "Redact Child", parent_project_id=parent["id"])
    viewer_id = create_org_user(client, admin_token, org_id, "redact_viewer@example.com", role="member")
    assert _assign_role(client, admin_token, child["id"], viewer_id, "stakeholder").status_code == 204

    token = login(client, "redact_viewer@example.com", "Password123!")
    resp = client.get(f"/api/v1/projects/{child['id']}", headers=auth_headers(token))
    assert resp.status_code == 200
    body = resp.json()
    assert body["parent_project_id"] is None
    assert body["parent_project_name"] is None

    # The project's own manager (admin, who also manages parent) still sees it.
    admin_resp = client.get(f"/api/v1/projects/{child['id']}", headers=auth_headers(admin_token)).json()
    assert admin_resp["parent_project_id"] == parent["id"]
    assert admin_resp["parent_project_name"] == "Redact Parent"


def test_get_project_shows_true_parent_to_a_manager_with_no_independent_parent_access(client, admin_token, org_id):
    """`_project_out_with_redacted_parent` exempts a caller who manages the child:
    a project's manager always sees the true parent (`ProjectAdminPage.tsx`;
    docs/decisions.md's "Hierarchical projects" entry), having the highest authority
    over the relationship. A manager with no role on the parent would otherwise see
    `parent_project_id: null` on the form that edits the relationship, which resends
    `parent_project_id` on every save and would detach the project from its parent."""
    parent = create_project(client, admin_token, org_id, "Manager Redact Parent", can_be_parent=True)
    child = create_project(client, admin_token, org_id, "Manager Redact Child", parent_project_id=parent["id"])
    manager_id = create_org_user(client, admin_token, org_id, "redact_child_manager@example.com", role="member")
    assert _assign_role(client, admin_token, child["id"], manager_id, "project_manager").status_code == 204

    token = login(client, "redact_child_manager@example.com", "Password123!")
    # Confirm this manager genuinely has no independent access to the
    # parent — the interesting case, not a false positive from some other
    # source of access.
    assert client.get(f"/api/v1/projects/{parent['id']}", headers=auth_headers(token)).status_code == 403

    resp = client.get(f"/api/v1/projects/{child['id']}", headers=auth_headers(token))
    assert resp.status_code == 200
    body = resp.json()
    assert body["parent_project_id"] == parent["id"]
    assert body["parent_project_name"] == "Manager Redact Parent"


def test_member_source_listed_sibling_does_not_leak_via_mirror_all(client, admin_token, org_id):
    """Decoupling: a member-source-listed C1's users must not leak into an
    unrelated sibling C2 via P's forward MIRROR_ALL (SOC2 review check)."""
    p = create_project(client, admin_token, org_id, "Decouple P", can_be_parent=True)
    c1 = create_project(client, admin_token, org_id, "Decouple C1", parent_project_id=p["id"])
    c2 = create_project(
        client, admin_token, org_id, "Decouple C2", parent_project_id=p["id"], role_inheritance_mode="mirror_all",
    )
    c1_user = create_org_user(client, admin_token, org_id, "decouple_c1_user@example.com", role="member")
    assert _assign_role(client, admin_token, c1["id"], c1_user, "stakeholder").status_code == 204
    assert client.post(
        f"/api/v1/projects/{p['id']}/member-sources", json={"source_project_id": c1["id"]}, headers=auth_headers(admin_token)
    ).status_code == 201

    token = login(client, "decouple_c1_user@example.com", "Password123!")
    # Reaches P via member-source...
    assert client.get(f"/api/v1/projects/{p['id']}", headers=auth_headers(token)).status_code == 200
    # ...but must NOT reach sibling C2 via P's MIRROR_ALL.
    assert client.get(f"/api/v1/projects/{c2['id']}", headers=auth_headers(token)).status_code == 403


def test_inherited_manager_receives_change_request_notification(client, admin_token, org_id):
    """A PROJECT_MANAGER who holds that role purely via forward inheritance
    must still be notified of change-request events, per decision 5
    (`get_project_users_by_role`)."""
    parent = create_project(client, admin_token, org_id, "Notify Parent", can_be_parent=True)
    inherited_pm = create_org_user(client, admin_token, org_id, "notify_inherited_pm@example.com", role="member")
    assert _assign_role(client, admin_token, parent["id"], inherited_pm, "project_manager").status_code == 204
    child = create_project(
        client, admin_token, org_id, "Notify Child", parent_project_id=parent["id"], role_inheritance_mode="mirror_all",
    )
    db = SessionLocal()
    try:
        managers = get_project_users_by_role(db, UUID(child["id"]), ProjectRole.PROJECT_MANAGER)
    finally:
        db.close()
    assert UUID(inherited_pm) in managers


# --- Provenance and materialize (decisions 9/10) -----------------------


def test_effective_members_shows_provenance_for_direct_and_inherited_users(client, admin_token, org_id):
    parent = create_project(client, admin_token, org_id, "Provenance Parent", can_be_parent=True)
    pm_id = create_org_user(client, admin_token, org_id, "provenance_pm@example.com", role="member")
    assert _assign_role(client, admin_token, parent["id"], pm_id, "project_manager").status_code == 204

    child = create_project(
        client, admin_token, org_id, "Provenance Child", parent_project_id=parent["id"],
        role_inheritance_mode="mirror_all",
    )
    direct_stakeholder = create_org_user(client, admin_token, org_id, "provenance_direct_sh@example.com", role="member")
    assert _assign_role(client, admin_token, child["id"], direct_stakeholder, "stakeholder").status_code == 204

    resp = client.get(f"/api/v1/projects/{child['id']}/effective-members", headers=auth_headers(admin_token))
    assert resp.status_code == 200, resp.text
    members = {m["user_id"]: m for m in resp.json()}

    assert members[pm_id]["effective_role"] == "project_manager"
    assert any(s["kind"] == "forward_inherited" and s["via_project_name"] == "Provenance Parent" for s in members[pm_id]["sources"])

    assert members[direct_stakeholder]["effective_role"] == "stakeholder"
    assert any(s["kind"] == "direct_role" for s in members[direct_stakeholder]["sources"])


def test_effective_members_requires_manage_not_just_view(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "Provenance Auth")
    viewer_id = create_org_user(client, admin_token, org_id, "provenance_viewer@example.com", role="member")
    assert _assign_role(client, admin_token, project["id"], viewer_id, "stakeholder").status_code == 204
    token = login(client, "provenance_viewer@example.com", "Password123!")
    resp = client.get(f"/api/v1/projects/{project['id']}/effective-members", headers=auth_headers(token))
    assert resp.status_code == 403


def test_materialize_converts_inherited_access_to_direct_and_survives_disabling_inheritance(client, admin_token, org_id):
    parent = create_project(client, admin_token, org_id, "Materialize Parent", can_be_parent=True)
    pm_id = create_org_user(client, admin_token, org_id, "materialize_pm@example.com", role="member")
    assert _assign_role(client, admin_token, parent["id"], pm_id, "project_manager").status_code == 204

    child = create_project(
        client, admin_token, org_id, "Materialize Child", parent_project_id=parent["id"],
        role_inheritance_mode="mirror_all",
    )
    token = login(client, "materialize_pm@example.com", "Password123!")
    assert client.get(f"/api/v1/projects/{child['id']}", headers=auth_headers(token)).status_code == 200

    result = client.post(f"/api/v1/projects/{child['id']}/materialize-inherited-access", headers=auth_headers(admin_token))
    assert result.status_code == 200, result.text
    body = result.json()
    assert any(c["user_id"] == pm_id and c["role"] == "project_manager" for c in body["created"])

    # Idempotent: calling again creates nothing new for this user.
    result2 = client.post(f"/api/v1/projects/{child['id']}/materialize-inherited-access", headers=auth_headers(admin_token))
    assert not any(c["user_id"] == pm_id for c in result2.json()["created"])
    assert any(s["user_id"] == pm_id for s in result2.json()["skipped"])

    # Disabling inheritance no longer removes pm_id's access — they kept
    # their own direct role from materialization.
    assert _set_parent(client, admin_token, child["id"], role_inheritance_mode="none").status_code == 200
    assert client.get(f"/api/v1/projects/{child['id']}", headers=auth_headers(token)).status_code == 200


# --- Per-user materialize (docs/decisions.md) --------------------------------------------------------
#
# `POST /{project_id}/materialize-inherited-access/{user_id}` is the per-row
# counterpart to the bulk endpoint above: same rank logic, idempotency and
# audit action (`inherited_access_materialized`), filtered to one user's
# provenance entries. The tests pin its own behaviour; it reuses the bulk logic.


def test_materialize_for_user_converts_only_that_users_inherited_access(client, admin_token, org_id):
    """Two users both inherit PROJECT_MANAGER from the parent; materializing
    for one of them by user id must not touch the other's provenance at
    all — the per-row action is scoped to its target, not a disguised bulk
    call."""
    parent = create_project(client, admin_token, org_id, "PerUser Materialize Parent", can_be_parent=True)
    pm_id = create_org_user(client, admin_token, org_id, "peruser_materialize_pm@example.com", role="member")
    other_pm_id = create_org_user(client, admin_token, org_id, "peruser_materialize_other_pm@example.com", role="member")
    assert _assign_role(client, admin_token, parent["id"], pm_id, "project_manager").status_code == 204
    assert _assign_role(client, admin_token, parent["id"], other_pm_id, "project_manager").status_code == 204

    child = create_project(
        client, admin_token, org_id, "PerUser Materialize Child", parent_project_id=parent["id"],
        role_inheritance_mode="mirror_all",
    )

    result = client.post(
        f"/api/v1/projects/{child['id']}/materialize-inherited-access/{pm_id}", headers=auth_headers(admin_token)
    )
    assert result.status_code == 200, result.text
    body = result.json()
    assert any(c["user_id"] == pm_id and c["role"] == "project_manager" for c in body["created"])
    assert not any(c["user_id"] == other_pm_id for c in body["created"])

    resp = client.get(f"/api/v1/projects/{child['id']}/effective-members", headers=auth_headers(admin_token))
    members = {m["user_id"]: m for m in resp.json()}
    assert any(s["kind"] == "direct_role" and s["role"] == "project_manager" for s in members[pm_id]["sources"])
    # The other user still only has the inherited source — no direct row
    # was created for them by this per-user call.
    assert all(s["kind"] != "direct_role" for s in members[other_pm_id]["sources"])
    assert any(s["kind"] == "forward_inherited" for s in members[other_pm_id]["sources"])


def test_materialize_for_user_is_idempotent(client, admin_token, org_id):
    """Calling twice must not create a duplicate direct role or a second
    audit event."""
    parent = create_project(client, admin_token, org_id, "PerUser Idempotent Parent", can_be_parent=True)
    pm_id = create_org_user(client, admin_token, org_id, "peruser_idempotent_pm@example.com", role="member")
    assert _assign_role(client, admin_token, parent["id"], pm_id, "project_manager").status_code == 204
    child = create_project(
        client, admin_token, org_id, "PerUser Idempotent Child", parent_project_id=parent["id"],
        role_inheritance_mode="mirror_all",
    )

    first = client.post(
        f"/api/v1/projects/{child['id']}/materialize-inherited-access/{pm_id}", headers=auth_headers(admin_token)
    )
    assert first.status_code == 200, first.text
    assert any(c["user_id"] == pm_id for c in first.json()["created"])

    second = client.post(
        f"/api/v1/projects/{child['id']}/materialize-inherited-access/{pm_id}", headers=auth_headers(admin_token)
    )
    assert second.status_code == 200, second.text
    assert not any(c["user_id"] == pm_id for c in second.json()["created"])
    assert any(s["user_id"] == pm_id for s in second.json()["skipped"])

    db = SessionLocal()
    try:
        rows = db.scalars(
            select(UserProjectRole).where(UserProjectRole.user_id == UUID(pm_id), UserProjectRole.project_id == UUID(child["id"]))
        ).all()
    finally:
        db.close()
    assert len(rows) == 1, "must not create a duplicate direct role on a second call"

    db = SessionLocal()
    try:
        events = list(
            db.scalars(
                select(AuditEvent).where(
                    AuditEvent.entity_id == child["id"], AuditEvent.action == "inherited_access_materialized",
                )
            )
        )
    finally:
        db.close()
    assert len(events) == 1, "a no-op re-materialize must not log a second audit event"


def test_materialize_for_user_selects_highest_ranked_inherited_role(client, admin_token, org_id):
    """A user with multiple inherited roles at different ranks (member-
    source MIRROR_ALL from one project giving STAKEHOLDER, forward
    inheritance from the parent giving PROJECT_MANAGER) must end up with
    only their single highest-ranked role materialized as direct — matching
    the bulk endpoint's own `_ROLE_RANK` selection logic exactly."""
    parent = create_project(client, admin_token, org_id, "PerUser Rank Parent", can_be_parent=True)
    source = create_project(client, admin_token, org_id, "PerUser Rank Source")
    user_id = create_org_user(client, admin_token, org_id, "peruser_rank_user@example.com", role="member")
    assert _assign_role(client, admin_token, parent["id"], user_id, "project_manager").status_code == 204
    assert _assign_role(client, admin_token, source["id"], user_id, "stakeholder").status_code == 204

    child = create_project(
        client, admin_token, org_id, "PerUser Rank Child", parent_project_id=parent["id"],
        role_inheritance_mode="mirror_all",
    )
    assert client.post(
        f"/api/v1/projects/{child['id']}/member-sources",
        json={"source_project_id": source["id"], "mirror_mode": "mirror_all"}, headers=auth_headers(admin_token),
    ).status_code == 201

    sources_before = client.get(
        f"/api/v1/projects/{child['id']}/effective-members", headers=auth_headers(admin_token)
    ).json()
    member_before = next(m for m in sources_before if m["user_id"] == user_id)
    inherited_roles_before = {s["role"] for s in member_before["sources"] if s["kind"] in ("forward_inherited", "member_source_inherited")}
    assert inherited_roles_before == {"project_manager", "stakeholder"}, member_before

    result = client.post(
        f"/api/v1/projects/{child['id']}/materialize-inherited-access/{user_id}", headers=auth_headers(admin_token)
    )
    assert result.status_code == 200, result.text
    created = result.json()["created"]
    assert created == [{"user_id": user_id, "role": "project_manager"}], created

    db = SessionLocal()
    try:
        rows = db.scalars(
            select(UserProjectRole.role).where(
                UserProjectRole.user_id == UUID(user_id), UserProjectRole.project_id == UUID(child["id"])
            )
        ).all()
    finally:
        db.close()
    assert set(rows) == {"project_manager"}, "only the single highest-ranked inherited role must become direct"


def test_materialize_for_user_is_a_noop_when_user_has_no_inherited_role(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, "PerUser No Inherited Project")
    user_id = create_org_user(client, admin_token, org_id, "peruser_no_inherited@example.com", role="member")
    assert _assign_role(client, admin_token, project["id"], user_id, "stakeholder").status_code == 204

    result = client.post(
        f"/api/v1/projects/{project['id']}/materialize-inherited-access/{user_id}", headers=auth_headers(admin_token)
    )
    assert result.status_code == 200, result.text
    assert result.json() == {"created": [], "skipped": []}

    db = SessionLocal()
    try:
        rows = db.scalars(
            select(UserProjectRole.role).where(
                UserProjectRole.user_id == UUID(user_id), UserProjectRole.project_id == UUID(project["id"])
            )
        ).all()
    finally:
        db.close()
    assert set(rows) == {"stakeholder"}, "the pre-existing direct role must be untouched, and nothing new created"


def test_materialize_for_user_audit_log_has_expected_detail(client, admin_token, org_id):
    parent = create_project(client, admin_token, org_id, "PerUser Audit Parent", can_be_parent=True)
    pm_id = create_org_user(client, admin_token, org_id, "peruser_audit_pm@example.com", role="member")
    assert _assign_role(client, admin_token, parent["id"], pm_id, "project_manager").status_code == 204
    child = create_project(
        client, admin_token, org_id, "PerUser Audit Child", parent_project_id=parent["id"],
        role_inheritance_mode="mirror_all",
    )

    assert client.post(
        f"/api/v1/projects/{child['id']}/materialize-inherited-access/{pm_id}", headers=auth_headers(admin_token)
    ).status_code == 200

    db = SessionLocal()
    try:
        event = db.scalar(
            select(AuditEvent).where(
                AuditEvent.entity_id == child["id"], AuditEvent.action == "inherited_access_materialized",
            )
        )
    finally:
        db.close()
    assert event is not None
    assert event.detail.get("target_user_id") == pm_id
    assert any(c["user_id"] == pm_id and c["role"] == "project_manager" for c in event.detail.get("created", []))


def test_materialize_for_user_requires_manage_not_just_view(client, admin_token, org_id):
    parent = create_project(client, admin_token, org_id, "PerUser NonManager Parent", can_be_parent=True)
    pm_id = create_org_user(client, admin_token, org_id, "peruser_nonmanager_pm@example.com", role="member")
    assert _assign_role(client, admin_token, parent["id"], pm_id, "project_manager").status_code == 204
    child = create_project(
        client, admin_token, org_id, "PerUser NonManager Child", parent_project_id=parent["id"],
        role_inheritance_mode="mirror_all",
    )
    outsider_id = create_org_user(client, admin_token, org_id, "peruser_nonmanager_outsider@example.com", role="member")
    assert _assign_role(client, admin_token, child["id"], outsider_id, "stakeholder").status_code == 204
    outsider_token = login(client, "peruser_nonmanager_outsider@example.com", "Password123!")

    resp = client.post(
        f"/api/v1/projects/{child['id']}/materialize-inherited-access/{pm_id}", headers=auth_headers(outsider_token)
    )
    assert resp.status_code == 403


# --- Org-admin hierarchy-visibility bypass -----------------------------------------------------------------
#
# `_project_out_with_redacted_parent` exempts managers and org admins
# (`can_manage_project_settings` checks `is_org_admin`). An org admin with no
# role on a project must still reach it: `get_project`/`get_project_ancestors`/
# `get_project_children` use `require_project_view_or_manage` (as
# `list_project_groups` does, for "structure, not content"), because
# `require_project_view` requires an effective role on the project itself. The
# parent/ancestor/children fields of `list_projects`/`get_project_ancestors`/
# `get_project_children` add an explicit `is_org_admin(...)` OR-condition to
# `_accessible_project_ids`, whose own result is unchanged. See docs/decisions.md's
# "Project hierarchy on Project Overview" entry.


def test_org_admin_sees_true_parent_children_and_ancestors_with_zero_project_role(client, admin_token, org_id):
    """The positive case: an org admin who holds no role/group membership on
    either the parent or the child project — not even indirectly — still
    sees the true relationship on all three endpoints this PR touches."""
    parent = create_project(client, admin_token, org_id, "OrgAdmin Bypass Parent", can_be_parent=True)
    child = create_project(
        client, admin_token, org_id, "OrgAdmin Bypass Child",
        parent_project_id=parent["id"], role_inheritance_mode="none",
    )
    create_org_user(client, admin_token, org_id, "hierarchy_org_admin@example.com", role="org_admin")
    org_admin_token = login(client, "hierarchy_org_admin@example.com", "Password123!")

    # Confirm this is genuinely the interesting case, not a false positive
    # from some other source of access: zero effective role on either
    # project via the ordinary content-access check.
    assert client.get(
        f"/api/v1/projects/{child['id']}/requirements", headers=auth_headers(org_admin_token)
    ).status_code == 403

    child_resp = client.get(f"/api/v1/projects/{child['id']}", headers=auth_headers(org_admin_token))
    assert child_resp.status_code == 200, child_resp.text
    assert child_resp.json()["parent_project_id"] == parent["id"]
    assert child_resp.json()["parent_project_name"] == "OrgAdmin Bypass Parent"

    children_resp = client.get(f"/api/v1/projects/{parent['id']}/children", headers=auth_headers(org_admin_token))
    assert children_resp.status_code == 200, children_resp.text
    assert {c["id"] for c in children_resp.json()} == {child["id"]}

    ancestors_resp = client.get(f"/api/v1/projects/{child['id']}/ancestors", headers=auth_headers(org_admin_token))
    assert ancestors_resp.status_code == 200, ancestors_resp.text
    assert [a["id"] for a in ancestors_resp.json()] == [parent["id"]]


def _scoped_token(client, token, org_id, project_ids):
    """A Personal Access Token limited to the given projects of the organisation."""
    created = client.post(
        "/api/v1/me/pats",
        json={"name": "trail-scope", "allowed_organization_ids": [org_id], "allowed_project_ids": project_ids},
        headers=auth_headers(token),
    )
    assert created.status_code == 201, created.text
    return created.json()["token"]


def test_a_token_scoped_to_the_child_does_not_learn_its_parent_through_the_trail(client, admin_token, org_id):
    """The org-admin bypass widens who may see the chain, never what the credential may reach: a token limited to
    the child still gets an empty trail, while the same person's session sees the parent."""
    parent = create_project(client, admin_token, org_id, "Trail Scope Parent", can_be_parent=True)
    child = create_project(client, admin_token, org_id, "Trail Scope Child", parent_project_id=parent["id"])
    narrow = _scoped_token(client, admin_token, org_id, [child["id"]])

    full = client.get(f"/api/v1/projects/{child['id']}/ancestors", headers=auth_headers(admin_token))
    assert [a["id"] for a in full.json()] == [parent["id"]]
    scoped = client.get(f"/api/v1/projects/{child['id']}/ancestors", headers=auth_headers(narrow))
    assert scoped.status_code == 200, scoped.text
    assert scoped.json() == []


def test_a_token_scoped_to_the_parent_does_not_list_its_children(client, admin_token, org_id):
    parent = create_project(client, admin_token, org_id, "Trail Scope Down Parent", can_be_parent=True)
    child = create_project(client, admin_token, org_id, "Trail Scope Down Child", parent_project_id=parent["id"])
    narrow = _scoped_token(client, admin_token, org_id, [parent["id"]])

    full = client.get(f"/api/v1/projects/{parent['id']}/children", headers=auth_headers(admin_token))
    assert [c["id"] for c in full.json()] == [child["id"]]
    scoped = client.get(f"/api/v1/projects/{parent['id']}/children", headers=auth_headers(narrow))
    assert scoped.status_code == 200, scoped.text
    assert scoped.json() == []


def test_org_admin_of_a_different_organisation_gets_no_bypass(client, admin_token, org_id):
    """Regression: the bypass is scoped to `is_org_admin` on the *specific*
    project's own organisation — an org admin of some other organisation
    entirely gets the ordinary redacted/403 behaviour, same as any outsider,
    proving this isn't a blanket "any org admin, anywhere" opt-out."""
    parent = create_project(client, admin_token, org_id, "Cross Org Bypass Parent", can_be_parent=True)
    child = create_project(
        client, admin_token, org_id, "Cross Org Bypass Child",
        parent_project_id=parent["id"], role_inheritance_mode="none",
    )
    _other_org, other_admin_token = create_org_admin_in(client, admin_token, "Hierarchy Bypass Other Org")

    assert client.get(f"/api/v1/projects/{child['id']}", headers=auth_headers(other_admin_token)).status_code == 403
    assert client.get(
        f"/api/v1/projects/{parent['id']}/children", headers=auth_headers(other_admin_token)
    ).status_code == 403
    assert client.get(
        f"/api/v1/projects/{child['id']}/ancestors", headers=auth_headers(other_admin_token)
    ).status_code == 403


def test_non_admin_with_role_on_child_only_still_gets_redacted_parent_and_truncated_ancestors(
    client, admin_token, org_id
):
    """Negative/regression: a non-admin, ordinary member who holds a real
    role on the child but none on the parent is unaffected by the bypass —
    proves it's admin-scoped, not opened generally. This is the same
    scenario the pre-existing manager-exemption test above covers for
    `GET /{project_id}` (see
    `test_get_project_shows_true_parent_to_a_manager_with_no_independent_
    parent_access`, which additionally exercises the *manager* exemption on
    the child, not the plain-`stakeholder` case here); repeated here for the
    ancestors/children endpoints specifically, which had no coverage before
    this PR."""
    parent = create_project(client, admin_token, org_id, "Non Admin Bypass Parent", can_be_parent=True)
    child = create_project(
        client, admin_token, org_id, "Non Admin Bypass Child",
        parent_project_id=parent["id"], role_inheritance_mode="none",
    )
    member_id = create_org_user(client, admin_token, org_id, "non_admin_child_only@example.com", role="member")
    assert _assign_role(client, admin_token, child["id"], member_id, "stakeholder").status_code == 204
    token = login(client, "non_admin_child_only@example.com", "Password123!")

    # No independent access to the parent at all.
    assert client.get(f"/api/v1/projects/{parent['id']}", headers=auth_headers(token)).status_code == 403

    child_resp = client.get(f"/api/v1/projects/{child['id']}", headers=auth_headers(token))
    assert child_resp.status_code == 200, child_resp.text
    assert child_resp.json()["parent_project_id"] is None
    assert child_resp.json()["parent_project_name"] is None

    # Truncates immediately: the very first ancestor (the parent) is
    # already inaccessible, so the chain is empty, not partially shown.
    ancestors_resp = client.get(f"/api/v1/projects/{child['id']}/ancestors", headers=auth_headers(token))
    assert ancestors_resp.status_code == 200, ancestors_resp.text
    assert ancestors_resp.json() == []

    # `GET /{parent_id}/children` is unreachable for this user at all — they
    # neither view nor manage the parent, org-admin bypass included.
    assert client.get(
        f"/api/v1/projects/{parent['id']}/children", headers=auth_headers(token)
    ).status_code == 403


def test_list_projects_shows_true_parent_and_children_to_org_admin_across_the_visibility_boundary(
    client, admin_token, org_id
):
    """`list_projects` itself still only *lists* projects the caller is
    accessible on (unchanged by this PR — an org admin with zero role
    anywhere still sees an empty list, matching the "No server-admin bypass"
    /I-M-05 comment on that endpoint) — but for a project the org admin
    *can* see, the `parent_project_name`/`children` fields on that row now
    show the true relationship even when the parent/child itself is outside
    their accessible set."""
    parent = create_project(client, admin_token, org_id, "List Bypass Parent", can_be_parent=True)
    child = create_project(
        client, admin_token, org_id, "List Bypass Child",
        parent_project_id=parent["id"], role_inheritance_mode="none",
    )
    org_admin_id = create_org_user(client, admin_token, org_id, "list_hierarchy_org_admin@example.com", role="org_admin")
    # Grant the org admin an ordinary direct role on the child only, so it's
    # the one row `list_projects` actually returns for them — the parent
    # stays outside their accessible set entirely.
    assert _assign_role(client, admin_token, child["id"], org_admin_id, "stakeholder").status_code == 204
    org_admin_token = login(client, "list_hierarchy_org_admin@example.com", "Password123!")

    listed = client.get("/api/v1/projects?archived=false", headers=auth_headers(org_admin_token)).json()
    rows_by_id = {p["id"]: p for p in listed}
    assert parent["id"] not in rows_by_id  # still not independently accessible/listed
    assert rows_by_id[child["id"]]["parent_project_id"] == parent["id"]
    assert rows_by_id[child["id"]]["parent_project_name"] == "List Bypass Parent"
