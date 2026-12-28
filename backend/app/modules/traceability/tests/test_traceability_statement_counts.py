"""Guards the statement counts of the traceability and governance reads: each is the same however many records and links a
project holds, and stays under a ceiling that fails when the request's module and role lookups stop being memoised
(`services.request_memo`)."""

from __future__ import annotations

from sqlalchemy import event

from app.database import engine
from app.modules.traceability import rule_evaluation
from app.modules.traceability.tests.test_governance_baseline_policy import _set_project, _settings
from tests.conftest import auth_headers
from tests.link_world import REQ, World

CHECKS = ("traceability:required_fields", "traceability:required_approvals", "traceability:traceability_rules")
#: The most statements each read issues. Each is well above today's count and far below the count without the memo.
CEILINGS = {
    "status of a type": 80,
    "status of a record": 100,
    "list extensions": 60,
    "coverage": 260,
    "health": 330,
    "rules": 80,
    "baseline policy": 120,
    "matrix view": 90,
    "baseline check preview": 150,
}


class _Statements:
    """Counts the statements the engine runs while open."""

    def __enter__(self):
        self.count = 0
        event.listen(engine, "before_cursor_execute", self._count)
        return self

    def __exit__(self, *_exc) -> None:
        event.remove(engine, "before_cursor_execute", self._count)

    def _count(self, *_args) -> None:
        self.count += 1


def _measure(client, token, paths: dict[str, str]) -> dict[str, int]:
    counts = {}
    for name, path in paths.items():
        with _Statements() as statements:
            response = client.get(path, headers=auth_headers(token))
        assert response.status_code == 200, f"{name}: {response.text}"
        counts[name] = statements.count
    return counts


def test_traceability_reads_do_not_grow_with_records_or_links(client, admin_token, monkeypatch):
    world = World(client, admin_token, "Trace Statement Counts")
    token, org_id = world.token, world.org["id"]
    resp = client.put(f"/api/v1/orgs/{org_id}/modules/traceability", json={"enabled": True}, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    project = world.project("Counted")
    base = f"/api/v1/projects/{project['id']}"
    trace = f"{base}/modules/traceability"
    rule = {"name": "Requirements trace", "source_type": REQ, "level": "required",
            "requires": {"op": "link", "targets": [{"artefact_type": REQ}]}}
    created = client.post(f"{trace}/rules", json=rule, headers=auth_headers(token))
    assert created.status_code == 201, created.text
    matrix = client.post(
        f"{trace}/matrices", headers=auth_headers(token),
        json={"name": "Chain", "definition": {
            "rows": {"artefact_type": REQ}, "levels": [{"targets": [{"artefact_type": REQ}], "direction": "either"}],
        }},
    )
    assert matrix.status_code == 201, matrix.text
    _set_project(client, token, project["id"], _settings(
        checks=CHECKS, fields=[{"artefact_type": REQ, "field_key": "reasoning"}], stage=True, manual=True, approvals="manual",
    ))

    records = [world.requirement(project, f"First {n}") for n in range(4)]
    world.link((REQ, records[0]), (REQ, records[1]))

    def paths() -> dict[str, str]:
        ids = "&".join(f"record_id={i}" for i in records)
        return {
            "status of a type": f"{trace}/status/{REQ}",
            "status of a record": f"{trace}/status/{REQ}/{records[0]}",
            "list extensions": f"{base}/records/{REQ}/extensions?{ids}",
            "coverage": f"{trace}/coverage",
            "health": f"{trace}/health",
            "rules": f"{trace}/rules",
            "baseline policy": f"{trace}/baseline-policy",
            "matrix view": f"{trace}/matrices/{matrix.json()['id']}/view",
            "baseline check preview": f"{trace}/baseline-checks?kind=manual",
        }

    first = _measure(client, token, paths())
    for n in range(12):
        record = world.requirement(project, f"Second {n}")
        world.link((REQ, record), (REQ, records[n % 4]))
        records.append(record)
    second = _measure(client, token, paths())

    grown = {name: (first[name], second[name]) for name in first if second[name] > first[name]}
    assert not grown, f"statement counts grew with the records: {grown}"
    over = {name: count for name, count in second.items() if count > CEILINGS[name]}
    assert not over, f"statement counts over their ceiling: {over}"

    # Health judges the same records as a stage baseline, a manual baseline and an approval: one evaluation serves all.
    evaluated: list[str] = []
    evaluate = rule_evaluation.evaluate_rule

    def counted(*args, **kwargs):
        evaluated.append(kwargs["source_type"])
        return evaluate(*args, **kwargs)

    monkeypatch.setattr(rule_evaluation, "evaluate_rule", counted)
    _measure(client, token, {"health": f"{trace}/health"})
    assert evaluated == [REQ]
