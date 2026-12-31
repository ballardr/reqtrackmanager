"""
Module: modules.stakeholders.long_text

Declares which long free-text columns hold Markdown and which stay plain and
why, wired into `ModuleDefinition.markdown_fields`/`plain_text_fields`
(`tests/test_long_text_inventory.py` fails for an undeclared column). A comment
or note is bounded by `NOTE_LIMIT`. Dependencies: this module's models,
`modules.registry`.
"""

from __future__ import annotations

from app.modules.registry import MarkdownField, markdown_columns
from app.modules.stakeholders.models import (
    Engagement,
    EngagementPrompt,
    PersonaVersion,
    ResearchFinding,
    StakeholderGroup,
    StakeholderNeedVersion,
    StakeholderVersion,
)
from app.services.long_text_core import _CHANGE_NOTE

MARKDOWN_FIELDS: tuple[MarkdownField, ...] = (
    *markdown_columns(EngagementPrompt, "prompt", "response_notes"),
    *markdown_columns(Engagement, "purpose", "summary", "notes"),
    *markdown_columns(PersonaVersion,
        "description", "goals", "needs", "behaviours", "context_environment", "skills_proficiency", "frequency_of_use", "constraints",
    ),
    *markdown_columns(ResearchFinding, "description"),
    *markdown_columns(StakeholderGroup, "description"),
    *markdown_columns(StakeholderNeedVersion, "description", "rationale"),
    *markdown_columns(StakeholderVersion,
        "description", "interests", "responsibilities", "goals_needs", "priorities", "constraints", "workflows_scenarios", "contact_info",
        "availability_constraints",
    ),
)

PLAIN_TEXT_FIELDS: dict[str, str] = {
    "persona_versions.change_note": _CHANGE_NOTE,
    "stakeholder_need_versions.change_note": _CHANGE_NOTE,
    "stakeholder_versions.change_note": _CHANGE_NOTE,
}
