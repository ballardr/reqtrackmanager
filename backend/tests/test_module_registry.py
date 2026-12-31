"""Tests for the module system's two-tier gating and backend plugin loading:
effective entitlement/enablement resolution (`app.modules.registry.is_module_entitled`/
`is_module_enabled`), the 404-not-403 behaviour of the `require_org_module_enabled`/
`require_project_module_enabled` dependencies, `build_registry`'s three-source merge
and its `ALLOW_EXTERNAL_MODULES` gating, and the org-tier (`/orgs/{id}/modules`) and
server-tier (`/system/modules`, `/system/orgs/{id}/module-entitlements`) admin endpoints.

A test that registers a fixture module in the process-global `INSTALLED_MODULES` uses
the `fake_module` fixture, which always removes it and rebuilds the registry cache
(`build_registry(force=True)`), so the mutable list does not leak state between tests."""

import uuid as uuid_lib
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, text

from app.config import get_settings
from app.database import SessionLocal
from app.models.audit import AuditEvent
from app.models.module import OrganizationModuleEnablement, OrganizationModuleEntitlement
from app.models.user import User
from app.modules import registry as module_registry
from app.modules.registry import (
    ModuleDefinition,
    OrgCreationChoiceOption,
    apply_external_module_migrations,
    build_registry,
    default_org_creation_choice_keys,
    get_org_creation_choices,
    import_all_module_models,
    run_on_org_created_hooks,
)
from app.services.rbac import require_org_module_enabled, require_project_module_enabled
from tests.conftest import auth_headers, create_org_admin_in, create_org_user, create_project, login

FAKE_MODULE_KEY = "fake_test_module"


class _FakeRequest:
    """Minimal stand-in for FastAPI's `Request` — just enough for
    `check_pat_scope`/`check_pat_project_scope`'s `getattr(request.state,
    ..., None)` reads to behave like an ordinary (non-PAT) session
    request, so the RBAC dependencies under test can be called directly
    without going through the full FastAPI DI/HTTP stack."""

    def __init__(self):
        self.state = SimpleNamespace()


def _fake_module(**overrides) -> ModuleDefinition:
    defaults = dict(
        key=FAKE_MODULE_KEY, name="Fake Test Module",
        description="A fixture module registered only for this test file's own assertions.",
        version="0.0.1", default_enabled=True, implemented=False, get_router=lambda: None,
    )
    defaults.update(overrides)
    return ModuleDefinition(**defaults)


@pytest.fixture
def fake_module():
    """Registers a fake module into `INSTALLED_MODULES` for the duration
    of one test, rebuilding the registry cache before and after so the
    change (and its later removal) actually takes effect."""
    module_registry.INSTALLED_MODULES.append(_fake_module())
    build_registry(force=True)
    yield FAKE_MODULE_KEY
    module_registry.INSTALLED_MODULES[:] = [
        m for m in module_registry.INSTALLED_MODULES if m.key != FAKE_MODULE_KEY
    ]
    build_registry(force=True)


def _get_admin_user(db) -> User:
    return db.query(User).filter(User.email == "admin@example.com").first()


# --- Effective entitlement/enablement resolution ----------------------------


def test_effective_entitlement_and_enablement_all_four_combinations(client, admin_token, org_id, fake_module):
    db = SessionLocal()
    try:
        org_uuid = uuid_lib.UUID(org_id)

        # (a) entitled (default policy is OPEN, no override row) + enabled
        # (registry default_enabled=True, no override row).
        assert module_registry.is_module_entitled(db, org_uuid, fake_module) is True
        assert module_registry.is_module_enabled(db, org_uuid, fake_module) is True

        # (b) entitled + explicitly disabled via an OrganizationModuleEnablement row.
        enablement = OrganizationModuleEnablement(organization_id=org_uuid, module_key=fake_module, enabled=False, default_project_enabled=False)
        db.add(enablement)
        db.commit()
        assert module_registry.is_module_entitled(db, org_uuid, fake_module) is True
        assert module_registry.is_module_enabled(db, org_uuid, fake_module) is False

        # (c) not entitled, but an enablement row says enabled=True — the AND
        # logic must still yield an effective False.
        db.delete(enablement)
        db.commit()
        db.add(OrganizationModuleEntitlement(organization_id=org_uuid, module_key=fake_module, entitled=False))
        db.add(OrganizationModuleEnablement(organization_id=org_uuid, module_key=fake_module, enabled=True, default_project_enabled=True))
        db.commit()
        assert module_registry.is_module_entitled(db, org_uuid, fake_module) is False
        assert module_registry.is_module_enabled(db, org_uuid, fake_module) is False

        # (d) not entitled, no enablement row either.
        db.query(OrganizationModuleEnablement).filter(
            OrganizationModuleEnablement.organization_id == org_uuid,
            OrganizationModuleEnablement.module_key == fake_module,
        ).delete()
        db.commit()
        assert module_registry.is_module_entitled(db, org_uuid, fake_module) is False
        assert module_registry.is_module_enabled(db, org_uuid, fake_module) is False
    finally:
        db.close()


