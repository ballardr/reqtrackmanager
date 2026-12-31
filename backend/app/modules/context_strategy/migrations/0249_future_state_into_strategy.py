"""A Future State becomes a Strategy of the type "Future state"

Revision ID: 0249
Revises: 0248
Create Date: 2026-12-21

Creates the Strategy type lists (`strategy_type_definitions`, `project_strategy_types`), seeds "Strategy" and "Future state"
(prefix `FUT`) for every organisation, adds the type, `target_date` and `assumptions` columns to `strategy_versions`, copies
every Future State (record, versions, files) into the Strategy tables with its id and code, moves every shared row that names
the `future_state` type to `strategy` (links, tags, places, comments, audit events, configuration), merges the two kinds'
configuration with the stricter value winning (each tightening is an audit event of its owner), joins the Future State roles
to the Strategy roles (an audit event per organisation lists the principals that gain a role), folds the Future State counter
and prefix overrides into the Future state type, merges the sub-component switches (a kind a project had off becomes its
hidden type), and drops the Future State tables. A database built from the current models has no Future State table and is
left as it is. The pre-checks stop the upgrade with a message when two records would share a code.

The downgrade recreates the Future State tables from the records of the Future state type and gives the Future State roles
to every holder of the Strategy roles; the Strategy fields `objective`, `priority`, `time_horizon` of those records, the
`target_date` and `assumptions` of other Strategies, and any other Strategy type are not restored.

Table names, column names and conditions formatted into a statement are literals of this file (the reason for every
`nosemgrep`); values that come from rows are bound.
"""

import json
import logging
from collections.abc import Sequence
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from alembic import op
from app.services import record_type_merge as merge

revision: str = "0249"
down_revision: str | None = "0248"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger("alembic.runtime.migration")

_OLD = "future_state"
_NEW = "strategy"
_SUBTYPE = "Future state"
# Saved report layouts: a source of the old type reads the new type filtered to the sub-type, with the three fields that differ renamed.
_LAYOUT_RETYPE = merge.LayoutRetype(
    _OLD, _NEW, {"desired_state": "desired_future_state", "outcomes": "expected_outcomes", "success_measures": "measures_of_success"},
    {"field": "strategy_type", "op": "eq", "value": _SUBTYPE},
)
_STRATEGY_TYPE = "Strategy"
_DEFAULT_PREFIX = "FUT"
_MODULE = "context_strategy"
_KIND = "strategy_type"
_ROLE_KEYS = ("future_state_owner", "future_state_approver", "org_future_state_owner", "org_future_state_approver")
_PERMISSION_OLD = "future_state:"
_PERMISSION_NEW = "strategy:"


def _exists(conn: Connection, name: str) -> bool:
    """Whether a table exists."""
    return bool(conn.execute(text("SELECT to_regclass(:n) IS NOT NULL"), {"n": name}).scalar())


# --- Schema -------------------------------------------------------------------------------------------------------------


