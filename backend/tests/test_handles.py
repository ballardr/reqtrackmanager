"""Member handles: generation for every path that adds a member, clashes, release without reuse, the organisation's
rule and its off switch, regeneration, name parts from sign-up, single sign-on and SCIM, erasure, the organisation
bundle, the backfill migration, and organisation group names that must be unique."""

from __future__ import annotations

import importlib.util
import json
import threading
import uuid
from pathlib import Path

from sqlalchemy import select, text

from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.database import SessionLocal, engine
from app.models.audit import AuditEvent
from app.models.handle import OrganizationHandle
from app.models.organization import Organization, OrgGroup, UserOrgRole
from app.models.user import User
from app.services import handles
from app.services.oidc_provisioning import find_or_provision_user
from tests.conftest import auth_headers, create_org_admin_in, create_org_user, create_project, login


def _scim_token(client, token, org_id) -> str:
    resp = client.post(f"/api/v1/orgs/{org_id}/scim-token", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]


def _scim_user(client, scim, email, display_name=None, **name):
    body = {"userName": email}
    if display_name:
        body["displayName"] = display_name
    if name:
        body["name"] = name
    resp = client.post("/scim/v2/Users", json=body, headers=auth_headers(scim))
    assert resp.status_code == 201, resp.text
    return resp.json()


def _handles_of(client, token, org_id) -> dict[str, str | None]:
    users = client.get(f"/api/v1/orgs/{org_id}/users", headers=auth_headers(token)).json()
    return {u["email"]: u["handle"] for u in users}


def _user_id(email) -> uuid.UUID:
    with SessionLocal() as db:
        return db.scalars(select(User.id).where(User.email == email)).one()


def _settings(client, token, org_id, rule=None, enabled=True, self_service=True):
    current = client.get(f"/api/v1/orgs/{org_id}/handles/settings", headers=auth_headers(token)).json()
    return client.put(
        f"/api/v1/orgs/{org_id}/handles/settings",
        json={"enabled": enabled, "self_service": self_service, "rule": rule or current["rule"]}, headers=auth_headers(token),
    )


# --- generation -----------------------------------------------------------------------------------------------


def test_every_member_has_a_handle_whichever_path_added_them(client, admin_token, org_id):
    create_org_user(client, admin_token, org_id, "janesmith@example.com")
    scim = _scim_token(client, admin_token, org_id)
    _scim_user(client, scim, "via.scim@example.com", "Sam Rivera")
    found = _handles_of(client, admin_token, org_id)
    assert found["admin@example.com"]
    assert found["janesmith@example.com"] == "janesmith"
    assert found["via.scim@example.com"] == "riveras"


def test_a_clash_gets_a_number_and_a_second_organisation_starts_again(client, admin_token, org_id):
    scim = _scim_token(client, admin_token, org_id)
    _scim_user(client, scim, "one@example.com", "Jane Smith")
    _scim_user(client, scim, "two@example.com", "Jane Smith")
    _scim_user(client, scim, "three@example.com", "Jill Smith")
    found = _handles_of(client, admin_token, org_id)
    assert (found["one@example.com"], found["two@example.com"], found["three@example.com"]) == ("smithj", "smithj2", "smithj3")

    other, other_token = create_org_admin_in(client, admin_token, "Other Handles Org")
    other_scim = _scim_token(client, other_token, other["id"])
    _scim_user(client, other_scim, "elsewhere@example.com", "Jane Smith")
    assert _handles_of(client, other_token, other["id"])["elsewhere@example.com"] == "smithj"


def test_two_people_joining_at_once_never_receive_the_same_handle(client, admin_token, org_id):
    with SessionLocal() as db:
        users = []
        for number in range(6):
            user = User(email=f"race{number}@example.com", display_name="Pat Jones", auth_backend="native")
            db.add(user)
            users.append(user)
        db.commit()
        user_ids = [u.id for u in users]
    errors: list[BaseException] = []

    def join(user_id):
        try:
            with SessionLocal() as db:
                db.add(UserOrgRole(user_id=user_id, organization_id=uuid.UUID(org_id), role="member"))
                db.commit()
        except BaseException as exc:  # noqa: BLE001 - reported by the assertion below
            errors.append(exc)

    threads = [threading.Thread(target=join, args=(uid,)) for uid in user_ids]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    found = [h for e, h in _handles_of(client, admin_token, org_id).items() if e.startswith("race")]
    assert len(found) == 6 and len(set(found)) == 6


