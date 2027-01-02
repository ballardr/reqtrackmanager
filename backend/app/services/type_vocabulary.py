"""
Module: services.type_vocabulary

Generic two-tier type vocabulary: an organisation base list plus per-project rename, reorder, disable and add, shared by
every typed module artefact (Persona, Stakeholder, Risk) as a `TypeVocabulary` instance. Lives in core so a module never
imports another module's package.

Design decisions:
- Nested projects: by default no ancestor fallback, since an empty project table already means "use organisation defaults"
  (**Decided by: Agent**). `inherit_from_ancestors=True` opts in: a project with no configuration of its own (a bare
  passthrough row is not configuration) shows the nearest ancestor's list, else the organisation's, and its first change
  copies the inherited configuration into it (`materialize_inherited`).
- Organisation types are never deleted while referenced (cross-project reassignment has no single correct target); a
  project stops using one or it is disabled.
- A vocabulary that classifies the records of a registered type (`subtype_of`) refuses to rename, delete or hide a type
  another module's settings name (an approval policy limited to one type), through
  `registry.run_subtype_removal_hooks`, so the name never dangles. Disabling keeps the name and is
  allowed unless a policy requires the project to offer the type (`registry.run_subtype_disabling_hooks`).
- `EffectiveType.id` is an organisation type id or a project type row id; `get_or_create_project_type` resolves either,
  creating a passthrough row on first selection.
- A project can hide an organisation type (`hide_org_type`, a `definition_suppression` tombstone) and restore it. Hidden
  means absent from the list and not newly selectable; a record already holding it keeps it. A type with a row is not re-created.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.project import Project
from app.schemas.project import OrderMove
from app.services import definition_suppression, record_subtypes
from app.services.import_names import with_bundle_names
from app.services.ordering import OrderedMove, move_effective, target_index
from app.services.project_hierarchy import get_project_chain_ids

#: How many ancestors `configuration_source` will walk (a guard against a corrupt tree).
_ANCESTOR_CAP = 50


class SubtypeInUse(ValueError):
    """A type cannot be renamed, deleted or hidden because a module's settings name it."""


@dataclass(frozen=True)
class EffectiveType:
    """One row of a project's merged type list.

    Attributes:
        id: The project type row's id, or the org type's while the project has no row for it.
        name: Effective display name.
        display_order: Effective picker order.
        is_enabled: Disabled types stay listed (so they can be re-enabled)
            but are rejected when selected.
        source: `"org"` (shown as the organisation set it, wherever the project placed it), `"project_override"` (the
            project changed its name or settings) or `"project_local"`.
        extras: The vocabulary's `extra_columns` as effective here (an override's value, else the organisation's).
        own_extras: The `extra_columns` whose value is the project's own (or that of the project it inherits the list from).
    """

    id: uuid.UUID
    name: str
    display_order: int
    is_enabled: bool
    source: str
    extras: dict[str, Any] = field(default_factory=dict)
    own_extras: frozenset[str] = frozenset()


