"""
Module: modules.architecture.export

The Architecture module's contribution to the organisation and project bundles: the organisation's default
element and connection types and symbols; a project's own types and symbols with the organisation defaults it
has hidden, its elements (with ports, tags, places) and connections, and their links to Requirements.
Registered through `ModuleOrgBundleHooks` and `ModuleProjectBundleHooks`, so no core export file names this module.

Design decisions:
- A project exports the configuration it owns (rows and tombstones), not an ancestor's it inherits; the
  importing project has its own ancestors.
- Types travel by name. An import skips a name the target already lists (so seeded defaults are not doubled)
  and reports a hidden default the organisation lacks.
- An element or connection travels with its code as information only; an import numbers records afresh, and
  the codes key the parent, a connection's two ends and the links within the bundle. `version` is not
  carried (an imported record starts at 1). A record's type is matched by name among the organisation's rows
  and the project's own (including a hidden default); a type the target lacks is created in the project.
- Links travel through `services.bundle_links`: only links to records in this bundle and to Requirements.
- Symbols: the organisation's library (files embedded) travels in the organisation bundle, a project's
  uploads in the project bundle with the organisation symbols it hides. A symbol travels by name and an
  upload with its file, which an import checks and sanitises as an upload; a built-in travels by key. A type
  or element names its symbol as `{"tier", "name"}`, never an id, so a bundle cannot point a record at
  another organisation's symbol.
- The four vocabulary keys are template configuration; records, collections and their links are template
  records, reset to fresh drafts without creator or archived records.
- Diagrams travel with their element boxes (keyed by element code, or a foreign reference for an element
  another owner shares), notes, line anchors (two elements and their attach points, plus the connection code
  for a connection's own route) and toggles. A toggle rule names vocabulary rows by name and manual members
  by code, so a bundle holds no ids. An import numbers the diagram afresh and drops, with a warning, a box,
  member, anchor or scope it cannot resolve. A diagram is a template record, reset to a draft placing only
  the template's own elements.
- State machine diagrams travel with their states and transitions (`state_machine_export`); a state names
  its parent and a transition its two states by name, codes being information only. A template keeps only
  the diagrams of elements it carries, as drafts.
- Realisations and boundary boxes: a connection lists the codes of the outer connections it realises
  (`realises`) and a diagram its boundary boxes (outer connection code and box), both naming connections of
  the same bundle only. An import re-applies each realisation through the editor's rule, dropping with a
  warning one that fails it, and a box whose connection is not an outer connection of the scope.
- Folders travel as `{kind, path, sort_order}` (parents first); a record or uploaded symbol names its folder
  by path (`folder`), never an id. An import reuses a folder with the path and creates the rest, so a record
  is never dropped for its folder. The folder list is template configuration; a record's path is part of
  the record.
- Sharing: a collection and its members (element codes) travel in its owner's bundle; grants never do, so an
  import cannot publish anything to a project or group. An organisation bundle carries organisation-owned
  elements (ports; no tags or places) and collections. A connection end another owner shares travels as a
  reference (owner code and element code, never a name); an import resolves it through `visibility` for the
  importing person and drops the connection with a warning when it cannot be read.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.file import FileAsset
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.architecture import allocation_export, note_bundle, state_machine_export
from app.modules.architecture import boundaries as boundary_rules
from app.modules.architecture import folders as folder_rules
from app.modules.architecture.diagram_line_path import bundle_default_shape, bundle_line_shape, clean_waypoints
from app.modules.architecture.diagrams import leaders_of
from app.modules.architecture.enums import (
    DISPLAY_NOTE_MAX,
    AttachPoint,
    LeaderKind,
    LineEnd,
    PortDirection,
    RecordStatus,
)
from app.modules.architecture.models import (
    ArchitectureAllocationDismissal,
    ArchitectureCollection,
    ArchitectureCollectionMember,
    ArchitectureConnection,
    ArchitectureConnectionRealisation,
    ArchitectureDiagram,
    ArchitectureDiagramAnchor,
    ArchitectureDiagramBoundary,
    ArchitectureDiagramNote,
    ArchitectureDiagramPlacement,
    ArchitectureDiagramToggle,
    ArchitectureDiagramToggleMember,
    ArchitectureElement,
    ArchitectureNoteLeader,
    ArchitecturePort,
    ArchitectureSymbol,
)
from app.modules.architecture.realisations import project_realisations, reaches, realises_rule_holds
from app.modules.architecture.records import ElementOwner
from app.modules.architecture.schemas import BoundaryIn
from app.modules.architecture.service import (
    CONNECTION_ARTEFACT_TYPE,
    CONNECTION_CODE_PREFIX,
    CONNECTION_TYPES,
    DIAGRAM_ARTEFACT_TYPE,
    DIAGRAM_CODE_PREFIX,
    DOMAINS,
    ELEMENT_ARTEFACT_TYPE,
    ELEMENT_CODE_PREFIX,
    ELEMENT_TYPES,
    STATE_ARTEFACT_TYPE,
    STATE_MACHINE_ARTEFACT_TYPE,
    SYMBOLS,
    ArchitectureVocabulary,
)
from app.modules.architecture.symbols import BUILTIN_SVG, clean_symbol_svg
from app.modules.architecture.visibility import Viewer, ancestor_parents, visible_element_ids
from app.services import definition_suppression, report_images
from app.services.bundle_comments import export_comments, import_comments, strip_comments
from app.services.bundle_common import BundleImportWarnings, UserResolver, import_bundled_file
from app.services.bundle_links import export_artefact_links, import_artefact_links
from app.services.bundle_record_links import link_key, restored_record
from app.services.external_references import prime_record_references, record_references, restore_record_references
from app.services.placements import prime_record_placements, record_placements, restore_record_placements
from app.services.principals import principal_columns_from_bundle, principal_to_bundle
from app.services.report_raster import ImageRejectedError
from app.services.sequences import generate_unique_code
from app.services.tags import prime_record_tag_names, record_tag_names, restore_record_tags
from app.services.template_reset import fresh_drafts

ORG_DOMAINS_KEY = "architecture_domains"
PROJECT_DOMAINS_KEY = "architecture_project_domains"
HIDDEN_DOMAINS_KEY = "architecture_hidden_domains"
ORG_ELEMENT_TYPES_KEY = "architecture_element_types"
ORG_CONNECTION_TYPES_KEY = "architecture_connection_types"
PROJECT_ELEMENT_TYPES_KEY = "architecture_project_element_types"
PROJECT_CONNECTION_TYPES_KEY = "architecture_project_connection_types"
HIDDEN_ELEMENT_TYPES_KEY = "architecture_hidden_element_types"
HIDDEN_CONNECTION_TYPES_KEY = "architecture_hidden_connection_types"

#: Each vocabulary with the bundle key of its organisation rows, its project rows and its hidden defaults. The domains
#: come first: a type names its domains, so they exist when the types are added.
_VOCABULARIES: tuple[tuple[ArchitectureVocabulary, str, str, str], ...] = (
    (DOMAINS, ORG_DOMAINS_KEY, PROJECT_DOMAINS_KEY, HIDDEN_DOMAINS_KEY),
    (ELEMENT_TYPES, ORG_ELEMENT_TYPES_KEY, PROJECT_ELEMENT_TYPES_KEY, HIDDEN_ELEMENT_TYPES_KEY),
    (CONNECTION_TYPES, ORG_CONNECTION_TYPES_KEY, PROJECT_CONNECTION_TYPES_KEY, HIDDEN_CONNECTION_TYPES_KEY),
)

ELEMENTS_KEY = "architecture_elements"
CONNECTIONS_KEY = "architecture_connections"
DIAGRAMS_KEY = "architecture_diagrams"
STATE_MACHINES_KEY = "architecture_state_machine_diagrams"
LINKS_KEY = "architecture_links"
COLLECTIONS_KEY = "architecture_collections"
FOLDERS_KEY = "architecture_folders"
ORG_FOLDERS_KEY = "architecture_org_folders"
ORG_ELEMENTS_KEY = "architecture_org_elements"
ORG_COLLECTIONS_KEY = "architecture_org_collections"
ORG_SYMBOLS_KEY = "architecture_org_symbols"
PROJECT_SYMBOLS_KEY = "architecture_project_symbols"
HIDDEN_SYMBOLS_KEY = "architecture_hidden_symbols"

#: Project bundle keys of the vocabularies and the symbol library, for the template classification (configuration).
PROJECT_KEYS = frozenset(
    key for _v, _o, project_key, hidden_key in _VOCABULARIES for key in (project_key, hidden_key)
) | {PROJECT_SYMBOLS_KEY, HIDDEN_SYMBOLS_KEY, FOLDERS_KEY}
#: Project bundle keys of the records, for the template classification (records).
RECORD_KEYS = frozenset({ELEMENTS_KEY, CONNECTIONS_KEY, DIAGRAMS_KEY, STATE_MACHINES_KEY, LINKS_KEY, COLLECTIONS_KEY})


#: The comment keys of a record with no comments, so every row has the same shape.
_NO_COMMENTS: dict[str, list[dict[str, Any]]] = {"comments": [], "comment_pins": []}


def _no_anchor(_kind: str, _key: str) -> str | None:
    """Elements and connections have no drawing to pin on, so no pin has a portable anchor."""
    return None


def _row_json(
    vocabulary: ArchitectureVocabulary, row, symbol_refs: dict[UUID, dict[str, str]], parent_names: dict[UUID, str],
    suggested_names: dict[UUID, str], domain_names: dict[UUID, str],
) -> dict[str, Any]:
    """A row's bundle form: every column except identity, owner and timestamps, with a symbol as a `symbol` reference
    (`{"tier", "name"}`) in place of its id, an element type's suggestions as `suggested_names`, a connection type's
    parents as `parent_names` and a type's domains as `domain_names`."""
    entry = {column: getattr(row, column) for column in vocabulary.copied_columns() if column != "symbol_id"}
    if vocabulary is ELEMENT_TYPES or vocabulary is CONNECTION_TYPES:
        entry["domain_names"] = sorted(domain_names[d] for d in row.domain_ids if d in domain_names)
    if vocabulary is ELEMENT_TYPES:
        entry["symbol"] = symbol_refs.get(row.symbol_id) if row.symbol_id else None
        entry["suggested_names"] = sorted(suggested_names[c] for c in row.suggested_connection_type_ids if c in suggested_names)
    if vocabulary is CONNECTION_TYPES:
        entry["parent_names"] = sorted(parent_names[p] for p in row.parent_ids if p in parent_names)
    return entry