def test_name_parts_feed_the_rule_and_the_display_name_is_only_a_guess(client, admin_token, org_id):
    scim = _scim_token(client, admin_token, org_id)
    created = _scim_user(client, scim, "parts@example.com", "Dr Q. Public", givenName="Quinn", familyName="van Berg")
    assert created["name"]["givenName"] == "Quinn" and created["name"]["familyName"] == "van Berg"
    assert _handles_of(client, admin_token, org_id)["parts@example.com"] == "vanbergq"
    with SessionLocal() as db:
        row = db.scalars(select(OrganizationHandle).where(OrganizationHandle.handle == "vanbergq")).one()
        assert row.source == "generated"
    _scim_user(client, scim, "guess@example.com", "Rae Jones")
    with SessionLocal() as db:
        assert db.scalars(select(OrganizationHandle).where(OrganizationHandle.handle == "jonesr")).one().source == "guessed"


def test_scim_replace_and_patch_update_name_parts(client, admin_token, org_id):
    scim = _scim_token(client, admin_token, org_id)
    user = _scim_user(client, scim, "edit@example.com", "Edit Me")
    resp = client.patch(
        f"/scim/v2/Users/{user['id']}",
        json={"Operations": [{"op": "replace", "path": "name.givenName", "value": "Eddie"}]}, headers=auth_headers(scim),
    )
    assert resp.json()["name"]["givenName"] == "Eddie"
    resp = client.put(
        f"/scim/v2/Users/{user['id']}", json={"name": {"familyName": "Mee"}}, headers=auth_headers(scim),
    )
    assert resp.json()["name"] == {"formatted": "Edit Me", "givenName": "Eddie", "familyName": "Mee"}
    too_long = client.put(f"/scim/v2/Users/{user['id']}", json={"name": {"givenName": "x" * 300}}, headers=auth_headers(scim))
    assert too_long.status_code == 400


def test_single_sign_on_claims_fill_name_parts_without_overwriting_stored_ones(client, admin_token, org_id):
    with SessionLocal() as db:
        org = db.get(Organization, uuid.UUID(org_id))
        user = find_or_provision_user(
            db, {"sub": "s-1", "email": "sso.new@example.com", "email_verified": True, "name": "Sso New",
                 "given_name": "Sso", "family_name": "New"}, issuer="https://idp.example.com", org=org,
        )
        assert (user.given_name, user.family_name) == ("Sso", "New")
        user.given_name = "Kept"
        again = find_or_provision_user(
            db, {"sub": "s-1", "email": "sso.new@example.com", "given_name": "Other", "family_name": "Other"},
            issuer="https://idp.example.com", org=org,
        )
        assert again.given_name == "Kept"


def test_sign_up_and_the_profile_store_name_parts_and_the_lock_applies(client, admin_token, org_id):
    create_org_user(client, admin_token, org_id, "profile@example.com")
    token = login(client, "profile@example.com", "Password123!")
    resp = client.patch(
        "/api/v1/auth/me/preferences", json={"given_name": " Pat ", "family_name": "Jones"}, headers=auth_headers(token)
    )
    assert resp.status_code == 200
    assert (resp.json()["given_name"], resp.json()["family_name"]) == ("Pat", "Jones")
    user_id = _user_id("profile@example.com")
    client.put(
        f"/api/v1/orgs/{org_id}/users/{user_id}/display-name-lock", json={"display_name_locked": True},
        headers=auth_headers(admin_token),
    )
    locked = client.patch("/api/v1/auth/me/preferences", json={"given_name": "Zed"}, headers=auth_headers(token))
    assert locked.status_code == 403
    cleared = client.patch("/api/v1/auth/me/preferences", json={"family_name": ""}, headers=auth_headers(admin_token))
    assert cleared.status_code == 200 and cleared.json()["family_name"] is None


# --- changing a handle ---------------------------------------------------------------------------------------