class TypeVocabulary:
    """Operations over one artefact's org/project type tables.

    Args:
        kind: Registered `definition_suppression` kind (e.g. `"persona_type"`).
        label: Singular noun used in error messages (e.g. "Persona type").
        org_model: The org-level definition model (`organization_id`, `name`,
            `sort_order`, `is_active`).
        project_model: The project-level model (`project_id`, `org_type_id`,
            `name_override`, `display_order_override`, `is_enabled`).
        default_names: Names seeded for each new organisation.
        inherit_from_ancestors: Whether a project with no configuration of its own shows its nearest
            ancestor's effective list (see the module docstring).
        extra_columns: Names of further nullable columns both models carry (an external system's `url_template`).
            An override's null means "follow the organisation entry"; they are copied with an inherited list and
            reported in `EffectiveType.extras`.
        clean_extra: `(column, value) -> cleaned value`, raising `ValueError` for one that is not acceptable; applied
            to an `extra_columns` value arriving from a bundle (an API payload is validated by its schema).
        org_type_in_use: `(db, org_type_id) -> bool`, whether any artefact
            row references the org type directly.
        project_type_in_use: `(db, project_type_id) -> bool`, whether any
            artefact row references the project type row.
        subtype_of: The registered record type whose records this list classifies (a record's sub-type is the type's name),
            or `None`. A type that settings of another module name by that name cannot be renamed, deleted or hidden.
        validate_extras: `(db, organization_id, project_id or None, extras) -> None`, raising `ValueError` for an
            `extra_columns` value that is unusable in that scope (a value another setting already holds); run by the
            endpoints before a value is stored (`check_extras`).
        combine_extra: `(column, project's value, organisation's value) -> value in effect` where a project has a value of
            its own for an organisation type. Left out, the project's replaces the organisation's.
    """

    def __init__(
        self, *, kind: str, label: str, org_model, project_model, default_names: tuple[str, ...],
        org_type_in_use: Callable[[Session, uuid.UUID], bool],
        project_type_in_use: Callable[[Session, uuid.UUID], bool],
        inherit_from_ancestors: bool = False, extra_columns: tuple[str, ...] = (),
        clean_extra: Callable[[str, Any], Any] | None = None, subtype_of: str | None = None,
        validate_extras: Callable[[Session, uuid.UUID, uuid.UUID | None, dict[str, Any]], None] | None = None,
        combine_extra: Callable[[str, Any, Any], Any] | None = None,
    ) -> None:
        self.subtype_of = subtype_of
        self.validate_extras = validate_extras
        self.inherit_from_ancestors = inherit_from_ancestors
        self.extra_columns = extra_columns
        self.clean_extra = clean_extra
        self.combine_extra = combine_extra
        self.kind = kind
        self.label = label
        self.org_model = org_model
        self.project_model = project_model
        self.default_names = default_names
        self._org_type_in_use = org_type_in_use
        self._project_type_in_use = project_type_in_use
        definition_suppression.register_definition_kind(kind)
        if subtype_of is not None:
            record_subtypes.register(subtype_of, self)

    def offered(self, db: Session, project: Project) -> list[str]:
        """`record_subtypes.SubtypeList.offered`: the enabled entries of the project's effective list."""
        return [e.name for e in self.resolve_effective(db, project.id, project.organization_id) if e.is_enabled]

    def ensure(self, db: Session, project: Project, name: str) -> record_subtypes.EnsureOutcome:
        """`record_subtypes.SubtypeList.ensure`: enables the entry called `name`, else restores the hidden organisation
        entry, else adds an entry of the project's own."""
        self.materialize_inherited(db, project.id)
        for entry in self.resolve_effective(db, project.id, project.organization_id):
            if record_subtypes.same_name(entry.name, name):
                row = self.get_or_create_project_type(db, project.id, project.organization_id, entry.id)
                self.set_override(db, row, is_enabled=True)
                return "enabled"
        hidden = {
            t.id for t in self.list_hidden(db, project.id, project.organization_id)
            if t.is_active and record_subtypes.same_name(t.name, name)
        }
        if hidden and self.restore_hidden(db, project.id, project.organization_id, hidden) and any(
            record_subtypes.same_name(each, name) for each in self.offered(db, project)
        ):
            return "restored"
        self.create_project_local(db, project.id, name.strip())
        return "created"

    def check_extras(
        self, db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None, extras: dict[str, Any],
    ) -> None:
        """Refuses `extras` that the list's `validate_extras` rejects in that scope.

        Raises:
            ValueError: With the reason.
        """
        if self.validate_extras is not None and extras:
            self.validate_extras(db, organization_id, project_id, extras)

    def require_name_free(
        self, db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None, name: str,
    ) -> None:
        """Refuses a change that takes `name` out of the list while some module's settings name it.

        Args:
            db: Active session (read only).
            organization_id: The organisation.
            project_id: The project whose own list changes, `None` for the organisation's list.
            name: The effective name that is renamed, deleted or hidden.

        Raises:
            SubtypeInUse: When the list classifies records (`subtype_of`) and a module's hook names the type.
        """
        if self.subtype_of is None:
            return
        from app.modules import registry

        message = registry.run_subtype_removal_hooks(db, self.subtype_of, organization_id, project_id, name)
        if message is not None:
            raise SubtypeInUse(message)

    def require_name_not_required(
        self, db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None, name: str,
    ) -> None:
        """Refuses to disable the entry called `name` while a policy requires the project, or a project the
        organisation's list serves, to offer it.

        Args:
            db: Active session (read only).
            organization_id: The organisation.
            project_id: The project whose own list changes, `None` for the organisation's list.
            name: The effective name that is disabled.

        Raises:
            SubtypeInUse: When a module's hook gives a reason.
        """
        if self.subtype_of is None:
            return
        from app.modules import registry

        message = registry.run_subtype_disabling_hooks(db, self.subtype_of, organization_id, project_id, name)
        if message is not None:
            raise SubtypeInUse(message)

    def row_name(self, db: Session, row) -> str:
        """The name a project type row currently shows: its own, else its organisation type's."""
        if row.name_override:
            return row.name_override
        org_type = db.get(self.org_model, row.org_type_id) if row.org_type_id is not None else None
        return org_type.name if org_type is not None else ""

    def seed_defaults(
        self, db: Session, organization_id: uuid.UUID, *, extras: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Adds the default org types for a new organisation (`extras`: values for `extra_columns` by type name). The
        caller owns the transaction."""
        for i, name in enumerate(self.default_names):
            db.add(self.org_model(
                organization_id=organization_id, name=name, sort_order=i, is_active=True, **(extras or {}).get(name, {}),
            ))

    def create_org_type(self, db: Session, organization_id: uuid.UUID, name: str, **extras: Any):
        """Creates an org type at the end of the organisation's order (`extras`: values for `extra_columns`).

        Raises:
            ValueError: If the organisation already has a type with `name`.
        """
        if db.scalar(
            select(self.org_model.id).where(self.org_model.organization_id == organization_id, self.org_model.name == name)
        ) is not None:
            raise ValueError(f"A {self.label} named {name!r} already exists for this organisation.")
        count = len(db.scalars(select(self.org_model.id).where(self.org_model.organization_id == organization_id)).all())
        org_type = self.org_model(organization_id=organization_id, name=name, sort_order=count, **extras)
        db.add(org_type)
        db.flush()
        return org_type

    def delete_org_type(self, db: Session, org_type) -> None:
        """Deletes an org type.

        Raises:
            ValueError: If a project row or an artefact still references it.
        """
        self.require_name_free(db, org_type.organization_id, None, org_type.name)
        referenced = db.scalar(select(self.project_model.id).where(self.project_model.org_type_id == org_type.id).limit(1))
        if referenced is not None or self._org_type_in_use(db, org_type.id):
            raise ValueError(
                f"This {self.label} is still in use and cannot be removed. "
                "Disable it instead, or ask each referencing project to stop using it first."
            )
        definition_suppression.forget_definition(db, self.kind, org_type.id)
        db.delete(org_type)
        db.flush()

    def active_org_types(self, db: Session, organization_id: uuid.UUID) -> list:
        """The organisation's active types in their order: what an organisation-owned record may be typed as."""
        return list(db.scalars(
            select(self.org_model).where(self.org_model.organization_id == organization_id, self.org_model.is_active.is_(True))
            .order_by(self.org_model.sort_order, self.org_model.id)
        ).all())

    def has_own_configuration(self, db: Session, project_id: uuid.UUID) -> bool:
        """Whether the project configures the list itself: an override, a project-local type, a disabled type or a
        hidden default. A bare passthrough row (an organisation type recorded only because a record used it) is not."""
        if definition_suppression.get_suppressed_ids(db, project_id, self.kind):
            return True
        model = self.project_model
        configured = (
            (model.org_type_id.is_(None)) | (model.name_override.is_not(None))
            | (model.display_order_override.is_not(None)) | (model.is_enabled.is_(False))
        )
        for column in self.extra_columns:
            configured = configured | getattr(model, column).is_not(None)
        return db.scalar(select(model.id).where(model.project_id == project_id, configured).limit(1)) is not None

    def configuration_source(self, db: Session, project_id: uuid.UUID) -> uuid.UUID:
        """The project whose configuration `project_id` shows: itself, or (for an opted-in vocabulary, when it has
        none of its own) its nearest ancestor with some, else itself (the organisation's list). Cycle-safe and capped."""
        if not self.inherit_from_ancestors or self.has_own_configuration(db, project_id):
            return project_id
        visited = {project_id}
        current = db.scalar(select(Project.parent_project_id).where(Project.id == project_id))
        for _ in range(_ANCESTOR_CAP):
            if current is None or current in visited:
                break
            if self.has_own_configuration(db, current):
                return current
            visited.add(current)
            current = db.scalar(select(Project.parent_project_id).where(Project.id == current))
        return project_id

    def materialize_inherited(self, db: Session, project_id: uuid.UUID) -> dict[uuid.UUID, uuid.UUID]:
        """Before a project changes an inherited list, copies the ancestor's configuration into it so the change
        edits the project's own copy and never the ancestor's. Does nothing when the project is not inheriting.

        Returns:
            `{the ancestor's row id: the project's copy}` for translating an id taken from the inherited list.
        """
        source_id = self.configuration_source(db, project_id)
        if source_id == project_id:
            return {}
        mapping: dict[uuid.UUID, uuid.UUID] = {}
        passthroughs = {
            r.org_type_id: r for r in db.scalars(select(self.project_model).where(
                self.project_model.project_id == project_id, self.project_model.org_type_id.is_not(None),
            ))
        }
        # query-order-ok: each row is copied independently
        for row in db.scalars(select(self.project_model).where(self.project_model.project_id == source_id)):
            copy = passthroughs.get(row.org_type_id) if row.org_type_id is not None else None
            if copy is None:
                copy = self.project_model(project_id=project_id, org_type_id=row.org_type_id)
                db.add(copy)
            # A passthrough the project already holds (records use it) takes the ancestor's settings in place.
            copy.name_override = row.name_override
            copy.display_order_override = row.display_order_override
            copy.is_enabled = row.is_enabled
            for column in self.extra_columns:
                setattr(copy, column, getattr(row, column))
            db.flush()
            mapping[row.id] = copy.id
        for org_type_id in definition_suppression.get_suppressed_ids(db, source_id, self.kind):
            definition_suppression.hide_definition(db, project_id, self.kind, org_type_id)
        return mapping

    def usable_row_id(self, db: Session, project_id: uuid.UUID, organization_id: uuid.UUID, type_ref_id: uuid.UUID) -> uuid.UUID:
        """The row a record stores for an entry chosen from the project's effective list: that list's own row (the
        ancestor's, when inherited), or a passthrough created here for an organisation entry.

        Raises:
            ValueError: If the id is not in the project's effective list, or the entry is disabled there.
        """
        entries = {e.id: e for e in self.resolve_effective(db, project_id, organization_id)}
        entry = entries.get(type_ref_id)
        if entry is None:
            # An organisation id still names its entry once an override or passthrough row stands for it in the list.
            standing = db.scalar(select(self.project_model.id).where(
                self.project_model.project_id == self.configuration_source(db, project_id),
                self.project_model.org_type_id == type_ref_id,
            ))
            entry = entries.get(standing) if standing is not None else None
        if entry is None:
            raise ValueError(f"This is not a valid {self.label} for this project.")
        if not entry.is_enabled:
            raise ValueError(f"This {self.label} is disabled for this project.")
        row = db.get(self.project_model, entry.id)
        if row is not None:
            return row.id
        return self.get_or_create_project_type(db, project_id, organization_id, entry.id).id

    def rows_standing_for(self, db: Session, project_id: uuid.UUID, type_ref_id: uuid.UUID) -> list[uuid.UUID]:
        """The rows a record of the project may hold for one entry of the project's list, for filtering records by type. A
        record created while the project inherited its list holds the ancestor's row, also after the project has a list of
        its own, so the entry's counterparts along the project's chain are included: the rows of the same organisation
        type, or a project type of the same name.

        Args:
            db: Active session (read only).
            project_id: The project whose records are filtered.
            type_ref_id: An id of the project's list: a project row, or an organisation type.

        Returns:
            The row ids; empty for an id that stands for nothing along the chain.
        """
        rows = list(db.scalars(
            select(self.project_model).where(self.project_model.project_id.in_(get_project_chain_ids(db, project_id)))
            .order_by(self.project_model.id)
        ))
        chosen = next((r for r in rows if r.id == type_ref_id), None)
        org_type_id = type_ref_id if chosen is None else chosen.org_type_id
        if org_type_id is not None:
            return [r.id for r in rows if r.org_type_id == org_type_id]
        assert chosen is not None
        return [r.id for r in rows if r.org_type_id is None and r.name_override == chosen.name_override]

    def resolve_effective(self, db: Session, project_id: uuid.UUID, organization_id: uuid.UUID) -> list[EffectiveType]:
        """A project's effective list: every active org type the project has
        not hidden (with its override applied) plus every project-local type,
        ordered by effective display order. An inheriting vocabulary shows the
        configuration of `configuration_source` instead."""
        project_id = self.configuration_source(db, project_id)
        org_types = db.scalars(
            select(self.org_model).where(self.org_model.organization_id == organization_id, self.org_model.is_active.is_(True))
            .order_by(self.org_model.sort_order, self.org_model.id)
        ).all()
        rows = db.scalars(
            select(self.project_model).where(self.project_model.project_id == project_id)
            .order_by(self.project_model.display_order_override, self.project_model.name_override, self.project_model.id)
        ).all()
        overrides = {r.org_type_id: r for r in rows if r.org_type_id is not None}
        hidden = definition_suppression.get_suppressed_ids(db, project_id, self.kind)
        effective: list[EffectiveType] = []
        for org_type in org_types:
            if org_type.id in hidden:
                continue
            o = overrides.get(org_type.id)
            if o is None:
                effective.append(EffectiveType(
                    org_type.id, org_type.name, org_type.sort_order, True, "org",
                    {c: getattr(org_type, c) for c in self.extra_columns},
                ))
            else:
                effective.append(EffectiveType(
                    o.id, o.name_override if o.name_override is not None else org_type.name,
                    o.display_order_override if o.display_order_override is not None else org_type.sort_order,
                    o.is_enabled, "project_override" if self._is_changed(o) else "org",
                    {c: self.extra_in_effect(c, getattr(o, c), getattr(org_type, c)) for c in self.extra_columns},
                    self._own_extras(o),
                ))
        for r in rows:
            if r.org_type_id is None:
                effective.append(EffectiveType(
                    r.id, r.name_override or "", r.display_order_override or 0, r.is_enabled, "project_local",
                    {c: getattr(r, c) for c in self.extra_columns}, self._own_extras(r),
                ))
        effective.sort(key=lambda e: e.display_order)
        return effective

    def extra_in_effect(self, column: str, own: Any, organization_value: Any) -> Any:
        """The value of an `extra_columns` column in a project.

        Args:
            column: The column.
            own: The project's value, `None` to follow the organisation.
            organization_value: The organisation type's value.
        """
        if own is None:
            return organization_value
        return own if self.combine_extra is None else self.combine_extra(column, own, organization_value)

    def _is_changed(self, row) -> bool:
        """Whether a project's row for an organisation type changes its name or settings; a place alone does not."""
        return row.name_override is not None or not row.is_enabled or bool(self._own_extras(row))

    def _own_extras(self, row) -> frozenset[str]:
        """The `extra_columns` a project's row gives a value of its own."""
        return frozenset(column for column in self.extra_columns if getattr(row, column) is not None)

    def move_type(
        self, db: Session, project_id: uuid.UUID, organization_id: uuid.UUID, type_ref_id: uuid.UUID, move: OrderMove,
    ) -> OrderedMove:
        """Moves an entry of the project's effective list (`services.ordering.move_effective`). An inherited list is
        copied into the project first, and only when the move changes its order. Flushed, not committed.

        Raises:
            LookupError: If the id is no entry of the list.
            HTTPException: 400 if the position is beyond the last entry.
        """
        entries = self.resolve_effective(db, project_id, organization_id)
        current = next((i for i, e in enumerate(entries) if e.id == type_ref_id), None)
        if current is not None and target_index(current, len(entries), move) != current:
            mapping = self.materialize_inherited(db, project_id)
            if mapping or self.inherit_from_ancestors:
                type_ref_id = mapping.get(type_ref_id, type_ref_id)
                entries = self.resolve_effective(db, project_id, organization_id)
        return move_effective(
            db, entries=entries, project_model=self.project_model, project_id=project_id, type_ref_id=type_ref_id, move=move,
        )

    def get_or_create_project_type(self, db: Session, project_id: uuid.UUID, organization_id: uuid.UUID, type_ref_id: uuid.UUID):
        """Resolves an `EffectiveType.id` to a project row, creating a
        passthrough row the first time an org type is selected.

        Raises:
            ValueError: If the id is not a type this project can use.
        """
        existing = db.get(self.project_model, type_ref_id)
        if existing is not None and existing.project_id == project_id:
            return existing
        org_type = db.get(self.org_model, type_ref_id)
        if org_type is None or org_type.organization_id != organization_id or not org_type.is_active:
            raise ValueError(f"This is not a valid {self.label} for this project.")
        passthrough = db.scalar(
            select(self.project_model).where(self.project_model.project_id == project_id, self.project_model.org_type_id == org_type.id)
        )
        if passthrough is not None:
            return passthrough
        if org_type.id in definition_suppression.get_suppressed_ids(db, project_id, self.kind):
            raise ValueError(f"This {self.label} is hidden in this project.")
        # A concurrent request may insert the same passthrough row first: the conflict is ignored and the winner read back.
        inserted = db.scalars(
            select(self.project_model).from_statement(
                pg_insert(self.project_model)
                .values(project_id=project_id, org_type_id=org_type.id, is_enabled=True)
                .on_conflict_do_nothing()
                .returning(self.project_model)
            )
        ).one_or_none()
        if inserted is not None:
            return inserted
        return db.scalars(
            select(self.project_model).where(self.project_model.project_id == project_id, self.project_model.org_type_id == org_type.id)
        ).one()

    def remove_type(self, db: Session, project_id: uuid.UUID, organization_id: uuid.UUID, type_ref_id: uuid.UUID) -> tuple[str, uuid.UUID]:
        """What "delete" means for a type in a project: a project-local type is
        deleted (`delete_project_type`); an organisation default (listed by its
        org id or its override row id) is hidden here (`hide_org_type`).

        Returns:
            `("deleted", row id)` or `("hidden", org type id)`.

        Raises:
            LookupError: If the id is no type of this project.
            ValueError: If a local type is still in use.
        """
        row = db.get(self.project_model, type_ref_id)
        if row is not None and row.project_id == project_id and row.org_type_id is None:
            self.delete_project_type(db, row)
            return "deleted", row.id
        try:
            return "hidden", self.hide_org_type(db, project_id, organization_id, type_ref_id).id
        except SubtypeInUse:
            raise
        except ValueError as exc:
            raise LookupError(str(exc)) from exc

    def hide_org_type(self, db: Session, project_id: uuid.UUID, organization_id: uuid.UUID, type_ref_id: uuid.UUID):
        """Hides an organisation type in a project. `type_ref_id` is an
        `EffectiveType.id` of an org-backed row: the org type id, or the id of
        the project's override row for it. The override row is kept, so records
        that use it are unaffected.

        Returns:
            The hidden org type.

        Raises:
            ValueError: If the id is not an org-backed type of this project.
        """
        row = db.get(self.project_model, type_ref_id)
        if row is not None and row.project_id == project_id:
            org_type_id = row.org_type_id
        else:
            org_type_id = type_ref_id
        org_type = db.get(self.org_model, org_type_id) if org_type_id is not None else None
        if org_type is None or org_type.organization_id != organization_id:
            raise ValueError(f"This is not an organisation {self.label} that can be hidden here.")
        self.require_name_free(
            db, organization_id, project_id, self.row_name(db, row) if row is not None and row.project_id == project_id else org_type.name,
        )
        definition_suppression.hide_definition(db, project_id, self.kind, org_type.id)
        return org_type

    def list_hidden(self, db: Session, project_id: uuid.UUID, organization_id: uuid.UUID) -> list:
        """The organisation types hidden in the project (or in the ancestor it inherits from), in the organisation's order."""
        hidden = definition_suppression.get_suppressed_ids(db, self.configuration_source(db, project_id), self.kind)
        if not hidden:
            return []
        return list(db.scalars(
            select(self.org_model)
            .where(self.org_model.organization_id == organization_id, self.org_model.id.in_(hidden))
            .order_by(self.org_model.sort_order, self.org_model.id)
        ).all())

    def restore_hidden(
        self, db: Session, project_id: uuid.UUID, organization_id: uuid.UUID, org_type_ids: set[uuid.UUID] | None = None,
    ) -> list:
        """Shows hidden organisation types in the project again: all of them,
        or only `org_type_ids`. Returns the restored org types."""
        hidden = self.list_hidden(db, project_id, organization_id)
        wanted = {t.id for t in hidden}
        if org_type_ids is not None:
            wanted &= org_type_ids
        restored = definition_suppression.restore_definitions(db, project_id, self.kind, wanted)
        return [t for t in hidden if t.id in restored]

    def hidden_names(self, db: Session, project_id: uuid.UUID, organization_id: uuid.UUID) -> list[str]:
        """Names of the organisation types hidden in the project, for a project bundle."""
        return [t.name for t in self.list_hidden(db, project_id, organization_id)]

    def hide_by_names(self, db: Session, project_id: uuid.UUID, organization_id: uuid.UUID, names: list[str]) -> list[str]:
        """Hides the organisation types called `names` (a project bundle import).

        Returns:
            The names the organisation has no type for (skipped).
        """
        by_name = with_bundle_names({
            t.name: t for t in db.scalars(select(self.org_model).where(self.org_model.organization_id == organization_id))
        }, self.org_model)
        missing: list[str] = []
        for name in names:
            org_type = by_name.get(name)
            if org_type is None:
                missing.append(name)
            else:
                definition_suppression.hide_definition(db, project_id, self.kind, org_type.id)
        return missing

    def create_project_local(
        self, db: Session, project_id: uuid.UUID, name: str, *, display_order: int | None = None, **extras: Any,
    ):
        """Creates a fully project-local type (`extras`: values for `extra_columns`); without `display_order` it is
        placed after every entry the project's list shows.

        Raises:
            ValueError: If the project already has a local type named `name`.
        """
        if db.scalar(
            select(self.project_model.id).where(
                self.project_model.project_id == project_id, self.project_model.org_type_id.is_(None),
                self.project_model.name_override == name,
            )
        ) is not None:
            raise ValueError(f"A project-local {self.label} named {name!r} already exists for this project.")
        if display_order is None:
            organization_id = db.scalar(select(Project.organization_id).where(Project.id == project_id))
            listed = self.resolve_effective(db, project_id, organization_id) if organization_id is not None else []
            display_order = max((e.display_order for e in listed), default=-1) + 1
        row = self.project_model(
            project_id=project_id, org_type_id=None, name_override=name, display_order_override=display_order,
            is_enabled=True, **extras,
        )
        db.add(row)
        db.flush()
        return row

    @staticmethod
    def set_override(
        db: Session, row, *, name: str | None = None, display_order: int | None = None, is_enabled: bool | None = None,
        extras: dict[str, Any] | None = None,
    ):
        """Partial update of a project type row; only non-`None` fields change (`extras`: `extra_columns` values,
        set as given, so `None` there clears the override)."""
        for column, value in (extras or {}).items():
            setattr(row, column, value)
        if name is not None:
            row.name_override = name
        if display_order is not None:
            row.display_order_override = display_order
        if is_enabled is not None:
            row.is_enabled = is_enabled
        db.flush()
        return row

    def delete_project_type(self, db: Session, row) -> None:
        """Deletes a project type row (an org override reverts to the org
        default; a local type is removed).

        Raises:
            ValueError: If an artefact still references the row.
        """
        if self.subtype_of is not None:
            organization_id = db.scalar(select(Project.organization_id).where(Project.id == row.project_id))
            if organization_id is not None:
                self.require_name_free(db, organization_id, row.project_id, self.row_name(db, row))
        if self._project_type_in_use(db, row.id):
            raise ValueError(f"This {self.label} is still in use and cannot be removed.")
        db.delete(row)
        db.flush()

    def display_name(self, db: Session, *, org_type_id: uuid.UUID | None, project_type_id: uuid.UUID | None) -> str | None:
        """Effective name for whichever reference an artefact version holds,
        or `None` when untyped. Read once per type while an export's `memoize_module_state()` block is active."""
        from app.modules.registry import module_state_memo

        memo = module_state_memo()
        key = ("type_display_name", self.project_model.__name__, org_type_id, project_type_id)
        if memo is not None and key in memo:
            return memo[key]
        name = self._display_name(db, org_type_id=org_type_id, project_type_id=project_type_id)
        if memo is not None:
            memo[key] = name
        return name

    def display_names(
        self, db: Session, refs: Iterable[tuple[uuid.UUID | None, uuid.UUID | None]]
    ) -> dict[tuple[uuid.UUID | None, uuid.UUID | None], str | None]:
        """`display_name` for many `(org_type_id, project_type_id)` references in two statements (the project rows, then
        the organisation types they and the references point at), for a list to name every row's type at once.

        Returns:
            `{(org_type_id, project_type_id): name}` for each reference given (an untyped one maps to `None`).
        """
        return self._names_and_rows(db, refs)[0]

    def _names_and_rows(
        self, db: Session, refs: Iterable[tuple[uuid.UUID | None, uuid.UUID | None]]
    ) -> tuple[dict[tuple[uuid.UUID | None, uuid.UUID | None], str | None], dict[uuid.UUID, Any]]:
        """`display_names` and the project rows it read, so a caller that needs both asks the database once.

        Returns:
            `(names, project rows by id)`.
        """
        wanted = set(refs)
        project_ids = {p for _o, p in wanted if p is not None}
        rows = {r.id: r for r in db.scalars(select(self.project_model).where(self.project_model.id.in_(sorted(project_ids))))} if project_ids else {}
        org_ids = {o for o, p in wanted if p is None and o is not None}
        org_ids |= {r.org_type_id for r in rows.values() if r.name_override is None and r.org_type_id is not None}
        org_types = {t.id: t for t in db.scalars(select(self.org_model).where(self.org_model.id.in_(sorted(org_ids))))} if org_ids else {}
        names: dict[tuple[uuid.UUID | None, uuid.UUID | None], str | None] = {}
        for org_type_id, project_type_id in wanted:
            if project_type_id is not None:
                row = rows.get(project_type_id)
                if row is None:
                    names[(org_type_id, project_type_id)] = None
                elif row.name_override is not None:
                    names[(org_type_id, project_type_id)] = row.name_override
                else:
                    org_type = org_types.get(row.org_type_id) if row.org_type_id else None
                    names[(org_type_id, project_type_id)] = org_type.name if org_type is not None else None
            else:
                org_type = org_types.get(org_type_id) if org_type_id is not None else None
                names[(org_type_id, project_type_id)] = org_type.name if org_type is not None else None
        return names, rows

    def prime_display_names(self, db: Session, refs: Iterable[tuple[uuid.UUID | None, uuid.UUID | None]]) -> None:
        """Reads many types' names in bulk for `display_name` to answer from, inside an export's
        `memoize_module_state()` block (a no-op elsewhere), and whether each project type is local to the project."""
        from app.modules.registry import module_state_memo

        memo = module_state_memo()
        if memo is None:
            return
        names, rows = self._names_and_rows(db, list(refs))
        for (org_type_id, project_type_id), name in names.items():
            memo[("type_display_name", self.project_model.__name__, org_type_id, project_type_id)] = name
        for row_id, row in rows.items():
            memo[("type_is_local", self.project_model.__name__, row_id)] = row.org_type_id is None

    def is_project_local(self, db: Session, project_type_id: uuid.UUID) -> bool:
        """Whether a project type row is the project's own (no organisation type behind it)."""
        from app.modules.registry import module_state_memo

        memo = module_state_memo()
        key = ("type_is_local", self.project_model.__name__, project_type_id)
        if memo is not None and key in memo:
            return memo[key]
        row = db.get(self.project_model, project_type_id)
        return row is not None and row.org_type_id is None

    def _display_name(self, db: Session, *, org_type_id: uuid.UUID | None, project_type_id: uuid.UUID | None) -> str | None:
        """`display_name` without the cache."""
        if project_type_id is not None:
            row = db.get(self.project_model, project_type_id)
            if row is None:
                return None
            if row.name_override is not None:
                return row.name_override
            org_type = db.get(self.org_model, row.org_type_id) if row.org_type_id else None
            return org_type.name if org_type is not None else None
        if org_type_id is not None:
            org_type = db.get(self.org_model, org_type_id)
            return org_type.name if org_type is not None else None
        return None
