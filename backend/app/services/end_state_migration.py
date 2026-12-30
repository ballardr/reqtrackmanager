"""
Module: services.end_state_migration

The SQL a migration runs to move a record type from its own end states (`superseded`, `retired`, `archived`, `closed`,
`cancelled`, ...) and its archive flag onto the standard ones (Withdrawn or Abandoned with a reason, Completed, Rejected),
and back on a downgrade.

Responsibilities:
- `seed_reasons`: one reason name per kind for every organisation that has none.
- `insert_outcomes`: write the `record_outcomes` overlay row of every selected record that becomes Withdrawn, Abandoned or
  Rejected, choosing the organisation's reason name of the kind, before the states change.
- `rename_states`, `rename_lifecycle_config`: change stored status values and the per-state lifecycle settings.
- `migrate_versioned` and `migrate_flat`: the whole conversion of one type (status on its version rows, or on the record
  itself): old end states, the archive flag, renames, and the removal of the flag columns.
- `unmigrate_versioned`, `unmigrate_flat`, `restore_outcomes`, `delete_outcomes`: the downgrade.

Design decisions:
- Plain SQL against table names, never ORM models: a migration must not depend on models later changes remove.
- Identifiers and conditions cannot be bind parameters, so they are formatted into the statement; each is a literal of the
  calling migration, never a stored or supplied value (the reason for every `nosemgrep` here). Values that come from rows
  are always bound.
- The overlay is written first, from the old values, then the states are renamed; the order matters and is the caller's.
- A migrated end starts its reinstate window at the record's last change (`updated_at`), so a record retired long ago is
  not offered Reinstate.
- A record's owner is its project's organisation, else the record's own `organization_id` (`has_organization`).
- The reason name is the organisation's first name of the kind; an organisation with none (a bare kind) gets a null
  definition and the kind's label, which the application accepts.
- An archive flag on a record in force becomes Withdrawn (reason Retired); on a record in a working state, Abandoned
  (reason Other); on a record already in an end state it only disappears.

Dependencies: `alembic.op`.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text

from alembic import op

REASON_LABEL: Mapping[str, str] = {
    "superseded": "Superseded", "retired": "Retired", "revoked": "Revoked", "not_needed": "Not needed",
    "replaced": "Replaced", "inactive": "Inactive", "other": "Other",
}
#: Reason kind, the end kind it serves (`None` for both), in the order an organisation lists them.
_KINDS: tuple[tuple[str, str | None], ...] = (
    ("superseded", "withdrawn"), ("retired", "withdrawn"), ("revoked", "withdrawn"), ("not_needed", "abandoned"),
    ("replaced", "abandoned"), ("inactive", "abandoned"), ("other", None),
)
_FLAG_COLUMNS = ("is_archived", "archived_at", "archived_by")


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
    for order, (kind, end_kind) in enumerate(_KINDS):
        conn.execute(text(
            "INSERT INTO end_reason_definitions (id, created_at, updated_at, organization_id, name, kind, end_kind, sort_order, is_active) "
            "SELECT gen_random_uuid(), now(), now(), o.id, :name, :kind, :end_kind, :order, true FROM organizations o "
            "WHERE NOT EXISTS (SELECT 1 FROM end_reason_definitions d WHERE d.organization_id = o.id)"
        ), {"name": REASON_LABEL[kind], "kind": kind, "end_kind": end_kind, "order": order})


def insert_outcomes(
    *, artefact_type: str, from_sql: str, where_sql: str, id_expr: str, project_expr: str, organization_expr: str, reason_kind: str,
    previous_state: str, when_expr: str = "now()", end_kind: str = "withdrawn", successor_sql: tuple[str, str] | None = None,
) -> None:
    """Writes the overlay rows of the records selected by `from_sql` and `where_sql` (over the record table, alias `r`).

    Args:
        artefact_type: The registered record type.
        from_sql: `FROM` and any joins of the selection over the old values.
        where_sql: The condition selecting the records that end.
        id_expr: The record id expression.
        project_expr: The project id expression (`NULL` for an organisation-owned record).
        organization_expr: The organisation id expression for a record the organisation owns (`NULL` otherwise).
        reason_kind: The reason kind (`superseded`, `retired`, `revoked`, `not_needed`, `replaced`, `inactive`, `other`), or
            an empty string for a Rejected duplicate, which has no reason.
        previous_state: The state Reinstate or Restart returns to.
        when_expr: When the end happened.
        end_kind: `withdrawn`, `abandoned`, or `rejected` for a duplicate.
        successor_sql: `(successor type, successor id expression)` when the record names one.
    """
    conn = op.get_bind()
    successor_type, successor_id = successor_sql if successor_sql else ("NULL", "NULL")
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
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
            SELECT wd.id, wd.name FROM end_reason_definitions wd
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
            # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
            text(f"UPDATE {table} SET {column} = :new WHERE {column} = :old AND ({where})"),  # noqa: S608
            {"old": old, "new": new},
        )


def rename_lifecycle_config(artefact_type: str, mapping: Mapping[str, str]) -> None:
    """Renames state keys in the lifecycle settings of one type: a project's turned-off states and an organisation's
    required states. A merged state stays on unless every state merged into it was off.

    Args:
        artefact_type: The registered record type.
        mapping: `{old state key: new state key}`; several old keys may share one new key.
    """
    conn = op.get_bind()
    by_new: dict[str, list[str]] = {}
    for old, new in mapping.items():
        by_new.setdefault(new, []).append(old)
    rows = conn.execute(
        text("SELECT id, disabled_states FROM project_lifecycle_settings WHERE artefact_type = :t ORDER BY id"), {"t": artefact_type},
    ).all()
    for row_id, disabled in rows:
        current = list(disabled or [])
        updated = list(current)
        for new, olds in by_new.items():
            if not any(o in updated for o in olds):
                continue
            all_off = all(o in updated for o in olds)
            updated = [s for s in updated if s not in olds]
            if all_off and new not in updated:
                updated.append(new)
        if updated != current:
            conn.execute(
                text("UPDATE project_lifecycle_settings SET disabled_states = CAST(:v AS jsonb) WHERE id = :i"),
                {"v": json.dumps(updated), "i": row_id},
            )
    for new, olds in by_new.items():
        conn.execute(text(
            "DELETE FROM organization_lifecycle_requirements r WHERE artefact_type = :t AND state = ANY(:olds) AND EXISTS ("
            "SELECT 1 FROM organization_lifecycle_requirements k WHERE k.artefact_type = r.artefact_type "
            "AND k.organization_id = r.organization_id AND k.state = :new)"
        ), {"t": artefact_type, "olds": olds, "new": new})
        conn.execute(text(
            "UPDATE organization_lifecycle_requirements SET state = :new WHERE artefact_type = :t AND state = ANY(:olds)"
        ), {"t": artefact_type, "olds": olds, "new": new})


@dataclass(frozen=True)
class _Shape:
    """Where a type's status lives, as SQL fragments.

    Attributes:
        record_table: The record table (alias `r`).
        from_sql: The `FROM` (with the join to the current version of a versioned type).
        status: The status expression over `from_sql`.
        when: The expression for when an end happened, before the archive instant is known.
        version_table: The version table of a versioned type, else `None`.
        fk: The version table's record column.
        column: The status column of a flat type.
    """

    record_table: str
    from_sql: str
    status: str
    when: str
    version_table: str | None
    fk: str | None
    column: str

    def update(self, to: str, where: str) -> str:
        """The `UPDATE` setting the current status of the records matching `where` (over the old values) to `to`."""
        if self.version_table is None:
            return f"UPDATE {self.record_table} r SET {self.column} = '{to}' WHERE {where}"  # noqa: S608
        return (
            f"UPDATE {self.version_table} vv SET status = '{to}' FROM {self.record_table} r "  # noqa: S608
            f"WHERE vv.{self.fk} = r.id AND vv.valid_to IS NULL AND vv.id IN ("
            f"SELECT v.id FROM {self.record_table} r JOIN {self.version_table} v ON v.{self.fk} = r.id AND v.valid_to IS NULL "
            f"WHERE {where})"
        )


def _in(column: str, values: Sequence[str]) -> str:
    """`column IN (...)` over literals (`false` for none)."""
    return f"{column} IN ({', '.join(repr(v) for v in values)})" if values else "false"


def _convert(
    shape: _Shape, *, artefact_type: str, ever_sql: str, approved_states: Sequence[str], working_states: Sequence[str],
    withdrawn_from: Mapping[str, str], abandoned_from: Mapping[str, str], renames: Mapping[str, str] | None,
    flag_column: str | None, has_organization: bool, successors: Mapping[str, tuple[str, str]] | None,
) -> None:
    """Runs the conversion described on `migrate_versioned` over one `_Shape`."""
    org = "r.organization_id" if has_organization else "NULL"
    previous = approved_states[-1] if approved_states else working_states[0]
    first = working_states[0]
    flagged = flag_column is not None and column_exists(shape.record_table, flag_column)
    archived_when = (
        f"COALESCE(r.archived_at, {shape.when})" if flagged and column_exists(shape.record_table, "archived_at") else shape.when
    )
    common: dict[str, Any] = {"artefact_type": artefact_type, "id_expr": "r.id", "project_expr": "r.project_id", "organization_expr": org}
    for old, kind in withdrawn_from.items():
        insert_outcomes(
            **common, from_sql=shape.from_sql, where_sql=f"{shape.status} = '{old}' AND {ever_sql}", reason_kind=kind,
            previous_state=previous, when_expr=shape.when, successor_sql=(successors or {}).get(old),
        )
        insert_outcomes(
            **common, from_sql=shape.from_sql, where_sql=f"{shape.status} = '{old}' AND NOT ({ever_sql})", reason_kind="other",
            previous_state=first, when_expr=shape.when, end_kind="abandoned",
        )
    for old, kind in abandoned_from.items():
        insert_outcomes(
            **common, from_sql=shape.from_sql, where_sql=f"{shape.status} = '{old}'", reason_kind=kind,
            previous_state=first, when_expr=shape.when, end_kind="abandoned",
        )
    in_force = f"{_in(shape.status, approved_states)} AND r.{flag_column}" if flagged else "false"
    working = f"{_in(shape.status, working_states)} AND r.{flag_column}" if flagged else "false"
    if flagged:
        insert_outcomes(
            **common, from_sql=shape.from_sql, where_sql=in_force, reason_kind="retired", previous_state=previous,
            when_expr=archived_when,
        )
        insert_outcomes(
            **common, from_sql=shape.from_sql, where_sql=working, reason_kind="other", previous_state=first,
            when_expr=archived_when, end_kind="abandoned",
        )
    conn = op.get_bind()
    for old in withdrawn_from:
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        conn.execute(text(shape.update("withdrawn", f"{shape.status} = '{old}' AND {ever_sql}")))
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        conn.execute(text(shape.update("abandoned", f"{shape.status} = '{old}' AND NOT ({ever_sql})")))
    for old in abandoned_from:
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        conn.execute(text(shape.update("abandoned", f"{shape.status} = '{old}'")))
    if flagged:
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        conn.execute(text(shape.update("withdrawn", in_force)))
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        conn.execute(text(shape.update("abandoned", working)))
        for column in _FLAG_COLUMNS:
            # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
            conn.execute(text(f"ALTER TABLE {shape.record_table} DROP COLUMN IF EXISTS {column}"))  # noqa: S608
    if shape.version_table is None:
        rename_states(shape.record_table, shape.column, renames or {})
    else:
        rename_states(shape.version_table, "status", renames or {})


def migrate_versioned(
    *, artefact_type: str, record_table: str, version_table: str, fk: str, approved_states: tuple[str, ...],
    working_states: tuple[str, ...], withdrawn_from: Mapping[str, str] | None = None,
    abandoned_from: Mapping[str, str] | None = None, renames: Mapping[str, str] | None = None, has_organization: bool = True,
    flag_column: str | None = "is_archived", successors: Mapping[str, tuple[str, str]] | None = None,
) -> None:
    """Moves a versioned type (status on its version rows) onto the standard end states.

    A record whose current version has an old state in `withdrawn_from` becomes Withdrawn with that reason when it was ever
    in an `approved_states` state, else Abandoned (reason Other); a current version in `abandoned_from` becomes Abandoned
    with that reason; a record carrying the archive flag becomes Withdrawn (Retired) from an approved state or Abandoned
    (Other) from a working state; every other old value takes its `renames` entry in every version; the flag columns
    are dropped.

    Args:
        artefact_type: The registered record type.
        record_table: The record table (alias `r`: `id`, `project_id`, optionally `organization_id`, the archive flag).
        version_table: The version table (`status`, `valid_to`, `version_number`).
        fk: The version table's column naming the record.
        approved_states: The states that count as in force (their last is what Reinstate restores).
        working_states: The states that count as not yet in force (their first is what Restart returns to).
        withdrawn_from: `{old state: reason kind}` of the states that become Withdrawn.
        abandoned_from: `{old state: reason kind}` of the states that become Abandoned.
        renames: `{old state: new state}` applied to every version after the moves.
        has_organization: Whether the record table has an `organization_id` column.
        flag_column: The archive flag column, or `None` when the table has none.
        successors: `{old state: (successor type, successor id expression)}` for a state that names its successor.
    """
    ever = (
        f"EXISTS (SELECT 1 FROM {version_table} h WHERE h.{fk} = r.id AND {_in('h.status', approved_states)})"
    )
    shape = _Shape(
        record_table=record_table,
        from_sql=f"FROM {record_table} r JOIN {version_table} v ON v.{fk} = r.id AND v.valid_to IS NULL",
        status="v.status", when="v.created_at", version_table=version_table, fk=fk, column="status",
    )
    _convert(
        shape, artefact_type=artefact_type, ever_sql=ever, approved_states=approved_states, working_states=working_states,
        withdrawn_from=withdrawn_from or {}, abandoned_from=abandoned_from or {}, renames=renames, flag_column=flag_column,
        has_organization=has_organization, successors=successors,
    )
    last_approved = (
        f"(SELECT h.status FROM {version_table} h WHERE h.{fk} = o.artefact_id AND {_in('h.status', approved_states)} "
        "ORDER BY h.version_number DESC LIMIT 1)"
    )
    # Reinstate restores the last in-force state a record had, not the newest of the list.
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    op.get_bind().execute(text(
        f"UPDATE record_outcomes o SET previous_state = {last_approved} "  # noqa: S608
        f"WHERE o.artefact_type = :t AND o.end_kind = 'withdrawn' AND {last_approved} IS NOT NULL"
    ), {"t": artefact_type})


def migrate_flat(
    *, artefact_type: str, table: str, approved_states: tuple[str, ...], working_states: tuple[str, ...],
    withdrawn_from: Mapping[str, str] | None = None, abandoned_from: Mapping[str, str] | None = None,
    renames: Mapping[str, str] | None = None, has_organization: bool = False, column: str = "status",
    flag_column: str | None = "is_archived", successors: Mapping[str, tuple[str, str]] | None = None,
) -> None:
    """The conversion of `migrate_versioned` for a type whose status is a column of the record table itself.

    A record has no history, so every `withdrawn_from` state is taken as one the record was in force in.

    Args:
        artefact_type: The registered record type.
        table: The record table.
        approved_states: The states that count as in force.
        working_states: The states that count as not yet in force.
        withdrawn_from: `{old state: reason kind}` of the states that become Withdrawn.
        abandoned_from: `{old state: reason kind}` of the states that become Abandoned.
        renames: `{old state: new state}`.
        has_organization: Whether the table has an `organization_id` column.
        column: The status column.
        flag_column: The archive flag column, or `None`.
        successors: `{old state: (successor type, successor id expression)}`.
    """
    shape = _Shape(
        record_table=table, from_sql=f"FROM {table} r", status=f"r.{column}", when="r.updated_at", version_table=None, fk=None,
        column=column,
    )
    _convert(
        shape, artefact_type=artefact_type, ever_sql="true", approved_states=approved_states, working_states=working_states,
        withdrawn_from=withdrawn_from or {}, abandoned_from=abandoned_from or {}, renames=renames, flag_column=flag_column,
        has_organization=has_organization, successors=successors,
    )


def restore_flag(table: str) -> None:
    """Adds the archive flag columns back (the downgrade), all clear."""
    op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS is_archived BOOLEAN NOT NULL DEFAULT false")  # noqa: S608
    op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS archived_at TIMESTAMPTZ")  # noqa: S608
    op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS archived_by UUID REFERENCES users(id)")  # noqa: S608


def restore_outcomes(
    *, artefact_type: str, table: str, column: str, by_kind: Mapping[str, str], withdrawn_default: str,
    abandoned_to: str | None = None, id_column: str = "id",
) -> None:
    """Maps Withdrawn and Abandoned records back to their old states by the overlay's reason kind. The overlay is kept
    for `delete_outcomes`.

    Args:
        artefact_type: The registered record type.
        table: The table holding the status (the record table, or a version table).
        column: The status column.
        by_kind: `{reason kind: old state}` for a Withdrawn record.
        withdrawn_default: The old state of a Withdrawn row with no overlay or an unmapped reason.
        abandoned_to: The old state of an Abandoned row (`None` leaves `abandoned` in place for a type that keeps it).
        id_column: The record id column of `table` (the version table's foreign key for a versioned type).
    """
    conn = op.get_bind()
    for kind, old in by_kind.items():
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        conn.execute(text(
            f"UPDATE {table} t SET {column} = :old FROM record_outcomes o "  # noqa: S608
            f"WHERE t.{id_column} = o.artefact_id AND o.artefact_type = :type AND o.reason_kind = :kind AND t.{column} = 'withdrawn'"
        ), {"old": old, "type": artefact_type, "kind": kind})
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    conn.execute(text(f"UPDATE {table} SET {column} = :old WHERE {column} = 'withdrawn'"), {"old": withdrawn_default})  # noqa: S608
    if abandoned_to is not None:
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        conn.execute(text(f"UPDATE {table} SET {column} = :old WHERE {column} = 'abandoned'"), {"old": abandoned_to})  # noqa: S608


def delete_outcomes(artefact_type: str) -> None:
    """Removes every overlay of a type (the downgrade, after the states are restored)."""
    op.get_bind().execute(text("DELETE FROM record_outcomes WHERE artefact_type = :t"), {"t": artefact_type})


def unmigrate_versioned(
    *, artefact_type: str, record_table: str, version_table: str, fk: str, by_kind: Mapping[str, str], default: str,
    abandoned_to: str | None = None, renames: Mapping[str, str] | None = None,
) -> None:
    """The downgrade of `migrate_versioned`: the archive flag returns (a record that was Retired or Abandoned by the
    migration is flagged again), Withdrawn versions go back by their overlay's reason kind, and the overlays are removed.

    Args:
        artefact_type: The registered record type.
        record_table: The record table (it gets its flag columns back).
        version_table: The version table.
        fk: The version table's record column.
        by_kind: `{reason kind: old state}`; the reasons `retired` and `other` restore the state the record left.
        default: The old state of a Withdrawn version with no overlay and of every historical Withdrawn version.
        abandoned_to: The old state of an Abandoned version.
        renames: `{new state: old state}` applied to every version.
    """
    conn = op.get_bind()
    restore_flag(record_table)
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    conn.execute(text(
        f"UPDATE {record_table} r SET is_archived = true FROM record_outcomes o "  # noqa: S608
        "WHERE o.artefact_type = :t AND o.artefact_id = r.id AND o.reason_kind IN ('retired', 'other')"
    ), {"t": artefact_type})
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    conn.execute(text(
        f"UPDATE {version_table} v SET status = o.previous_state FROM record_outcomes o "  # noqa: S608
        f"WHERE v.{fk} = o.artefact_id AND o.artefact_type = :t AND o.reason_kind IN ('retired', 'other') "
        "AND v.status IN ('withdrawn', 'abandoned') AND v.valid_to IS NULL AND o.previous_state IS NOT NULL"
    ), {"t": artefact_type})
    restore_outcomes(
        artefact_type=artefact_type, table=version_table, column="status", by_kind=by_kind, withdrawn_default=default,
        abandoned_to=abandoned_to, id_column=fk,
    )
    rename_states(version_table, "status", renames or {})
    delete_outcomes(artefact_type)


def unmigrate_flat(
    *, artefact_type: str, table: str, by_kind: Mapping[str, str], default: str, abandoned_to: str | None = None,
    renames: Mapping[str, str] | None = None, column: str = "status", flagged: bool = True,
) -> None:
    """The downgrade of `migrate_flat`: as `unmigrate_versioned` over a status column of the record table.

    Args:
        artefact_type: The registered record type.
        table: The record table.
        by_kind: `{reason kind: old state}`.
        default: The old state of a Withdrawn row with no mapped reason.
        abandoned_to: The old state of an Abandoned row.
        renames: `{new state: old state}`.
        column: The status column.
        flagged: Whether the table had an archive flag before the upgrade (`flag_column` of `migrate_flat`).
    """
    conn = op.get_bind()
    if flagged:
        restore_flag(table)
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        conn.execute(text(
            f"UPDATE {table} r SET is_archived = true FROM record_outcomes o "  # noqa: S608
            "WHERE o.artefact_type = :t AND o.artefact_id = r.id AND o.reason_kind IN ('retired', 'other')"
        ), {"t": artefact_type})
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    conn.execute(text(
        f"UPDATE {table} r SET {column} = o.previous_state FROM record_outcomes o "  # noqa: S608
        f"WHERE r.id = o.artefact_id AND o.artefact_type = :t AND o.reason_kind IN ('retired', 'other') "
        f"AND r.{column} IN ('withdrawn', 'abandoned') AND o.previous_state IS NOT NULL"
    ), {"t": artefact_type})
    restore_outcomes(
        artefact_type=artefact_type, table=table, column=column, by_kind=by_kind, withdrawn_default=default,
        abandoned_to=abandoned_to,
    )
    rename_states(table, column, renames or {})
    delete_outcomes(artefact_type)