def test_a_person_changes_their_own_handle_and_the_old_one_is_never_given_to_anyone_else(client, admin_token, org_id):
    create_org_user(client, admin_token, org_id, "alpha.person@example.com")
    create_org_user(client, admin_token, org_id, "beta.person@example.com")
    alpha, beta = _user_id("alpha.person@example.com"), _user_id("beta.person@example.com")
    old = _handles_of(client, admin_token, org_id)["alpha.person@example.com"]
    token = login(client, "alpha.person@example.com", "Password123!")

    resp = client.put(f"/api/v1/orgs/{org_id}/users/{alpha}/handle", json={"handle": "@Alpha_One"}, headers=auth_headers(token))
    assert resp.status_code == 200 and resp.json() == {"handle": "alpha_one"}

    beta_token = login(client, "beta.person@example.com", "Password123!")
    taken = client.put(f"/api/v1/orgs/{org_id}/users/{beta}/handle", json={"handle": old}, headers=auth_headers(beta_token))
    assert taken.status_code == 409
    live = client.put(f"/api/v1/orgs/{org_id}/users/{beta}/handle", json={"handle": "alpha_one"}, headers=auth_headers(beta_token))
    assert live.status_code == 409

    back = client.put(f"/api/v1/orgs/{org_id}/users/{alpha}/handle", json={"handle": old}, headers=auth_headers(token))
    assert back.status_code == 200 and back.json() == {"handle": old}
    with SessionLocal() as db:
        rows = db.scalars(select(OrganizationHandle).where(OrganizationHandle.user_id == alpha)).all()
        assert sum(r.released_at is None for r in rows) == 1


def test_who_may_change_a_handle_and_what_is_refused(client, admin_token, org_id):
    create_org_user(client, admin_token, org_id, "one.member@example.com")
    create_org_user(client, admin_token, org_id, "two.member@example.com")
    one, two = _user_id("one.member@example.com"), _user_id("two.member@example.com")
    one_token = login(client, "one.member@example.com", "Password123!")
    assert client.put(f"/api/v1/orgs/{org_id}/users/{two}/handle", json={"handle": "stolen"}, headers=auth_headers(one_token)).status_code == 403
    for bad in ("a", "has space", "admin", "x" * 40, "-no"):
        r = client.put(f"/api/v1/orgs/{org_id}/users/{one}/handle", json={"handle": bad}, headers=auth_headers(one_token))
        assert r.status_code == 422, bad
    admin_set = client.put(f"/api/v1/orgs/{org_id}/users/{two}/handle", json={"handle": "chosen.by.admin"}, headers=auth_headers(admin_token))
    assert admin_set.status_code == 200
    other, other_token = create_org_admin_in(client, admin_token, "Elsewhere Org")
    outsider = client.put(f"/api/v1/orgs/{other['id']}/users/{two}/handle", json={"handle": "outsider"}, headers=auth_headers(other_token))
    assert outsider.status_code == 404


def test_an_organisation_can_stop_members_changing_their_own_handle(client, admin_token, org_id):
    create_org_user(client, admin_token, org_id, "locked.member@example.com")
    user = _user_id("locked.member@example.com")
    token = login(client, "locked.member@example.com", "Password123!")
    assert _settings(client, admin_token, org_id, self_service=False).status_code == 200
    mine = client.get("/api/v1/auth/me/memberships", headers=auth_headers(token)).json()["organizations"][0]
    assert mine["handles_self_service"] is False
    refused = client.put(f"/api/v1/orgs/{org_id}/users/{user}/handle", json={"handle": "mine.now"}, headers=auth_headers(token))
    assert refused.status_code == 403
    assert client.put(f"/api/v1/orgs/{org_id}/users/{user}/handle", json={"handle": "by.admin"}, headers=auth_headers(admin_token)).status_code == 200
    admin_id = _user_id("admin@example.com")
    own = client.put(f"/api/v1/orgs/{org_id}/users/{admin_id}/handle", json={"handle": "boss.one"}, headers=auth_headers(admin_token))
    assert own.status_code == 200
    _settings(client, admin_token, org_id, self_service=True)
    assert client.put(f"/api/v1/orgs/{org_id}/users/{user}/handle", json={"handle": "mine.now"}, headers=auth_headers(token)).status_code == 200