def test_org_modules_endpoint_reflects_computed_entitlement_and_enablement(client, admin_token, org_id, fake_module):
    resp = client.get(f"/api/v1/orgs/{org_id}/modules", headers=auth_headers(admin_token))
    assert resp.status_code == 200
    by_key = {m["module_key"]: m for m in resp.json()}
    assert by_key[fake_module]["entitled"] is True
    assert by_key[fake_module]["enabled"] is True
    assert by_key[fake_module]["default_enabled"] is True
    assert by_key[fake_module]["implemented"] is False

    db = SessionLocal()
    try:
        db.add(
            OrganizationModuleEntitlement(
                organization_id=uuid_lib.UUID(org_id), module_key=fake_module, entitled=False
            )
        )
        db.commit()
    finally:
        db.close()

    resp = client.get(f"/api/v1/orgs/{org_id}/modules", headers=auth_headers(admin_token))
    by_key = {m["module_key"]: m for m in resp.json()}
    # Non-entitled modules are included, not filtered out (greyed out client-side).
    assert by_key[fake_module]["entitled"] is False
    assert by_key[fake_module]["enabled"] is False


# --- require_org_module_enabled / require_project_module_enabled -----------


def test_require_org_module_enabled_404_for_unregistered_module(client, admin_token, org_id):
    db = SessionLocal()
    try:
        admin_user = _get_admin_user(db)
        dependency = require_org_module_enabled("this_module_key_is_not_registered_anywhere")
        with pytest.raises(HTTPException) as exc_info:
            dependency(organization_id=uuid_lib.UUID(org_id), request=_FakeRequest(), current_user=admin_user, db=db)
        assert exc_info.value.status_code == 404
    finally:
        db.close()


def test_require_org_module_enabled_404_when_disabled(client, admin_token, org_id, fake_module):
    db = SessionLocal()
    try:
        org_uuid = uuid_lib.UUID(org_id)
        db.add(OrganizationModuleEnablement(organization_id=org_uuid, module_key=fake_module, enabled=False, default_project_enabled=False))
        db.commit()
        admin_user = _get_admin_user(db)
        dependency = require_org_module_enabled(fake_module)
        with pytest.raises(HTTPException) as exc_info:
            dependency(organization_id=org_uuid, request=_FakeRequest(), current_user=admin_user, db=db)
        assert exc_info.value.status_code == 404
    finally:
        db.close()


def test_require_org_module_enabled_404_when_not_entitled(client, admin_token, org_id, fake_module):
    db = SessionLocal()
    try:
        org_uuid = uuid_lib.UUID(org_id)
        db.add(OrganizationModuleEntitlement(organization_id=org_uuid, module_key=fake_module, entitled=False))
        db.commit()
        admin_user = _get_admin_user(db)
        dependency = require_org_module_enabled(fake_module)
        with pytest.raises(HTTPException) as exc_info:
            dependency(organization_id=org_uuid, request=_FakeRequest(), current_user=admin_user, db=db)
        assert exc_info.value.status_code == 404
    finally:
        db.close()


def test_require_org_module_enabled_passes_when_effectively_enabled(client, admin_token, org_id, fake_module):
    db = SessionLocal()
    try:
        admin_user = _get_admin_user(db)
        dependency = require_org_module_enabled(fake_module)
        result = dependency(
            organization_id=uuid_lib.UUID(org_id), request=_FakeRequest(), current_user=admin_user, db=db
        )
        assert result.id == admin_user.id
    finally:
        db.close()


