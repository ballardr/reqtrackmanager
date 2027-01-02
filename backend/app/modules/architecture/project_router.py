"""
Module: modules.architecture.project_router

Project-scoped API of the Architecture module, mounted at
`/api/v1/projects/{project_id}/modules/architecture`: the project's effective
element types, connection types and symbols, its own rows, hiding and restoring the
organisation's defaults, and the project's elements, ports and connections
(`record_routes`), the diagrams a record appears on (`record_diagram_routes`), collections (`collection_routes`),
diagrams (`diagram_routes`) and the JSON and Structurizr
interchange (`interchange_routes`) and the read of the baselines (`baseline_routes`).

RBAC: the record type's sub-component and project membership to read; a
vocabulary change needs `_shared.require_architecture_admin` and a record change
`_shared.require_architect`.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.modules.architecture import _shared as sh
from app.modules.architecture import symbol_routes, vocabulary_routes
from app.modules.architecture.allocation_routes import add_allocation_routes
from app.modules.architecture.baseline_routes import add_baseline_routes
from app.modules.architecture.baseline_snapshot import SNAPSHOT_PROVIDERS
from app.modules.architecture.collection_routes import add_project_collection_routes
from app.modules.architecture.diagram_routes import add_diagram_routes
from app.modules.architecture.diagram_text_routes import add_diagram_text_routes
from app.modules.architecture.folder_routes import add_project_folder_routes
from app.modules.architecture.interchange_routes import add_interchange_routes, require_importer
from app.modules.architecture.mermaid_import_routes import add_mermaid_import_routes
from app.modules.architecture.record_diagram_routes import add_record_diagram_routes
from app.modules.architecture.record_routes import add_record_routes
from app.modules.architecture.reports import REPORT_ROUTERS
from app.modules.architecture.schemas import (
    ConnectionTypeCreate,
    ConnectionTypeOut,
    ConnectionTypeUpdate,
    DomainCreate,
    DomainOut,
    DomainUpdate,
    ElementTypeCreate,
    ElementTypeOut,
    ElementTypeUpdate,
    ProjectCapabilitiesOut,
    SymbolOut,
    SymbolUpdate,
)
from app.modules.architecture.service import (
    ARCHITECTURE_MODULE_KEY,
    CONNECTION_TYPES,
    DOMAINS,
    ELEMENT_TYPES,
    SYMBOLS,
    TYPE_SUBCOMPONENT_KEY,
)
from app.modules.architecture.state_machine_routes import add_state_machine_routes
from app.services.baseline import manual_baseline_types
from app.services.rbac import require_project_subcomponent_enabled
from app.services.record_rights import is_allowed

router = APIRouter(
    prefix=f"/api/v1/projects/{{project_id}}/modules/{ARCHITECTURE_MODULE_KEY}", tags=["architecture-project"],
)

_require_view = require_project_subcomponent_enabled(ARCHITECTURE_MODULE_KEY, TYPE_SUBCOMPONENT_KEY)

vocabulary_routes.add_project_routes(
    router, path="element-types", vocabulary=ELEMENT_TYPES, create_schema=ElementTypeCreate,
    update_schema=ElementTypeUpdate, out_schema=ElementTypeOut, entity_type="architecture_element_type",
    require_view=_require_view,
)
vocabulary_routes.add_project_routes(
    router, path="connection-types", vocabulary=CONNECTION_TYPES, create_schema=ConnectionTypeCreate,
    update_schema=ConnectionTypeUpdate, out_schema=ConnectionTypeOut, entity_type="architecture_connection_type",
    require_view=_require_view,
)
vocabulary_routes.add_project_routes(
    router, path="domains", vocabulary=DOMAINS, create_schema=DomainCreate, update_schema=DomainUpdate, out_schema=DomainOut,
    entity_type="architecture_domain", require_view=_require_view,
)
vocabulary_routes.add_project_routes(
    router, path="symbols", vocabulary=SYMBOLS, create_schema=None, update_schema=SymbolUpdate, out_schema=SymbolOut,
    entity_type="architecture_symbol", require_view=_require_view, create_route=False,
)
symbol_routes.add_project_symbol_routes(router, require_view=_require_view)



@router.get("/capabilities", response_model=ProjectCapabilitiesOut)
def get_capabilities(project_id: UUID, current_user: User = Depends(_require_view), db: Session = Depends(get_db)):
    """What the caller may change in this project beyond its single records (its types, a file import, a baseline), for
    screens that show an action only to someone it will work for. Open to any project member; the actions themselves still
    enforce the role."""
    project = sh.get_project(db, project_id)
    allowed = manual_baseline_types(db, project, current_user)
    return ProjectCapabilitiesOut(
        manage_types=is_allowed(sh.require_architecture_admin, db, current_user, project),
        import_file=is_allowed(require_importer, db, current_user, project_id),
        baseline_types=[artefact_type for artefact_type in SNAPSHOT_PROVIDERS if artefact_type in allowed],
    )


add_record_routes(router)
add_record_diagram_routes(router)
add_diagram_routes(router)
add_state_machine_routes(router)
add_diagram_text_routes(router)
add_mermaid_import_routes(router)
add_allocation_routes(router)
add_baseline_routes(router)
add_interchange_routes(router)
router.include_router(REPORT_ROUTERS.project)
add_project_collection_routes(router)
add_project_folder_routes(router)
