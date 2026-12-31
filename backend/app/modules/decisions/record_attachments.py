"""
Module: modules.decisions.record_attachments

Names each type's file-link table and record column for a custom report's
record-images block (`ModuleDefinition.record_attachments`). Only a record's
own attachments are listed, never a comment thread's; a type whose attachments
may show identifiable people is declared in `NO_RECORD_ATTACHMENTS`.
"""

from __future__ import annotations

from app.modules.decisions.comparisons.models import ComparisonFile
from app.modules.decisions.models import DecisionFile
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE
from app.modules.registry import RecordAttachmentProvider

RECORD_ATTACHMENTS: dict[str, RecordAttachmentProvider] = {
    "decision": RecordAttachmentProvider(DecisionFile, DecisionFile.decision_id),
    COMPARISON_ARTEFACT_TYPE: RecordAttachmentProvider(ComparisonFile, ComparisonFile.comparison_id),
}

NO_RECORD_ATTACHMENTS: dict[str, str] = {}