def test_a_change_is_audited_without_the_handle_text(client, admin_token, org_id):
    create_org_user(client, admin_token, org_id, "audited@example.com")
    user = _user_id("audited@example.com")
    client.put(f"/api/v1/orgs/{org_id}/users/{user}/handle", json={"handle": "secret.handle"}, headers=auth_headers(admin_token))
    with SessionLocal() as db:
        events = db.scalars(
            select(AuditEvent)
            .where(AuditEvent.action == "handle_changed", AuditEvent.entity_id == str(user))
            .order_by(AuditEvent.created_at, AuditEvent.id)
        ).all()
        assert len(events) == 1
        assert events[0].detail == {"source": "manual"} and "secret.handle" not in json.dumps(events[0].detail)


# --- the organisation's rule ---------------------------------------------------------------------------------


def test_the_rule_applies_to_new_members_and_never_rewrites_existing_handles(client, admin_token, org_id):
    scim = _scim_token(client, admin_token, org_id)
    _scim_user(client, scim, "before@example.com", "Ann Lee")
    assert _settings(client, admin_token, org_id, "{given}.{family}").status_code == 200
    _scim_user(client, scim, "after@example.com", "Bob Ray")
    found = _handles_of(client, admin_token, org_id)
    assert (found["before@example.com"], found["after@example.com"]) == ("leea", "bob.ray")


def test_settings_validate_the_rule_and_are_for_administrators_only(client, admin_token, org_id):
    assert _settings(client, admin_token, org_id, "{nope}").status_code == 422
    create_org_user(client, admin_token, org_id, "plain@example.com")
    token = login(client, "plain@example.com", "Password123!")
    assert client.get(f"/api/v1/orgs/{org_id}/handles/settings", headers=auth_headers(token)).status_code == 403
    assert _settings(client, token, org_id, "{given}").status_code == 403
    shown = client.get(f"/api/v1/orgs/{org_id}/handles/settings", headers=auth_headers(admin_token)).json()
    assert shown["rule"] == "{family}{given:1}" and shown["enabled"] is True and "{email_name}" in shown["presets"]


def test_the_preview_shows_an_example_and_members_without_saving(client, admin_token, org_id):
    resp = client.post(
        f"/api/v1/orgs/{org_id}/handles/preview", json={"rule": "{given:1}{family}"}, headers=auth_headers(admin_token)
    )
    rows = resp.json()
    assert rows[0] == {"user_id": None, "display_name": "Jane van Berg", "current": None, "proposed": "jvanberg", "manual": False}
    assert len(rows) > 1 and rows[1]["current"]
    assert client.get(f"/api/v1/orgs/{org_id}/handles/settings", headers=auth_headers(admin_token)).json()["rule"] == "{family}{given:1}"
    bad = client.post(f"/api/v1/orgs/{org_id}/handles/preview", json={"rule": "x"}, headers=auth_headers(admin_token))
    assert bad.status_code == 422


def test_regeneration_previews_then_applies_and_leaves_typed_handles_unless_chosen(client, admin_token, org_id):
    scim = _scim_token(client, admin_token, org_id)
    first = _scim_user(client, scim, "r1@example.com", "Ann Lee")
    second = _scim_user(client, scim, "r2@example.com", "Bob Ray")
    client.put(f"/api/v1/orgs/{org_id}/users/{second['id']}/handle", json={"handle": "bobby"}, headers=auth_headers(admin_token))
    _settings(client, admin_token, org_id, "{given}.{family}")
    preview = client.post(f"/api/v1/orgs/{org_id}/handles/regenerate/preview", json={}, headers=auth_headers(admin_token)).json()
    changed = {r["display_name"]: (r["current"], r["proposed"]) for r in preview}
    assert changed["Ann Lee"] == ("leea", "ann.lee") and "Bob Ray" not in changed

    applied = client.post(f"/api/v1/orgs/{org_id}/handles/regenerate", json={}, headers=auth_headers(admin_token))
    assert applied.json()["changed"] >= 1
    found = _handles_of(client, admin_token, org_id)
    assert found["r1@example.com"] == "ann.lee" and found["r2@example.com"] == "bobby"

    chosen = client.post(
        f"/api/v1/orgs/{org_id}/handles/regenerate", json={"user_ids": [second["id"]]}, headers=auth_headers(admin_token)
    )
    assert chosen.json()["changed"] == 1
    assert _handles_of(client, admin_token, org_id)["r2@example.com"] == "bob.ray"
    with SessionLocal() as db:  # the first regeneration's old handle is released, not reusable
        assert handles.hash_handle(uuid.UUID(org_id), "leea") in set(db.scalars(select(OrganizationHandle.handle_hash)))
    assert first["id"]