def _parent_names(db: Session, rows: Iterable) -> dict[UUID, str]:
    """`{id: name}` of every connection type the given rows sit under, in one statement."""
    wanted = {p for row in rows for p in getattr(row, "parent_ids", ())}
    if not wanted:
        return {}
    model = CONNECTION_TYPES.model
    return dict(db.execute(select(model.id, model.name).where(model.id.in_(wanted))).tuples().all())


def _suggested_names(db: Session, rows: Iterable) -> dict[UUID, str]:
    """`{id: name}` of every connection type the given element types suggest, in one statement."""
    wanted = {c for row in rows for c in getattr(row, "suggested_connection_type_ids", ())}
    if not wanted:
        return {}
    model = CONNECTION_TYPES.model
    return dict(db.execute(select(model.id, model.name).where(model.id.in_(wanted))).tuples().all())


def _domain_names(db: Session, rows: Iterable) -> dict[UUID, str]:
    """`{id: name}` of every domain the given types are in, in one statement."""
    wanted = {d for row in rows for d in getattr(row, "domain_ids", ())}
    if not wanted:
        return {}
    model = DOMAINS.model
    return dict(db.execute(select(model.id, model.name).where(model.id.in_(wanted))).tuples().all())


def _entry_domain_names(entry: dict[str, Any]) -> list[str]:
    """The domain names a bundled type row is in: `domain_names`, or for a bundle written before domains were rows its
    single `domain` value (`software` and `hardware` become Software and Hardware, `any` is none)."""
    names = entry.get("domain_names")
    if isinstance(names, list):
        return [n for n in names if isinstance(n, str)]
    legacy = entry.get("domain")
    return [legacy.title()] if legacy in ("software", "hardware") else []


def _symbol_refs(db: Session, symbol_ids: Iterable[UUID | None]) -> dict[UUID, dict[str, str]]:
    """`{symbol id: {"tier": "organisation" or "project", "name"}}` for the given ids, in one statement."""
    wanted = {i for i in symbol_ids if i}
    if not wanted:
        return {}
    return {
        r.id: {"tier": "organisation" if r.organization_id is not None else "project", "name": r.name}
        for r in db.scalars(select(ArchitectureSymbol).where(ArchitectureSymbol.id.in_(wanted)))
    }


def _add_rows(
    db: Session, vocabulary: ArchitectureVocabulary, entries: list[dict[str, Any]], *, taken: set[str], owner: dict[str, Any],
    symbol_for: Callable[[Any], UUID | None], organization_id: UUID, warnings: BundleImportWarnings,
) -> dict[str, list[str]]:
    """Adds the bundle rows whose name is not in `taken`, keeping their order after the owner's existing rows.

    A symbol is never read from the entry as an id: `symbol_for` turns its `symbol` reference into one of the owner's.
    A connection type's `parent_names` are linked once every row exists (a parent may come later in the list), for
    the rows added here only: a type the owner already lists keeps its own parents.

    Returns:
        `{element type name: suggested connection type names}` for the element types added, for
        `ElementTypeVocabulary.link_suggestions_by_names` once the connection types exist too (empty for other vocabularies).
    """
    columns = set(vocabulary.copied_columns()) - {"symbol_id"}
    parents_by_child: dict[str, list[str]] = {}
    suggestions: dict[str, list[str]] = {}
    added: list[tuple[Any, dict[str, Any]]] = []
    for entry in entries:
        name = entry.get("name")
        if not name or name.lower() in taken:
            continue
        extra = {"symbol_id": symbol_for(entry.get("symbol"))} if vocabulary is ELEMENT_TYPES else {}
        row = vocabulary.model(**owner, **{k: v for k, v in entry.items() if k in columns}, **extra)
        db.add(row)
        added.append((row, entry))
        taken.add(name.lower())
        if entry.get("parent_names"):
            parents_by_child[name] = [p for p in entry["parent_names"] if isinstance(p, str)]
        if vocabulary is ELEMENT_TYPES and entry.get("suggested_names"):
            suggestions[name] = [c for c in entry["suggested_names"] if isinstance(c, str)]
    db.flush()
    if vocabulary is ELEMENT_TYPES or vocabulary is CONNECTION_TYPES:
        for row, entry in added:
            for problem in DOMAINS.link_by_names(
                db, row, project_id=owner.get("project_id"), organization_id=organization_id,
                names=_entry_domain_names(entry), context=f"{vocabulary.label} {row.name!r}",
            ):
                warnings.add(problem)
    if parents_by_child and vocabulary is CONNECTION_TYPES:
        for problem in CONNECTION_TYPES.link_by_names(
            db, project_id=owner.get("project_id"), organization_id=organization_id, parents_by_child=parents_by_child,
        ):
            warnings.add(problem)
    return suggestions


# --- Symbols -----------------------------------------------------------------


def _symbol_entries(db: Session, rows: Sequence[ArchitectureSymbol], assets: dict[UUID, FileAsset]) -> list[dict[str, Any]]:
    """Symbol rows in bundle form: name, order, folder path and either the built-in key or the file (added to `assets`)."""
    folder_paths = folder_rules.paths_for(db, (r.folder_id for r in rows))
    files = {
        a.id: a for a in db.scalars(select(FileAsset).where(FileAsset.id.in_([r.file_asset_id for r in rows if r.file_asset_id])))
    } if any(r.file_asset_id for r in rows) else {}
    out = []
    for row in rows:
        entry: dict[str, Any] = {
            "name": row.name, "sort_order": row.sort_order, "builtin_key": row.builtin_key,
            "folder": folder_paths.get(row.folder_id) if row.folder_id else None,
        }
        asset = files.get(row.file_asset_id) if row.file_asset_id else None
        if asset is not None:
            assets[asset.id] = asset
            entry.update(file_ref=f"{asset.id}_{asset.filename}", filename=asset.filename)
        if row.builtin_key is not None or asset is not None:
            out.append(entry)
    return out


def _import_symbols(
    db: Session, entries: list[dict[str, Any]], file_bytes: dict[str, bytes], *, project_id: UUID | None,
    organization_id: UUID, actor_id: UUID, taken: set[str], warnings: BundleImportWarnings,
    folder_importer: folder_rules.FolderImporter,
) -> None:
    """Recreates the bundle's symbols for one owner. A name the owner already lists is skipped; a built-in whose key is
    unknown, or an upload with no file or an unsafe one, is reported. A file is checked and sanitised again, as an upload
    is, and stored under the importing organisation. An upload is filed in the folder its path names (created when
    missing); a built-in stays at the top level."""
    for entry in entries:
        name = str(entry.get("name") or "").strip()[:100]
        if not name or name.lower() in taken:
            continue
        fields: dict[str, Any]
        key = entry.get("builtin_key")
        if key is not None:
            if key not in BUILTIN_SVG or project_id is not None:
                warnings.add(f"Symbol {name!r} skipped — it is not a built-in symbol of this version.")
                continue
            fields = {"builtin_key": key}
        else:
            data = file_bytes.get(str(entry.get("file_ref", "")))
            if data is None:
                warnings.add(f"Symbol {name!r} skipped — its file is not in the bundle.")
                continue
            try:
                clean = clean_symbol_svg(data)
            except ImageRejectedError as exc:
                warnings.add(f"Symbol {name!r} skipped — {str(exc).rstrip('.').lower()}.")
                continue
            asset = import_bundled_file(
                db, organization_id=organization_id, uploaded_by=actor_id, filename=str(entry.get("filename") or f"{name}.svg"),
                content_type=report_images.SVG_TYPE, data=clean,
            )
            fields = {"file_asset_id": asset.id, "folder_id": folder_importer.ensure("symbol", entry.get("folder"))}
        SYMBOLS.create(db, project_id=project_id, organization_id=organization_id, name=name, **fields)
        taken.add(name.lower())
    db.flush()


def _symbol_folder_importer(
    db: Session, owner: ElementOwner, actor_id: UUID, folders: list[dict[str, Any]], warnings: BundleImportWarnings,
) -> folder_rules.FolderImporter:
    """A folder importer with the bundle's `symbol` folders already created, so their order is kept; the symbols are imported
    before the rest of the folders (the types and elements name them), so these cannot wait for that pass."""
    importer = folder_rules.FolderImporter(db, owner, actor_id, warnings)
    for folder in folders:
        if folder.get("kind") == "symbol":
            importer.ensure("symbol", folder.get("path"), folder.get("sort_order"))
    return importer


def _symbol_lookup(
    db: Session, organization_id: UUID, project_id: UUID | None, warnings: BundleImportWarnings, context: str,
) -> Callable[[Any], UUID | None]:
    """A function turning a bundle `symbol` reference into the id of a symbol this owner may use, else `None` (with a
    warning). A project looks in its own symbols and the organisation's (a hidden one included, as for a type); an
    organisation only in its own."""
    own = {r.name.casefold(): r.id for r in SYMBOLS.project_rows(db, project_id)} if project_id is not None else {}
    org = {r.name.casefold(): r.id for r in SYMBOLS.org_rows(db, organization_id)}

    def lookup(ref: Any) -> UUID | None:
        if not isinstance(ref, dict) or not ref.get("name"):
            return None
        wanted = str(ref["name"]).casefold()
        found = (own.get(wanted) or org.get(wanted)) if ref.get("tier") == "project" else (org.get(wanted) or own.get(wanted))
        if found is None:
            warnings.add(f"{context}: symbol {ref['name']!r} was not found here — the type's shape is drawn.")
        return found

    return lookup


# --- Organisation level ------------------------------------------------------


