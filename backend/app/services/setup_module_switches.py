"""
Module: services.setup_module_switches

The setup-file section that carries one module's switches: whether the module is on and each of its sub-components, at the
organisation level (the floor and the default a new project gets) and at the project level (the project's own state).

Responsibilities:
- Read the effective switches as rows (`kind` `module` or `subcomponent`) and write the ones that differ through
  `services.module_switches`, so a switch is checked, held and audited as on the settings screens.
- Reconcile managed group grants once after a changed switch, as the screens do.

Design decisions:
- Only a switch whose value differs from the destination's is written, so an import never creates an override row or an audit
  event for a value already in force.
- The module itself may be switched on by an import (within the organisation's entitlement); a switch a hold keeps on, an
  organisation's floor or a missing entitlement refuses that one row.
- Replace changes nothing here: a switch the file lacks is never reset, because every module state always has a value.
- Organisation-level switches need an organisation administrator and project-level ones project settings authority, as the
  screens do.

Dependencies: `services.module_switches`, `modules.registry`, `services.managed_grants`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from fastapi import HTTPException

from app.modules import registry
from app.modules.seams import SetupScope, SetupSection
from app.services import managed_grants, module_switches
from app.services.setup_files import rows_section
from app.services.setup_sections_core import _org_admin_only


def module_switches_section(module_key: str) -> SetupSection:
    """The switches section of `module_key`.

    Args:
        module_key: A registered module.

    Returns:
        The section (key `switches`, both levels), which works while the module is off, since it is what switches it on.
    """
    def read(scope: SetupScope) -> list[dict[str, Any]]:
        """The effective switches of the module and its sub-components at the destination's level."""
        db = scope.db
        definition = registry.get_module_registry()[module_key]
        if scope.project is not None:
            rows: list[dict[str, Any]] = [{
                "kind": "module", "enabled": registry.is_module_enabled_for_project(db, scope.project.id, module_key),
            }]
            rows += [
                {
                    "kind": "subcomponent", "key": sub.key,
                    "enabled": registry.is_module_subcomponent_enabled(db, scope.project.id, module_key, sub.key),
                }
                for sub in definition.sub_components if not sub.organization_only
            ]
            return rows
        org_id = scope.organization.id
        rows = [{
            "kind": "module", "enabled": registry.is_module_enabled(db, org_id, module_key),
            "default_project_enabled": registry.resolve_default_project_enabled(db, org_id, module_key),
        }]
        for sub in definition.sub_components:
            state = registry.resolve_org_subcomponent_state(db, org_id, module_key, sub.key)
            enabled, default = state if state is not None else (sub.default_enabled, sub.default_enabled)
            rows.append({"kind": "subcomponent", "key": sub.key, "enabled": enabled, "default_project_enabled": default})
        return rows

    def row_key(row: Mapping[str, Any]) -> str:
        """`module`, or `subcomponent:<key>`."""
        return "module" if row.get("kind") == "module" else f"subcomponent:{row.get('key', '')}"

    def write(scope: SetupScope, rows: list[dict[str, Any]], warn: Callable[[str], None]) -> dict[str, str]:
        """Sets each switch that differs; the module first, so its sub-components are judged against the new state."""
        db, actor = scope.db, scope.user.id
        held = {row_key(r): r for r in read(scope)}
        refused: dict[str, str] = {}
        changed = False
        ordered = sorted(rows, key=lambda r: 0 if r.get("kind") == "module" else 1)
        for row in ordered:
            key = row_key(row)
            now = held.get(key)
            if now is None:
                refused[key] = "This sub-component does not exist here."
                warn(f"{key}: {refused[key]}")
                continue
            enabled = bool(row.get("enabled"))
            default = row.get("default_project_enabled")
            default = None if default is None else bool(default)
            if enabled == now["enabled"] and (scope.project is not None or default is None or default == now.get("default_project_enabled")):
                continue
            savepoint = db.begin_nested()
            try:
                if scope.project is not None:
                    if row.get("kind") == "module":
                        module_switches.set_project_module(db, scope.project, module_key, enabled=enabled, actor_id=actor)
                    else:
                        module_switches.set_project_subcomponent(db, scope.project, module_key, str(row.get("key")), enabled=enabled, actor_id=actor)
                elif row.get("kind") == "module":
                    module_switches.set_org_module(
                        db, scope.organization.id, module_key, enabled=enabled, default_project_enabled=default, actor_id=actor,
                    )
                else:
                    module_switches.set_org_subcomponent(
                        db, scope.organization.id, module_key, str(row.get("key")), enabled=enabled,
                        default_project_enabled=default, actor_id=actor,
                    )
            except HTTPException as error:
                savepoint.rollback()
                refused[key] = str(error.detail)
                warn(f"{key}: {error.detail}")
                continue
            savepoint.commit()
            changed = True
        if changed:
            if scope.project is not None:
                managed_grants.sync_project(db, scope.project, actor=scope.user)
            else:
                managed_grants.sync_organization(db, scope.organization.id, actor=scope.user)
        return refused

    return rows_section(
        key="switches", name="Module and sub-component switches",
        description="Whether the module and each of its parts are on. An organisation also carries the default a new project gets.",
        levels=("organisation", "project"), read=read, write=write, remove=None, row_key=row_key,
        label=lambda r: "Module" if r.get("kind") == "module" else str(r.get("key", "")), allowed=_org_admin_only,
        works_when_module_off=True,
    )
