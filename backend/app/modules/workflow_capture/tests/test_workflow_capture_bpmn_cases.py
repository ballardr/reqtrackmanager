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
    for kind, source, target, label, allowed, *rest in cases["rules"]:
        same_pool = rest[0] if rest else True
        problem = link_problem(kind, source, target, label, same_pool=same_pool)
        assert (problem is None) is allowed, (kind, source, target, label, same_pool)
    assert {step_type: list(size) for step_type, size in SIZES.items()} == cases["sizes"]


def test_changing_a_shared_document_keeps_what_is_not_projected():
    case = _cases()["documents"][1]
    document = BpmnDocument.from_text(case["xml"])
    document.update_node("Task_1", name="Checked", step_type="user_task")
    added = document.add_node("task", "After")
    document.add_link("sequence", "Task_1", added)
    text = document.to_text()
    for kept in ("implicitThrowEvent", "How to check.", 'value="red"', "Inner_1", "boundaryEvent"):
        assert kept in text
    BpmnDocument.from_text(text)


def test_samples_from_other_tools_are_read_and_kept():
    for sample in _cases()["samples"]:
        read = BpmnDocument.from_text(sample["xml"])
        for document in (read, BpmnDocument.from_text(read.to_text())):
            assert {n.id: (n.step_type, n.name, n.lane) for n in document.nodes()} == {
                n["id"]: (n["type"], n["name"] or default_name(n["type"]), n["lane"]) for n in sample["nodes"]
            }, sample["name"]
            assert {c.id: (c.kind, c.name, c.parent if c.kind == "lane" else None) for c in document.containers()} == {
                c["id"]: (c["kind"], c["name"], c["parent"]) for c in sample["containers"]
            }, sample["name"]
            assert {c.id: (c.kind, c.source, c.target, c.label) for c in document.connections()} == {
                c["id"]: (c["kind"], c["source"], c["target"], c["label"]) for c in sample["links"]
            }, sample["name"]
            assert [(o.id, o.tag, o.name) for o in document.others()] == [
                (o["id"], o["tag"], o["name"]) for o in sample["others"]
            ], sample["name"]
            assert document.broken_links() == {}, sample["name"]
        for kept in sample["kept"]:
            assert kept in read.to_text(), (sample["name"], kept)


def test_a_label_placed_beside_a_shape_moves_with_it():
    document = BpmnDocument.from_text(
        '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL" '
        'xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" '
        'id="d" targetNamespace="x"><process id="p"><startEvent id="Start" name="Go"/></process>'
        '<bpmndi:BPMNDiagram id="g"><bpmndi:BPMNPlane id="l" bpmnElement="p">'
        '<bpmndi:BPMNShape id="Start_di" bpmnElement="Start"><dc:Bounds x="100" y="100" width="36" height="36"/>'
        '<bpmndi:BPMNLabel><dc:Bounds x="105" y="140" width="25" height="14"/></bpmndi:BPMNLabel>'
        "</bpmndi:BPMNShape></bpmndi:BPMNPlane></bpmndi:BPMNDiagram></definitions>"
    )
    document.set_bounds("Start", (130, 80, 36, 36))
    assert 'x="135" y="120" width="25" height="14"' in document.to_text()