def test_require_project_module_enabled_404_when_disabled(client, admin_token, org_id, fake_module):
    project = create_project(client, admin_token, org_id, "Module Gating Project Disabled")
    db = SessionLocal()
    try:
        org_uuid = uuid_lib.UUID(org_id)
        db.add(OrganizationModuleEnablement(organization_id=org_uuid, module_key=fake_module, enabled=False, default_project_enabled=False))
        db.commit()
        admin_user = _get_admin_user(db)
        dependency = require_project_module_enabled(fake_module)
        with pytest.raises(HTTPException) as exc_info:
            dependency(
                project_id=uuid_lib.UUID(project["id"]), request=_FakeRequest(), current_user=admin_user, db=db
            )
        assert exc_info.value.status_code == 404
    finally:
        db.close()


def test_require_project_module_enabled_404_when_not_entitled(client, admin_token, org_id, fake_module):
    project = create_project(client, admin_token, org_id, "Module Gating Project Not Entitled")
    db = SessionLocal()
    try:
        org_uuid = uuid_lib.UUID(org_id)
        db.add(OrganizationModuleEntitlement(organization_id=org_uuid, module_key=fake_module, entitled=False))
        db.commit()
        admin_user = _get_admin_user(db)
        dependency = require_project_module_enabled(fake_module)
        with pytest.raises(HTTPException) as exc_info:
            dependency(
                project_id=uuid_lib.UUID(project["id"]), request=_FakeRequest(), current_user=admin_user, db=db
            )
        assert exc_info.value.status_code == 404
    finally:
        db.close()


def test_require_project_module_enabled_passes_when_effectively_enabled(client, admin_token, org_id, fake_module):
    project = create_project(client, admin_token, org_id, "Module Gating Project OK")
    db = SessionLocal()
    try:
        admin_user = _get_admin_user(db)
        dependency = require_project_module_enabled(fake_module)
        result = dependency(
            project_id=uuid_lib.UUID(project["id"]), request=_FakeRequest(), current_user=admin_user, db=db
        )
        assert result.id == admin_user.id
    finally:
        db.close()


# --- Registry merge logic ----------------------------------------------------


def test_build_registry_merges_entry_point_modules_when_allowed(monkeypatch):
    entry_point_module = _fake_module(key="entry_point_fake_allowed", name="Entry Point Fake Allowed")
    monkeypatch.setattr(module_registry, "_discover_entry_point_modules", lambda: [entry_point_module])
    monkeypatch.setenv("ALLOW_EXTERNAL_MODULES", "true")
    get_settings.cache_clear()
    try:
        registry = build_registry(force=True)
        assert "entry_point_fake_allowed" in registry
        assert registry["entry_point_fake_allowed"].name == "Entry Point Fake Allowed"
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
        build_registry(force=True)


def test_build_registry_excludes_entry_point_modules_when_disallowed(monkeypatch):
    entry_point_module = _fake_module(key="entry_point_fake_disallowed", name="Entry Point Fake Disallowed")
    monkeypatch.setattr(module_registry, "_discover_entry_point_modules", lambda: [entry_point_module])
    monkeypatch.delenv("ALLOW_EXTERNAL_MODULES", raising=False)
    get_settings.cache_clear()
    try:
        registry = build_registry(force=True)
        assert "entry_point_fake_disallowed" not in registry
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
        build_registry(force=True)


def test_installed_modules_always_win_over_a_colliding_external_key(monkeypatch):
    installed = _fake_module(key="collision_key_test", name="Installed Wins")
    external = _fake_module(key="collision_key_test", name="External Loses")
    module_registry.INSTALLED_MODULES.append(installed)
    monkeypatch.setattr(module_registry, "_discover_entry_point_modules", lambda: [external])
    monkeypatch.setenv("ALLOW_EXTERNAL_MODULES", "true")
    get_settings.cache_clear()
    try:
        registry = build_registry(force=True)
        assert registry["collision_key_test"].name == "Installed Wins"
    finally:
        module_registry.INSTALLED_MODULES[:] = [
            m for m in module_registry.INSTALLED_MODULES if m.key != "collision_key_test"
        ]
        monkeypatch.undo()
        get_settings.cache_clear()
        build_registry(force=True)


