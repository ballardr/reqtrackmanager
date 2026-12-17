"""
Module: modules.workflow_capture.tests.test_workflow_capture_lane_labels

Holds the server's lane label rule to the cases the screen is tested against (`laneLabelCases.json`), so a screen and a
downloaded drawing write a lane alike. Skipped where the repository's frontend files are not visible.
"""

import json
from pathlib import Path

import pytest

from app.modules.workflow_capture.enums import LANE_LABEL_LABEL, LaneLabel
from app.modules.workflow_capture.lane_labels import lane_label

_MODULE = Path(__file__).resolve().parents[5] / "frontend" / "src" / "modules" / "workflow_capture"
_CASES = _MODULE / "laneLabelCases.json"

pytestmark = pytest.mark.skipif(not _CASES.is_file(), reason="the repository's frontend files are not visible")


def test_the_server_writes_lanes_as_the_screen_does() -> None:
    """Every shared case gives the same words, and the cases cover every setting."""
    cases = json.loads(_CASES.read_text())
    for case in cases:
        assert lane_label(case["mode"], case["name"], case["actor"]) == case["expected"], case
    assert {case["mode"] for case in cases} == {mode.value for mode in LaneLabel}


def test_the_screen_offers_the_settings_by_the_same_names() -> None:
    """The label of each setting is the one the screen shows."""
    types = (_MODULE / "types.ts").read_text()
    for value, label in LANE_LABEL_LABEL.items():
        assert f'{value}: "{label}"' in types, value
