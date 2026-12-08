"""
Module: modules.workflow_capture.tests.test_workflow_capture_bpmn_cases

The server reads BPMN documents and applies the connection rules as the browser editor does, checked against the cases
file the frontend's stories also run. The backend image holds only `backend/`, so inside it the file is not there and
these tests are skipped.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.modules.workflow_capture.bpmn_xml import SIZES, BpmnDocument, default_name, link_problem

_CASES = (
    Path(__file__).resolve().parents[5] / "frontend" / "src" / "modules" / "workflow_capture" / "bpmnCases.json"
)

pytestmark = pytest.mark.skipif(not _CASES.is_file(), reason="the repository's frontend files are not visible")


def _cases() -> dict:
    return json.loads(_CASES.read_text())


def test_the_shared_documents_are_read_as_the_browser_reads_them():
    for case in _cases()["documents"]:
        document = BpmnDocument.from_text(case["xml"])
        nodes = {n.id: (n.step_type, n.name) for n in document.nodes()}
        # The browser keeps an unnamed element unnamed; its step takes the type's name.
        assert nodes == {n["id"]: (n["type"], n["name"] or default_name(n["type"])) for n in case["nodes"]}, case["name"]
        links = {link.id: (link.kind, link.source, link.target, link.label) for link in document.links()}
        assert links == {
            link["id"]: (link["kind"], link["source"], link["target"], link["label"]) for link in case["links"]
        }, case["name"]


def test_the_shared_connection_rules_and_sizes():
    cases = _cases()
    for kind, source, target, label, allowed in cases["rules"]:
        assert (link_problem(kind, source, target, label) is None) is allowed, (kind, source, target, label)
    assert {step_type: list(size) for step_type, size in SIZES.items()} == cases["sizes"]


def test_changing_a_shared_document_keeps_what_is_not_projected():
    case = _cases()["documents"][1]
    document = BpmnDocument.from_text(case["xml"])
    document.update_node("Task_1", name="Checked", step_type="user_task")
    added = document.add_node("task", "After")
    document.add_link("sequence", "Task_1", added)
    text = document.to_text()
    for kept in ("complexGateway", "How to check.", 'value="red"', "Inner_1", "boundaryEvent"):
        assert kept in text
    BpmnDocument.from_text(text)