def _create_schema(conn: Connection) -> None:
    """Creates the type tables and the new `strategy_versions` columns (idempotent)."""
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS strategy_type_definitions (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            name VARCHAR(100) NOT NULL,
            sort_order INTEGER NOT NULL DEFAULT 0,
            is_active BOOLEAN NOT NULL DEFAULT true,
            code_prefix VARCHAR(5),
            CONSTRAINT uq_strategy_type_definitions_org_name UNIQUE (organization_id, name)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS project_strategy_types (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            org_type_id UUID REFERENCES strategy_type_definitions(id) ON DELETE SET NULL,
            name_override VARCHAR(100),
            display_order_override INTEGER,
            is_enabled BOOLEAN NOT NULL DEFAULT true,
            code_prefix VARCHAR(5),
            CONSTRAINT uq_project_strategy_types_project_org_type UNIQUE (project_id, org_type_id),
            CONSTRAINT ck_project_strategy_types_local_has_name CHECK (org_type_id IS NOT NULL OR name_override IS NOT NULL)
        )
        """
    )
    op.execute("ALTER TABLE strategy_versions ADD COLUMN IF NOT EXISTS target_date DATE")
    op.execute("ALTER TABLE strategy_versions ADD COLUMN IF NOT EXISTS assumptions TEXT NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE strategy_versions ALTER COLUMN assumptions DROP DEFAULT")
    op.execute(
        "ALTER TABLE strategy_versions ADD COLUMN IF NOT EXISTS org_strategy_type_id UUID "
        "REFERENCES strategy_type_definitions(id) ON DELETE SET NULL"
    )
    op.execute(
        "ALTER TABLE strategy_versions ADD COLUMN IF NOT EXISTS project_strategy_type_id UUID "
        "REFERENCES project_strategy_types(id) ON DELETE SET NULL"
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_strategy_versions_org_type ON strategy_versions (org_strategy_type_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_strategy_versions_project_type ON strategy_versions (project_strategy_type_id)")
    if not conn.execute(text("SELECT 1 FROM pg_constraint WHERE conname = 'ck_strategy_versions_one_type'")).scalar():
        op.execute(
            "ALTER TABLE strategy_versions ADD CONSTRAINT ck_strategy_versions_one_type "
            "CHECK (org_strategy_type_id IS NULL OR project_strategy_type_id IS NULL)"
        )


def _check_code_collisions(conn: Connection) -> None:
    """Stops the upgrade when a Future State and a Strategy of one owner hold the same code.

    Raises:
        RuntimeError: Naming the codes, so an administrator renumbers one before upgrading.
    """
    rows = conn.execute(text(
        "SELECT f.unique_code, f.project_id, f.organization_id FROM future_states f JOIN strategies s "
        "ON s.unique_code = f.unique_code AND s.project_id IS NOT DISTINCT FROM f.project_id "
        "AND s.organization_id IS NOT DISTINCT FROM f.organization_id ORDER BY f.unique_code, f.id"
    )).all()
    if rows:
        codes = ", ".join(sorted({row[0] for row in rows})[:20])
        raise RuntimeError(
            f"A Future State and a Strategy share a code ({codes}). Change the code prefix of one kind, renumber the "
            "records that clash, and run the upgrade again."
        )


# --- Types and records ----------------------------------------------------------------------------------------------------


def _seed_types(conn: Connection) -> None:
    """Gives every organisation the two default types; an organisation's `future_state` prefix override becomes the prefix
    of the Future state type."""
    conn.execute(text(
        "INSERT INTO strategy_type_definitions (id, organization_id, name, sort_order, is_active, code_prefix) "
        "SELECT gen_random_uuid(), o.id, :n, 0, true, NULL FROM organizations o ON CONFLICT DO NOTHING"
    ), {"n": _STRATEGY_TYPE})
    conn.execute(text(
        "INSERT INTO strategy_type_definitions (id, organization_id, name, sort_order, is_active, code_prefix) "
        "SELECT gen_random_uuid(), o.id, :n, 1, true, COALESCE((SELECT p.prefix FROM organization_code_prefixes p "
        "WHERE p.organization_id = o.id AND p.artefact_type = :old), :d) FROM organizations o ON CONFLICT DO NOTHING"
    ), {"n": _SUBTYPE, "old": _OLD, "d": _DEFAULT_PREFIX})


def _copy_future_states(conn: Connection) -> None:
    """Copies the Future State record, version and file rows into the Strategy tables with their ids."""
    conn.execute(text(
        "INSERT INTO strategies (id, created_at, updated_at, scope, organization_id, project_id, unique_code, creator_id) "
        "SELECT id, created_at, updated_at, scope, organization_id, project_id, unique_code, creator_id "
        "FROM future_states ORDER BY id"
    ))
    conn.execute(text("UPDATE record_outcomes SET artefact_type = 'strategy' WHERE artefact_type = 'future_state'"))
    conn.execute(text(
        "INSERT INTO strategy_versions (id, strategy_id, version_number, valid_from, valid_to, title, objective, current_state, "
        "desired_future_state, rationale, expected_outcomes, constraints, measures_of_success, target_date, assumptions, "
        "priority, time_horizon, status, change_note, created_by, created_at) SELECT id, future_state_id, version_number, "
        "valid_from, valid_to, title, '', current_state, desired_state, '', outcomes, constraints, success_measures, "
        "target_date, assumptions, 'medium', 'medium_term', status, change_note, created_by, created_at "
        "FROM future_state_versions ORDER BY id"
    ))
    conn.execute(text(
        "INSERT INTO strategy_files (id, strategy_id, file_id, linked_by, created_at) SELECT id, future_state_id, file_id, "
        "linked_by, created_at FROM future_state_files ORDER BY id"
    ))


def _assign_types(conn: Connection) -> None:
    """Gives every Strategy version its type: Future state for a copied record, Strategy for the rest. A project record
    names a passthrough row of its project, created here."""
    kind = "CASE WHEN s.id IN (SELECT id FROM future_states) THEN :fs ELSE :st END"
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    conn.execute(text(
        "INSERT INTO project_strategy_types (id, project_id, org_type_id, is_enabled) "
        f"SELECT gen_random_uuid(), x.project_id, x.org_type_id, true FROM (SELECT DISTINCT s.project_id, t.id AS org_type_id "  # noqa: S608
        "FROM strategies s JOIN projects p ON p.id = s.project_id JOIN strategy_type_definitions t "
        f"ON t.organization_id = p.organization_id AND t.name = {kind} WHERE s.project_id IS NOT NULL) x "
        "ON CONFLICT DO NOTHING"
    ), {"fs": _SUBTYPE, "st": _STRATEGY_TYPE})
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    conn.execute(text(
        "UPDATE strategy_versions v SET org_strategy_type_id = t.id FROM strategies s, strategy_type_definitions t "  # noqa: S608
        f"WHERE s.id = v.strategy_id AND s.organization_id IS NOT NULL AND t.organization_id = s.organization_id AND t.name = {kind}"
    ), {"fs": _SUBTYPE, "st": _STRATEGY_TYPE})
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    conn.execute(text(
        "UPDATE strategy_versions v SET project_strategy_type_id = pt.id FROM strategies s, projects p, "  # noqa: S608
        "strategy_type_definitions t, project_strategy_types pt WHERE s.id = v.strategy_id AND s.project_id IS NOT NULL "
        f"AND p.id = s.project_id AND t.organization_id = p.organization_id AND t.name = {kind} "
        "AND pt.project_id = s.project_id AND pt.org_type_id = t.id"
    ), {"fs": _SUBTYPE, "st": _STRATEGY_TYPE})


# --- Counters and prefixes -------------------------------------------------------------------------------------------------


def _fold_prefixes_and_counters(conn: Connection) -> None:
    """Moves a project's `future_state` prefix override onto its Future state type row and renames each `future_state`
    counter to `strategy:<prefix>` with the prefix the owner now numbers Future states with (the higher value wins when the
    target counter exists)."""
    conn.execute(text(
        "INSERT INTO project_strategy_types (id, project_id, org_type_id, is_enabled, code_prefix) "
        "SELECT gen_random_uuid(), c.project_id, t.id, true, c.prefix FROM project_code_prefixes c "
        "JOIN projects p ON p.id = c.project_id JOIN strategy_type_definitions t ON t.organization_id = p.organization_id "
        "AND t.name = :fs WHERE c.artefact_type = :old "
        "ON CONFLICT (project_id, org_type_id) DO UPDATE SET code_prefix = EXCLUDED.code_prefix"
    ), {"fs": _SUBTYPE, "old": _OLD})
    conn.execute(text("DELETE FROM project_code_prefixes WHERE artefact_type = :old"), {"old": _OLD})
    conn.execute(text("DELETE FROM organization_code_prefixes WHERE artefact_type = :old"), {"old": _OLD})
    _rename_counters(
        conn, "project_sequence_counters", "project_id",
        "SELECT COALESCE(pt.code_prefix, t.code_prefix) FROM projects p JOIN strategy_type_definitions t "
        "ON t.organization_id = p.organization_id AND t.name = :fs LEFT JOIN project_strategy_types pt "
        "ON pt.project_id = p.id AND pt.org_type_id = t.id WHERE p.id = c.project_id",
    )
    _rename_counters(
        conn, "organization_sequence_counters", "organization_id",
        "SELECT t.code_prefix FROM strategy_type_definitions t WHERE t.organization_id = c.organization_id AND t.name = :fs",
    )


def _rename_counters(conn: Connection, table: str, owner: str, prefix_sql: str) -> None:
    """Renames each `future_state` counter of `table` to `strategy:<prefix>`, keeping the higher value on a clash."""
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    rows = conn.execute(text(
        f"SELECT c.id, c.{owner}, c.next_seq, COALESCE(({prefix_sql}), :d) FROM {table} c "  # noqa: S608
        "WHERE c.artefact_type = :old ORDER BY c.id"
    ), {"old": _OLD, "fs": _SUBTYPE, "d": _DEFAULT_PREFIX}).all()
    for row_id, owner_id, next_seq, prefix in rows:
        target = f"{_NEW}:{prefix}"
        existing = conn.execute(
            # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
            text(f"SELECT id, next_seq FROM {table} WHERE {owner} = :o AND artefact_type = :t"),  # noqa: S608
            {"o": owner_id, "t": target},
        ).first()
        if existing is None:
            # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
            conn.execute(text(f"UPDATE {table} SET artefact_type = :t WHERE id = :i"), {"t": target, "i": row_id})  # noqa: S608
        else:
            conn.execute(
                # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
                text(f"UPDATE {table} SET next_seq = :n WHERE id = :i"),  # noqa: S608
                {"n": max(next_seq, existing[1]), "i": existing[0]},
            )
            # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
            conn.execute(text(f"DELETE FROM {table} WHERE id = :i"), {"i": row_id})  # noqa: S608


# --- Roles ---------------------------------------------------------------------------------------------------------------


def _widened_principals(conn: Connection) -> dict[Any, list[dict[str, Any]]]:
    """The principals that hold the Strategy role or the Future State role of a pair, but not both, by organisation. Each
    gains the other kind's capability when the roles join."""
    keys = ", ".join(f"'{key}'" for key in _ROLE_KEYS + tuple(key.replace("future_state", "strategy") for key in _ROLE_KEYS))
    sources = (
        ("user", "SELECT organization_id, user_id AS pid, project_id, scope_entity_id, role_key FROM user_module_roles"),
        ("group", "SELECT organization_id, org_group_id AS pid, project_id, scope_entity_id, role_key FROM group_module_roles"),
        (
            "project_group",
            "SELECT p.organization_id, g.project_group_id AS pid, p.id AS project_id, NULL::uuid AS scope_entity_id, "
            "g.role_key FROM project_group_module_roles g JOIN project_groups pg ON pg.id = g.project_group_id "
            "JOIN projects p ON p.id = pg.project_id",
        ),
    )
    module_tables = {"user": "user_module_roles", "group": "group_module_roles", "project_group": "project_group_module_roles"}
    found: dict[Any, list[dict[str, Any]]] = {}
    for kind, source in sources:
        alias = "g" if kind == "project_group" else module_tables[kind]
        module = f"{alias}.module_key = '{_MODULE}'"
        scoped = source + (f" WHERE {module}" if kind == "project_group" else f" WHERE {module}")
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        rows = conn.execute(text(
            f"SELECT organization_id, pid, project_id, replace(role_key, 'future_state', 'strategy') AS canonical, "  # noqa: S608
            f"bool_or(role_key LIKE '%future_state%') AS has_old FROM ({scoped}) r WHERE role_key IN ({keys}) "
            "GROUP BY organization_id, pid, project_id, scope_entity_id, canonical "
            "HAVING bool_or(role_key LIKE '%future_state%') <> bool_or(role_key NOT LIKE '%future_state%') "
            "ORDER BY organization_id, pid, canonical"
        )).all()
        for organization_id, pid, project_id, canonical, has_old in rows:
            found.setdefault(organization_id, []).append({
                "principal_kind": kind, "principal_id": str(pid), "project_id": str(project_id) if project_id else None,
                "role": canonical, "gains": _NEW if has_old else _OLD,
            })
    return found


def _record_widening(conn: Connection) -> int:
    """Writes one system-actor audit event per organisation listing the principals that gain a role, and logs the count."""
    total = 0
    for organization_id, gains in sorted(_widened_principals(conn).items(), key=lambda item: str(item[0])):
        total += len(gains)
        conn.execute(text(
            "INSERT INTO audit_events (id, organization_id, project_id, entity_type, entity_id, action, actor_id, detail, "
            "organization_control, created_at) VALUES (gen_random_uuid(), :o, NULL, 'record_type_merge', :e, "
            "'roles_widened', NULL, CAST(:d AS jsonb), false, now())"
        ), {
            "o": organization_id, "e": str(organization_id),
            "d": _json({"merged": _OLD, "into": _NEW, "principals_gaining_a_role": gains}),
        })
    logger.info("Future State roles joined the Strategy roles: %d principal role(s) gain a capability.", total)
    return total


def _json(value: Any) -> str:
    """`value` as a JSON document."""
    return json.dumps(value)


def _move_role_rows(conn: Connection, table: str, owner_columns: str) -> None:
    """Renames the Future State roles of a grant table to the Strategy roles, dropping a grant the principal already holds."""
    same = " AND ".join(f"n.{c} IS NOT DISTINCT FROM o.{c}" for c in owner_columns.split(", "))
    for old_key in _ROLE_KEYS:
        new_key = old_key.replace("future_state", "strategy")
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        conn.execute(text(
            f"DELETE FROM {table} o WHERE o.module_key = '{_MODULE}' AND o.role_key = :old "  # noqa: S608
            f"AND EXISTS (SELECT 1 FROM {table} n WHERE n.module_key = o.module_key AND n.role_key = :new AND {same})"
        ), {"old": old_key, "new": new_key})
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        conn.execute(text(
            f"UPDATE {table} SET role_key = :new WHERE module_key = '{_MODULE}' AND role_key = :old"  # noqa: S608
        ), {"old": old_key, "new": new_key})


def _move_colon_roles(conn: Connection, table: str, owner: str, extra: str = "") -> None:
    """Renames `context_strategy:<future state role>` keys of a table that stores `<module>:<role>`, dropping duplicates."""
    for old_key in _ROLE_KEYS:
        old_value, new_value = f"{_MODULE}:{old_key}", f"{_MODULE}:{old_key.replace('future_state', 'strategy')}"
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        conn.execute(text(
            f"DELETE FROM {table} o WHERE o.role_key = :old AND EXISTS (SELECT 1 FROM {table} n "  # noqa: S608
            f"WHERE n.{owner} = o.{owner} AND n.role_key = :new AND n.role_kind = o.role_kind{extra})"
        ), {"old": old_value, "new": new_value})
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        conn.execute(text(f"UPDATE {table} SET role_key = :new WHERE role_key = :old"), {"old": old_value, "new": new_value})  # noqa: S608


def _move_roles(conn: Connection) -> None:
    """Joins the Future State roles to the Strategy roles in every table that holds one, and the custom roles'
    permissions."""
    _record_widening(conn)
    _move_role_rows(conn, "user_module_roles", "user_id, organization_id, project_id, scope_entity_id")
    _move_role_rows(conn, "group_module_roles", "org_group_id, organization_id, project_id, scope_entity_id")
    _move_role_rows(conn, "project_group_module_roles", "project_group_id")
    for old_key in _ROLE_KEYS:
        value_old, value_new = f"{_MODULE}:{old_key}", f"{_MODULE}:{old_key.replace('future_state', 'strategy')}"
        conn.execute(text(
            "DELETE FROM managed_grants o WHERE o.role_key = :old AND EXISTS (SELECT 1 FROM managed_grants n WHERE "
            "n.project_id = o.project_id AND n.source_key = o.source_key AND n.requirement_id = o.requirement_id "
            "AND n.group_type = o.group_type AND n.group_id = o.group_id AND n.kind = o.kind AND n.role_key = :new)"
        ), {"old": value_old, "new": value_new})
        conn.execute(text("UPDATE managed_grants SET role_key = :new WHERE role_key = :old"), {"old": value_old, "new": value_new})
    _move_colon_roles(conn, "governance_approval_policy_roles", "policy_id")
    _move_colon_roles(conn, "governance_required_group_roles", "required_group_id")
    conn.execute(text(
        "DELETE FROM custom_role_permissions o WHERE o.permission LIKE :old AND EXISTS (SELECT 1 FROM custom_role_permissions n "
        "WHERE n.custom_role_id = o.custom_role_id AND n.permission = :new_prefix || substr(o.permission, :len))"
    ), {"old": _PERMISSION_OLD + "%", "new_prefix": _PERMISSION_NEW, "len": len(_PERMISSION_OLD) + 1})
    conn.execute(text(
        "UPDATE custom_role_permissions SET permission = :new_prefix || substr(permission, :len) WHERE permission LIKE :old"
    ), {"old": _PERMISSION_OLD + "%", "new_prefix": _PERMISSION_NEW, "len": len(_PERMISSION_OLD) + 1})
    conn.execute(text("DELETE FROM module_role_definitions WHERE module_key = :m AND role_key = ANY(:k)"), {"m": _MODULE, "k": list(_ROLE_KEYS)})


# --- Sub-component switches ------------------------------------------------------------------------------------------------


def _merge_switches(conn: Connection) -> None:
    """Replaces the `strategy` and `future_state` sub-component switches with one `strategy` switch that is on where either
    was, and hides in a project the type whose own switch was off, so no project gains a capability."""
    conn.execute(text(
        "UPDATE organization_module_subcomponent_defaults s SET enabled = s.enabled OR f.enabled, "
        "default_project_enabled = s.default_project_enabled OR f.default_project_enabled FROM "
        "organization_module_subcomponent_defaults f WHERE s.organization_id = f.organization_id AND s.module_key = :m "
        "AND f.module_key = :m AND s.subcomponent_key = 'strategy' AND f.subcomponent_key = :old"
    ), {"m": _MODULE, "old": _OLD})
    conn.execute(text(
        "UPDATE organization_module_subcomponent_defaults SET subcomponent_key = 'strategy' WHERE module_key = :m "
        "AND subcomponent_key = :old AND NOT EXISTS (SELECT 1 FROM organization_module_subcomponent_defaults x WHERE "
        "x.organization_id = organization_module_subcomponent_defaults.organization_id AND x.module_key = :m "
        "AND x.subcomponent_key = 'strategy')"
    ), {"m": _MODULE, "old": _OLD})
    conn.execute(text("DELETE FROM organization_module_subcomponent_defaults WHERE module_key = :m AND subcomponent_key = :old"),
                 {"m": _MODULE, "old": _OLD})

    rows = conn.execute(text(
        "SELECT p.id, p.organization_id, "
        "COALESCE((SELECT x.enabled FROM project_module_subcomponent_enablements x WHERE x.project_id = p.id AND x.module_key = :m "
        "AND x.subcomponent_key = 'strategy'), (SELECT d.default_project_enabled FROM organization_module_subcomponent_defaults d "
        "WHERE d.organization_id = p.organization_id AND d.module_key = :m AND d.subcomponent_key = 'strategy'), true) AS strategy_on, "
        "COALESCE((SELECT x.enabled FROM project_module_subcomponent_enablements x WHERE x.project_id = p.id AND x.module_key = :m "
        "AND x.subcomponent_key = :old), true) AS future_on, "
        "EXISTS (SELECT 1 FROM project_module_subcomponent_enablements x WHERE x.project_id = p.id AND x.module_key = :m "
        "AND x.subcomponent_key IN ('strategy', :old)) AS has_row "
        "FROM projects p ORDER BY p.id"
    ), {"m": _MODULE, "old": _OLD}).all()
    for project_id, organization_id, strategy_on, future_on, has_row in rows:
        merged = bool(strategy_on or future_on)
        if has_row or not merged:
            conn.execute(text("DELETE FROM project_module_subcomponent_enablements WHERE project_id = :p AND module_key = :m "
                              "AND subcomponent_key IN ('strategy', :old)"), {"p": project_id, "m": _MODULE, "old": _OLD})
            conn.execute(text(
                "INSERT INTO project_module_subcomponent_enablements (id, created_at, updated_at, project_id, module_key, "
                "subcomponent_key, enabled) VALUES (gen_random_uuid(), now(), now(), :p, :m, 'strategy', :e)"
            ), {"p": project_id, "m": _MODULE, "e": merged})
        if strategy_on != future_on and merged:
            hidden = _STRATEGY_TYPE if not strategy_on else _SUBTYPE
            conn.execute(text(
                "INSERT INTO project_definition_suppressions (project_id, definition_kind, org_definition_id) "
                "SELECT :p, :k, t.id FROM strategy_type_definitions t WHERE t.organization_id = :o AND t.name = :n "
                "ON CONFLICT DO NOTHING"
            ), {"p": project_id, "k": _KIND, "o": organization_id, "n": hidden})
    conn.execute(text("DELETE FROM project_module_subcomponent_enablements WHERE module_key = :m AND subcomponent_key = :old"),
                 {"m": _MODULE, "old": _OLD})


def _merge_configuration_requirements(conn: Connection, log: merge.MergeLog) -> None:
    """Renames a `future_state` sub-component requirement of a profile or project to `strategy`; a requirement the owner
    already has keeps the stricter level and enforcement."""
    levels = {"informational": 0, "warning": 1, "required": 2}
    enforcement = {"check": 0, "apply": 1, "lock": 2}
    table = "governance_configuration_requirements"
    rows = merge.fetch_rows(conn, table, "sub_component", _OLD)
    for row in rows:
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        target = conn.execute(text(
            f"SELECT id, level, enforcement FROM {table} WHERE profile_id IS NOT DISTINCT FROM :pr AND project_id IS NOT DISTINCT FROM :p "  # noqa: S608
            "AND kind = :k AND key = :key AND sub_component = :new"
        ), {"pr": row["profile_id"], "p": row["project_id"], "k": row["kind"], "key": row["key"], "new": _NEW}).first()
        if target is None:
            # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
            conn.execute(text(f"UPDATE {table} SET sub_component = :new WHERE id = :i"), {"new": _NEW, "i": row["id"]})  # noqa: S608
            continue
        level = max(row["level"], target[1], key=lambda v: levels.get(v, 0))
        enforced = max(row["enforcement"], target[2], key=lambda v: enforcement.get(v, 0))
        if (level, enforced) != (target[1], target[2]):
            log.tightened(row, table, "a configuration requirement of the Strategy part is now the stricter of the two")
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        conn.execute(text(f"UPDATE {table} SET level = :l, enforcement = :e WHERE id = :i"),  # noqa: S608
                     {"l": level, "e": enforced, "i": target[0]})
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        conn.execute(text(f"DELETE FROM {table} WHERE id = :i"), {"i": row["id"]})  # noqa: S608


# --- Upgrade --------------------------------------------------------------------------------------------------------------


def upgrade() -> None:
    """Merges the Future State tables, shared rows, configuration and roles into Strategy (see the module docstring)."""
    conn = op.get_bind()
    if not _exists(conn, "future_states"):
        return
    _check_code_collisions(conn)
    expected = conn.execute(text("SELECT (SELECT count(*) FROM future_states), (SELECT count(*) FROM future_state_versions), "
                                 "(SELECT count(*) FROM future_state_files), (SELECT count(*) FROM strategies)")).one()
    _create_schema(conn)
    _seed_types(conn)
    _copy_future_states(conn)
    _assign_types(conn)
    _fold_prefixes_and_counters(conn)

    log = merge.MergeLog(conn, _OLD, _NEW)
    merge.retype_ids(conn, _OLD, _NEW)
    merge.retype_names(conn, _OLD, _NEW, _SUBTYPE, merge.config_merges(log))
    merge.retype_rule_json(conn, _OLD, _NEW, _SUBTYPE)
    merge.retype_report_layouts(conn, _LAYOUT_RETYPE)
    _merge_configuration_requirements(conn, log)
    _move_roles(conn)
    _merge_switches(conn)
    log.flush()

    counts = conn.execute(text("SELECT (SELECT count(*) FROM strategies), (SELECT count(*) FROM strategy_versions "
                               "WHERE id IN (SELECT id FROM future_state_versions)), (SELECT count(*) FROM strategy_files "
                               "WHERE id IN (SELECT id FROM future_state_files))")).one()
    if counts[0] != expected[0] + expected[3] or counts[1] != expected[1] or counts[2] != expected[2]:
        raise RuntimeError("The Future State rows were not all copied into the Strategy tables; the upgrade is stopped.")
    op.execute("DROP TABLE future_state_files")
    op.execute("DROP TABLE future_state_versions")
    op.execute("DROP TABLE future_states")


# --- Downgrade ------------------------------------------------------------------------------------------------------------


def _recreate_future_state_tables() -> None:
    """Recreates the three Future State tables as they were."""
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS future_states (
            id UUID PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            scope VARCHAR(20) NOT NULL,
            organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
            project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
            unique_code VARCHAR(64) NOT NULL,
            creator_id UUID NOT NULL REFERENCES users(id),
            CONSTRAINT uq_future_states_project_unique_code UNIQUE (project_id, unique_code),
            CONSTRAINT uq_future_states_organization_unique_code UNIQUE (organization_id, unique_code),
            CONSTRAINT ck_future_states_scope_matches_owner CHECK (
                (scope = 'organization' AND organization_id IS NOT NULL AND project_id IS NULL) OR
                (scope = 'project' AND project_id IS NOT NULL AND organization_id IS NULL))
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_future_states_organization_id ON future_states (organization_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_future_states_project_id ON future_states (project_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS future_state_versions (
            id UUID PRIMARY KEY,
            future_state_id UUID NOT NULL REFERENCES future_states(id) ON DELETE CASCADE,
            version_number INTEGER NOT NULL,
            valid_from TIMESTAMPTZ NOT NULL,
            valid_to TIMESTAMPTZ,
            title VARCHAR(300) NOT NULL,
            current_state TEXT NOT NULL DEFAULT '',
            desired_state TEXT NOT NULL DEFAULT '',
            target_date DATE,
            outcomes TEXT NOT NULL DEFAULT '',
            success_measures TEXT NOT NULL DEFAULT '',
            constraints TEXT NOT NULL DEFAULT '',
            assumptions TEXT NOT NULL DEFAULT '',
            status VARCHAR(20) NOT NULL,
            change_note TEXT NOT NULL DEFAULT '',
            created_by UUID NOT NULL REFERENCES users(id),
            created_at TIMESTAMPTZ NOT NULL,
            UNIQUE (future_state_id, version_number)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_future_state_versions_current ON future_state_versions (future_state_id) "
        "WHERE valid_to IS NULL"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS future_state_files (
            id UUID PRIMARY KEY,
            future_state_id UUID NOT NULL REFERENCES future_states(id) ON DELETE CASCADE,
            file_id UUID NOT NULL REFERENCES file_assets(id) ON DELETE CASCADE,
            linked_by UUID NOT NULL REFERENCES users(id),
            created_at TIMESTAMPTZ NOT NULL,
            UNIQUE (future_state_id, file_id)
        )
        """
    )


def _restore_future_state_records(conn: Connection) -> str:
    """Moves the records of the Future state type back into the Future State tables.

    Returns:
        The `SELECT id` subquery naming the moved records (the ids are kept after the Strategy rows are deleted by the caller).
    """
    conn.execute(text(
        "CREATE TEMPORARY TABLE _moved_future_states ON COMMIT DROP AS SELECT s.id FROM strategies s "
        "JOIN strategy_versions v ON v.strategy_id = s.id AND v.valid_to IS NULL LEFT JOIN strategy_type_definitions ot "
        "ON ot.id = v.org_strategy_type_id LEFT JOIN project_strategy_types pt ON pt.id = v.project_strategy_type_id "
        "LEFT JOIN strategy_type_definitions pot ON pot.id = pt.org_type_id "
        "WHERE lower(COALESCE(ot.name, pt.name_override, pot.name, '')) = lower(:fs)"
    ), {"fs": _SUBTYPE})
    selection = "SELECT id FROM _moved_future_states"
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    conn.execute(text(
        "INSERT INTO future_states (id, created_at, updated_at, scope, organization_id, project_id, unique_code, creator_id) "
        "SELECT id, created_at, updated_at, scope, organization_id, project_id, unique_code, creator_id "
        f"FROM strategies WHERE id IN ({selection})"  # noqa: S608
    ))
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    conn.execute(text(
        f"UPDATE record_outcomes SET artefact_type = 'future_state' WHERE artefact_type = 'strategy' AND artefact_id IN ({selection})"  # noqa: S608
    ))
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    conn.execute(text(
        "INSERT INTO future_state_versions (id, future_state_id, version_number, valid_from, valid_to, title, current_state, "
        "desired_state, target_date, outcomes, success_measures, constraints, assumptions, status, change_note, created_by, "
        "created_at) SELECT id, strategy_id, version_number, valid_from, valid_to, title, current_state, desired_future_state, "
        "target_date, expected_outcomes, measures_of_success, constraints, assumptions, status, change_note, created_by, "
        f"created_at FROM strategy_versions WHERE strategy_id IN ({selection})"  # noqa: S608
    ))
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    conn.execute(text(
        "INSERT INTO future_state_files (id, future_state_id, file_id, linked_by, created_at) SELECT id, strategy_id, file_id, "
        f"linked_by, created_at FROM strategy_files WHERE strategy_id IN ({selection})"  # noqa: S608
    ))
    return selection


def _downgrade_roles(conn: Connection) -> None:
    """Gives every holder of a Strategy role the matching Future State role and renames the custom permissions back."""
    for table, owner in (
        ("user_module_roles", "user_id, module_key, organization_id, project_id, scope_entity_id, granted_by"),
        ("group_module_roles", "org_group_id, module_key, organization_id, project_id, scope_entity_id, granted_by"),
    ):
        for old_key in _ROLE_KEYS:
            new_key = old_key.replace("future_state", "strategy")
            columns = owner.split(", ")
            select = ", ".join(columns)
            # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
            conn.execute(text(
                f"INSERT INTO {table} (id, created_at, updated_at, role_key, {select}) "  # noqa: S608
                f"SELECT gen_random_uuid(), now(), now(), :old, {select} FROM {table} WHERE module_key = :m AND role_key = :new"
            ), {"old": old_key, "new": new_key, "m": _MODULE})
    for old_key in _ROLE_KEYS:
        new_key = old_key.replace("future_state", "strategy")
        conn.execute(text(
            "INSERT INTO project_group_module_roles (id, created_at, updated_at, project_group_id, module_key, role_key, granted_by) "
            "SELECT gen_random_uuid(), now(), now(), project_group_id, module_key, :old, granted_by FROM project_group_module_roles "
            "WHERE module_key = :m AND role_key = :new"
        ), {"old": old_key, "new": new_key, "m": _MODULE})
    conn.execute(text(
        "INSERT INTO custom_role_permissions (id, created_at, updated_at, custom_role_id, permission) "
        "SELECT gen_random_uuid(), now(), now(), custom_role_id, :old_prefix || substr(permission, :len) "
        "FROM custom_role_permissions WHERE permission LIKE :new ON CONFLICT DO NOTHING"
    ), {"old_prefix": _PERMISSION_OLD, "len": len(_PERMISSION_NEW) + 1, "new": _PERMISSION_NEW + "%"})


def downgrade() -> None:
    """Recreates the Future State tables from the records of the Future state type (see the module docstring)."""
    conn = op.get_bind()
    if _exists(conn, "future_states") or not _exists(conn, "strategy_type_definitions"):
        return
    _recreate_future_state_tables()
    selection = _restore_future_state_records(conn)
    merge.retype_ids(conn, _NEW, _OLD, selection)
    merge.retype_report_layouts(conn, _LAYOUT_RETYPE.reversed())
    conn.execute(text("UPDATE project_sequence_counters SET artefact_type = :o WHERE artefact_type LIKE 'strategy:%'"), {"o": _OLD})
    conn.execute(text("UPDATE organization_sequence_counters SET artefact_type = :o WHERE artefact_type LIKE 'strategy:%'"), {"o": _OLD})
    for table, subtype_column in (
        ("governance_approval_policies", "subtype"), ("governance_baseline_required_fields", "subtype"),
        ("governance_traceability_rules", "source_subtype"),
    ):
        type_column = "source_type" if table == "governance_traceability_rules" else "artefact_type"
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        conn.execute(text(
            f"UPDATE {table} SET {type_column} = :o, {subtype_column} = NULL WHERE {type_column} = :n AND {subtype_column} = :s"  # noqa: S608
        ), {"o": _OLD, "n": _NEW, "s": _SUBTYPE})
    _downgrade_roles(conn)
    conn.execute(text("DELETE FROM project_definition_suppressions WHERE definition_kind = :k"), {"k": _KIND})
    conn.execute(text(
        "INSERT INTO organization_module_subcomponent_defaults (id, created_at, updated_at, organization_id, module_key, "
        "subcomponent_key, enabled, default_project_enabled) SELECT gen_random_uuid(), now(), now(), organization_id, module_key, "
        ":o, enabled, default_project_enabled FROM organization_module_subcomponent_defaults WHERE module_key = :m "
        "AND subcomponent_key = 'strategy'"
    ), {"o": _OLD, "m": _MODULE})
    conn.execute(text(
        "INSERT INTO project_module_subcomponent_enablements (id, created_at, updated_at, project_id, module_key, "
        "subcomponent_key, enabled) SELECT gen_random_uuid(), now(), now(), project_id, module_key, :o, enabled "
        "FROM project_module_subcomponent_enablements WHERE module_key = :m AND subcomponent_key = 'strategy'"
    ), {"o": _OLD, "m": _MODULE})
    conn.execute(text("DELETE FROM strategy_files WHERE strategy_id IN (SELECT id FROM future_states)"))
    conn.execute(text("DELETE FROM strategy_versions WHERE strategy_id IN (SELECT id FROM future_states)"))
    conn.execute(text("DELETE FROM strategies WHERE id IN (SELECT id FROM future_states)"))
    op.execute("DROP INDEX IF EXISTS ix_strategy_versions_org_type")
    op.execute("DROP INDEX IF EXISTS ix_strategy_versions_project_type")
    op.execute("ALTER TABLE strategy_versions DROP CONSTRAINT IF EXISTS ck_strategy_versions_one_type")
    for column in ("project_strategy_type_id", "org_strategy_type_id", "assumptions", "target_date"):
        op.execute(f"ALTER TABLE strategy_versions DROP COLUMN IF EXISTS {column}")
    op.execute("DROP TABLE IF EXISTS project_strategy_types")
    op.execute("DROP TABLE IF EXISTS strategy_type_definitions")