def _org_element_json(db: Session, org: Organization) -> list[dict[str, Any]]:
    """The organisation-owned elements in bundle form (ports and comments included; no tags or places)."""
    elements = list(db.scalars(
        select(ArchitectureElement).where(ArchitectureElement.organization_id == org.id).order_by(ArchitectureElement.unique_code)
    ))
    codes = {e.id: e.unique_code for e in elements}
    type_names = {
        **{r.id: r.name for r in db.scalars(select(ELEMENT_TYPES.model).where(ELEMENT_TYPES.model.organization_id == org.id))},
        **{r.id: r.name for r in db.scalars(select(CONNECTION_TYPES.model).where(CONNECTION_TYPES.model.organization_id == org.id))},
    }
    ports: dict[UUID, list[ArchitecturePort]] = {}
    if elements:
        for port in db.scalars(
            select(ArchitecturePort).where(ArchitecturePort.element_id.in_(list(codes)))
            .order_by(ArchitecturePort.sort_order, ArchitecturePort.name)
        ):
            ports.setdefault(port.element_id, []).append(port)
    emails = _emails(db, {*(e.creator_id for e in elements), *(e.archived_by for e in elements)})
    symbol_refs = _symbol_refs(db, (e.symbol_id for e in elements))
    folder_paths = folder_rules.paths_for(db, (e.folder_id for e in elements))
    element_comments = export_comments(db, ELEMENT_ARTEFACT_TYPE, list(codes), _no_anchor)
    return [
        {
            "unique_code": e.unique_code, "name": e.name, "description": e.description, "display_note": e.display_note,
            "type_name": type_names.get(e.element_type_id), "parent_code": codes.get(e.parent_id) if e.parent_id else None,
            "symbol": symbol_refs.get(e.symbol_id) if e.symbol_id else None, "folder": folder_paths.get(e.folder_id) if e.folder_id else None,
            **element_comments.get(e.id, _NO_COMMENTS),
            "owner": principal_to_bundle(db, e.owner_type, e.owner_id), "status": e.status,
            "ports": [
                {
                    "name": p.name, "direction": p.direction, "sort_order": p.sort_order,
                    "connection_type_name": type_names.get(p.connection_type_id) if p.connection_type_id else None,
                }
                for p in ports.get(e.id, ())
            ],
            "created_by_email": _email(emails, e.creator_id), "created_at": _stamp(e.created_at),
            "is_archived": e.is_archived, "archived_at": _stamp(e.archived_at), "archived_by_email": _email(emails, e.archived_by),
        }
        for e in elements
    ]


def _collections_json(db: Session, owner_filter: Any, codes_of: Any) -> list[dict[str, Any]]:
    """Collections matching `owner_filter` with their members as element codes. Grants are never included."""
    collections = list(db.scalars(select(ArchitectureCollection).where(owner_filter).order_by(ArchitectureCollection.name)))
    members: dict[UUID, list[str]] = {}
    if collections:
        # query-order-ok: member codes are sorted when the collection is written
        for collection_id, element_id in db.execute(
            select(ArchitectureCollectionMember.collection_id, ArchitectureCollectionMember.element_id)
            .where(ArchitectureCollectionMember.collection_id.in_([c.id for c in collections]))
        ):
            code = codes_of(element_id)
            if code:
                members.setdefault(collection_id, []).append(code)
    return [
        {"name": c.name, "description": c.description, "members": sorted(members.get(c.id, []))} for c in collections
    ]


def export_org_data(db: Session, org: Organization) -> dict[str, Any]:
    """`ModuleOrgBundleHooks.export`: the organisation's default element and connection types, its own elements
    (with ports) and its collections with their members. Grants are never exported."""
    org_types = {vocabulary: vocabulary.org_rows(db, org.id) for vocabulary, _o, _p, _h in _VOCABULARIES}
    symbol_refs = _symbol_refs(db, (r.symbol_id for r in org_types[ELEMENT_TYPES]))
    parent_names = _parent_names(db, org_types[CONNECTION_TYPES])
    suggested_names = _suggested_names(db, org_types[ELEMENT_TYPES])
    domain_names = _domain_names(db, [*org_types[ELEMENT_TYPES], *org_types[CONNECTION_TYPES]])
    data: dict[str, Any] = {
        org_key: [
            _row_json(vocabulary, row, symbol_refs, parent_names, suggested_names, domain_names) for row in org_types[vocabulary]
        ]
        for vocabulary, org_key, _project_key, _hidden_key in _VOCABULARIES
    }
    data[ORG_FOLDERS_KEY] = folder_rules.export_entries(db, ElementOwner.of_organization(org))
    data[ORG_ELEMENTS_KEY] = _org_element_json(db, org)
    codes = dict(db.execute(
        select(ArchitectureElement.id, ArchitectureElement.unique_code).where(ArchitectureElement.organization_id == org.id)
    ).tuples().all())
    data[ORG_COLLECTIONS_KEY] = _collections_json(
        db, ArchitectureCollection.organization_id == org.id, lambda element_id: codes.get(element_id),
    )
    return data


def export_org_files(db: Session, org: Organization, assets: dict[UUID, FileAsset]) -> dict[str, Any]:
    """`ModuleOrgBundleHooks.export_files`: the organisation's symbols; each upload's file is added to `assets`."""
    return {ORG_SYMBOLS_KEY: _symbol_entries(db, SYMBOLS.org_rows(db, org.id), assets)}


def import_org_files(
    db: Session, org: Organization, data: dict[str, Any], file_bytes: dict[str, bytes], actor: User, warnings: BundleImportWarnings,
) -> None:
    """`ModuleOrgBundleHooks.import_files`: recreates the organisation's symbols (before its types and elements, which
    name them). A name the organisation already lists is kept as it is, so a fresh organisation's built-ins are not doubled."""
    _import_symbols(
        db, data.get(ORG_SYMBOLS_KEY, []), file_bytes, project_id=None, organization_id=org.id, actor_id=actor.id,
        taken={r.name.lower() for r in SYMBOLS.org_rows(db, org.id)}, warnings=warnings,
        folder_importer=_symbol_folder_importer(
            db, ElementOwner.of_organization(org), actor.id, data.get(ORG_FOLDERS_KEY, []), warnings,
        ),
    )


def import_org_data(
    db: Session, org: Organization, data: dict[str, Any], users: UserResolver, warnings: BundleImportWarnings,
    resolutions: dict[str, str] | None,
) -> None:
    """`ModuleOrgBundleHooks.import_`: recreates the defaults (skipping names the organisation already has), then its
    elements, numbered afresh from the organisation's counter, and its collections. No grant is created."""
    symbol_for = _symbol_lookup(db, org.id, None, warnings, "Element type")
    suggestions: dict[str, list[str]] = {}
    for vocabulary, org_key, _project_key, _hidden_key in _VOCABULARIES:
        rows = vocabulary.org_rows(db, org.id)
        taken = {r.name.lower() for r in rows}
        suggestions.update(_add_rows(
            db, vocabulary, data.get(org_key, []), taken=taken, owner={"organization_id": org.id}, symbol_for=symbol_for,
            organization_id=org.id, warnings=warnings,
        ))
    for problem in ELEMENT_TYPES.link_suggestions_by_names(
        db, project_id=None, organization_id=org.id, suggestions_by_element_type=suggestions,
    ):
        warnings.add(problem)

    def type_row(vocabulary: ArchitectureVocabulary, name: str | None):
        if not name:
            return None
        found = next((r for r in vocabulary.org_rows(db, org.id) if r.name.casefold() == name.casefold()), None)
        if found is None:
            warnings.add(f"{vocabulary.label} {name!r} was not found here and was created.")
            found = vocabulary.create(db, project_id=None, organization_id=org.id, name=name)
        return found

    element_symbol_for = _symbol_lookup(db, org.id, None, warnings, "Element")
    folder_importer = folder_rules.FolderImporter(
        db, ElementOwner.of_organization(org), users.resolve(None, required=True, context="Folder creator"), warnings,
    )
    for folder in data.get(ORG_FOLDERS_KEY, []):
        folder_importer.ensure(folder.get("kind", "element"), folder.get("path"), folder.get("sort_order"))
    created: dict[str, ArchitectureElement] = {}
    for entry in data.get(ORG_ELEMENTS_KEY, []):
        code = entry.get("unique_code", "")
        element_type = type_row(ELEMENT_TYPES, entry.get("type_name"))
        if code in created or element_type is None:
            warnings.add(f"Element {code or '?'} skipped — {'it appears more than once' if code in created else 'it has no type'}.")
            continue
        creator = users.resolve(entry.get("created_by_email"), required=True, context=f"Element {code} creator")
        archived = bool(entry.get("is_archived"))
        element = ArchitectureElement(
            organization_id=org.id,
            unique_code=generate_unique_code(db, org, ELEMENT_ARTEFACT_TYPE, ELEMENT_CODE_PREFIX),
            name=entry["name"], description=entry.get("description", ""), display_note=_display_note(entry),
            element_type_id=element_type.id, parent_id=None,
            symbol_id=element_symbol_for(entry.get("symbol")), folder_id=folder_importer.ensure("element", entry.get("folder")),
            status=RecordStatus(entry.get("status", "draft")).value, version=1, creator_id=creator, is_archived=archived,
            archived_at=_instant(entry.get("archived_at")),
            archived_by=(users.resolve(entry.get("archived_by_email"), required=False, context=f"Element {code} archiver") or creator)
            if archived else None,
            **principal_columns_from_bundle(
                db, entry, "owner", organization_id=org.id, project_id=None, users=users,
                warnings=warnings, context=f"Element {code} owner", required=False,
            ),
        )
        created_at = _instant(entry.get("created_at"))
        if created_at is not None:
            element.created_at = created_at
        db.add(element)
        db.flush()
        created[code] = element
        for order, port in enumerate(entry.get("ports", [])):
            connection_type = type_row(CONNECTION_TYPES, port.get("connection_type_name"))
            db.add(ArchitecturePort(
                element_id=element.id, name=port["name"], direction=port.get("direction", PortDirection.BOTH.value),
                connection_type_id=connection_type.id if connection_type else None, sort_order=port.get("sort_order", order),
            ))
    for entry in data.get(ORG_ELEMENTS_KEY, []):
        imported = created.get(entry.get("unique_code", ""))
        if imported is not None:
            import_comments(
                db, organization=org, artefact_type=ELEMENT_ARTEFACT_TYPE, record_id=imported.id, entry=entry, users=users,
                warnings=warnings, context=f"Element {entry.get('unique_code')}", resolve_anchor=_no_anchor,
            )
    for entry in data.get(ORG_ELEMENTS_KEY, []):
        parent_code = entry.get("parent_code")
        if parent_code and entry.get("unique_code") in created:
            if parent_code in created:
                created[entry["unique_code"]].parent_id = created[parent_code].id
            else:
                warnings.add(f"Element {entry['unique_code']}: parent {parent_code} is not in the bundle — left at the top level.")
    db.flush()
    _import_collections(
        db, data.get(ORG_COLLECTIONS_KEY, []), owner={"organization_id": org.id},
        owner_filter=ArchitectureCollection.organization_id == org.id,
        elements={code: e.id for code, e in created.items()}, creator_id=next((e.creator_id for e in created.values()), None),
        warnings=warnings,
    )