def test_turning_handles_off_hides_and_unindexes_them_but_keeps_them(client, admin_token, org_id):
    create_org_user(client, admin_token, org_id, "hidden.one@example.com")
    user = _user_id("hidden.one@example.com")
    client.put(f"/api/v1/orgs/{org_id}/users/{user}/handle", json={"handle": "zzqhandle"}, headers=auth_headers(admin_token))
    handle = _handles_of(client, admin_token, org_id)["hidden.one@example.com"]
    assert handle == "zzqhandle"
    assert _settings(client, admin_token, org_id, enabled=False).status_code == 200
    assert set(_handles_of(client, admin_token, org_id).values()) == {None}
    found = client.get(f"/api/v1/orgs/{org_id}/users/search", params={"q": "zzqhan"}, headers=auth_headers(admin_token)).json()
    assert found["members"] == []
    mine = client.get("/api/v1/auth/me/memberships", headers=auth_headers(admin_token)).json()["organizations"][0]
    assert mine["handle"] is None and mine["handles_enabled"] is False
    _settings(client, admin_token, org_id, enabled=True)
    assert _handles_of(client, admin_token, org_id)["hidden.one@example.com"] == handle


def test_handles_are_searchable_in_the_member_list_and_the_picker_search(client, admin_token, org_id):
    scim = _scim_token(client, admin_token, org_id)
    _scim_user(client, scim, "findme@example.com", "Zed Quillfeather")
    listed = client.get(f"/api/v1/orgs/{org_id}/users", params={"search": "@quillfeatherz"}, headers=auth_headers(admin_token)).json()
    assert [u["email"] for u in listed] == ["findme@example.com"] and listed[0]["handle"] == "quillfeatherz"
    picked = client.get(f"/api/v1/orgs/{org_id}/users/search", params={"q": "@quillfeatherz"}, headers=auth_headers(admin_token)).json()
    assert [m["email"] for m in picked["members"]] == ["findme@example.com"]
    ordered = client.get(f"/api/v1/orgs/{org_id}/users", params={"sort": "handle"}, headers=auth_headers(admin_token)).json()
    names = [u["handle"] or "" for u in ordered]
    assert names == sorted(names)


def test_a_project_s_effective_members_carry_handles_that_search_finds(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id, name="Handles Project")
    members = client.get(f"/api/v1/projects/{project['id']}/effective-members", headers=auth_headers(admin_token)).json()
    handle = next(m["handle"] for m in members if m["email"] == "admin@example.com")
    assert handle
    found = client.get(
        f"/api/v1/projects/{project['id']}/effective-members", params={"search": f"@{handle}"}, headers=auth_headers(admin_token)
    ).json()
    assert [m["email"] for m in found] == ["admin@example.com"]
    _settings(client, admin_token, org_id, enabled=False)
    hidden = client.get(f"/api/v1/projects/{project['id']}/effective-members", headers=auth_headers(admin_token)).json()
    assert {m["handle"] for m in hidden} == {None}


# --- erasure -------------------------------------------------------------------------------------------------


def test_erasing_a_person_keeps_only_the_hash_so_the_handle_is_still_not_reissued(client, admin_token, org_id):
    scim = _scim_token(client, admin_token, org_id)
    created = _scim_user(client, scim, "erase@example.com", "Gone Person", givenName="Gone", familyName="Person")
    victim = uuid.UUID(created["id"])
    org = uuid.UUID(org_id)
    with SessionLocal() as db:
        handles.erase_person(db, db.get(User, victim))
        db.commit()
        user = db.get(User, victim)
        assert user.given_name is None and user.family_name is None
        # query-order-ok: exactly one row is asserted
        rows = db.scalars(select(OrganizationHandle).where(OrganizationHandle.handle_hash == handles.hash_handle(org, "persong"))).all()
        assert len(rows) == 1 and rows[0].handle is None and rows[0].user_id is None
    create_org_user(client, admin_token, org_id, "heir@example.com")
    heir = _user_id("heir@example.com")
    r = client.put(f"/api/v1/orgs/{org_id}/users/{heir}/handle", json={"handle": "persong"}, headers=auth_headers(admin_token))
    assert r.status_code == 409


