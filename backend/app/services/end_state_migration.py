"""
Module: services.end_state_migration

The SQL a migration runs to move a record type from its own end states (`superseded`, `retired`, `archived`, `closed`,
`resolved`, `declined`, ...) onto the standard ones (`withdrawn` with a reason, `completed`, `cancelled`, `rejected`), and
back on a downgrade.

Responsibilities:
- `insert_outcomes`: write the `record_outcomes` overlay row of every record that becomes Withdrawn (or a duplicate
  Rejected), choosing the organisation's reason name of the kind, before the states change.
- `rename_states`: change the stored values of a status column with a plain mapping.
- `restore_outcomes`: the downgrade of `insert_outcomes` plus `rename_states`, mapping a Withdrawn record back by its
  reason kind and deleting the overlay.
- `seed_reasons`: one reason name per kind for every organisation that has none.

Design decisions:
- Plain SQL against table names, never ORM models: a migration must not depend on models later changes remove.
- The overlay is written first, from the old values, then the states are renamed; the order matters and is the caller's.
- A migrated withdrawal starts its reinstate window at the record's last change (`updated_at`), so a record that was
  retired long ago is not offered Reinstate.
- A record's owner is its project's organisation, else the record's own `organization_id` (`has_organization`).
- The reason name is the organisation's first name of the kind; an organisation with none (a bare kind) gets a null
  definition and the kind's label, which the application accepts.

Dependencies: `alembic.op`.
"""

from __future__ import annotations

from collections.abc import Mapping

from sqlalchemy import text

from alembic import op

REASON_LABEL: Mapping[str, str] = {
    "superseded": "Superseded", "retired": "Retired", "archived": "Archived", "revoked": "Revoked",
}
_KINDS = ("superseded", "retired", "archived", "revoked")


def table_exists(name: str) -> bool:
    """Whether a table exists (a database built from the current models already has the new shape)."""
    return bool(op.get_bind().execute(text("SELECT to_regclass(:n) IS NOT NULL"), {"n": name}).scalar())


def column_exists(table: str, column: str) -> bool:
    """Whether a column exists on a table."""
    return bool(op.get_bind().execute(
        text("SELECT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = :t AND column_name = :c)"),
        {"t": table, "c": column},
    ).scalar())


def seed_reasons() -> None:
    """Gives every organisation without reason names one per kind."""
    conn = op.get_bind()
    for order, kind in enumerate(_KINDS):
        conn.execute(text(
            "INSERT INTO withdrawal_reason_definitions (id, created_at, updated_at, organization_id, name, kind, sort_order, is_active) "
            "SELECT gen_random_uuid(), now(), now(), o.id, :name, :kind, :order, true FROM organizations o "
            "WHERE NOT EXISTS (SELECT 1 FROM withdrawal_reason_definitions d WHERE d.organization_id = o.id)"
        ), {"name": REASON_LABEL[kind], "kind": kind, "order": order})


def insert_outcomes(
    *, artefact_type: str, from_sql: str, where_sql: str, id_expr: str, project_expr: str, organization_expr: str, reason_kind: str,
    previous_state: str, when_expr: str = "now()", end_kind: str = "withdrawn", successor_sql: tuple[str, str] | None = None,
) -> None:
    """Writes the overlay rows of the records selected by `from_sql` and `where_sql` (over the record table, alias `r`).

    Args:
        artefact_type: The registered record type.
        from_sql: `FROM` and any joins of the selection over the old values.
        where_sql: The condition selecting the records that become Withdrawn.
        id_expr: The record id expression.
        project_expr: The project id expression (`NULL` for an organisation-owned record).
        organization_expr: The organisation id expression for a record the organisation owns (`NULL` otherwise).
        reason_kind: The reason kind (`superseded`, `retired`, `archived`, `revoked`), or an empty string for a Rejected
            duplicate, which has no reason.
        previous_state: The state Reinstate restores.
        when_expr: When the withdrawal happened.
        end_kind: `withdrawn`, or `rejected` for a duplicate.
        successor_sql: `(successor type, successor id expression)` when the record names one.
    """
    conn = op.get_bind()
    successor_type, successor_id = successor_sql if successor_sql else ("NULL", "NULL")
    conn.execute(text(
        f"""
        INSERT INTO record_outcomes (
            id, created_at, updated_at, artefact_type, artefact_id, project_id, organization_id, end_kind,
            reason_definition_id, reason_kind, reason_name, previous_state, successor_type, successor_id
        )
        SELECT gen_random_uuid(), {when_expr}, now(), :artefact_type, {id_expr}, {project_expr}, {organization_expr}, :end_kind,
               d.id, NULLIF(:reason_kind, ''), CASE WHEN :reason_kind = '' THEN NULL ELSE COALESCE(d.name, :label) END,
               :previous_state, {successor_type}, {successor_id}
        {from_sql}
        LEFT JOIN LATERAL (
            SELECT wd.id, wd.name FROM withdrawal_reason_definitions wd
            WHERE wd.organization_id = COALESCE(
                (SELECT pr.organization_id FROM projects pr WHERE pr.id = {project_expr}), {organization_expr}
            ) AND wd.kind = :reason_kind
            ORDER BY wd.sort_order, wd.id LIMIT 1
        ) d ON true
        WHERE {where_sql}
        ON CONFLICT (artefact_type, artefact_id) DO NOTHING
        """  # noqa: S608 - fragments are the migration's own literals, never user input
    ), {
        "artefact_type": artefact_type, "end_kind": end_kind, "reason_kind": reason_kind,
        "label": REASON_LABEL.get(reason_kind, ""), "previous_state": previous_state,
    })