def _import_collections(
    db: Session, entries: list[dict[str, Any]], *, owner: dict[str, Any], owner_filter: Any, elements: dict[str, UUID],
    creator_id: UUID | None, warnings: BundleImportWarnings,
) -> None:
    """Recreates the bundle's collections for one owner: a name the owner already has is skipped, a member whose element
    is not in the bundle is reported. No grant is created: sharing is chosen in the target, never imported."""
    taken = {name.lower() for name in db.scalars(select(ArchitectureCollection.name).where(owner_filter))}
    for entry in entries:
        name = entry.get("name", "")
        if not name or name.lower() in taken or creator_id is None:
            if name:
                reason = "the owner already has one with that name" if name.lower() in taken else "it has no creator"
                warnings.add(f"Collection {name!r} skipped — {reason}.")
            continue
        taken.add(name.lower())
        collection = ArchitectureCollection(**owner, name=name, description=entry.get("description", ""), creator_id=creator_id)
        db.add(collection)
        db.flush()
        for code in entry.get("members", []):
            element_id = elements.get(code)
            if element_id is None:
                warnings.add(f"Collection {name!r}: element {code} is not in the bundle — not added.")
                continue
            db.add(ArchitectureCollectionMember(collection_id=collection.id, element_id=element_id))
    db.flush()


# --- Project level -----------------------------------------------------------


def _stamp(value: datetime | None) -> str | None:
    """An instant as ISO 8601 (it is already UTC), or `None`."""
    return value.isoformat() if value else None


def _display_note(entry: dict[str, Any]) -> str:
    """The display note a bundle element entry names, cut to the cap (a bundle is not trusted to respect it; a bundle
    from before the field carries none)."""
    return str(entry.get("display_note") or "")[:DISPLAY_NOTE_MAX]


def _instant(value: str | None) -> datetime | None:
    """The instant a bundle entry names, or `None`."""
    return datetime.fromisoformat(value) if value else None


def _emails(db: Session, user_ids: set[UUID | None]) -> dict[UUID, str]:
    """`{user id: email}` for the given ids."""
    wanted = {u for u in user_ids if u}
    return {u.id: u.email for u in db.scalars(select(User).where(User.id.in_(wanted)))} if wanted else {}


def _email(emails: dict[UUID, str], user_id: UUID | None) -> str | None:
    """The email of `user_id`, or `None` for no user."""
    return emails.get(user_id) if user_id else None


def foreign_refs(db: Session, element_ids: set[UUID]) -> dict[UUID, dict[str, str]]:
    """`{element id: reference}` for connection ends another owner owns: `{"owner": "project" or "organization",
    "owner_code", "code"}`, codes only (the project already holds them in its connection)."""
    if not element_ids:
        return {}
    rows = db.execute(
        select(
            ArchitectureElement.id, ArchitectureElement.unique_code, ArchitectureElement.project_id, Project.code,
            Organization.code,
        ).outerjoin(Project, Project.id == ArchitectureElement.project_id)
        .outerjoin(Organization, Organization.id == ArchitectureElement.organization_id)
        .where(ArchitectureElement.id.in_(element_ids))
    ).all()
    return {
        element_id: {
            "owner": "project" if project_id is not None else "organization",
            "owner_code": project_code if project_id is not None else org_code, "code": code,
        }
        for element_id, code, project_id, project_code, org_code in rows
    }


def _resolve_foreign(
    db: Session, project: Project, current_user: User, ref: dict[str, str] | None,
) -> UUID | None:
    """The element a foreign-end reference names, if the person importing may read it (else `None`)."""
    if not ref or not ref.get("owner_code") or not ref.get("code"):
        return None
    owner_code = ref["owner_code"].upper()
    if ref.get("owner") == "organization":
        found = db.scalar(
            select(ArchitectureElement.id).join(Organization, Organization.id == ArchitectureElement.organization_id).where(
                func.upper(Organization.code) == owner_code, Organization.id == project.organization_id,
                ArchitectureElement.unique_code == ref["code"],
            )
        )
    else:
        found = db.scalar(
            select(ArchitectureElement.id).join(Project, Project.id == ArchitectureElement.project_id).where(
                func.upper(Project.code) == owner_code, Project.organization_id == project.organization_id,
                ArchitectureElement.unique_code == ref["code"],
            )
        )
    if found is None or found not in visible_element_ids(db, Viewer.of_user(current_user, project), [found]):
        return None
    return found


def export_project_data(db: Session, project: Project) -> tuple[dict[str, Any], dict]:
    """`ModuleProjectBundleHooks.export`: the project's own types and the organisation defaults it has hidden, its
    elements with ports, tags and places, its connections (an end another owner shares as a reference), its
    collections with their members (never their grants), and their links (archived records included: a bundle is
    a backup). The project's own symbols travel with their files (returned as the second value), and the
    organisation symbols it hides by name."""
    data: dict[str, Any] = {}
    assets: dict[UUID, FileAsset] = {}
    elements = list(db.scalars(
        select(ArchitectureElement).where(ArchitectureElement.project_id == project.id).order_by(ArchitectureElement.unique_code)
    ))
    own_types = {vocabulary: vocabulary.project_rows(db, project.id) for vocabulary, _o, _p, _h in _VOCABULARIES}
    symbol_refs = _symbol_refs(db, [*(r.symbol_id for r in own_types[ELEMENT_TYPES]), *(e.symbol_id for e in elements)])
    parent_names = _parent_names(db, own_types[CONNECTION_TYPES])
    suggested_names = _suggested_names(db, own_types[ELEMENT_TYPES])
    domain_names = _domain_names(db, [*own_types[ELEMENT_TYPES], *own_types[CONNECTION_TYPES]])
    for vocabulary, _org_key, project_key, hidden_key in _VOCABULARIES:
        data[project_key] = [
            _row_json(vocabulary, row, symbol_refs, parent_names, suggested_names, domain_names) for row in own_types[vocabulary]
        ]
        hidden = definition_suppression.get_suppressed_ids(db, project.id, vocabulary.kind)
        data[hidden_key] = [r.name for r in vocabulary.org_rows(db, project.organization_id) if r.id in hidden]
    data[PROJECT_SYMBOLS_KEY] = _symbol_entries(db, SYMBOLS.project_rows(db, project.id), assets)
    hidden_symbols = definition_suppression.get_suppressed_ids(db, project.id, SYMBOLS.kind)
    data[HIDDEN_SYMBOLS_KEY] = [r.name for r in SYMBOLS.org_rows(db, project.organization_id) if r.id in hidden_symbols]

    connections = list(db.scalars(
        select(ArchitectureConnection).where(ArchitectureConnection.project_id == project.id)
        .order_by(ArchitectureConnection.unique_code)
    ))
    machines = state_machine_export.load_machines(db, project)
    element_ids = [e.id for e in elements]
    connection_ids = [c.id for c in connections]
    codes = {e.id: e.unique_code for e in elements}
    type_names: dict[UUID, str] = {}
    for vocabulary in (ELEMENT_TYPES, CONNECTION_TYPES, DOMAINS):
        # Only this project's rows and its organisation's: a record never names a type of another organisation.
        model = vocabulary.model
        type_names.update(db.execute(select(model.id, model.name).where(
            (model.project_id == project.id) | (model.organization_id == project.organization_id)
        )).tuples().all())
    ports: dict[UUID, list[ArchitecturePort]] = {}
    port_names: dict[UUID, str] = {}
    if element_ids:
        for port in db.scalars(
            select(ArchitecturePort).where(ArchitecturePort.element_id.in_(element_ids))
            .order_by(ArchitecturePort.sort_order, ArchitecturePort.name)
        ):
            ports.setdefault(port.element_id, []).append(port)
            port_names[port.id] = port.name
    data[FOLDERS_KEY] = folder_rules.export_entries(db, ElementOwner.of_project(project))
    folder_paths = folder_rules.paths_for(db, [*(e.folder_id for e in elements), *(c.folder_id for c in connections)])
    prime_record_tag_names(db, ELEMENT_ARTEFACT_TYPE, element_ids)
    prime_record_tag_names(db, CONNECTION_ARTEFACT_TYPE, connection_ids)
    prime_record_placements(db, ELEMENT_ARTEFACT_TYPE, element_ids)
    prime_record_references(db, ELEMENT_ARTEFACT_TYPE, element_ids)
    prime_record_placements(db, CONNECTION_ARTEFACT_TYPE, connection_ids)
    prime_record_references(db, CONNECTION_ARTEFACT_TYPE, connection_ids)
    element_comments = export_comments(db, ELEMENT_ARTEFACT_TYPE, element_ids, _no_anchor)
    connection_comments = export_comments(db, CONNECTION_ARTEFACT_TYPE, connection_ids, _no_anchor)
    emails = _emails(
        db,
        {e.creator_id for e in elements} | {e.archived_by for e in elements}
        | {c.creator_id for c in connections} | {c.archived_by for c in connections}
        | set(db.scalars(select(ArchitectureDiagram.creator_id).where(ArchitectureDiagram.project_id == project.id)))
        | set(db.scalars(select(ArchitectureDiagram.archived_by).where(ArchitectureDiagram.project_id == project.id)))
        | {m.creator_id for m in machines} | {m.archived_by for m in machines},
    )

    data[ELEMENTS_KEY] = [
        {
            "unique_code": e.unique_code, "name": e.name, "description": e.description, "display_note": e.display_note,
            "type_name": type_names.get(e.element_type_id), "parent_code": codes.get(e.parent_id) if e.parent_id else None,
            "symbol": symbol_refs.get(e.symbol_id) if e.symbol_id else None,
            "folder": folder_paths.get(e.folder_id) if e.folder_id else None,
            "owner": principal_to_bundle(db, e.owner_type, e.owner_id), "status": e.status,
            "ports": [
                {
                    "name": p.name, "direction": p.direction, "sort_order": p.sort_order,
                    "connection_type_name": type_names.get(p.connection_type_id) if p.connection_type_id else None,
                }
                for p in ports.get(e.id, ())
            ],
            "created_by_email": _email(emails, e.creator_id), "created_at": _stamp(e.created_at),
            "is_archived": e.is_archived, "archived_at": _stamp(e.archived_at), "archived_by_email": _email(emails, e.archived_by),
            "link_key": link_key(ELEMENT_ARTEFACT_TYPE, e.id),
            "tags": record_tag_names(db, ELEMENT_ARTEFACT_TYPE, e.id),
            "placements": record_placements(db, ELEMENT_ARTEFACT_TYPE, e.id),
            "external_references": record_references(db, ELEMENT_ARTEFACT_TYPE, e.id),
            **element_comments.get(e.id, _NO_COMMENTS),
        }
        for e in elements
    ]
    foreign = foreign_refs(db, {
        end for c in connections for end in (c.source_element_id, c.target_element_id) if end not in codes
    } | {m.element_id for m in machines if m.element_id not in codes})
    connection_codes = {c.id: c.unique_code for c in connections}
    realises: dict[UUID, list[str]] = {}
    for row in project_realisations(db, project.id):
        if row.outer_connection_id in connection_codes:
            realises.setdefault(row.inner_connection_id, []).append(connection_codes[row.outer_connection_id])
    data[CONNECTIONS_KEY] = [
        {
            "unique_code": c.unique_code, "name": c.name, "type_name": type_names.get(c.connection_type_id),
            "source_code": codes.get(c.source_element_id), "source_port": port_names.get(c.source_port_id) if c.source_port_id else None,
            "source_ref": foreign.get(c.source_element_id),
            "target_code": codes.get(c.target_element_id), "target_port": port_names.get(c.target_port_id) if c.target_port_id else None,
            "target_ref": foreign.get(c.target_element_id),
            "protocol": c.protocol, "description": c.description, "status": c.status,
            "folder": folder_paths.get(c.folder_id) if c.folder_id else None,
            "realises": realises.get(c.id, []),
            "created_by_email": _email(emails, c.creator_id), "created_at": _stamp(c.created_at),
            "is_archived": c.is_archived, "archived_at": _stamp(c.archived_at), "archived_by_email": _email(emails, c.archived_by),
            "link_key": link_key(CONNECTION_ARTEFACT_TYPE, c.id),
            "tags": record_tag_names(db, CONNECTION_ARTEFACT_TYPE, c.id),
            "placements": record_placements(db, CONNECTION_ARTEFACT_TYPE, c.id),
            "external_references": record_references(db, CONNECTION_ARTEFACT_TYPE, c.id),
            **connection_comments.get(c.id, _NO_COMMENTS),
        }
        for c in connections
    ]
    data[DIAGRAMS_KEY], diagrams = _diagrams_json(
        db, project, codes, {c.id: c.unique_code for c in connections}, type_names, emails,
    )
    data[STATE_MACHINES_KEY], states = state_machine_export.export_state_machines(
        db, machines, lambda element_id: _element_ref(codes, foreign, element_id), lambda user_id: _email(emails, user_id),
    )
    data[COLLECTIONS_KEY] = _collections_json(
        db, ArchitectureCollection.project_id == project.id, lambda element_id: codes.get(element_id),
    )
    data[LINKS_KEY] = export_artefact_links(db, project, {
        ELEMENT_ARTEFACT_TYPE: {e.id: e.unique_code for e in elements},
        CONNECTION_ARTEFACT_TYPE: {c.id: c.unique_code for c in connections},
        DIAGRAM_ARTEFACT_TYPE: {d.id: d.unique_code for d in diagrams},
        STATE_MACHINE_ARTEFACT_TYPE: {m.id: m.unique_code for m in machines},
        STATE_ARTEFACT_TYPE: {s.id: s.unique_code for s in states},
    })
    data[allocation_export.DISMISSALS_KEY] = allocation_export.export_dismissals(
        db, project, _emails(db, set(db.scalars(select(ArchitectureAllocationDismissal.dismissed_by).where(
            ArchitectureAllocationDismissal.project_id == project.id, ArchitectureAllocationDismissal.dismissed_by.is_not(None),
        ))))
    )
    return data, assets