def test_anonymising_an_imported_person_clears_name_parts(client, admin_token, org_id):
    from app.services import imported_people as ip

    with SessionLocal() as db:
        stand_in = ip.stand_in_for(db, uuid.UUID(org_id), "someone@elsewhere.example", "Some One")
        stand_in.given_name = "Some"
        ip.anonymise(db, stand_in)
        assert stand_in.display_name == "Former person" and stand_in.given_name is None


# --- bundles -------------------------------------------------------------------------------------------------


def test_the_organisation_bundle_carries_the_rule_name_parts_and_handles_and_a_clash_gets_a_number(client, admin_token, org_id):
    scim = _scim_token(client, admin_token, org_id)
    _scim_user(client, scim, "bundle.member@example.com", "Bundle Member", givenName="Bundle", familyName="Member")
    client.put(
        f"/api/v1/orgs/{org_id}/users/{_user_id('bundle.member@example.com')}/handle", json={"handle": "bm.typed"},
        headers=auth_headers(admin_token),
    )
    _settings(client, admin_token, org_id, "{given}.{family}")
    exported = client.get(f"/api/v1/orgs/{org_id}/export", headers=auth_headers(admin_token))
    assert exported.status_code == 200
    imported = client.post(
        "/api/v1/orgs/import", data={"name": "Handles Copy"}, files={"file": ("bundle.zip", exported.content, "application/zip")},
        headers=auth_headers(admin_token),
    )
    assert imported.status_code == 201, imported.text
    copy_id = imported.json()["organization"]["id"]
    settings = client.get(f"/api/v1/orgs/{copy_id}/handles/settings", headers=auth_headers(admin_token)).json()
    assert settings["rule"] == "{given}.{family}" and settings["self_service"] is True
    assert _handles_of(client, admin_token, copy_id)["bundle.member@example.com"] == "bm.typed"
    with SessionLocal() as db:
        assert db.scalars(select(User.given_name).where(User.email == "bundle.member@example.com")).one() == "Bundle"

    merged = client.post(
        f"/api/v1/orgs/{copy_id}/import/merge", files={"file": ("bundle.zip", exported.content, "application/zip")},
        data={"resolutions": "{}"}, headers=auth_headers(admin_token),
    )
    assert merged.status_code == 200, merged.text
    assert _handles_of(client, admin_token, copy_id)["bundle.member@example.com"] == "bm.typed"


def test_a_bundle_handle_that_is_taken_in_the_target_gets_a_number(client, admin_token, org_id):
    other, other_token = create_org_admin_in(client, admin_token, "Target Handles Org")
    create_org_user(client, admin_token, org_id, "carrier@example.com")
    client.put(
        f"/api/v1/orgs/{org_id}/users/{_user_id('carrier@example.com')}/handle", json={"handle": "wanted"}, headers=auth_headers(admin_token)
    )
    scim = _scim_token(client, other_token, other["id"])
    taker = _scim_user(client, scim, "taker@example.com", "Wan Ted")
    client.put(f"/api/v1/orgs/{other['id']}/users/{taker['id']}/handle", json={"handle": "wanted"}, headers=auth_headers(other_token))
    exported = client.get(f"/api/v1/orgs/{org_id}/export", headers=auth_headers(admin_token)).content
    with SessionLocal() as db:
        db.execute(text("UPDATE user_org_roles SET created_at = created_at"))  # no-op; keeps the session warm
    merged = client.post(
        f"/api/v1/orgs/{other['id']}/import/merge", files={"file": ("bundle.zip", exported, "application/zip")},
        data={"resolutions": "{}"}, headers=auth_headers(other_token),
    )
    assert merged.status_code == 200, merged.text
    found = _handles_of(client, other_token, other["id"])
    assert found["taker@example.com"] == "wanted"
    assert found.get("carrier@example.com") in (None, "wanted2")


# --- backfill migration --------------------------------------------------------------------------------------