def rename_states(table: str, column: str, mapping: Mapping[str, str], where: str = "true") -> None:
    """Changes stored status values: every row whose `column` is a key of `mapping` takes the mapped value.

    Args:
        table: The table.
        column: The status column.
        mapping: `{old value: new value}`.
        where: Extra SQL condition on the rows (alias-free).
    """
    if not mapping:
        return
    conn = op.get_bind()
    for old, new in mapping.items():
        conn.execute(
            text(f"UPDATE {table} SET {column} = :new WHERE {column} = :old AND ({where})"),  # noqa: S608
            {"old": old, "new": new},
        )


def rename_lifecycle_config(artefact_type: str, mapping: Mapping[str, str]) -> None:
    """Renames state keys in the lifecycle settings of one type: a project's turned-off states and an organisation's
    required states.

    Args:
        artefact_type: The registered record type.
        mapping: `{old state key: new state key}`.
    """
    conn = op.get_bind()
    for old, new in mapping.items():
        conn.execute(text(
            "UPDATE project_lifecycle_settings SET disabled_states = ("  # noqa: S608
            "SELECT COALESCE(jsonb_agg(CASE WHEN s = :old THEN :new ELSE s END ORDER BY ord), '[]'::jsonb) "
            "FROM jsonb_array_elements_text(disabled_states) WITH ORDINALITY AS e(s, ord)) "
            "WHERE artefact_type = :t AND jsonb_exists(disabled_states, :old)"
        ), {"t": artefact_type, "old": old, "new": new})
        conn.execute(text(
            "UPDATE organization_lifecycle_requirements SET state = :new WHERE artefact_type = :t AND state = :old"
        ), {"t": artefact_type, "old": old, "new": new})


def restore_outcomes(
    *, artefact_type: str, table: str, column: str, by_kind: Mapping[str, str], withdrawn_default: str,
    id_column: str = "id",
) -> None:
    """Maps Withdrawn records back to their old states by the overlay's reason kind, then removes the overlay.

    Args:
        artefact_type: The registered record type.
        table: The table holding the status (the record table, or a version table).
        column: The status column.
        by_kind: `{reason kind: old state}`.
        withdrawn_default: The old state of a Withdrawn row with no overlay or an unmapped reason.
        id_column: The record id column of `table` (the version table's foreign key for a versioned type).
    """
    conn = op.get_bind()
    for kind, old in by_kind.items():
        conn.execute(text(
            f"UPDATE {table} t SET {column} = :old FROM record_outcomes o "  # noqa: S608
            f"WHERE t.{id_column} = o.artefact_id AND o.artefact_type = :type AND o.reason_kind = :kind AND t.{column} = 'withdrawn'"
        ), {"old": old, "type": artefact_type, "kind": kind})
    conn.execute(text(f"UPDATE {table} SET {column} = :old WHERE {column} = 'withdrawn'"), {"old": withdrawn_default})  # noqa: S608


def delete_outcomes(artefact_type: str) -> None:
    """Removes every overlay of a type (the downgrade, after the states are restored)."""
    op.get_bind().execute(text("DELETE FROM record_outcomes WHERE artefact_type = :t"), {"t": artefact_type})