def _element_ref(codes: dict[UUID, str], foreign: dict[UUID, dict[str, str]], element_id: UUID) -> dict[str, Any]:
    """How a bundle names an element: its code in this project, or (for one another owner shares) the owner reference."""
    return {"code": codes[element_id]} if element_id in codes else {"ref": foreign.get(element_id)}


def _leader_json(
    leader: ArchitectureNoteLeader, codes: dict[UUID, str], foreign: dict[UUID, dict[str, str]], connection_codes: dict[UUID, str],
) -> dict[str, Any] | None:
    """A leader for the bundle: its line (`note_bundle.leader_json`) and the target named by code (an element by code or
    foreign reference, a connection by code) or as a position; `None` for a connection that is not in the bundle."""
    row = note_bundle.leader_json(leader)
    if leader.kind == LeaderKind.ELEMENT.value and leader.element_id is not None:
        row["element"] = _element_ref(codes, foreign, leader.element_id)
    elif leader.kind == LeaderKind.CONNECTION.value and leader.connection_id in connection_codes:
        row["connection_code"] = connection_codes[leader.connection_id]
    elif leader.kind == LeaderKind.POINT.value:
        row["x"], row["y"] = leader.x, leader.y
    else:
        return None
    return row


def _note_json(
    note: ArchitectureDiagramNote, leaders: list[ArchitectureNoteLeader], codes: dict[UUID, str],
    foreign: dict[UUID, dict[str, str]], connection_codes: dict[UUID, str],
) -> dict[str, Any]:
    """An annotation note for the bundle: its block (`note_bundle.note_json`) and leaders."""
    return {
        **note_bundle.note_json(note),
        "leaders": [j for row in leaders if (j := _leader_json(row, codes, foreign, connection_codes)) is not None],
    }


def _diagrams_json(
    db: Session, project: Project, codes: dict[UUID, str], connection_codes: dict[UUID, str], type_names: dict[UUID, str],
    emails: dict[UUID, str],
) -> tuple[list[dict[str, Any]], list[ArchitectureDiagram]]:
    """The project's diagrams for the bundle, and the rows exported: boxes, notes, line anchors and toggles, with elements
    named by code (or a foreign reference) and a toggle's rule types by name."""
    rows = list(db.scalars(
        select(ArchitectureDiagram).where(ArchitectureDiagram.project_id == project.id).order_by(ArchitectureDiagram.unique_code)
    ))
    if not rows:
        return [], rows
    ids = [d.id for d in rows]
    folder_paths = folder_rules.paths_for(db, (d.folder_id for d in rows))
    boxes = list(db.scalars(
        select(ArchitectureDiagramPlacement).where(ArchitectureDiagramPlacement.diagram_id.in_(ids))
        .order_by(ArchitectureDiagramPlacement.created_at, ArchitectureDiagramPlacement.id)
    ))
    notes = list(db.scalars(
        select(ArchitectureDiagramNote).where(ArchitectureDiagramNote.diagram_id.in_(ids))
        .order_by(ArchitectureDiagramNote.sort_order, ArchitectureDiagramNote.id)
    ))
    leaders = leaders_of(db, [n.id for n in notes])
    anchors = list(db.scalars(
        select(ArchitectureDiagramAnchor).where(ArchitectureDiagramAnchor.diagram_id.in_(ids))
        .order_by(ArchitectureDiagramAnchor.created_at, ArchitectureDiagramAnchor.id)
    ))
    boundaries = list(db.scalars(
        select(ArchitectureDiagramBoundary).where(ArchitectureDiagramBoundary.diagram_id.in_(ids))
        .order_by(ArchitectureDiagramBoundary.created_at, ArchitectureDiagramBoundary.id)
    ))
    toggles = list(db.scalars(
        select(ArchitectureDiagramToggle).where(ArchitectureDiagramToggle.diagram_id.in_(ids))
        .order_by(ArchitectureDiagramToggle.sort_order, ArchitectureDiagramToggle.name)
    ))
    members = list(db.scalars(
        select(ArchitectureDiagramToggleMember).where(ArchitectureDiagramToggleMember.toggle_id.in_([t.id for t in toggles]))
        .order_by(ArchitectureDiagramToggleMember.created_at, ArchitectureDiagramToggleMember.id)
    )) if toggles else []
    wanted = (
        {b.element_id for b in boxes} | {d.scope_element_id for d in rows if d.scope_element_id}
        | {m.element_id for m in members if m.element_id}
        | {row.element_id for rows in leaders.values() for row in rows if row.element_id}
    )
    foreign = foreign_refs(db, {e for e in wanted if e not in codes})
    prime_record_tag_names(db, DIAGRAM_ARTEFACT_TYPE, ids)
    prime_record_placements(db, DIAGRAM_ARTEFACT_TYPE, ids)
    prime_record_references(db, DIAGRAM_ARTEFACT_TYPE, ids)

    def anchor_code(kind: str, key: str) -> str | None:
        """The code of a pin's box (an element) or line (a connection), or `None` when it is not in this bundle."""
        try:
            target = UUID(key)
        except ValueError:
            return None
        return (codes if kind == "node" else connection_codes).get(target)

    diagram_comments = export_comments(db, DIAGRAM_ARTEFACT_TYPE, ids, anchor_code)
    by_diagram_boxes: dict[UUID, list[ArchitectureDiagramPlacement]] = {}
    for box in boxes:
        by_diagram_boxes.setdefault(box.diagram_id, []).append(box)
    by_diagram_notes: dict[UUID, list[ArchitectureDiagramNote]] = {}
    for note in notes:
        if note.diagram_id is not None:
            by_diagram_notes.setdefault(note.diagram_id, []).append(note)
    by_diagram_anchors: dict[UUID, list[ArchitectureDiagramAnchor]] = {}
    for anchor in anchors:
        by_diagram_anchors.setdefault(anchor.diagram_id, []).append(anchor)
    by_diagram_boundaries: dict[UUID, list[ArchitectureDiagramBoundary]] = {}
    for boundary in boundaries:
        by_diagram_boundaries.setdefault(boundary.diagram_id, []).append(boundary)
    by_diagram_toggles: dict[UUID, list[ArchitectureDiagramToggle]] = {}
    for toggle in toggles:
        by_diagram_toggles.setdefault(toggle.diagram_id, []).append(toggle)
    by_toggle_members: dict[UUID, list[ArchitectureDiagramToggleMember]] = {}
    for member in members:
        by_toggle_members.setdefault(member.toggle_id, []).append(member)

    def type_list(rule: dict[str, Any], key: str) -> list[str]:
        return [type_names[UUID(i)] for i in rule.get(key, []) if UUID(i) in type_names]

    def toggle_json(t: ArchitectureDiagramToggle) -> dict[str, Any]:
        rule = t.rule or {}
        ms = by_toggle_members.get(t.id, [])
        return {
            "name": t.name, "default_on": t.default_on, "sort_order": t.sort_order,
            "rule": {
                "element_type_names": type_list(rule, "element_type_ids"),
                "connection_type_names": type_list(rule, "connection_type_ids"),
                "domain_names": type_list(rule, "domain_ids"), "tags": rule.get("tags", []),
            },
            "elements": [_element_ref(codes, foreign, m.element_id) for m in ms if m.element_id],
            "connection_codes": [connection_codes[m.connection_id] for m in ms if m.connection_id in connection_codes],
        }

    return [
        {
            "unique_code": d.unique_code, "name": d.name, "purpose": d.purpose,
            "scope": _element_ref(codes, foreign, d.scope_element_id) if d.scope_element_id else None,
            "connection_detail": d.connection_detail, "line_hops": d.line_hops, "show_connection_names": d.show_connection_names,
            "line_shape": d.line_shape, "status": d.status,
            "folder": folder_paths.get(d.folder_id) if d.folder_id else None,
            "boxes": [
                {**_element_ref(codes, foreign, b.element_id), "x": b.x, "y": b.y, "width": b.width, "height": b.height,
                 "collapsed": b.collapsed}
                for b in by_diagram_boxes.get(d.id, ())
            ],
            "notes": [
                _note_json(n, leaders.get(n.id, []), codes, foreign, connection_codes) for n in by_diagram_notes.get(d.id, ())
            ],
            "anchors": [
                {"source": _element_ref(codes, foreign, a.source_element_id), "target": _element_ref(codes, foreign, a.target_element_id),
                 "source_point": a.source_point, "target_point": a.target_point,
                 "points": clean_waypoints(a.points), "line_shape": a.line_shape,
                 **({"connection_code": connection_codes[a.connection_id]} if a.connection_id is not None else {})}
                for a in by_diagram_anchors.get(d.id, ()) if a.connection_id is None or a.connection_id in connection_codes
            ],
            "boundaries": [
                {"connection_code": connection_codes[b.connection_id], "x": b.x, "y": b.y, "width": b.width, "height": b.height}
                for b in by_diagram_boundaries.get(d.id, ()) if b.connection_id in connection_codes
            ],
            "toggles": [toggle_json(t) for t in by_diagram_toggles.get(d.id, ())],
            "created_by_email": _email(emails, d.creator_id), "created_at": _stamp(d.created_at),
            "is_archived": d.is_archived, "archived_at": _stamp(d.archived_at), "archived_by_email": _email(emails, d.archived_by),
            "link_key": link_key(DIAGRAM_ARTEFACT_TYPE, d.id),
            "tags": record_tag_names(db, DIAGRAM_ARTEFACT_TYPE, d.id),
            "placements": record_placements(db, DIAGRAM_ARTEFACT_TYPE, d.id),
            "external_references": record_references(db, DIAGRAM_ARTEFACT_TYPE, d.id),
            **diagram_comments.get(d.id, _NO_COMMENTS),
        }
        for d in rows
    ], rows


