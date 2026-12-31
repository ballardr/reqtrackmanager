"""
Module: services.record_type_merge

Moves the records of one registered record type into another (the second type then holds them as a sub-type) in every
shared table that names a type, as one generic helper a migration calls. A migration that merges two record tables copies
their rows with their ids first, so every table keyed by `(record type, record id)` needs only its type string changed and
no id is remapped.

Responsibilities:
- `ID_RETYPES`: each shared table keyed by a type and a record id (links, tags, places, comments, outcomes, reviews,
  audit events, notifications, subscriptions, baseline items, external references, proposed links, exceptions).
- `NAME_RETYPES`: each configuration table keyed by a type name alone (policies, lifecycle settings, requirements,
  exemptions, separation settings, link rules, prefixes), each with a conflict rule for the row the target type already
  has: `move` (no conflict is possible), `drop` (the target's row stands), `sub_type` (the row becomes the target's row for
  the sub-type) or `merge` (a stricter-wins statement the caller supplies).
- `MergeLog` and `config_merges`: the stricter-wins merge of each `merge` spec's rows (the log becomes one audit event per
  organisation or project whose settings tightened).
- `retype_ids` / `retype_names`: apply the specs; `retype_ids` takes an optional id selection so a downgrade moves back only
  the records that were the sub-type.
- `retype_rule_json`: rewrite a record type named inside a rule's JSON (a leaf's targets) to the target type and sub-type.
- `type_string_columns`: every column of the models that holds a record type name, the input of the completeness test.

Design decisions:
- Plain SQL against table names, never ORM models: a migration must not depend on models later changes remove.
- Table and column names cannot be bind parameters, so they are formatted into the statement; each comes from the constants
  below or is a literal of the calling migration (the reason for every `nosemgrep` here). Values that come from rows are
  always bound.
- The list here is the only place that knows which tables name a type; `tests/test_record_type_merge.py` reads every column
  of the models whose name ends in a type suffix and fails for one that is neither listed nor named with a reason, so a
  merge cannot leave rows pointing at a type that no longer exists.
- A table whose rows are unique per type (a counter, a prefix, a setting) takes the conflict rule of its spec; a row of the
  merged type is never overwritten by a looser one (the merge never loosens a setting).

Dependencies: `sqlalchemy` (a `Connection`).
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.engine import Connection

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IdRetype:
    """A table that names a record by a type column and an id column.

    Attributes:
        table: The table name.
        type_column: The column holding the record type string.
        id_column: The column holding the record id (a UUID, or text for the audit trail).
        text_id: Whether `id_column` is text (compared as text with a UUID selection).
    """

    table: str
    type_column: str
    id_column: str
    text_id: bool = False


@dataclass(frozen=True)
class NameRetype:
    """A configuration table keyed by a record type name (with no record id).

    Attributes:
        table: The table name.
        type_column: The column holding the record type string.
        key: The other columns that make a row unique together with the type (empty when nothing else does).
        rule: `move` (rename the type), `drop` (delete the former type's row when the target has one for the same key),
            `sub_type` (rename the type and set `subtype_column` to the sub-type) or `merge` (the caller merges a conflict
            before the rest are moved).
        subtype_column: The column set to the sub-type by a `sub_type` rule.
    """

    table: str
    type_column: str
    key: tuple[str, ...] = ()
    rule: Literal["move", "drop", "sub_type", "merge"] = "move"
    subtype_column: str | None = None


ID_RETYPES: tuple[IdRetype, ...] = (
    IdRetype("artefact_links", "source_type", "source_id"),
    IdRetype("artefact_links", "target_type", "target_id"),
    IdRetype("artefact_placements", "artefact_type", "artefact_id"),
    IdRetype("artefact_tags", "artefact_type", "artefact_id"),
    IdRetype("audit_events", "entity_type", "entity_id", text_id=True),
    IdRetype("baseline_items", "item_type", "item_id"),
    IdRetype("change_request_proposed_links", "other_type", "other_id"),
    IdRetype("external_references", "artefact_type", "artefact_id"),
    IdRetype("notifications", "entity_type", "entity_id", text_id=True),
    IdRetype("record_comment_pins", "artefact_type", "record_id"),
    IdRetype("record_comments", "artefact_type", "record_id"),
    IdRetype("record_outcomes", "artefact_type", "artefact_id"),
    IdRetype("record_outcomes", "successor_type", "successor_id"),
    IdRetype("record_reviews", "artefact_type", "artefact_id"),
    IdRetype("record_self_approvals", "artefact_type", "record_id"),
    IdRetype("subscriptions", "entity_type", "entity_id"),
    IdRetype("traceability_exceptions", "artefact_type", "artefact_id"),
)

NAME_RETYPES: tuple[NameRetype, ...] = (
    NameRetype("artefact_type_link_rules", "artefact_type", ("organization_id", "project_id"), "merge"),
    NameRetype("governance_approval_policies", "artefact_type", ("profile_id", "project_id"), "sub_type", "subtype"),
    NameRetype("governance_baseline_required_fields", "artefact_type", ("policy_id", "field_key"), "sub_type", "subtype"),
    NameRetype("governance_lifecycle_requirements", "artefact_type", ("profile_id", "state"), "merge"),
    NameRetype("governance_link_review_policies", "artefact_type", ("profile_id", "project_id", "link_type_id"), "merge"),
    NameRetype("governance_review_policies", "artefact_type", ("profile_id", "project_id"), "merge"),
    NameRetype("governance_traceability_rules", "source_type", (), "sub_type", "source_subtype"),
    NameRetype("organization_approval_separation_exemptions", "artefact_type", ("organization_id", "project_id"), "merge"),
    NameRetype("organization_approval_separation_requirements", "artefact_type", ("organization_id",), "merge"),
    NameRetype("organization_lifecycle_exemptions", "artefact_type", ("organization_id", "project_id"), "merge"),
    NameRetype("organization_lifecycle_requirements", "artefact_type", ("organization_id", "state"), "merge"),
    NameRetype("project_approval_separation_settings", "artefact_type", ("project_id",), "merge"),
    NameRetype("project_lifecycle_settings", "artefact_type", ("project_id",), "merge"),
)

#: Columns whose name ends in a type suffix but that do not hold a record type name of the registry, each with its reason.
NOT_RECORD_TYPE_COLUMNS: dict[str, str] = {
    "organization_code_prefixes.artefact_type": "retyped by the merge's prefix step, which also carries the prefix over",
    "project_code_prefixes.artefact_type": "retyped by the merge's prefix step, which also carries the prefix over",
    "organization_sequence_counters.artefact_type": "retyped by the merge's counter step, keyed by the target's prefix",
    "project_sequence_counters.artefact_type": "retyped by the merge's counter step, keyed by the target's prefix",
    "governance_review_policies.default_owner_type": "a principal kind (user or group), not a record type",
    "pain_point_scores.target_type": "the scored target's kind (a persona), not a retired record type",
    "decisions.owner_type": "a principal kind (user or group)",
    "organization_stale_policies.artefact_type": "the table is created after every record type merge, so no row names a retired type",
    "project_stale_policies.artefact_type": "the table is created after every record type merge, so no row names a retired type",
    "governance_stale_policies.artefact_type": "the table is created after every record type merge, so no row names a retired type",
    "record_stale_reminders.artefact_type": "the table is created after every record type merge, so no row names a retired type",
}

_TYPE_SUFFIX = re.compile(r"(artefact_type|entity_type|item_type|other_type|source_type|target_type|successor_type)$")
_PRINCIPAL_SUFFIX = re.compile(r"owner_type$")


def type_string_columns() -> set[str]:
    """Every `table.column` of the models whose name ends in a record-type suffix, except a principal kind.

    Returns:
        The set the completeness test compares with `ID_RETYPES`, `NAME_RETYPES` and `NOT_RECORD_TYPE_COLUMNS`.
    """
    from app.database import Base
    from app.modules import registry

    registry.import_all_module_models()
    found: set[str] = set()
    for table in Base.metadata.tables.values():
        for column in table.columns:
            if _TYPE_SUFFIX.search(column.name) and not _PRINCIPAL_SUFFIX.search(column.name):
                found.add(f"{table.name}.{column.name}")
    return found


def covered_columns() -> set[str]:
    """The `table.column`s the specs and the named exceptions account for."""
    covered = {f"{spec.table}.{spec.type_column}" for spec in ID_RETYPES}
    covered |= {f"{spec.table}.{spec.type_column}" for spec in NAME_RETYPES}
    covered |= set(NOT_RECORD_TYPE_COLUMNS)
    return covered


def _id_selection(spec: IdRetype, ids_sql: str | None) -> str:
    """The `AND ...` clause limiting a retype to the records `ids_sql` selects (empty for every record of the type)."""
    if ids_sql is None:
        return ""
    if spec.text_id:
        return f" AND {spec.id_column} IN (SELECT q.id::text FROM ({ids_sql}) q)"
    return f" AND {spec.id_column} IN ({ids_sql})"


def retype_ids(conn: Connection, old: str, new: str, ids_sql: str | None = None) -> dict[str, int]:
    """Changes the record type of every row of the id-keyed tables from `old` to `new`.

    Args:
        conn: The connection (a migration's `op.get_bind()`).
        old: The type string the rows carry now.
        new: The type string they carry afterwards.
        ids_sql: A `SELECT id ...` subquery limiting the move to some records (a downgrade moves back only the sub-type's
            records); `None` moves every record of `old`.

    Returns:
        `{table.column: rows changed}`.
    """
    counts: dict[str, int] = {}
    for spec in ID_RETYPES:
        statement = (
            f"UPDATE {spec.table} SET {spec.type_column} = :new "  # noqa: S608 - names come from the constant above
            f"WHERE {spec.type_column} = :old{_id_selection(spec, ids_sql)}"
        )
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        result = conn.execute(text(statement), {"old": old, "new": new})
        counts[f"{spec.table}.{spec.type_column}"] = result.rowcount or 0
    return counts


def retype_names(
    conn: Connection, old: str, new: str, subtype: str, merges: dict[str, Callable[[Connection], None]] | None = None,
) -> dict[str, int]:
    """Moves the configuration rows of `old` onto `new`, applying each spec's conflict rule.

    Args:
        conn: The connection.
        old: The former type.
        new: The target type.
        subtype: The sub-type the former type's rows take where the table holds one.
        merges: `{table: callable}` for each `merge` spec, run before the remaining rows are moved; it must merge the
            conflicting rows into the target's row and delete the former type's row.

    Returns:
        `{table.column: rows moved}`.

    Raises:
        ValueError: If a `merge` spec has no callable.
    """
    counts: dict[str, int] = {}
    merges = merges or {}
    for spec in NAME_RETYPES:
        if spec.rule == "merge":
            merge = merges.get(spec.table)
            if merge is None:
                raise ValueError(f"No merge is given for {spec.table}.")
            merge(conn)
        elif spec.rule == "drop" and spec.key:
            same_key = " AND ".join(f"o.{c} IS NOT DISTINCT FROM n.{c}" for c in spec.key)
            # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
            conn.execute(text(
                f"DELETE FROM {spec.table} o WHERE o.{spec.type_column} = :old AND EXISTS "  # noqa: S608
                f"(SELECT 1 FROM {spec.table} n WHERE n.{spec.type_column} = :new AND {same_key})"
            ), {"old": old, "new": new})
        subtype_set = ""
        if spec.rule == "sub_type" and spec.subtype_column:
            subtype_set = f", {spec.subtype_column} = COALESCE({spec.subtype_column}, :subtype)"
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        result = conn.execute(text(
            f"UPDATE {spec.table} SET {spec.type_column} = :new{subtype_set} WHERE {spec.type_column} = :old"  # noqa: S608
        ), {"old": old, "new": new, "subtype": subtype})
        counts[f"{spec.table}.{spec.type_column}"] = result.rowcount or 0
    return counts


def retype_json(node: Any, old: str, new: str, subtype: str, type_key: str = "artefact_type") -> Any:
    """Rewrites a record type named inside a rule's JSON document.

    Every object whose `type_key` is `old` gets `new`, and its `subtype` is set to `subtype` where it names none.

    Args:
        node: The decoded JSON (dicts, lists, scalars).
        old: The former type.
        new: The target type.
        subtype: The sub-type to carry.
        type_key: The object key that holds a record type.

    Returns:
        The rewritten document (a new structure; `node` is not modified).
    """
    if isinstance(node, dict):
        rewritten = {key: retype_json(value, old, new, subtype, type_key) for key, value in node.items()}
        if rewritten.get(type_key) == old:
            rewritten[type_key] = new
            if not rewritten.get("subtype"):
                rewritten["subtype"] = subtype
        return rewritten
    if isinstance(node, list):
        return [retype_json(item, old, new, subtype, type_key) for item in node]
    return node


def retype_rule_json(conn: Connection, old: str, new: str, subtype: str) -> int:
    """Rewrites the target types inside every traceability rule's condition documents.

    Args:
        conn: The connection.
        old: The former type.
        new: The target type.
        subtype: The sub-type to carry.

    Returns:
        How many rules changed.
    """
    changed = 0
    rows = conn.execute(text(
        "SELECT id, applies_when, requires FROM governance_traceability_rules "
        "WHERE applies_when::text LIKE :needle OR requires::text LIKE :needle ORDER BY id"
    ), {"needle": f'%"{old}"%'}).all()
    for rule_id, applies_when, requires in rows:
        conn.execute(
            text("UPDATE governance_traceability_rules SET applies_when = CAST(:a AS jsonb), requires = CAST(:r AS jsonb) WHERE id = :id"),
            {
                "a": json.dumps(retype_json(applies_when, old, new, subtype)),
                "r": json.dumps(retype_json(requires, old, new, subtype)),
                "id": rule_id,
            },
        )
        changed += 1
    return changed


# --- Saved report layouts ---------------------------------------------------------------------------------------------

_LAYOUT_DEFAULT_ALIAS = "record"
_LAYOUT_PLACEHOLDER = re.compile(r"(\{\{\s*)([a-z][a-z0-9_-]*)\.([a-z][a-z0-9_]*)(\s*\}\})")


@dataclass(frozen=True)
class LayoutRetype:
    """How a saved report layout's sources of one record type are rewritten onto another.

    Attributes:
        old: The record type whose sources are rewritten.
        new: The record type they name once rewritten.
        fields: `{former field key: new field key}` for fields the two types name differently.
        condition: A `where` leaf (`{field, op, value}`) that selects the merged records within the target type, or None
            when the target type has no sub-type. The forward rewrite adds it to a source; the reverse rewrite only
            touches a source that carries it and removes it.
        forward: True when `condition` is added, False when it is required and removed.
    """

    old: str
    new: str
    fields: dict[str, str]
    condition: dict[str, Any] | None
    forward: bool = True

    def reversed(self) -> LayoutRetype:
        """The rewrite that undoes this one (a downgrade)."""
        return LayoutRetype(self.new, self.old, {after: before for before, after in self.fields.items()}, self.condition, not self.forward)


def _rename_text(value: str, alias: str, fields: dict[str, str]) -> str:
    """Renames the fields of `{{alias.field}}` placeholders in a string."""

    def swap(match: re.Match[str]) -> str:
        if match.group(2) != alias or match.group(3) not in fields:
            return match.group(0)
        return f"{match.group(1)}{alias}.{fields[match.group(3)]}{match.group(4)}"

    return _LAYOUT_PLACEHOLDER.sub(swap, value)


def _rename_scope(node: Any, alias: str, fields: dict[str, str]) -> Any:
    """Renames what the descendants of a block read from the record named `alias`: placeholders in text and the
    `name.field` of an `if` test. A nested `source` is left to its own block."""
    if isinstance(node, str):
        return _rename_text(node, alias, fields)
    if isinstance(node, list):
        return [_rename_scope(item, alias, fields) for item in node]
    if not isinstance(node, dict):
        return node
    result: dict[str, Any] = {}
    for key, value in node.items():
        if key in ("source", "columns", "joins"):
            result[key] = value
        elif key == "ref" and isinstance(value, str):
            head, _, tail = value.partition(".")
            result[key] = f"{head}.{fields.get(tail, tail)}" if head == alias else value
        else:
            result[key] = _rename_scope(value, alias, fields)
    return result


def _rename_condition_fields(node: Any, fields: dict[str, str]) -> Any:
    """Renames the `field` of every leaf in a `where` or `sort` list (a leaf, or an `all`, `any` or `not` node)."""
    if isinstance(node, list):
        return [_rename_condition_fields(item, fields) for item in node]
    if isinstance(node, dict):
        return {
            key: (fields.get(value, value) if key == "field" and isinstance(value, str) else _rename_condition_fields(value, fields))
            for key, value in node.items()
        }
    return node


def _rewrite_source(source: dict[str, Any], change: LayoutRetype) -> dict[str, Any] | None:
    """The source with its record type, `where` and `sort` rewritten, or None when the reverse rewrite finds no type condition
    (the source reads records of other types too, so it stays as it is)."""
    where = source.get("where", [])
    if not change.forward and change.condition is not None:
        if change.condition not in where:
            return None
        where = [leaf for leaf in where if leaf != change.condition]
    where = _rename_condition_fields(where, change.fields)
    rewritten = {**source, "record_type": change.new}
    if change.forward and change.condition is not None:
        where = [*where, change.condition]
    if where:
        rewritten["where"] = where
    else:
        rewritten.pop("where", None)
    if "sort" in source:
        rewritten["sort"] = _rename_condition_fields(source["sort"], change.fields)
    return rewritten


def _rewrites(source: Any, change: LayoutRetype) -> dict[str, Any] | None:
    """The rewritten source when `source` reads `change.old` and can be moved, else None."""
    if isinstance(source, dict) and source.get("record_type") == change.old and "group" not in source:
        return _rewrite_source(source, change)
    return None


def retype_layout_tree(node: Any, change: LayoutRetype) -> Any:
    """Rewrites every source of `change.old` in a saved report layout tree onto `change.new`.

    A block (`each`, `table`, `sheet`) or sheet join whose source reads the old type gets the new type, the type condition
    and renamed fields in its `where`, `sort` and `columns`; the text and `if` tests beneath it that read its record by its
    name are renamed too.

    Args:
        node: The decoded layout tree (dicts, lists, scalars).
        change: The rewrite to apply.

    Returns:
        The rewritten tree (a new structure; `node` is not modified).
    """
    if isinstance(node, list):
        return [retype_layout_tree(item, change) for item in node]
    if not isinstance(node, dict):
        return node
    result = {key: retype_layout_tree(value, change) for key, value in node.items() if key not in ("source", "columns")}
    if "source" in node:
        result["source"] = node["source"]
    if "columns" in node:
        result["columns"] = node["columns"]
    aliases: dict[str, str] = {}
    root = _rewrites(node.get("source"), change)
    root_alias = node["as"] if isinstance(node.get("as"), str) else _LAYOUT_DEFAULT_ALIAS
    if root is not None:
        result["source"] = root
        aliases[root_alias] = root_alias
    for join in node.get("joins", []) if isinstance(node.get("joins"), list) else []:
        if isinstance(join, dict) and isinstance(join.get("as"), str) and _rewrites(join.get("source"), change) is not None:
            aliases[join["as"]] = join["as"]
    if aliases:
        for alias in aliases:
            result = _rename_scope(result, alias, change.fields)
        result = {**result}
        if isinstance(node.get("columns"), list):
            result["columns"] = [
                {**column, "field": change.fields[column["field"]]}
                if isinstance(column, dict) and column.get("field") in change.fields
                and column.get("from", root_alias) in aliases else column
                for column in node["columns"]
            ]
    return {key: result[key] for key in node if key in result}


def retype_report_layouts(conn: Connection, change: LayoutRetype) -> int:
    """Rewrites the saved versions and drafts of every report layout that reads `change.old`.

    Args:
        conn: The connection.
        change: The rewrite to apply.

    Returns:
        How many stored trees changed. A changed tree's stored hash is recomputed the way `report_layout_tree.tree_hash` does.
    """
    changed = 0
    for table in ("report_layout_versions", "report_layout_drafts"):
        # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
        rows = conn.execute(text(f"SELECT id, tree FROM {table} WHERE tree::text LIKE :needle ORDER BY id"), {"needle": f'%"{change.old}"%'}).all()  # noqa: S608
        for row_id, tree in rows:
            rewritten = retype_layout_tree(tree, change)
            if rewritten != tree:
                canonical = json.dumps(rewritten, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                conn.execute(
                    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
                    text(f"UPDATE {table} SET tree = CAST(:t AS jsonb), tree_hash = :h WHERE id = :id"),  # noqa: S608
                    {"t": json.dumps(rewritten), "h": hashlib.sha256(canonical.encode("utf-8")).hexdigest(), "id": row_id},
                )
                changed += 1
    return changed


def retyped_names(names: Iterable[str], old: str, new: str) -> list[str]:
    """`names` with `old` replaced by `new` (once), for a list of type names read from a saved definition."""
    result: list[str] = []
    for name in names:
        mapped = new if name == old else name
        if mapped not in result:
            result.append(mapped)
    return result


# --- Stricter-wins merge of configuration rows -----------------------------------------------------------------------


class MergeLog:
    """The settings a merge tightened, written as one audit event per organisation or project that owns them.

    Attributes:
        old: The former type.
        new: The target type.
    """

    def __init__(self, conn: Connection, old: str, new: str) -> None:
        """Creates an empty log.

        Args:
            conn: The connection, used to resolve each setting's organisation.
            old: The former type.
            new: The target type.
        """
        self._conn = conn
        self.old = old
        self.new = new
        self._changes: dict[tuple[uuid.UUID | None, uuid.UUID | None], list[dict[str, str]]] = {}
        self._project_org: dict[uuid.UUID, uuid.UUID | None] = {}
        self._profile_org: dict[uuid.UUID, uuid.UUID | None] = {}

    def organization_of_project(self, project_id: uuid.UUID) -> uuid.UUID | None:
        """The organisation of a project (cached)."""
        if project_id not in self._project_org:
            self._project_org[project_id] = self._conn.execute(
                text("SELECT organization_id FROM projects WHERE id = :p"), {"p": project_id}
            ).scalar()
        return self._project_org[project_id]

    def organization_of_profile(self, profile_id: uuid.UUID) -> uuid.UUID | None:
        """The organisation of a governance profile (cached)."""
        if profile_id not in self._profile_org:
            self._profile_org[profile_id] = self._conn.execute(
                text("SELECT organization_id FROM governance_profiles WHERE id = :p"), {"p": profile_id}
            ).scalar()
        return self._profile_org[profile_id]

    def tightened(self, row: dict[str, Any], setting: str, detail: str) -> None:
        """Records that a setting became stricter for the owner of `row`.

        Args:
            row: A row of either type; its `project_id`, `profile_id` or `organization_id` names the owner.
            setting: The table the setting lives in.
            detail: What changed, in words (no personal data).
        """
        project_id = row.get("project_id")
        organization_id = row.get("organization_id")
        if project_id is not None:
            organization_id = self.organization_of_project(project_id)
        elif organization_id is None and row.get("profile_id") is not None:
            organization_id = self.organization_of_profile(row["profile_id"])
        self._changes.setdefault((organization_id, project_id), []).append({"setting": setting, "change": detail})

    def flush(self) -> int:
        """Writes one system-actor audit event per owner and logs the total.

        Returns:
            The number of settings recorded.
        """
        total = 0
        for (organization_id, project_id), changes in sorted(self._changes.items(), key=lambda item: str(item[0])):
            total += len(changes)
            entity_id = project_id or organization_id
            if entity_id is None:
                continue
            self._conn.execute(text(
                "INSERT INTO audit_events (id, organization_id, project_id, entity_type, entity_id, action, actor_id, "
                "detail, organization_control, created_at) VALUES (gen_random_uuid(), :o, :p, 'record_type_merge', :e, "
                "'tightened', NULL, CAST(:d AS jsonb), :c, now())"
            ), {
                "o": organization_id, "p": project_id, "e": str(entity_id), "c": project_id is not None,
                "d": json.dumps({"merged": self.old, "into": self.new, "settings": changes}),
            })
        logger.info("Merge of %s into %s tightened %d setting(s).", self.old, self.new, total)
        return total


def fetch_rows(conn: Connection, table: str, type_column: str, value: str) -> list[dict[str, Any]]:
    """Every row of `table` whose type column is `value`, ordered by id."""
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    result = conn.execute(text(f"SELECT * FROM {table} WHERE {type_column} = :v ORDER BY id"), {"v": value})  # noqa: S608
    return [dict(row._mapping) for row in result]


def _key(row: dict[str, Any], columns: Iterable[str]) -> tuple[Any, ...]:
    """The tuple of `columns` of `row` that identifies it besides its type."""
    return tuple(row.get(column) for column in columns)


def _delete(conn: Connection, table: str, row_id: Any) -> None:
    """Deletes one row by id."""
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    conn.execute(text(f"DELETE FROM {table} WHERE id = :i"), {"i": row_id})  # noqa: S608


def _set(conn: Connection, table: str, row_id: Any, **values: Any) -> None:
    """Sets columns of one row by id (`values` are bound parameters)."""
    assignments = ", ".join(f"{column} = :{column}" for column in values)
    # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
    conn.execute(text(f"UPDATE {table} SET {assignments} WHERE id = :_id"), {**values, "_id": row_id})  # noqa: S608


def _union_merge(table: str, type_column: str, key: tuple[str, ...]) -> Callable[[Connection, str, str, MergeLog], None]:
    """A merge where the row of either type is kept (a requirement: having more is stricter)."""

    def merge(conn: Connection, old: str, new: str, log: MergeLog) -> None:
        """Keeps one row per key: the target's, else the former type's moved over."""
        old_rows = fetch_rows(conn, table, type_column, old)
        new_rows = fetch_rows(conn, table, type_column, new)
        old_keys = {_key(row, key) for row in old_rows}
        new_keys = {_key(row, key) for row in new_rows}
        for row in old_rows:
            if _key(row, key) in new_keys:
                _delete(conn, table, row["id"])
            else:
                log.tightened(row, table, f"the requirement now also applies to {new}")
        for row in new_rows:
            if _key(row, key) not in old_keys:
                log.tightened(row, table, f"the requirement now also applies to {old}")

    return merge


def _intersect_merge(table: str, type_column: str, key: tuple[str, ...]) -> Callable[[Connection, str, str, MergeLog], None]:
    """A merge where only a row both types have survives (an exemption: having fewer is stricter)."""

    def merge(conn: Connection, old: str, new: str, log: MergeLog) -> None:
        """Keeps the target's row only where the former type has one too, with `include_children` both."""
        old_rows = {_key(row, key): row for row in fetch_rows(conn, table, type_column, old)}
        for row in fetch_rows(conn, table, type_column, new):
            counterpart = old_rows.pop(_key(row, key), None)
            if counterpart is None:
                _delete(conn, table, row["id"])
                log.tightened(row, table, f"an exemption held for {new} only is removed")
            elif row.get("include_children") and not counterpart.get("include_children"):
                _set(conn, table, row["id"], include_children=False)
                log.tightened(row, table, "an exemption no longer covers nested projects")
        for row in old_rows.values():
            log.tightened(row, table, f"an exemption held for {old} only is removed")
        for row in fetch_rows(conn, table, type_column, old):
            _delete(conn, table, row["id"])

    return merge


def _merge_project_separation(conn: Connection, old: str, new: str, log: MergeLog) -> None:
    """`project_approval_separation_settings`: a separate approver is required if either type required one."""
    table = "project_approval_separation_settings"
    new_rows = {row["project_id"]: row for row in fetch_rows(conn, table, "artefact_type", new)}
    for row in fetch_rows(conn, table, "artefact_type", old):
        target = new_rows.get(row["project_id"])
        if target is None:
            if row["separate_approver"]:
                log.tightened(row, table, f"a separate approver is now also required for {new}")
            continue
        if bool(row["separate_approver"]) != bool(target["separate_approver"]):
            _set(conn, table, target["id"], separate_approver=True)
            log.tightened(row, table, "a separate approver is now required for both")
        _delete(conn, table, row["id"])
    for project_id, target in new_rows.items():
        if target["separate_approver"] and not any(r["project_id"] == project_id for r in fetch_rows(conn, table, "artefact_type", old)):
            log.tightened(target, table, f"a separate approver is now also required for {old}")


def _merge_project_lifecycle(conn: Connection, old: str, new: str, log: MergeLog) -> None:
    """`project_lifecycle_settings`: a state stays off only where both types had it off."""
    table = "project_lifecycle_settings"
    new_rows = {row["project_id"]: row for row in fetch_rows(conn, table, "artefact_type", new)}
    old_rows = {row["project_id"]: row for row in fetch_rows(conn, table, "artefact_type", old)}
    for project_id, target in new_rows.items():
        kept = [s for s in target["disabled_states"] if s in (old_rows.get(project_id) or {}).get("disabled_states", [])]
        if kept != target["disabled_states"]:
            log.tightened(target, table, f"states turned off for {new} only are turned on again")
            conn.execute(
                # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text
                text(f"UPDATE {table} SET disabled_states = CAST(:s AS jsonb) WHERE id = :i"),  # noqa: S608
                {"s": json.dumps(kept), "i": target["id"]},
            )
    for project_id, row in old_rows.items():
        if row["disabled_states"] and project_id not in new_rows:
            log.tightened(row, table, f"states turned off for {old} only are turned on again")
        _delete(conn, table, row["id"])


def _merge_link_review(conn: Connection, old: str, new: str, log: MergeLog) -> None:
    """`governance_link_review_policies`: a mark or a refusal applies if either type's policy had it."""
    table = "governance_link_review_policies"
    key = ("profile_id", "project_id", "link_type_id")
    new_rows = {_key(row, key): row for row in fetch_rows(conn, table, "artefact_type", new)}
    for row in fetch_rows(conn, table, "artefact_type", old):
        target = new_rows.get(_key(row, key))
        if target is None:
            continue
        review = bool(row["review_required"] or target["review_required"])
        not_valid = bool(row["not_valid"] or target["not_valid"])
        notify = True if (row["notify"] is True or target["notify"] is True) else (
            target["notify"] if target["notify"] is not None else row["notify"]
        )
        if (review, not_valid) != (bool(target["review_required"]), bool(target["not_valid"])) or (
            (review, not_valid) != (bool(row["review_required"]), bool(row["not_valid"]))
        ):
            log.tightened(row, table, "the link review policy of both types is now the stricter of the two")
        _set(conn, table, target["id"], review_required=review, not_valid=not_valid, notify=notify)
        _delete(conn, table, row["id"])


def _merge_review_policy(conn: Connection, old: str, new: str, log: MergeLog) -> None:
    """`governance_review_policies`: the shorter interval and the longer lead win; the target's default owner stands."""
    table = "governance_review_policies"
    key = ("profile_id", "project_id")
    new_rows = {_key(row, key): row for row in fetch_rows(conn, table, "artefact_type", new)}
    for row in fetch_rows(conn, table, "artefact_type", old):
        target = new_rows.get(_key(row, key))
        if target is None:
            continue
        intervals = [v for v in (row["interval_days"], target["interval_days"]) if v is not None]
        leads = [v for v in (row["lead_days"], target["lead_days"]) if v is not None]
        interval = min(intervals) if intervals else None
        lead = max(leads) if leads else None
        if interval != row["interval_days"] or interval != target["interval_days"] or lead != row["lead_days"] or lead != target["lead_days"]:
            log.tightened(row, table, "the review interval and lead time of both types are now the stricter of the two")
        owner_type, owner_id = target["default_owner_type"], target["default_owner_id"]
        if owner_id is None:
            owner_type, owner_id = row["default_owner_type"], row["default_owner_id"]
        _set(conn, table, target["id"], interval_days=interval, lead_days=lead, default_owner_type=owner_type, default_owner_id=owner_id)
        _delete(conn, table, row["id"])


def _merge_link_rules(conn: Connection, old: str, new: str, log: MergeLog) -> None:
    """`artefact_type_link_rules`: where both types had a closed list, the merged type allows only the link types in both."""
    table = "artefact_type_link_rules"
    key = ("organization_id", "project_id")
    new_rows = {_key(row, key): row for row in fetch_rows(conn, table, "artefact_type", new)}
    for row in fetch_rows(conn, table, "artefact_type", old):
        target = new_rows.get(_key(row, key))
        if target is None:
            continue
        entries = text("SELECT link_type_id FROM artefact_type_link_rule_entries WHERE rule_id = :r")
        allowed = {r[0] for r in conn.execute(entries, {"r": target["id"]})}
        other = {r[0] for r in conn.execute(entries, {"r": row["id"]})}
        common = allowed & other
        if common != allowed or common != other:
            log.tightened(row, table, "the list of permitted link types is now the types both lists had")
        if common and common != allowed:
            conn.execute(
                text("DELETE FROM artefact_type_link_rule_entries WHERE rule_id = :r AND link_type_id <> ALL(:keep)"),
                {"r": target["id"], "keep": list(common)},
            )
        _delete(conn, table, row["id"])


#: Requirement tables (the row of either type is kept) and exemption tables (only a row both types have is kept), with the
#: columns that identify a row besides its type.
_UNION_TABLES: dict[str, tuple[str, ...]] = {
    "governance_lifecycle_requirements": ("profile_id", "state"),
    "organization_approval_separation_requirements": ("organization_id",),
    "organization_lifecycle_requirements": ("organization_id", "state"),
}
_INTERSECT_TABLES: dict[str, tuple[str, ...]] = {
    "organization_approval_separation_exemptions": ("organization_id", "project_id"),
    "organization_lifecycle_exemptions": ("organization_id", "project_id"),
}


def config_merges(log: MergeLog) -> dict[str, Callable[[Connection], None]]:
    """The callables `retype_names` takes for its `merge` specs, each applying the stricter-wins rule of its table.

    Args:
        log: Receives each setting that became stricter.

    Returns:
        `{table: callable(connection)}` covering every `merge` spec of `NAME_RETYPES`.
    """
    old, new = log.old, log.new

    def bind(fn: Callable[[Connection, str, str, MergeLog], None]) -> Callable[[Connection], None]:
        """Fixes the types and the log of a merge function."""
        return lambda conn: fn(conn, old, new, log)

    merges: dict[str, Callable[[Connection], None]] = {
        "artefact_type_link_rules": bind(_merge_link_rules),
        "governance_link_review_policies": bind(_merge_link_review),
        "governance_review_policies": bind(_merge_review_policy),
        "project_approval_separation_settings": bind(_merge_project_separation),
        "project_lifecycle_settings": bind(_merge_project_lifecycle),
    }
    for table, key in _UNION_TABLES.items():
        merges[table] = bind(_union_merge(table, "artefact_type", key))
    for table, key in _INTERSECT_TABLES.items():
        merges[table] = bind(_intersect_merge(table, "artefact_type", key))
    return merges
