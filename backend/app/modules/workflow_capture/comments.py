"""
Module: modules.workflow_capture.comments

Opts workflows and steps into the generic record comments (`services.record_comments`), whose routes
(`routers.record_comments`) serve every type.

Responsibilities:
- `RECORD_COMMENTS`: the `RecordCommentProvider` of each type.

External dependencies: `modules.registry`.
"""

from __future__ import annotations

from app.modules.registry import RecordCommentProvider
from app.modules.workflow_capture.constants import STEP_ARTEFACT_TYPE, WORKFLOW_ARTEFACT_TYPE

RECORD_COMMENTS: dict[str, RecordCommentProvider] = {
    WORKFLOW_ARTEFACT_TYPE: RecordCommentProvider(),
    STEP_ARTEFACT_TYPE: RecordCommentProvider(),
}