def reset_for_template(data: dict[str, Any]) -> None:
    """`ModuleProjectBundleHooks.template_reset`: starter elements and connections become fresh drafts (archived ones
    and their creators are dropped), and a connection or link whose element did not survive is removed. A
    connection that ended at an element another owner shares is removed too (a template points at nothing outside
    itself); a collection keeps only the members that survived."""
    fresh_drafts(data.get(ELEMENTS_KEY, []), status=RecordStatus.DRAFT.value)
    fresh_drafts(data.get(CONNECTIONS_KEY, []), status=RecordStatus.DRAFT.value)
    fresh_drafts(data.get(DIAGRAMS_KEY, []), status=RecordStatus.DRAFT.value)
    for key in (ELEMENTS_KEY, CONNECTIONS_KEY, DIAGRAMS_KEY):
        strip_comments(data.get(key, []))
    kept = {e["unique_code"] for e in data.get(ELEMENTS_KEY, [])}
    data[CONNECTIONS_KEY] = [
        c for c in data.get(CONNECTIONS_KEY, []) if c.get("source_code") in kept and c.get("target_code") in kept
    ]
    kept_connections = {c["unique_code"] for c in data[CONNECTIONS_KEY]}
    for connection in data[CONNECTIONS_KEY]:
        connection["realises"] = [code for code in connection.get("realises", []) if code in kept_connections]

    def own(ref: dict[str, Any] | None) -> bool:
        return ref is not None and ref.get("code") in kept

    for diagram in data.get(DIAGRAMS_KEY, []):
        diagram["scope"] = diagram.get("scope") if own(diagram.get("scope")) else None
        diagram["boxes"] = [b for b in diagram.get("boxes", []) if own(b)]
        diagram["boundaries"] = [b for b in diagram.get("boundaries", []) if b.get("connection_code") in kept_connections]
        for toggle in diagram.get("toggles", []):
            toggle["elements"] = [e for e in toggle.get("elements", []) if own(e)]
            toggle["connection_codes"] = [c for c in toggle.get("connection_codes", []) if c in kept_connections]
    for collection in data.get(COLLECTIONS_KEY, []):
        collection["members"] = [code for code in collection.get("members", []) if code in kept]
    data[STATE_MACHINES_KEY] = state_machine_export.reset_for_template(data.get(STATE_MACHINES_KEY, []), kept)
    surviving = {
        ELEMENT_ARTEFACT_TYPE: kept, CONNECTION_ARTEFACT_TYPE: kept_connections,
        DIAGRAM_ARTEFACT_TYPE: {d["unique_code"] for d in data.get(DIAGRAMS_KEY, [])},
        STATE_MACHINE_ARTEFACT_TYPE: {m["unique_code"] for m in data[STATE_MACHINES_KEY]},
        STATE_ARTEFACT_TYPE: {s["unique_code"] for m in data[STATE_MACHINES_KEY] for s in m.get("states", [])},
    }
    data[LINKS_KEY] = [
        link for link in data.get(LINKS_KEY, [])
        if all(end["ref"] in surviving.get(end["type"], {end["ref"]}) for end in (link["source"], link["target"]))
    ]


def _type_row(vocabulary: ArchitectureVocabulary, db: Session, project: Project, name: str | None, warnings: BundleImportWarnings):
    """The vocabulary row named `name`: one the project can use, else any organisation or project row of that
    name (a default the project hides), else a new project row so the record keeps its type."""
    if not name:
        return None
    wanted = name.casefold()
    rows = [
        *vocabulary.resolve_effective(db, project.id, project.organization_id).rows,
        *vocabulary.project_rows(db, project.id), *vocabulary.org_rows(db, project.organization_id),
    ]
    found = next((r for r in rows if r.name.casefold() == wanted), None)
    if found is None:
        warnings.add(f"{vocabulary.label} {name!r} was not found here and was created in the project.")
        found = vocabulary.create(db, project_id=project.id, organization_id=project.organization_id, name=name)
    return found


def _resolve_ref(
    db: Session, project: Project, current_user: User, elements: dict[str, UUID], ref: dict[str, Any] | None,
) -> UUID | None:
    """The element a bundle reference names: a code created by this import, or a foreign reference the person
    importing may read (else `None`)."""
    if not ref:
        return None
    if ref.get("code"):
        return elements.get(ref["code"])
    return _resolve_foreign(db, project, current_user, ref.get("ref"))


def _rule_ids(rule: dict[str, Any], key: str, vocabulary: ArchitectureVocabulary, db: Session, project: Project) -> list[str]:
    """The ids (as text) of the vocabulary rows a bundled rule names, skipping a name the project cannot resolve."""
    rows = [
        *vocabulary.resolve_effective(db, project.id, project.organization_id).rows,
        *vocabulary.project_rows(db, project.id), *vocabulary.org_rows(db, project.organization_id),
    ]
    by_name = {r.name.casefold(): r.id for r in rows}
    return [str(by_name[n.casefold()]) for n in rule.get(key, []) if n.casefold() in by_name]


def _rule_domain_ids(rule: dict[str, Any], db: Session, project: Project) -> list[str]:
    """The ids (as text) of the domains a bundled rule names (`domain_names`; a bundle written before domains were rows names
    `software` or `hardware` in `domains`), skipping a name the project cannot resolve."""
    names = rule.get("domain_names")
    if not isinstance(names, list):
        names = [d.title() for d in rule.get("domains", []) if d in ("software", "hardware")]
    return _rule_ids({"domain_names": names}, "domain_names", DOMAINS, db, project)


def _legacy_leader(entry: dict[str, Any]) -> list[dict[str, Any]]:
    """The leader of a note in the single-leader bundle format (`leader` with a `kind` and `arrow`), as the list of
    one that the current format carries; none for a note with no leader."""
    old = entry.get("leader") or {}
    if old.get("kind", LeaderKind.NONE.value) == LeaderKind.NONE.value:
        return []
    return [{**old, "end_style": LineEnd.ARROW.value if old.get("arrow", True) else LineEnd.NONE.value}]


def _import_leaders(
    db: Session, project: Project, current_user: User, elements: dict[str, UUID], connections: dict[str, UUID],
    note_id: UUID, entry: dict[str, Any], placed: set[UUID], code: str, warnings: BundleImportWarnings,
) -> None:
    """Recreates a note's leaders. One whose target cannot be resolved (an element not on the imported diagram, a connection
    that was not imported, a position that is not a number) is dropped with a warning, and the note is kept; an unknown
    start point or end style reads as automatic or plain; vertices are cleaned as for a line anchor."""
    raw = entry.get("leaders") if "leaders" in entry else _legacy_leader(entry)
    for order, leader in enumerate(raw if isinstance(raw, list) else []):
        if not isinstance(leader, dict):
            continue
        kind = leader.get("kind")
        row = note_bundle.leader_row(note_id, order, leader)
        restored = False
        if kind == LeaderKind.ELEMENT.value:
            element = _resolve_ref(db, project, current_user, elements, leader.get("element") or {})
            if element is not None and element in placed:
                row.element_id, restored = element, True
        elif kind == LeaderKind.CONNECTION.value:
            connection = connections.get(leader.get("connection_code", ""))
            if connection is not None:
                row.connection_id, restored = connection, True
        elif kind == LeaderKind.POINT.value:
            x, y = leader.get("x"), leader.get("y")
            if (
                isinstance(x, int | float) and isinstance(y, int | float) and not isinstance(x, bool) and not isinstance(y, bool)
                and math.isfinite(x) and math.isfinite(y)
            ):
                row.x, row.y, restored = float(x), float(y), True
        if restored:
            db.add(row)
        else:
            warnings.add(f"Diagram {code}: a note's leader could not be restored — left out.")


