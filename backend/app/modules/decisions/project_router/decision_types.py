"""
Module: modules.decisions.project_router.decision_types

A project's view of the Decision type list, through the shared registrar in `services.vocabulary_endpoints`: the
effective list (organisation types with this project's overrides, hidden ones left out, plus the project's own),
adding a type of the project's own, rename, reorder and enable or disable, deleting a project's own type or hiding an
organisation type, and restoring hidden ones. Changing the list needs a Decision Owner (or project manager).
"""

from __future__ import annotations

from fastapi import APIRouter

from app.modules.decisions.project_router._shared import _require_edit_role, _require_view
from app.modules.decisions.service import DECISION_TYPES
from app.services.vocabulary_endpoints import register_project_vocabulary

PATH = "/decision-types"
#: The audit entity name stem of a change to a project's list (`project_decision_type`).
ENTITY_TYPE = "decision_type"

router = APIRouter(tags=["decisions-types"])

register_project_vocabulary(
    router, path=PATH, vocabulary=DECISION_TYPES, entity_type=ENTITY_TYPE, view_dependency=_require_view,
    require_manage=_require_edit_role,
)