def test_allow_external_modules_false_never_calls_discovery_functions(monkeypatch):
    """Confirms sources 2/3 aren't merely filtered afterward when the flag
    is off, but never even invoked — monkeypatching both discovery
    functions to raise, then confirming `build_registry` doesn't raise."""

    def _boom_entry_points():
        raise AssertionError("_discover_entry_point_modules must not be called when ALLOW_EXTERNAL_MODULES is false")

    def _boom_path(path_str):
        raise AssertionError("_discover_path_modules must not be called when ALLOW_EXTERNAL_MODULES is false")

    monkeypatch.setattr(module_registry, "_discover_entry_point_modules", _boom_entry_points)
    monkeypatch.setattr(module_registry, "_discover_path_modules", _boom_path)
    monkeypatch.delenv("ALLOW_EXTERNAL_MODULES", raising=False)
    monkeypatch.setenv("EXTRA_MODULES_PATH", "/some/path/that/would/trigger/discovery/if/called")
    get_settings.cache_clear()
    try:
        build_registry(force=True)  # must not raise
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
        build_registry(force=True)


# --- import_all_module_models (Base.metadata auto-registration) -------------
#
# These monkeypatch `module_registry.importlib.import_module` instead of
# importing a fake models module: a real dynamic import would register a fake
# table on the process-wide `Base.metadata` for the whole session (SQLAlchemy
# cannot unregister a mapped class), and `test_schema_migrations_match_models.py`
# would then fail on a table absent from the migrated schema. The tests assert
# on what was called.
#
# Assertions check membership/subset, not equality: Compliance is a permanent
# `INSTALLED_MODULES` entry with its own `models_import_path`
# (`"app.modules.compliance.models"`), so every call also imports it.