def _import_anchors(
    db: Session, project: Project, current_user: User, elements: dict[str, UUID], connections: dict[str, UUID],
    diagram_id: UUID, entries: list[dict[str, Any]], placed: set[UUID], code: str, warnings: BundleImportWarnings,
) -> None:
    """Recreates a diagram's line anchors. One whose ends are not both boxes of the imported diagram, whose point is not
    one of the eight, or that repeats a line already anchored, is dropped with a warning. An entry with a `connection_code`
    is that connection's own route: the connection must be one of this import, it may set no point and no vertex, and it
    may appear once; any other is dropped."""
    valid = {p.value for p in AttachPoint}
    seen: set[frozenset[UUID]] = set()
    seen_connections: set[UUID] = set()
    for entry in entries:
        source = _resolve_ref(db, project, current_user, elements, entry.get("source") or {})
        target = _resolve_ref(db, project, current_user, elements, entry.get("target") or {})
        points = (entry.get("source_point"), entry.get("target_point"))
        vertices = clean_waypoints(entry.get("points"))
        connection_code = entry.get("connection_code")
        connection = connections.get(connection_code) if isinstance(connection_code, str) else None
        own = connection_code is not None
        if (
            source is None or target is None or source == target or source not in placed or target not in placed
            or any(p is not None and p not in valid for p in points)
            or (own and (connection is None or connection in seen_connections))
            or (not own and ((points == (None, None) and not vertices) or frozenset((source, target)) in seen))
        ):
            warnings.add(f"Diagram {code}: a line anchor could not be restored — left out.")
            continue
        if connection is not None:
            seen_connections.add(connection)
        else:
            seen.add(frozenset((source, target)))
        db.add(ArchitectureDiagramAnchor(
            diagram_id=diagram_id, source_element_id=source, target_element_id=target, connection_id=connection,
            source_point=points[0], target_point=points[1], points=vertices, line_shape=bundle_line_shape(entry),
        ))


def _import_boundaries(
    db: Session, diagram: ArchitectureDiagram, connections: dict[str, UUID], entries: list[dict[str, Any]], code: str,
    warnings: BundleImportWarnings,
) -> None:
    """Recreates a diagram's boundary boxes. A box needs a scope and a connection of this import that crosses the
    scope's boundary; any other is dropped with a warning."""
    if not entries:
        return
    rows = {
        c.id: c for c in db.scalars(select(ArchitectureConnection).where(ArchitectureConnection.id.in_(connections.values())))
    } if connections else {}
    wanted = [(entry, connections.get(entry.get("connection_code") or "")) for entry in entries]
    boxes = [BoundaryIn(connection_id=cid, **{k: entry.get(k, d) for k, d in (("x", 0.0), ("y", 0.0), ("width", 120.0), ("height", 48.0))})
             for entry, cid in wanted if cid in rows]
    if diagram.scope_element_id is None:
        crossing: set[UUID] = set()
    else:
        crossing = set(boundary_rules.outer_sides(db, diagram.scope_element_id, [rows[b.connection_id] for b in boxes]))
    kept = [b for b in boxes if b.connection_id in crossing]
    if len(kept) != len(entries):
        warnings.add(f"Diagram {code}: a boundary box could not be restored — left out.")
    boundary_rules.sync_boundaries(db, diagram.id, kept)


def _import_realisations(
    db: Session, entries: list[dict[str, Any]], connections: dict[str, UUID], warnings: BundleImportWarnings,
) -> None:
    """Re-applies each connection's realisations. A pair the rule does not accept here (an end that did not import, a
    cycle) is dropped with a warning."""
    pairs = [
        (code, outer) for entry in entries for code in [entry.get("unique_code", "")] for outer in entry.get("realises", [])
        if code in connections
    ]
    if not pairs:
        return
    rows = {c.id: c for c in db.scalars(select(ArchitectureConnection).where(ArchitectureConnection.id.in_(connections.values())))}
    parents = ancestor_parents(db, {e for c in rows.values() for e in (c.source_element_id, c.target_element_id)})
    edges: dict[UUID, set[UUID]] = {}
    for code, outer_code in pairs:
        inner_id, outer_id = connections[code], connections.get(outer_code)
        if (
            outer_id is None or inner_id == outer_id or not realises_rule_holds(parents, rows[inner_id], rows[outer_id])
            or reaches(edges, outer_id, inner_id)
        ):
            warnings.add(f"Connection {code}: a realisation of {outer_code} could not be restored — left out.")
            continue
        edges.setdefault(inner_id, set()).add(outer_id)
        db.add(ArchitectureConnectionRealisation(inner_connection_id=inner_id, outer_connection_id=outer_id))
    db.flush()


def _import_diagrams(
    db: Session, project: Project, entries: list[dict[str, Any]], elements: dict[str, UUID], connections: dict[str, UUID],
    current_user: User, users: UserResolver, warnings: BundleImportWarnings, folder_importer: folder_rules.FolderImporter,
) -> dict[str, UUID]:
    """Recreates the bundle's diagrams, numbered afresh, with their boxes, notes and toggles. A box, scope or member
    that cannot be resolved is dropped with a warning. Returns `{bundle code: new id}`."""
    created: dict[str, UUID] = {}
    for entry in entries:
        code = entry.get("unique_code", "")
        creator = users.resolve(entry.get("created_by_email"), required=True, context=f"Diagram {code} creator")
        archived = bool(entry.get("is_archived"))
        scope = entry.get("scope")
        scope_id = _resolve_ref(db, project, current_user, elements, scope)
        if scope and scope_id is None:
            warnings.add(f"Diagram {code}: its scope element is not available here — set to the system context.")
        diagram = ArchitectureDiagram(
            project_id=project.id, unique_code=generate_unique_code(db, project, DIAGRAM_ARTEFACT_TYPE, DIAGRAM_CODE_PREFIX),
            name=entry["name"], purpose=entry.get("purpose", ""), scope_element_id=scope_id,
            connection_detail=bool(entry.get("connection_detail")), line_hops=bool(entry.get("line_hops")),
            show_connection_names=bool(entry.get("show_connection_names")), line_shape=bundle_default_shape(entry),
            folder_id=folder_importer.ensure("diagram", entry.get("folder")),
            status=RecordStatus(entry.get("status", "draft")).value, version=1,
            creator_id=creator, is_archived=archived, archived_at=_instant(entry.get("archived_at")),
            archived_by=(users.resolve(entry.get("archived_by_email"), required=False, context=f"Diagram {code} archiver") or creator)
            if archived else None,
        )
        created_at = _instant(entry.get("created_at"))
        if created_at is not None:
            diagram.created_at = created_at
        db.add(diagram)
        db.flush()
        created[code] = diagram.id
        seen: set[UUID] = set()
        for box in entry.get("boxes", []):
            element_id = _resolve_ref(db, project, current_user, elements, box)
            if element_id is None or element_id in seen:
                warnings.add(f"Diagram {code}: an element box is not available here — left out.")
                continue
            seen.add(element_id)
            db.add(ArchitectureDiagramPlacement(
                diagram_id=diagram.id, element_id=element_id, x=box.get("x", 0.0), y=box.get("y", 0.0),
                width=box.get("width", 160.0), height=box.get("height", 80.0), collapsed=bool(box.get("collapsed")),
            ))
        _import_anchors(db, project, current_user, elements, connections, diagram.id, entry.get("anchors", []), seen, code, warnings)
        _import_boundaries(db, diagram, connections, entry.get("boundaries", []), code, warnings)
        note_rows: list[tuple[ArchitectureDiagramNote, dict[str, Any]]] = []
        for order, note in enumerate(entry.get("notes", [])):
            note_row = note_bundle.note_row(note, order, diagram_id=diagram.id)
            db.add(note_row)
            note_rows.append((note_row, note))
        if note_rows:
            db.flush()  # a leader row names its note
        for note_row, note in note_rows:
            _import_leaders(db, project, current_user, elements, connections, note_row.id, note, seen, code, warnings)
        names: set[str] = set()
        for order, toggle in enumerate(entry.get("toggles", [])):
            name = toggle.get("name", "")
            if not name or name.casefold() in names:
                warnings.add(f"Diagram {code}: a toggle with a missing or repeated name was skipped.")
                continue
            names.add(name.casefold())
            rule = toggle.get("rule", {})
            row = ArchitectureDiagramToggle(
                diagram_id=diagram.id, name=name, default_on=bool(toggle.get("default_on", True)), sort_order=order,
                rule={
                    key: value for key, value in {
                        "element_type_ids": _rule_ids(rule, "element_type_names", ELEMENT_TYPES, db, project),
                        "connection_type_ids": _rule_ids(rule, "connection_type_names", CONNECTION_TYPES, db, project),
                        "domain_ids": _rule_domain_ids(rule, db, project), "tags": list(rule.get("tags", [])),
                    }.items() if value
                },
            )
            db.add(row)
            db.flush()
            member_elements = {
                i for i in (_resolve_ref(db, project, current_user, elements, ref) for ref in toggle.get("elements", [])) if i
            }
            member_connections = {connections[c] for c in toggle.get("connection_codes", []) if c in connections}
            for element_id in member_elements:
                db.add(ArchitectureDiagramToggleMember(toggle_id=row.id, element_id=element_id))
            for connection_id in member_connections:
                db.add(ArchitectureDiagramToggleMember(toggle_id=row.id, connection_id=connection_id))
        restore_record_tags(
            db, organization_id=project.organization_id, record_project_id=project.id, actor_id=creator,
            artefact_type=DIAGRAM_ARTEFACT_TYPE, artefact_id=diagram.id, names=entry.get("tags"),
        )
        restored_record(DIAGRAM_ARTEFACT_TYPE, entry, diagram.id)
        restore_record_placements(
            db, project_id=project.id, actor_id=creator, artefact_type=DIAGRAM_ARTEFACT_TYPE, artefact_id=diagram.id,
            entries=entry.get("placements"),
        )
        restore_record_references(
            db, organization_id=project.organization_id, record_project_id=project.id, actor_id=creator,
            artefact_type=DIAGRAM_ARTEFACT_TYPE, artefact_id=diagram.id, entries=entry.get("external_references"),
        )
    db.flush()
    return created


def _import_comments(
    db: Session, project: Project, data: dict[str, Any], elements: dict[str, UUID], connections: dict[str, UUID],
    diagram_ids: dict[str, UUID], users: UserResolver, warnings: BundleImportWarnings,
) -> None:
    """Recreates the comments of every imported element, connection and diagram once all of them exist (a pin on a box
    or line needs the new ids). A pin whose box or line did not import stays as a free marker."""

    def resolve(kind: str, code: str) -> str | None:
        found = (elements if kind == "node" else connections).get(code)
        return str(found) if found else None

    for key, artefact_type, created, label in (
        (ELEMENTS_KEY, ELEMENT_ARTEFACT_TYPE, elements, "Element"),
        (CONNECTIONS_KEY, CONNECTION_ARTEFACT_TYPE, connections, "Connection"),
        (DIAGRAMS_KEY, DIAGRAM_ARTEFACT_TYPE, diagram_ids, "Diagram"),
    ):
        for entry in data.get(key, []):
            record_id = created.get(entry.get("unique_code", ""))
            if record_id is not None:
                import_comments(
                    db, project=project, artefact_type=artefact_type, record_id=record_id, entry=entry, users=users,
                    warnings=warnings, context=f"{label} {entry.get('unique_code')}", resolve_anchor=resolve,
                )