def test_the_migration_backfill_numbers_existing_members_in_the_order_they_joined(client, admin_token, org_id):
    scim = _scim_token(client, admin_token, org_id)
    _scim_user(client, scim, "old.one@example.com", "Old Timer")
    _scim_user(client, scim, "old.two@example.com", "Old Timer")
    before = _handles_of(client, admin_token, org_id)
    with SessionLocal() as db:
        db.execute(text("DELETE FROM organization_handles"))
        db.commit()
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0216_member_handles.py"
    spec = importlib.util.spec_from_file_location("migration_0216", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        module._backfill()
    assert _handles_of(client, admin_token, org_id) == before


# --- organisation group names --------------------------------------------------------------------------------


def test_organisation_group_names_are_unique_without_regard_to_case(client, admin_token, org_id):
    h = auth_headers(admin_token)
    assert client.post(f"/api/v1/orgs/{org_id}/groups", json={"name": "Platform"}, headers=h).status_code == 201
    assert client.post(f"/api/v1/orgs/{org_id}/groups", json={"name": " platform "}, headers=h).status_code == 409
    other, other_token = create_org_admin_in(client, admin_token, "Group Names Org")
    assert client.post(f"/api/v1/orgs/{other['id']}/groups", json={"name": "Platform"}, headers=auth_headers(other_token)).status_code == 201


def test_directory_provisioning_refuses_a_duplicate_group_name(client, admin_token, org_id):
    scim = _scim_token(client, admin_token, org_id)
    h = auth_headers(scim)
    first = client.post("/scim/v2/Groups", json={"displayName": "Directory Team"}, headers=h).json()
    assert client.post("/scim/v2/Groups", json={"displayName": "DIRECTORY TEAM"}, headers=h).status_code == 409
    second = client.post("/scim/v2/Groups", json={"displayName": "Other Team"}, headers=h).json()
    assert client.put(f"/scim/v2/Groups/{second['id']}", json={"displayName": "Directory Team"}, headers=h).status_code == 409
    patch = client.patch(
        f"/scim/v2/Groups/{second['id']}",
        json={"Operations": [{"op": "replace", "path": "displayName", "value": "directory team"}]}, headers=h,
    )
    assert patch.status_code == 409
    assert client.put(f"/scim/v2/Groups/{first['id']}", json={"displayName": "Directory Team"}, headers=h).status_code == 200


def test_existing_duplicates_are_listed_for_the_administrator_and_never_renamed(client, admin_token, org_id):
    with SessionLocal() as db:
        db.add_all([OrgGroup(organization_id=uuid.UUID(org_id), name="Twin"), OrgGroup(organization_id=uuid.UUID(org_id), name="twin")])
        db.commit()
    listed = client.get(f"/api/v1/orgs/{org_id}/groups/duplicate-names", headers=auth_headers(admin_token)).json()
    assert len(listed) == 1 and len(listed[0]["group_ids"]) == 2
    names = [g["name"] for g in client.get(f"/api/v1/orgs/{org_id}/groups", headers=auth_headers(admin_token)).json()]
    assert sorted(names) == ["Twin", "twin"]
    create_org_user(client, admin_token, org_id, "nonadmin@example.com")
    token = login(client, "nonadmin@example.com", "Password123!")
    assert client.get(f"/api/v1/orgs/{org_id}/groups/duplicate-names", headers=auth_headers(token)).status_code == 403


def test_importing_a_bundle_with_duplicate_group_names_renames_the_later_one(client, admin_token, org_id):
    with SessionLocal() as db:
        db.add_all([OrgGroup(organization_id=uuid.UUID(org_id), name="Twin"), OrgGroup(organization_id=uuid.UUID(org_id), name="Twin")])
        db.commit()
    exported = client.get(f"/api/v1/orgs/{org_id}/export", headers=auth_headers(admin_token)).content
    imported = client.post(
        "/api/v1/orgs/import", data={"name": "Twins Copy"}, files={"file": ("bundle.zip", exported, "application/zip")},
        headers=auth_headers(admin_token),
    )
    assert imported.status_code == 201, imported.text
    body = imported.json()
    names = sorted(g["name"] for g in client.get(f"/api/v1/orgs/{body['organization']['id']}/groups", headers=auth_headers(admin_token)).json())
    assert names == ["Twin", "Twin (2)"]
    assert any("Twin (2)" in w for w in body["warnings"])
