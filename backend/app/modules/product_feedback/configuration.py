"""
Module: product_feedback.configuration

The Product Feedback settings a project reads through `GET /projects/{id}/configuration`: who may submit requests, the
order of a request page's sections and the request channels in effect.

Responsibilities:
- `CONFIGURATION_SECTIONS`: the module's `ModuleDefinition.configuration_sections`.

Dependencies: `services.project_configuration`, `product_feedback.service` and `vocabularies`.
"""

from __future__ import annotations

from typing import Any

from app.modules.product_feedback.service import (
    REQUEST_SUBCOMPONENT_KEY,
    get_request_page_sections,
    get_submission_policy,
)
from app.modules.product_feedback.vocabularies import REQUEST_CHANNELS
from app.modules.seams import ConfigurationScope, ConfigurationSection
from app.services.project_configuration import vocabulary_values


def _settings(scope: ConfigurationScope) -> dict[str, Any]:
    """Who may submit requests and the order of a request page's sections."""
    return {
        "submission_policy": get_submission_policy(scope.db, scope.project.id),
        "request_page_sections": get_request_page_sections(scope.db, scope.project.id),
    }


def _request_channels(scope: ConfigurationScope) -> list[dict[str, Any]]:
    """The request channels in effect in the project."""
    return vocabulary_values(scope.db, scope.project, REQUEST_CHANNELS)


CONFIGURATION_SECTIONS: tuple[ConfigurationSection, ...] = (
    ConfigurationSection(
        key="settings", name="Product Feedback settings", description="Who may submit requests and the order of a request page's sections.",
        access="view", read=_settings, sub_component=REQUEST_SUBCOMPONENT_KEY,
    ),
    ConfigurationSection(
        key="request_channels", name="Request channels", description="The channels a request can come from, as in effect in the project.",
        access="view", read=_request_channels, sub_component=REQUEST_SUBCOMPONENT_KEY,
    ),
)