def import_project_data(
    db: Session, project: Project, data: dict[str, Any], file_bytes_by_ref: dict[str, bytes], current_user: User,
    users: UserResolver, warnings: BundleImportWarnings,
) -> None:
    """`ModuleProjectBundleHooks.import_`: recreates the project's own types and hides the organisation defaults
    it had hidden, then its elements (parents after their children are created), connections and links, numbered
    afresh. A name the project already lists is skipped; a reference that cannot be matched is reported."""
    _import_symbols(
        db, data.get(PROJECT_SYMBOLS_KEY, []), file_bytes_by_ref, project_id=project.id, organization_id=project.organization_id,
        actor_id=current_user.id,
        taken={r.name.lower() for r in SYMBOLS.resolve_effective(db, project.id, project.organization_id).rows}, warnings=warnings,
        folder_importer=_symbol_folder_importer(
            db, ElementOwner.of_project(project), current_user.id, data.get(FOLDERS_KEY, []), warnings,
        ),
    )
    for name in SYMBOLS.hide_by_names(db, project.id, project.organization_id, data.get(HIDDEN_SYMBOLS_KEY, [])):
        warnings.add(f"Symbol {name!r} was hidden in the source project but the organisation has no such symbol.")
    type_symbol_for = _symbol_lookup(db, project.organization_id, project.id, warnings, "Element type")
    element_symbol_for = _symbol_lookup(db, project.organization_id, project.id, warnings, "Element")
    suggestions: dict[str, list[str]] = {}
    for vocabulary, _org_key, project_key, hidden_key in _VOCABULARIES:
        entries = data.get(project_key, [])
        if entries:
            taken = {r.name.lower() for r in vocabulary.resolve_effective(db, project.id, project.organization_id).rows}
            suggestions.update(_add_rows(
                db, vocabulary, entries, taken=taken, owner={"project_id": project.id}, symbol_for=type_symbol_for,
                organization_id=project.organization_id, warnings=warnings,
            ))
        for name in vocabulary.hide_by_names(db, project.id, project.organization_id, data.get(hidden_key, [])):
            warnings.add(
                f"{vocabulary.label} {name!r} was hidden in the source project but the organisation has no such {vocabulary.label.lower()}."
            )
    for problem in ELEMENT_TYPES.link_suggestions_by_names(
        db, project_id=project.id, organization_id=project.organization_id, suggestions_by_element_type=suggestions,
    ):
        warnings.add(problem)

    folder_importer = folder_rules.FolderImporter(db, ElementOwner.of_project(project), current_user.id, warnings)
    for folder in data.get(FOLDERS_KEY, []):
        folder_importer.ensure(folder.get("kind", ""), folder.get("path"), folder.get("sort_order"))
    created: dict[str, ArchitectureElement] = {}
    elements: dict[str, UUID] = {}
    connections: dict[str, UUID] = {}
    ports: dict[tuple[str, str], UUID] = {}
    seen: set[str] = set()
    for entry in data.get(ELEMENTS_KEY, []):
        code = entry.get("unique_code", "")
        element_type = _type_row(ELEMENT_TYPES, db, project, entry.get("type_name"), warnings)
        if code in seen or element_type is None:
            warnings.add(f"Element {code or '?'} skipped — {'it appears more than once' if code in seen else 'it has no type'}.")
            continue
        seen.add(code)
        creator = users.resolve(entry.get("created_by_email"), required=True, context=f"Element {code} creator")
        archived = bool(entry.get("is_archived"))
        element = ArchitectureElement(
            project_id=project.id, unique_code=generate_unique_code(db, project, ELEMENT_ARTEFACT_TYPE, ELEMENT_CODE_PREFIX),
            name=entry["name"], description=entry.get("description", ""), display_note=_display_note(entry),
            element_type_id=element_type.id, parent_id=None,
            symbol_id=element_symbol_for(entry.get("symbol")), folder_id=folder_importer.ensure("element", entry.get("folder")),
            status=RecordStatus(entry.get("status", "draft")).value, version=1, creator_id=creator, is_archived=archived,
            archived_at=_instant(entry.get("archived_at")),
            archived_by=(users.resolve(entry.get("archived_by_email"), required=False, context=f"Element {code} archiver") or creator)
            if archived else None,
            **principal_columns_from_bundle(
                db, entry, "owner", organization_id=project.organization_id, project_id=project.id, users=users,
                warnings=warnings, context=f"Element {code} owner", required=False,
            ),
        )
        created_at = _instant(entry.get("created_at"))
        if created_at is not None:
            element.created_at = created_at
        db.add(element)
        db.flush()
        elements[code] = element.id
        created[code] = element
        for order, port in enumerate(entry.get("ports", [])):
            connection_type = _type_row(CONNECTION_TYPES, db, project, port.get("connection_type_name"), warnings)
            row = ArchitecturePort(
                element_id=element.id, name=port["name"], direction=port.get("direction", PortDirection.BOTH.value),
                connection_type_id=connection_type.id if connection_type else None, sort_order=port.get("sort_order", order),
            )
            db.add(row)
            db.flush()
            ports[(code, port["name"])] = row.id
        restore_record_tags(
            db, organization_id=project.organization_id, record_project_id=project.id, actor_id=creator,
            artefact_type=ELEMENT_ARTEFACT_TYPE, artefact_id=element.id, names=entry.get("tags"),
        )
        restored_record(ELEMENT_ARTEFACT_TYPE, entry, element.id)
        restore_record_placements(
            db, project_id=project.id, actor_id=creator, artefact_type=ELEMENT_ARTEFACT_TYPE, artefact_id=element.id,
            entries=entry.get("placements"),
        )
        restore_record_references(
            db, organization_id=project.organization_id, record_project_id=project.id, actor_id=creator,
            artefact_type=ELEMENT_ARTEFACT_TYPE, artefact_id=element.id, entries=entry.get("external_references"),
        )
    for entry in data.get(ELEMENTS_KEY, []):
        parent_code = entry.get("parent_code")
        if not parent_code or entry.get("unique_code") not in elements:
            continue
        if parent_code not in elements:
            warnings.add(f"Element {entry['unique_code']}: parent {parent_code} is not in the bundle — left at the top level.")
            continue
        created[entry["unique_code"]].parent_id = elements[parent_code]
    db.flush()

    for entry in data.get(CONNECTIONS_KEY, []):
        code = entry.get("unique_code", "")
        connection_type = _type_row(CONNECTION_TYPES, db, project, entry.get("type_name"), warnings)
        source = elements.get(entry.get("source_code") or "") or _resolve_foreign(db, project, current_user, entry.get("source_ref"))
        target = elements.get(entry.get("target_code") or "") or _resolve_foreign(db, project, current_user, entry.get("target_ref"))
        if connection_type is None or source is None or target is None or source == target:
            warnings.add(
                f"Connection {code or '?'} skipped — its type, or one of its elements (in the bundle or shared with this "
                "project), is not available."
            )
            continue
        creator = users.resolve(entry.get("created_by_email"), required=True, context=f"Connection {code} creator")
        archived = bool(entry.get("is_archived"))
        connection = ArchitectureConnection(
            project_id=project.id,
            unique_code=generate_unique_code(db, project, CONNECTION_ARTEFACT_TYPE, CONNECTION_CODE_PREFIX),
            name=entry.get("name", ""), connection_type_id=connection_type.id, source_element_id=source,
            source_port_id=ports.get((entry.get("source_code") or "", entry.get("source_port") or "")),
            target_element_id=target, target_port_id=ports.get((entry.get("target_code") or "", entry.get("target_port") or "")),
            protocol=entry.get("protocol", ""), description=entry.get("description", ""),
            folder_id=folder_importer.ensure("connection", entry.get("folder")),
            status=RecordStatus(entry.get("status", "draft")).value, version=1, creator_id=creator, is_archived=archived,
            archived_at=_instant(entry.get("archived_at")),
            archived_by=(users.resolve(entry.get("archived_by_email"), required=False, context=f"Connection {code} archiver") or creator)
            if archived else None,
        )
        created_at = _instant(entry.get("created_at"))
        if created_at is not None:
            connection.created_at = created_at
        db.add(connection)
        db.flush()
        connections[code] = connection.id
        restore_record_tags(
            db, organization_id=project.organization_id, record_project_id=project.id, actor_id=creator,
            artefact_type=CONNECTION_ARTEFACT_TYPE, artefact_id=connection.id, names=entry.get("tags"),
        )
        restored_record(CONNECTION_ARTEFACT_TYPE, entry, connection.id)
        restore_record_placements(
            db, project_id=project.id, actor_id=creator, artefact_type=CONNECTION_ARTEFACT_TYPE,
            artefact_id=connection.id, entries=entry.get("placements"),
        )
        restore_record_references(
            db, organization_id=project.organization_id, record_project_id=project.id, actor_id=creator,
            artefact_type=CONNECTION_ARTEFACT_TYPE, artefact_id=connection.id, entries=entry.get("external_references"),
        )
    _import_realisations(db, data.get(CONNECTIONS_KEY, []), connections, warnings)
    diagram_ids = _import_diagrams(
        db, project, data.get(DIAGRAMS_KEY, []), elements, connections, current_user, users, warnings, folder_importer,
    )
    _import_comments(db, project, data, elements, connections, diagram_ids, users, warnings)
    machine_ids, state_ids = state_machine_export.import_state_machines(
        db, project, data.get(STATE_MACHINES_KEY, []), lambda ref: _resolve_ref(db, project, current_user, elements, ref),
        current_user.id, users, warnings,
    )
    _import_collections(
        db, data.get(COLLECTIONS_KEY, []), owner={"project_id": project.id},
        owner_filter=ArchitectureCollection.project_id == project.id, elements=elements, creator_id=current_user.id,
        warnings=warnings,
    )
    import_artefact_links(
        db, project, data.get(LINKS_KEY, []),
        {
            ELEMENT_ARTEFACT_TYPE: elements, CONNECTION_ARTEFACT_TYPE: connections, DIAGRAM_ARTEFACT_TYPE: diagram_ids,
            STATE_MACHINE_ARTEFACT_TYPE: machine_ids, STATE_ARTEFACT_TYPE: state_ids,
        },
        current_user, users, warnings, context="System Architecture",
    )
    allocation_export.import_dismissals(
        db, project, data.get(allocation_export.DISMISSALS_KEY, []), elements, current_user, users, warnings,
    )
    db.flush()