def test_import_all_module_models_imports_every_declared_path(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(module_registry.importlib, "import_module", calls.append)
    fake_a = _fake_module(key="models_fake_a", models_import_path="fake.package.a.models")
    fake_b = _fake_module(key="models_fake_b", models_import_path="fake.package.b.models")
    module_registry.INSTALLED_MODULES.extend([fake_a, fake_b])
    build_registry(force=True)
    try:
        import_all_module_models()
        assert {"fake.package.a.models", "fake.package.b.models"} <= set(calls)
    finally:
        module_registry.INSTALLED_MODULES[:] = [
            m for m in module_registry.INSTALLED_MODULES if m.key not in {"models_fake_a", "models_fake_b"}
        ]
        build_registry(force=True)


def test_import_all_module_models_skips_a_module_with_no_models_import_path(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(module_registry.importlib, "import_module", calls.append)
    fake = _fake_module(key="models_fake_none")  # models_import_path defaults to None
    module_registry.INSTALLED_MODULES.append(fake)
    build_registry(force=True)
    try:
        import_all_module_models()
        assert "fake" not in " ".join(calls), "a module with no models_import_path must not trigger any import"
    finally:
        module_registry.INSTALLED_MODULES[:] = [
            m for m in module_registry.INSTALLED_MODULES if m.key != "models_fake_none"
        ]
        build_registry(force=True)


def test_import_all_module_models_one_failure_does_not_block_the_others(monkeypatch):
    """A module whose `models_import_path` fails to import (a typo, a
    genuine bug in that module) is logged and skipped — it must not abort
    every other module's own import."""
    calls: list[str] = []

    def _fake_import(path: str):
        if path == "fake.package.broken.models":
            raise ModuleNotFoundError(path)
        calls.append(path)

    monkeypatch.setattr(module_registry.importlib, "import_module", _fake_import)
    broken = _fake_module(key="models_fake_broken", models_import_path="fake.package.broken.models")
    healthy = _fake_module(key="models_fake_healthy", models_import_path="fake.package.healthy.models")
    module_registry.INSTALLED_MODULES.extend([broken, healthy])
    build_registry(force=True)
    try:
        import_all_module_models()  # must not raise
        assert "fake.package.healthy.models" in calls
    finally:
        module_registry.INSTALLED_MODULES[:] = [
            m for m in module_registry.INSTALLED_MODULES if m.key not in {"models_fake_broken", "models_fake_healthy"}
        ]
        build_registry(force=True)


# --- apply_external_module_migrations ----------------------------------------
#
# Each test uses a throwaway in-memory SQLite engine (`create_engine("sqlite://")`)
# instead of the shared Postgres test database, exercising the
# `engine.begin()`/`connection.execute(text(...))` mechanics `run_migrations(connection)`
# uses without touching shared state. `importlib.import_module` is monkeypatched
# (as above) so no fake module needs to exist on disk.


def test_apply_external_module_migrations_noop_when_disallowed(monkeypatch):
    def _boom(path):
        raise AssertionError("must not even attempt to import a migrations module when disallowed")

    monkeypatch.setattr(module_registry.importlib, "import_module", _boom)
    monkeypatch.delenv("ALLOW_EXTERNAL_MODULES", raising=False)
    get_settings.cache_clear()
    fake = _fake_module(key="migrations_fake_disallowed", migrations_import_path="fake.migrations")
    module_registry.INSTALLED_MODULES.append(fake)  # present in the registry, just not entitled to run
    build_registry(force=True)
    try:
        apply_external_module_migrations(create_engine("sqlite://"))  # must not raise
    finally:
        module_registry.INSTALLED_MODULES[:] = [
            m for m in module_registry.INSTALLED_MODULES if m.key != "migrations_fake_disallowed"
        ]
        get_settings.cache_clear()
        build_registry(force=True)


def test_apply_external_module_migrations_applies_for_an_external_module_when_allowed(monkeypatch):
    ran_with: list = []

    def _run_migrations(connection):
        connection.execute(text("CREATE TABLE widget (id INTEGER PRIMARY KEY)"))
        ran_with.append(connection)

    fake_migrations_module = SimpleNamespace(run_migrations=_run_migrations)
    monkeypatch.setattr(
        module_registry.importlib, "import_module",
        lambda path: fake_migrations_module if path == "fake.migrations.external" else (_ for _ in ()).throw(
            ModuleNotFoundError(path)
        ),
    )
    external = _fake_module(key="migrations_fake_external", migrations_import_path="fake.migrations.external")
    monkeypatch.setattr(module_registry, "_discover_entry_point_modules", lambda: [external])
    monkeypatch.setenv("ALLOW_EXTERNAL_MODULES", "true")
    get_settings.cache_clear()
    build_registry(force=True)
    engine = create_engine("sqlite://")
    try:
        apply_external_module_migrations(engine)
        assert len(ran_with) == 1
        with engine.connect() as conn:
            conn.execute(text("SELECT * FROM widget"))  # query-order-ok: only proves the table exists
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
        build_registry(force=True)


def test_apply_external_module_migrations_skips_a_first_party_module_even_if_declared(monkeypatch):
    """A module in `INSTALLED_MODULES` declaring `migrations_import_path`
    anyway must be ignored — first-party migrations go through the reviewed
    core Alembic chain, never this mechanism, regardless of what a
    first-party `ModuleDefinition` itself declares."""

    def _boom(path):
        raise AssertionError("a first-party module's migrations_import_path must never be imported")

    monkeypatch.setattr(module_registry.importlib, "import_module", _boom)
    monkeypatch.setenv("ALLOW_EXTERNAL_MODULES", "true")
    get_settings.cache_clear()
    fake = _fake_module(key="migrations_fake_first_party", migrations_import_path="fake.migrations.first_party")
    module_registry.INSTALLED_MODULES.append(fake)
    build_registry(force=True)
    try:
        apply_external_module_migrations(create_engine("sqlite://"))  # must not raise
    finally:
        module_registry.INSTALLED_MODULES[:] = [
            m for m in module_registry.INSTALLED_MODULES if m.key != "migrations_fake_first_party"
        ]
        monkeypatch.undo()
        get_settings.cache_clear()
        build_registry(force=True)


def test_apply_external_module_migrations_one_failure_does_not_block_the_others(monkeypatch):
    ran: list[str] = []

    def _broken_run_migrations(connection):
        raise RuntimeError("boom")

    def _healthy_run_migrations(connection):
        connection.execute(text("CREATE TABLE widget (id INTEGER PRIMARY KEY)"))
        ran.append("healthy")

    modules_by_path = {
        "fake.migrations.broken": SimpleNamespace(run_migrations=_broken_run_migrations),
        "fake.migrations.healthy": SimpleNamespace(run_migrations=_healthy_run_migrations),
    }
    monkeypatch.setattr(module_registry.importlib, "import_module", lambda path: modules_by_path[path])
    broken = _fake_module(key="migrations_fake_broken", migrations_import_path="fake.migrations.broken")
    healthy = _fake_module(key="migrations_fake_healthy", migrations_import_path="fake.migrations.healthy")
    monkeypatch.setattr(module_registry, "_discover_entry_point_modules", lambda: [broken, healthy])
    monkeypatch.setenv("ALLOW_EXTERNAL_MODULES", "true")
    get_settings.cache_clear()
    build_registry(force=True)
    try:
        apply_external_module_migrations(create_engine("sqlite://"))  # must not raise
        assert ran == ["healthy"]
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
        build_registry(force=True)


# --- Org-admin endpoints (/orgs/{id}/modules) --------------------------------


def test_org_modules_get_403_for_non_admin(client, admin_token, org_id, fake_module):
    create_org_user(client, admin_token, org_id, "plain_modules_reader@example.com", role="member")
    token = login(client, "plain_modules_reader@example.com", "Password123!")
    resp = client.get(f"/api/v1/orgs/{org_id}/modules", headers=auth_headers(token))
    assert resp.status_code == 403


def test_org_modules_put_403_for_non_admin(client, admin_token, org_id, fake_module):
    create_org_user(client, admin_token, org_id, "plain_modules_writer@example.com", role="member")
    token = login(client, "plain_modules_writer@example.com", "Password123!")
    resp = client.put(
        f"/api/v1/orgs/{org_id}/modules/{fake_module}", json={"enabled": False}, headers=auth_headers(token)
    )
    assert resp.status_code == 403


def test_org_admin_cannot_enable_a_non_entitled_module(client, admin_token, org_id, fake_module):
    db = SessionLocal()
    try:
        db.add(
            OrganizationModuleEntitlement(
                organization_id=uuid_lib.UUID(org_id), module_key=fake_module, entitled=False
            )
        )
        db.commit()
    finally:
        db.close()

    resp = client.put(
        f"/api/v1/orgs/{org_id}/modules/{fake_module}", json={"enabled": True}, headers=auth_headers(admin_token)
    )
    assert resp.status_code == 403
    assert "not entitled" in resp.json()["detail"].lower()


def test_org_modules_put_404_for_unregistered_module(client, admin_token, org_id):
    resp = client.put(
        f"/api/v1/orgs/{org_id}/modules/no-such-module", json={"enabled": True}, headers=auth_headers(admin_token)
    )
    assert resp.status_code == 404


def test_org_admin_can_toggle_an_entitled_module_and_it_is_audit_logged(client, admin_token, org_id, fake_module):
    resp = client.put(
        f"/api/v1/orgs/{org_id}/modules/{fake_module}", json={"enabled": False}, headers=auth_headers(admin_token)
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["enabled"] is False
    assert body["entitled"] is True

    db = SessionLocal()
    try:
        event = db.query(AuditEvent).filter(AuditEvent.action == "module.enablement_updated").first()
        assert event is not None
        assert event.detail["module_key"] == fake_module
        assert event.detail["enabled"] is False
    finally:
        db.close()


# --- Server-tier endpoints ----------------------------------------------------


def test_system_modules_requires_module_administrator_or_server_admin(client, admin_token, org_id, fake_module):
    create_org_user(client, admin_token, org_id, "plain_system_modules@example.com", role="member")
    token = login(client, "plain_system_modules@example.com", "Password123!")
    resp = client.get("/api/v1/system/modules", headers=auth_headers(token))
    assert resp.status_code == 403

    resp = client.get("/api/v1/system/modules", headers=auth_headers(admin_token))
    assert resp.status_code == 200
    assert fake_module in {m["module_key"] for m in resp.json()}


def test_org_admin_alone_cannot_access_system_module_endpoints(client, admin_token, fake_module):
    """Org admin is a different tier entirely from `MODULE_ADMINISTRATOR`/
    `SERVER_ADMIN` — must not implicitly satisfy this server-tier check."""
    _, other_admin_token = create_org_admin_in(client, admin_token, "Org For Module Registry Server Check")
    resp = client.get("/api/v1/system/modules", headers=auth_headers(other_admin_token))
    assert resp.status_code == 403


def test_module_administrator_can_use_the_full_server_tier_module_surface(client, admin_token, org_id, fake_module):
    user_id = create_org_user(client, admin_token, org_id, "module_admin_for_registry@example.com", role="member")
    resp = client.post(
        f"/api/v1/system/users/{user_id}/server-roles", json={"role": "module_administrator"},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 204
    token = login(client, "module_admin_for_registry@example.com", "Password123!")

    assert client.get("/api/v1/system/modules", headers=auth_headers(token)).status_code == 200
    assert client.get(
        f"/api/v1/system/orgs/{org_id}/module-entitlements", headers=auth_headers(token)
    ).status_code == 200

    resp = client.put(
        f"/api/v1/system/orgs/{org_id}/module-entitlements/{fake_module}", json={"entitled": False},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200
    assert resp.json()["entitled"] is False
    assert resp.json()["has_override"] is True


def test_system_org_module_entitlements_404_for_unknown_org(client, admin_token, fake_module):
    resp = client.get(
        f"/api/v1/system/orgs/{uuid_lib.uuid4()}/module-entitlements", headers=auth_headers(admin_token)
    )
    assert resp.status_code == 404

    resp = client.put(
        f"/api/v1/system/orgs/{uuid_lib.uuid4()}/module-entitlements/{fake_module}", json={"entitled": True},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 404


def test_system_org_module_entitlements_404_for_unknown_module_key(client, admin_token, org_id):
    resp = client.put(
        f"/api/v1/system/orgs/{org_id}/module-entitlements/no-such-module", json={"entitled": True},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 404


def test_system_org_module_entitlements_reflects_override_state(client, admin_token, org_id, fake_module):
    resp = client.get(f"/api/v1/system/orgs/{org_id}/module-entitlements", headers=auth_headers(admin_token))
    assert resp.status_code == 200
    by_key = {m["module_key"]: m for m in resp.json()}
    assert by_key[fake_module]["entitled"] is True
    assert by_key[fake_module]["has_override"] is False
    assert by_key[fake_module]["default_policy_used"] is True

    resp = client.put(
        f"/api/v1/system/orgs/{org_id}/module-entitlements/{fake_module}", json={"entitled": False},
        headers=auth_headers(admin_token),
    )
    assert resp.status_code == 200
    assert resp.json()["entitled"] is False
    assert resp.json()["has_override"] is True
    assert resp.json()["default_policy_used"] is False

    resp = client.get(f"/api/v1/system/orgs/{org_id}/module-entitlements", headers=auth_headers(admin_token))
    by_key = {m["module_key"]: m for m in resp.json()}
    assert by_key[fake_module]["entitled"] is False
    assert by_key[fake_module]["has_override"] is True


# --- `on_org_created` generic hook dispatch --------------


def test_run_on_org_created_hooks_calls_every_registered_hook(org_id):
    """`run_on_org_created_hooks` (`app.modules.registry`) is what
    `routers.orgs.create_organization`/`services.bootstrap.run_bootstrap`
    call, instead of importing a specific module (e.g. Compliance), to seed
    org-scoped defaults. Pins that the dispatch reaches a module's
    `on_org_created` hook with the right arguments and leaves a module with
    none (the default `None`) alone."""
    calls: list[tuple] = []
    module_registry.INSTALLED_MODULES.append(
        _fake_module(on_org_created=lambda db, organization_id: calls.append((db, organization_id)))
    )
    build_registry(force=True)
    try:
        db = SessionLocal()
        try:
            org_uuid = uuid_lib.UUID(org_id)
            run_on_org_created_hooks(db, org_uuid)
            assert calls == [(db, org_uuid)]
        finally:
            db.close()
    finally:
        module_registry.INSTALLED_MODULES[:] = [
            m for m in module_registry.INSTALLED_MODULES if m.key != FAKE_MODULE_KEY
        ]
        build_registry(force=True)


def test_run_on_org_created_hooks_skips_modules_with_no_hook(org_id, fake_module):
    """A module declaring no `on_org_created` (the default `None` — every
    module before this cleanup, and most modules generally) is simply
    skipped, not treated as an error — the same "declare nothing, get
    skipped" shape every other optional hook/field on `ModuleDefinition`
    already has."""
    db = SessionLocal()
    try:
        # Would raise if the dispatch loop tried to call `None` as a
        # function for `fake_module` (which declares no `on_org_created`).
        run_on_org_created_hooks(db, uuid_lib.UUID(org_id))
    finally:
        db.close()


# --- `org_creation_choices` / `on_org_created_with_choices` ---


def _register_fake_choice_module(*, default_selected: bool):
    calls: list[frozenset[str]] = []
    module = _fake_module(
        org_creation_choices=(
            OrgCreationChoiceOption(
                key="fake_test_module:opt_a", group_label="Fake Choices", label="Option A",
                description="Fake choice A.", default_selected=default_selected,
            ),
        ),
        on_org_created_with_choices=lambda db, organization_id, selected_keys: calls.append(selected_keys),
    )
    module_registry.INSTALLED_MODULES.append(module)
    build_registry(force=True)
    return calls


def _unregister_fake_module():
    module_registry.INSTALLED_MODULES[:] = [
        m for m in module_registry.INSTALLED_MODULES if m.key != FAKE_MODULE_KEY
    ]
    build_registry(force=True)


def test_get_org_creation_choices_includes_a_registered_modules_options():
    calls = _register_fake_choice_module(default_selected=True)
    try:
        keys = {option.key for option in get_org_creation_choices()}
        assert "fake_test_module:opt_a" in keys
    finally:
        _unregister_fake_module()
    assert calls == []  # sanity: listing options never calls the seeding hook


def test_default_org_creation_choice_keys_includes_only_default_selected_options():
    _register_fake_choice_module(default_selected=True)
    try:
        assert "fake_test_module:opt_a" in default_org_creation_choice_keys()
    finally:
        _unregister_fake_module()

    _register_fake_choice_module(default_selected=False)
    try:
        assert "fake_test_module:opt_a" not in default_org_creation_choice_keys()
    finally:
        _unregister_fake_module()


def test_run_on_org_created_hooks_falls_back_to_defaults_when_no_keys_given(org_id):
    """`selected_choice_keys=None` (the parameter's default — what a caller
    that predates this mechanism, e.g. `services.bootstrap.run_bootstrap`,
    implicitly passes) resolves to every `default_selected` option, not to
    an empty set — this is what keeps this mechanism backward compatible."""
    calls = _register_fake_choice_module(default_selected=True)
    try:
        db = SessionLocal()
        try:
            run_on_org_created_hooks(db, uuid_lib.UUID(org_id))
        finally:
            db.close()
        # The resolved set merges every module's default-selected options
        # (registered modules, e.g. Decision Management's ADR packs, take part
        # too) and a module filters to its own keys, so this asserts only that
        # the fake module's key is in what it received.
        assert len(calls) == 1
        assert "fake_test_module:opt_a" in calls[0]
    finally:
        _unregister_fake_module()


def test_run_on_org_created_hooks_respects_an_explicit_empty_selection(org_id):
    """An explicit empty set (a caller/form that unchecked every box) is
    honoured exactly — it must not be treated the same as `None`."""
    calls = _register_fake_choice_module(default_selected=True)
    try:
        db = SessionLocal()
        try:
            run_on_org_created_hooks(db, uuid_lib.UUID(org_id), frozenset())
        finally:
            db.close()
        assert calls == [frozenset()]
    finally:
        _unregister_fake_module()


def test_run_on_org_created_hooks_respects_an_explicit_selection(org_id):
    calls = _register_fake_choice_module(default_selected=False)
    try:
        db = SessionLocal()
        try:
            run_on_org_created_hooks(db, uuid_lib.UUID(org_id), frozenset({"fake_test_module:opt_a"}))
        finally:
            db.close()
        assert calls == [frozenset({"fake_test_module:opt_a"})]
    finally:
        _unregister_fake_module()


#: Type names a seed may hold before the module that will register them exists, each with the reason.
_RESERVED_LINK_ENDS = {"design": "Reserved for the Engineering Design module."}


def test_every_link_type_seed_names_a_registered_or_reserved_type():
    """A seed that names a type no module registers offers a link nobody can make, without any error."""
    from app.modules.registry import get_all_registered_artefact_types, get_module_registry

    registered = get_all_registered_artefact_types()
    unknown = {
        (definition.key, seed.forward_name, name)
        for definition in get_module_registry().values()
        for seed in definition.link_type_seeds
        for name in (*(seed.allowed_source_types or ()), *(seed.allowed_target_types or ()))
        if name not in registered and name not in _RESERVED_LINK_ENDS
    }
    assert not unknown, unknown
    assert not registered & set(_RESERVED_LINK_ENDS), "A registered type is no longer reserved; remove it from the list."


def test_every_retired_type_name_resolves_to_a_registered_type():
    from app.modules.registry import get_all_registered_artefact_types, get_retired_artefact_types

    registered = get_all_registered_artefact_types()
    for old, retired in get_retired_artefact_types().items():
        assert old not in registered and retired.into in registered, old