def migrate_versioned(
    *, artefact_type: str, record_table: str, version_table: str, fk: str, approved_states: tuple[str, ...],
    withdrawn_from: Mapping[str, str], never_approved_to: str, has_organization: bool = True,
    renames: Mapping[str, str] | None = None, flag_column: str = "is_archived",
) -> None:
    """Moves a versioned type (status on its version rows) onto the standard end states.

    A record whose current version has an old state in `withdrawn_from` becomes Withdrawn with that reason when it was ever
    in an `approved_states` state, else returns to `never_approved_to` with the archive flag; an approved record that carries
    the archive flag becomes Withdrawn (Archived); every other old value takes its `renames` entry in every version.

    Args:
        artefact_type: The registered record type.
        record_table: The record table (alias `r`: `id`, `project_id`, optionally `organization_id`, the archive flag).
        version_table: The version table (`status`, `valid_to`, `version_number`).
        fk: The version table's column naming the record.
        approved_states: The states that count as in force.
        withdrawn_from: `{old state: reason kind}` of the states that become Withdrawn.
        never_approved_to: The state a never-approved record of an old end state returns to.
        has_organization: Whether the record table has an `organization_id` column.
        renames: `{old state: new state}` applied to every version after the moves.
        flag_column: The archive flag column.
    """
    conn = op.get_bind()
    org = "r.organization_id" if has_organization else "NULL"
    approved_sql = ", ".join(f"'{s}'" for s in approved_states)
    current = f"FROM {record_table} r JOIN {version_table} v ON v.{fk} = r.id AND v.valid_to IS NULL"
    ever = f"EXISTS (SELECT 1 FROM {version_table} h WHERE h.{fk} = r.id AND h.status IN ({approved_sql}))"
    last_approved = (
        f"(SELECT h.status FROM {version_table} h WHERE h.{fk} = r.id AND h.status IN ({approved_sql}) "
        "ORDER BY h.version_number DESC LIMIT 1)"
    )
    for old, kind in withdrawn_from.items():
        insert_outcomes(
            artefact_type=artefact_type, from_sql=current, where_sql=f"v.status = '{old}' AND {ever}", id_expr="r.id",
            project_expr="r.project_id", organization_expr=org, reason_kind=kind, previous_state=approved_states[-1],
            when_expr="v.created_at",
        )
    flagged = f"v.status IN ({approved_sql}) AND r.{flag_column}"
    insert_outcomes(
        artefact_type=artefact_type, from_sql=current, where_sql=flagged, id_expr="r.id", project_expr="r.project_id",
        organization_expr=org, reason_kind="archived", previous_state=approved_states[-1], when_expr="v.created_at",
    )
    # Reinstate restores the last in-force state a record had, not the newest of the list.
    conn.execute(text(
        f"UPDATE record_outcomes o SET previous_state = {last_approved.replace('r.id', 'o.artefact_id')} "  # noqa: S608
        f"WHERE o.artefact_type = :t AND {last_approved.replace('r.id', 'o.artefact_id')} IS NOT NULL"
    ), {"t": artefact_type})
    for old in withdrawn_from:
        conn.execute(text(
            f"UPDATE {record_table} r SET {flag_column} = true FROM {version_table} v "  # noqa: S608
            f"WHERE v.{fk} = r.id AND v.valid_to IS NULL AND v.status = '{old}' AND NOT {ever}"
        ))
        conn.execute(text(
            f"UPDATE {version_table} v SET status = :to FROM {record_table} r "  # noqa: S608
            f"WHERE v.{fk} = r.id AND v.valid_to IS NULL AND v.status = '{old}' AND NOT {ever}"
        ), {"to": never_approved_to})
    conn.execute(text(
        f"UPDATE {version_table} v SET status = 'withdrawn' FROM {record_table} r "  # noqa: S608
        f"WHERE v.{fk} = r.id AND v.valid_to IS NULL AND {flagged}"
    ))
    rename_states(version_table, "status", {**{old: "withdrawn" for old in withdrawn_from}, **(renames or {})})


def unmigrate_versioned(
    *, artefact_type: str, version_table: str, fk: str, by_kind: Mapping[str, str], default: str,
) -> None:
    """The downgrade of `migrate_versioned`: Withdrawn current versions go back by their overlay's reason kind (an Archived
    one back to the state it left, keeping the archive flag), history versions to `default`, and the overlays are removed.

    Args:
        artefact_type: The registered record type.
        version_table: The version table.
        fk: The version table's record column.
        by_kind: `{reason kind: old state}`; the reason `archived` is restored to the overlay's `previous_state`.
        default: The old state of a Withdrawn version with no overlay and of every historical Withdrawn version.
    """
    conn = op.get_bind()
    conn.execute(text(
        f"UPDATE {version_table} v SET status = o.previous_state FROM record_outcomes o "  # noqa: S608
        f"WHERE v.{fk} = o.artefact_id AND o.artefact_type = :t AND o.reason_kind = 'archived' AND v.status = 'withdrawn' "
        "AND v.valid_to IS NULL AND o.previous_state IS NOT NULL"
    ), {"t": artefact_type})
    for kind, old in by_kind.items():
        conn.execute(text(
            f"UPDATE {version_table} v SET status = :old FROM record_outcomes o "  # noqa: S608
            f"WHERE v.{fk} = o.artefact_id AND o.artefact_type = :t AND o.reason_kind = :kind AND v.status = 'withdrawn'"
        ), {"old": old, "t": artefact_type, "kind": kind})
    conn.execute(text(f"UPDATE {version_table} SET status = :d WHERE status = 'withdrawn'"), {"d": default})  # noqa: S608
    delete_outcomes(artefact_type)
