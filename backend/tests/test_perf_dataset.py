"""Tests for the performance dataset generator (`app/services/perf_dataset`).

Covered: the profiles file validates and scales as stated, a spec is deterministic and keyed so a snapshot is
never reused for a different one, the generator refuses to run outside the performance stack, a generated dataset
is consistent (codes, counters, versions, links), it populates every column the application's own create path
populates (the drift guard), and every registered artefact type has a generator, a stated reason, or a place on
the tracked-gap list (which may only shrink).
"""

from __future__ import annotations

import random
import uuid
from pathlib import Path

import pytest
import yaml
from sqlalchemy import event, func, select, text

from app.database import SessionLocal, engine
from app.models.project import Project
from app.models.requirement import Requirement
from app.modules.registry import get_all_registered_artefact_types, get_no_perf_generator_types, get_perf_generators
from app.services.perf_dataset import textgen
from app.services.perf_dataset.build import RefusedToRun, check_integrity, require_perf_stack
from app.services.perf_dataset.context import insert_rows, uuid_from
from app.services.perf_dataset.spec import ProfileError, build_spec
from tests.conftest import auth_headers, create_component_and_category, create_project
from tests.perf_dataset_world import SMALL, generate_small, reset_database
from tests.test_list_sort import SCREENS, SHARED_COLUMNS, needs_frontend_sources, screen_keys

# One of the slowest files of the suite; a quick local run leaves it out with `-m "not slow"` (CI runs everything).
pytestmark = pytest.mark.slow

_PROFILES_FILE = Path(__file__).resolve().parents[2] / "perf" / "datasets" / "profiles.yaml"

#: Registered artefact types whose generator is still to be written. Shrinks only: a type that gains a generator
#: (or a reason) must be removed from this set, and a new type must ship with one of the three.
TRACKED_GAPS: frozenset[str] = frozenset()


needs_profiles = pytest.mark.skipif(not _PROFILES_FILE.is_file(), reason="perf/ is not available in this environment")


def _profiles() -> dict:
    return yaml.safe_load(_PROFILES_FILE.read_text())


# --- the profiles file and the spec ----------------------------------------------------------------------


@needs_profiles
def test_shipped_profiles_build_every_combination():
    profiles = _profiles()
    for tier in profiles["tiers"]:
        for breadth in profiles["breadth"]:
            for density in profiles["link_density"]:
                spec = build_spec(profiles, tier=tier, breadth=breadth, density=density)
                assert spec.requirements_per_project == profiles["tiers"][tier]
                assert spec.total_requirements == spec.total_projects * spec.requirements_per_project


@needs_profiles
def test_shipped_tiers_match_the_documented_sizes():
    assert _profiles()["tiers"] == {"T0": 30, "T1": 100, "T2": 1000, "T3": 5000, "T4": 20000}


@needs_profiles
def test_nested_profile_counts_every_level():
    spec = build_spec(_profiles(), tier="T0", breadth="nested-3x5")
    assert spec.topology.projects_in_org == 1 + 5 + 25


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"tier": "T9"}, "unknown tier"),
        ({"tier": "T0", "breadth": "x"}, "unknown breadth"),
        ({"tier": "T0", "density": "x"}, "unknown link density"),
        ({"tier": "T0", "seed": "1"}, "seed"),
    ],
)
@needs_profiles
def test_build_spec_rejects_unknown_names(kwargs, message):
    with pytest.raises(ProfileError, match=message):
        build_spec(_profiles(), **kwargs)


@needs_profiles
def test_build_spec_rejects_a_missing_section_and_a_bad_number():
    profiles = _profiles()
    del profiles["ratios"]
    with pytest.raises(ProfileError, match="missing section"):
        build_spec(profiles, tier="T0")
    profiles = _profiles()
    profiles["ratios"]["actions"] = -1
    with pytest.raises(ProfileError, match="ratios.actions"):
        build_spec(profiles, tier="T0")


@needs_profiles
def test_snapshot_key_changes_with_every_input_that_changes_the_data():
    profiles = _profiles()
    base = build_spec(profiles, tier="T1").snapshot_key("rev1")
    assert build_spec(profiles, tier="T1").snapshot_key("rev1") == base
    assert build_spec(profiles, tier="T2").snapshot_key("rev1") != base
    assert build_spec(profiles, tier="T1", seed=2).snapshot_key("rev1") != base
    assert build_spec(profiles, tier="T1", density="dense").snapshot_key("rev1") != base
    assert build_spec(profiles, tier="T1").snapshot_key("rev2") != base
    changed = _profiles()
    changed["ratios"]["comments"] = 9
    assert build_spec(changed, tier="T1").snapshot_key("rev1") != base


def test_text_and_ids_are_deterministic_and_varied():
    a, b = random.Random("x"), random.Random("x")
    assert [textgen.title(a) for _ in range(5)] == [textgen.title(b) for _ in range(5)]
    assert uuid_from(random.Random(1)) == uuid_from(random.Random(1))
    assert uuid_from(random.Random(1)).version == 4
    lengths = {len(textgen.paragraphs(random.Random(i), empty_chance=0.2, long_chance=0.2)) for i in range(60)}
    assert 0 in lengths and max(lengths) > 400  # empty through multi-paragraph


def test_generator_refuses_outside_the_performance_stack(monkeypatch):
    monkeypatch.delenv("PERF_STACK", raising=False)
    with pytest.raises(RefusedToRun):
        require_perf_stack()
    monkeypatch.setenv("PERF_STACK", "1")
    require_perf_stack()


# --- generating a dataset --------------------------------------------------------------------------------


def test_generated_dataset_is_consistent_and_sized(client):
    manifest = generate_small(client, "two")
    assert manifest["integrity_problems"] == []
    assert manifest["spec"]["total_requirements"] == 60
    rows = manifest["rows"]
    assert rows["requirements"] == 60
    assert rows["requirement_versions"] >= 60  # at least one version each, more where edited
    assert rows["requirement_actions"] == 2 * round(30 * 0.3)
    assert rows["audit_events"] > rows["requirements"]
    # Requirement comments plus the change requests' threads (they share the record comment table).
    assert rows["record_comments"] >= 2 * round(30 * 1.5)
    assert rows["change_requests"] == 2 * round(30 * 0.3)
    assert manifest["link_degree_histogram"]["links"] > 0
    db = SessionLocal()
    try:
        counters = db.execute(select(Project.next_requirement_seq, Project.next_action_seq).where(Project.name.like("Perf Project%"))).all()
        assert counters and all(c[0] == 31 for c in counters)
        codes = db.scalars(select(Requirement.unique_code).order_by(Requirement.unique_code)).all()
        assert len(codes) == len(set((c, i) for i, c in enumerate(codes)))
    finally:
        db.close()


def test_every_generated_type_is_written_and_every_link_end_exists(client):
    """Each type with a ratio produces records, its counter is past its codes (the manifest reports none otherwise),
    and every link in the dataset joins two records that exist."""
    manifest = generate_small(client, "two")
    assert manifest["integrity_problems"] == []
    rows = manifest["rows"]
    written = {
        "change_requests", "risks", "decisions", "pain_points", "strategies", "guiding_principles", "open_questions",
        "personas", "stakeholders", "stakeholder_needs", "stakeholder_groups", "engagements", "research_findings",
        "compliance_evidence", "compliance_standards", "compliance_requirements", "project_compliance_requirements",
        "architecture_elements", "architecture_ports", "architecture_connections", "architecture_diagrams",
        "architecture_diagram_placements",
    }
    assert {t for t in written if rows.get(t, 0) == 0} == set()
    assert manifest["link_degree_histogram"]["cross_type_links"] > 0
    db = SessionLocal()
    try:
        known = set().union(*_row_ids(db).values())
        ends = db.execute(text("SELECT source_id, target_id FROM artefact_links")).all()
        assert ends and all(a in known and b in known for a, b in ends)
    finally:
        db.close()


def test_the_generated_people_can_sign_in_and_read_what_was_generated(client):
    manifest = generate_small(client, "single")
    org = manifest["organisations"][0]
    token = client.post("/api/v1/auth/login", json={"email": org["member_emails"][0], "password": "Password123!"}).json()["access_token"]
    project_id = manifest["projects"][0]["id"]
    listed = client.get(f"/api/v1/projects/{project_id}/requirements", headers=auth_headers(token))
    assert listed.status_code == 200
    assert 0 < len(listed.json()) <= 30  # archived requirements are hidden by default


def _comments_path(project_id: str, artefact_type: str, record_id: str) -> str:
    """The comment address of a record beneath `/api/v1`: the shared one where the type registers a comment provider,
    else the one beneath the type's own detail."""
    from app.modules.registry import get_record_comment_providers, get_scaling_probes

    shared = artefact_type in get_record_comment_providers()
    root = f"artefacts/{artefact_type}" if shared else get_scaling_probes()[artefact_type].list_path
    return f"/projects/{project_id}/{root}/{record_id}/comments"


def test_the_manifest_tells_the_load_generator_how_to_address_every_type(client):
    """`record_types` comes from the scaling probes (so a new module is covered with no edit) and every project lists
    sampled ids for each type it holds, so a scenario can address a record of any type without listing first."""
    from app.modules.registry import get_scaling_probes

    manifest = generate_small(client, "single")
    assert set(manifest["record_types"]) == set(get_scaling_probes())
    assert manifest["record_types"]["risk"] == {
        "list_path": "modules/risk_management/risks", "has_detail": True, "has_comments": True, "importable": True,
        "linkable": True, "shared_comments": False,
    }
    assert manifest["record_types"]["workflow"]["shared_comments"] is True
    assert manifest["record_types"]["stakeholder_group"]["has_detail"] is False
    assert manifest["record_types"]["traceability_exception"]["linkable"] is False  # the link scenarios skip it
    project = manifest["projects"][0]
    assert {"risk", "decision", "pain_point", "engagement", "compliance_evidence"} <= set(project["type_samples"])
    assert all(len(ids) <= 200 and ids for ids in project["type_samples"].values())


def test_generated_placements_stay_inside_their_own_project_tree(client):
    """Every placement names a component (and a category under it) of the project that owns the record, for a type
    that has placements at all, and none is written for a requirement, which keeps its own component."""
    manifest = generate_small(client, "two")
    assert manifest["integrity_problems"] == []
    assert manifest["rows"]["artefact_placements"] > 0
    db = SessionLocal()
    try:
        crossing = db.execute(text(
            "SELECT count(*) FROM artefact_placements p JOIN project_components c ON c.id = p.component_id "
            "LEFT JOIN project_categories k ON k.id = p.category_id "
            "WHERE c.project_id <> p.project_id OR (k.id IS NOT NULL AND (k.component_id <> p.component_id OR k.project_id <> p.project_id))"
        )).scalar_one()
        assert crossing == 0
        assert db.execute(text("SELECT count(*) FROM artefact_placements WHERE artefact_type = 'requirement'")).scalar_one() == 0
        assert db.execute(text("SELECT count(DISTINCT artefact_type) FROM artefact_placements")).scalar_one() > 3
        assert db.execute(text(
            "SELECT count(*) FROM audit_events WHERE action = 'placed'"
        )).scalar_one() == db.execute(text("SELECT count(*) FROM artefact_placements")).scalar_one()
    finally:
        db.close()


def test_the_application_reads_every_generated_type(client):
    """The application's own endpoints serve what the generators wrote: each type's list, a record's detail, its
    comments and its link graph answer 200 for an ordinary member, and the list holds the generated records."""
    from app.modules.registry import get_not_linkable_types, get_scaling_probes

    manifest = generate_small(client, "single")
    org = manifest["organisations"][0]
    token = client.post("/api/v1/auth/login", json={"email": org["admin_email"], "password": "Password123!"}).json()["access_token"]
    headers = auth_headers(token)
    project_id = manifest["projects"][0]["id"]
    problems = []
    for artefact_type, probe in get_scaling_probes().items():
        if artefact_type in ("requirement", "requirement_action"):
            continue
        base = f"/api/v1/projects/{project_id}/{probe.list_path}"
        listed = client.get(base, headers=headers)
        if listed.status_code != 200 or not listed.json():
            problems.append(f"{artefact_type}: list {listed.status_code} {listed.text[:120]}")
            continue
        first = listed.json()[0]["id"]
        paths = [f"{base}/{first}"] if probe.has_detail else []
        paths += [f"/api/v1{_comments_path(project_id, artefact_type, first)}"] if probe.has_comments else []
        if artefact_type not in get_not_linkable_types():
            paths += [f"/api/v1/projects/{project_id}/artefacts/{artefact_type}/{first}/link-graph?depth=2"]
        paths += [f"/api/v1/projects/{project_id}/artefacts/{artefact_type}/{first}/placements"]
        paths += [f"/api/v1/projects/{project_id}/placements/{artefact_type}?id={first}"]
        for path in paths:
            resp = client.get(path, headers=headers)
            if resp.status_code != 200:
                problems.append(f"{artefact_type}: {path.split(project_id)[-1]} {resp.status_code} {resp.text[:120]}")
    compliance = f"/api/v1/projects/{project_id}/modules/compliance"
    assignments = client.get(f"{compliance}/project-compliance", headers=headers)
    if assignments.status_code != 200 or len(assignments.json()) != 1:
        problems.append(f"compliance: assignments {assignments.status_code} {assignments.text[:120]}")
    else:
        rows = client.get(f"{compliance}/project-compliance/{assignments.json()[0]['id']}/requirements", headers=headers)
        if rows.status_code != 200 or len(rows.json()) != 6:
            problems.append(f"compliance: requirements {rows.status_code} {rows.text[:120]}")
    evidence = client.get(f"{compliance}/evidence", headers=headers)
    if evidence.status_code != 200 or not evidence.json():
        problems.append(f"compliance: evidence {evidence.status_code} {evidence.text[:120]}")
    assert not problems, problems


def test_links_have_planted_hubs_pair_statistics_dormant_links_and_a_part_one_viewer_cannot_open(client):
    """The cross-type link dataset: the busiest record of a type is a planted hub, the manifest reports links and the
    largest hub per type pair and the most-linked records per type, sibling-project links are written (dormant: the
    application never shows them), and in a nested profile one member holds no role on the deepest projects, so the
    graph from a parent omits and counts what that member cannot open."""
    manifest = generate_small(client, "nested")
    assert manifest["integrity_problems"] == []
    pairs = manifest["link_pairs"]
    assert pairs["requirement>requirement"]["max_partner_degree"] >= 5
    others = {pair: stats for pair, stats in pairs.items() if pair != "requirement>requirement"}
    assert any(pair.endswith(">requirement") and stats["max_partner_degree"] >= 5 for pair, stats in others.items())
    assert all(project["type_hubs"]["requirement"] for project in manifest["projects"])
    assert manifest["link_degree_histogram"]["dormant_links"] > 0
    db = SessionLocal()
    try:
        siblings = db.scalar(text(
            "SELECT count(*) FROM artefact_links l JOIN projects a ON a.id = l.source_project_id "
            "JOIN projects b ON b.id = l.target_project_id "
            "WHERE a.parent_project_id IS NOT NULL AND a.parent_project_id = b.parent_project_id AND a.id <> b.id"
        ))
        assert siblings == manifest["link_degree_histogram"]["dormant_links"]
        # A requirement of the root that a child links up to.
        row = db.execute(text(
            "SELECT l.target_id, l.target_project_id FROM artefact_links l JOIN projects c ON c.id = l.source_project_id "
            "WHERE l.source_type = 'requirement' AND l.target_type = 'requirement' AND c.parent_project_id = l.target_project_id LIMIT 1"
        )).one()
    finally:
        db.close()
    org = manifest["organisations"][0]
    assert org["restricted_email"]

    def graph(email: str) -> dict:
        token = client.post("/api/v1/auth/login", json={"email": email, "password": "Password123!"}).json()["access_token"]
        url = f"/api/v1/projects/{row.target_project_id}/artefacts/requirement/{row.target_id}/link-graph?depth=1"
        resp = client.get(url, headers=auth_headers(token))
        assert resp.status_code == 200, resp.text
        return resp.json()

    full, restricted = graph(org["admin_email"]), graph(org["restricted_email"])
    assert full["hidden_count"] == 0 and restricted["hidden_count"] > 0
    assert len(restricted["nodes"]) < len(full["nodes"])


def test_nested_profile_links_a_child_to_its_parent(client):
    manifest = generate_small(client, "nested")
    assert len(manifest["projects"]) == 3
    assert manifest["integrity_problems"] == []
    assert manifest["link_degree_histogram"].get("cross_level_links", 0) > 0
    db = SessionLocal()
    try:
        cross = db.scalar(text("SELECT count(*) FROM artefact_links WHERE source_project_id IS NOT NULL AND target_project_id IS NOT NULL"))
        histogram = manifest["link_degree_histogram"]
        # Requirement-to-requirement links to the parent, plus those the other types' links make.
        assert cross == histogram["cross_level_links"] + histogram.get("cross_type_cross_level_links", 0)
    finally:
        db.close()


def test_many_cross_level_links_never_repeat_a_link(client):
    """A large nested tier draws the same child, parent and link type more than once; each link is written once."""
    manifest = generate_small(client, "nested", seed=3, profiles={**SMALL, "cross_level_link_fraction": 40})
    assert manifest["integrity_problems"] == []
    assert manifest["link_degree_histogram"]["cross_level_links"] > 0


def test_same_spec_produces_the_same_shape(client):
    first = generate_small(client, "single", seed=7)
    reset_database()
    second = generate_small(client, "single", seed=7)
    assert first["rows"] == second["rows"]
    assert first["link_degree_histogram"] == second["link_degree_histogram"]
    reset_database()
    different = generate_small(client, "single", seed=8)
    assert different["rows"] != first["rows"] or different["link_degree_histogram"] != first["link_degree_histogram"]


def test_density_scales_the_number_of_links(client):
    sparse = generate_small(client, "single", density="sparse")["link_degree_histogram"]["links"]
    reset_database()
    typical = generate_small(client, "single", density="typical")["link_degree_histogram"]["links"]
    assert typical > sparse * 2


@needs_profiles
def test_link_degree_has_a_heavy_tail():
    profiles = _profiles()
    spec = build_spec(profiles, tier="T3", density="typical")
    from app.services.perf_dataset.core import _zipf_cumulative

    n = spec.requirements_per_project
    rng = random.Random(3)
    cumulative = _zipf_cumulative(rng, n, spec.ratios.hub_exponent)
    degree = [0] * n
    for a, b in zip(rng.choices(range(n), cum_weights=cumulative, k=n * 3), rng.choices(range(n), cum_weights=cumulative, k=n * 3), strict=False):
        degree[a] += 1
        degree[b] += 1
    mean = sum(degree) / n
    assert 5 < mean < 7  # two endpoints per link, mean degree 3 per direction
    assert max(degree) > 20 * mean  # a few hubs hold hundreds


def test_check_integrity_flags_a_broken_dataset(client):
    manifest = generate_small(client, "single")
    project_id = uuid.UUID(manifest["projects"][0]["id"])
    db = SessionLocal()
    try:
        db.execute(
            text(
                "UPDATE requirement_versions SET valid_to = now() WHERE valid_to IS NULL "
                "AND requirement_id = (SELECT id FROM requirements WHERE project_id = :p LIMIT 1)"
            ),
            {"p": project_id},
        )
        db.execute(text("UPDATE projects SET next_requirement_seq = 1 WHERE id = :p"), {"p": project_id})
        db.commit()
        problems = check_integrity(db, [project_id])
        assert any("no current version" in p for p in problems)
        assert any("next_requirement_seq" in p for p in problems)
        assert check_integrity(db, []) == ["no projects were generated"]
    finally:
        db.close()


def test_insert_rows_chunks_and_counts(client):
    manifest = generate_small(client, "single")
    db = SessionLocal()
    try:
        from app.models.tag import Tag

        project = uuid.UUID(manifest["projects"][0]["id"])
        org = uuid.UUID(manifest["projects"][0]["organization_id"])
        rows = [
            {
                "id": uuid.uuid4(),
                "organization_id": org,
                "project_id": project,
                "name": f"t{i}",
                "name_key": f"t{i}",
                "colour": None,
                "created_by": None,
            }
            for i in range(7)
        ]
        assert insert_rows(db, Tag, rows, chunk=3) == 7
        assert insert_rows(db, Tag, [], chunk=3) == 0
    finally:
        db.rollback()
        db.close()


# --- drift guard: the generator populates what the application populates --------------------------------


def _populated_columns(db, table: str, where: str, params: dict) -> set[str]:
    """Columns of `table` that are non-null in at least one row matching `where`."""
    columns = [r[0] for r in db.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name = :t"), {"t": table})]
    select_list = ", ".join(f'bool_or("{c}" IS NOT NULL) AS "{c}"' for c in columns)
    row = db.execute(text(f"SELECT {select_list} FROM {table} WHERE {where}"), params).mappings().one()  # noqa: S608
    return {c for c in columns if row[c]}


def test_generator_populates_every_column_the_api_create_path_populates(client, admin_token, org_id):
    headers = auth_headers(admin_token)
    project = create_project(client, admin_token, org_id, "API parity project")
    component_id, category_id = create_component_and_category(client, admin_token, project["id"])
    base = f"/api/v1/projects/{project['id']}"
    first = client.post(
        f"{base}/requirements",
        headers=headers,
        json={"name": "First", "reasoning": "Because.", "component_id": component_id, "category_id": category_id, "keywords": ["alpha"]},
    ).json()
    second = client.post(
        f"{base}/requirements",
        headers=headers,
        json={"name": "Second", "reasoning": "Because.", "component_id": component_id, "category_id": category_id, "keywords": []},
    ).json()
    assert client.post(f"{base}/requirements/{first['id']}/comments", headers=headers, json={"body": "A comment."}).status_code == 201
    jira = next(s for s in client.get(f"{base}/external-systems", headers=headers).json() if s["name"] == "Jira")
    assert client.post(
        f"{base}/artefacts/requirement/{first['id']}/external-references", headers=headers,
        json={"system_id": jira["id"], "key": "API-1", "note": "n", "role": "origin", "url": "https://t.example/1"},
    ).status_code == 201
    link_type = next(t for t in client.get(f"/api/v1/orgs/{org_id}/link-types", headers=headers).json() if not t.get("dedicated_endpoint"))
    assert (
        client.post(
            f"{base}/requirements/{first['id']}/links", headers=headers, json={"target_requirement_id": second["id"], "link_type_id": link_type["id"]}
        ).status_code
        == 201
    )
    action_type = client.get(f"{base}/action-types", headers=headers).json()[0]
    assert (
        client.post(
            f"{base}/requirements/{first['id']}/actions/create-and-link",
            headers=headers,
            json={"title": "Do it", "description": "Soon.", "action_type_id": action_type["id"]},
        ).status_code
        == 201
    )

    manifest = generate_small(client, "single")
    generated = manifest["projects"][0]["id"]
    db = SessionLocal()
    try:
        checks = [
            ("requirements", "project_id = :p", {"p": uuid.UUID(project["id"])}, {"p": uuid.UUID(generated)}),
            (
                "requirement_versions",
                "requirement_id IN (SELECT id FROM requirements WHERE project_id = :p)",
                {"p": uuid.UUID(project["id"])},
                {"p": uuid.UUID(generated)},
            ),
            (
                "record_comments",
                "artefact_type = 'requirement' AND record_id IN (SELECT id FROM requirements WHERE project_id = :p)",
                {"p": uuid.UUID(project["id"])},
                {"p": uuid.UUID(generated)},
            ),
            ("requirement_actions", "project_id = :p", {"p": uuid.UUID(project["id"])}, {"p": uuid.UUID(generated)}),
            ("artefact_tags", "project_id = :p", {"p": uuid.UUID(project["id"])}, {"p": uuid.UUID(generated)}),
            (
                "audit_events",
                "project_id = :p AND entity_type = 'requirement' AND action = 'created'",
                {"p": uuid.UUID(project["id"])},
                {"p": uuid.UUID(generated)},
            ),
            ("audit_events", "project_id = :p AND entity_type = 'requirement_link'", {"p": uuid.UUID(project["id"])}, {"p": uuid.UUID(generated)}),
            ("audit_events", "project_id = :p AND entity_type = 'requirement_action'", {"p": uuid.UUID(project["id"])}, {"p": uuid.UUID(generated)}),
            ("audit_events", "project_id = :p AND action = 'tagged'", {"p": uuid.UUID(project["id"])}, {"p": uuid.UUID(generated)}),
            ("audit_events", "project_id = :p AND action = 'reference_added'", {"p": uuid.UUID(project["id"])}, {"p": uuid.UUID(generated)}),
            ("external_references", "project_id = :p", {"p": uuid.UUID(project["id"])}, {"p": uuid.UUID(generated)}),
            ("project_external_systems", "project_id = :p", {"p": uuid.UUID(project["id"])}, {"p": uuid.UUID(generated)}),
            (
                "artefact_links",
                "source_type = 'requirement' AND source_id IN (SELECT id FROM requirements WHERE project_id = :p)",
                {"p": uuid.UUID(project["id"])},
                {"p": uuid.UUID(generated)},
            ),
            (
                "artefact_links",
                "source_type = 'requirement_action' AND target_id IN (SELECT id FROM requirements WHERE project_id = :p)",
                {"p": uuid.UUID(project["id"])},
                {"p": uuid.UUID(generated)},
            ),
        ]
        for table, where, api_params, generated_params in checks:
            from_api = _populated_columns(db, table, where, api_params)
            from_generator = _populated_columns(db, table, where, generated_params)
            assert from_api, f"the API wrote no {table} row for: {where}"
            assert from_api <= from_generator, f"{table} ({where}): the generator leaves {sorted(from_api - from_generator)} empty"
        tags = _populated_columns(db, "tags", "project_id = :p", {"p": uuid.UUID(project["id"])})
        assert tags <= _populated_columns(db, "tags", "project_id = :p", {"p": uuid.UUID(generated)})
        assert db.scalar(select(func.count()).select_from(Requirement).where(Requirement.project_id == uuid.UUID(generated))) == 30
    finally:
        db.close()


#: Tables the module-type parity test leaves to the requirement test or that have no API-created counterpart.
_PARITY_SKIPPED = frozenset({
    "requirements", "requirement_versions", "requirement_actions", "audit_events", "tags", "artefact_tags", "artefact_links",
    "project_sequence_counters",
})


def _row_ids(db) -> dict[str, set]:
    """`{table: ids}` for every table that has an `id` column."""
    from app.database import Base

    out = {}
    for table in Base.metadata.sorted_tables:
        if "id" in table.c:
            out[table.name] = {r[0] for r in db.execute(select(table.c.id))}
    return out


def _columns_populated_in(db, table: str, exclude: set, new: bool) -> set[str]:
    """Columns non-null in at least one row of `table` that is (new) or is not (old) outside `exclude`."""
    columns = [r[0] for r in db.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name = :t"), {"t": table})]
    if not columns:
        return set()
    select_list = ", ".join(f'bool_or("{c}" IS NOT NULL) AS "{c}"' for c in columns)
    clause = "id <> ALL(:ids)" if new else "id = ANY(:ids)"
    row = db.execute(text(f"SELECT {select_list} FROM {table} WHERE {clause}"), {"ids": list(exclude)}).mappings().one()  # noqa: S608
    return {c for c in columns if row[c]}


def test_every_generated_type_populates_the_columns_its_api_create_path_populates(client, admin_token):
    """The drift guard for the module types: create one record of each type (and a comment on it) through the API,
    generate a dataset, and require every column the API populated to be populated in the generated rows of that
    table, so a column added to a model cannot stay empty in the dataset."""
    from app.modules.registry import get_module_registry, get_scaling_probes
    from tests.conftest import create_org_admin_in

    org, token = create_org_admin_in(client, admin_token, "Generator Parity Co")
    for key, definition in get_module_registry().items():
        assert client.put(f"/api/v1/orgs/{org['id']}/modules/{key}", json={"enabled": True}, headers=auth_headers(token)).status_code == 200
        for sub in definition.sub_components:
            client.put(f"/api/v1/orgs/{org['id']}/modules/{key}/subcomponents/{sub.key}", json={"enabled": True}, headers=auth_headers(token))
    project_id = create_project(client, token, org["id"], "Generator parity project")["id"]

    class Api:
        def post(self, path, body=None):
            resp = client.post(f"/api/v1{path}", json=body or {}, headers=auth_headers(token))
            assert resp.status_code in (200, 201), f"POST {path}: {resp.text}"
            return resp.json()

        def put(self, path, body=None):
            resp = client.put(f"/api/v1{path}", json=body or {}, headers=auth_headers(token))
            assert resp.status_code in (200, 201), f"PUT {path}: {resp.text}"
            return resp.json()

        def get(self, path):
            resp = client.get(f"/api/v1{path}", headers=auth_headers(token))
            assert resp.status_code == 200, f"GET {path}: {resp.text}"
            return resp.json()

    api = Api()
    generated = get_perf_generators()
    jira = next(s for s in api.get(f"/projects/{project_id}/external-systems") if s["name"] == "Jira")
    for artefact_type, probe in get_scaling_probes().items():
        if artefact_type not in generated or artefact_type in ("requirement", "requirement_action"):
            continue
        ids = probe.create(api, project_id, 0, 2)
        if probe.has_comments:
            api.post(_comments_path(project_id, artefact_type, ids[0]), {"body": "A comment."})
        api.post(
            f"/projects/{project_id}/artefacts/{artefact_type}/{ids[0]}/external-references",
            {"system_id": jira["id"], "key": "API-1", "note": "n", "role": "delivery", "url": "https://t.example/1"},
        )

    db = SessionLocal()
    try:
        before = _row_ids(db)
    finally:
        db.close()
    manifest = generate_small(client, "single")
    db = SessionLocal()
    try:
        from app.database import Base

        problems, compared = [], []
        for table, written in manifest["rows"].items():
            if table in _PARITY_SKIPPED or "id" not in Base.metadata.tables[table].c:
                continue
            old = before.get(table, set())
            if not old or not written:
                continue
            from_api = _columns_populated_in(db, table, old, new=False)
            from_generator = _columns_populated_in(db, table, old, new=True)
            compared.append(table)
            if not from_api <= from_generator:
                problems.append(f"{table}: the generator leaves {sorted(from_api - from_generator)} empty")
        assert not problems, problems
        # The comparison really ran over every generated type's tables (a silent skip would pass).
        assert {"risks", "decisions", "pain_points", "personas", "engagements", "research_findings", "strategies"} <= set(compared)
    finally:
        db.close()


# --- registry: every type has a generator, a reason, or a tracked gap ------------------------------------


def test_every_registered_artefact_type_has_a_generator_a_reason_or_a_tracked_gap():
    generators = set(get_perf_generators())
    reasons = set(get_no_perf_generator_types())
    missing = get_all_registered_artefact_types() - generators - reasons - TRACKED_GAPS
    assert not missing, f"artefact types with no performance dataset generator and no stated reason: {sorted(missing)}"


def test_the_tracked_gap_list_only_names_types_still_without_a_generator():
    registered = get_all_registered_artefact_types()
    done = TRACKED_GAPS & (set(get_perf_generators()) | set(get_no_perf_generator_types()))
    assert not done, f"remove from TRACKED_GAPS, they now have a generator or reason: {sorted(done)}"
    assert not (TRACKED_GAPS - registered), f"TRACKED_GAPS names unregistered types: {sorted(TRACKED_GAPS - registered)}"


def test_core_generators_run_requirements_before_actions():
    generators = get_perf_generators()
    assert generators["requirement"].order < generators["requirement_action"].order


@needs_profiles
def test_the_dataset_entry_the_runner_writes_passes_the_bundle_check(client, tmp_path):
    """The `dataset.json` entry built from a real generated manifest is accepted by the bundle writer and its
    anonymisation check. A key added to the entry without the allowlist once threw away a whole night's measurements at the
    end of the run; this fails in CI instead."""
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from perf import run_profile
    from perf.lib import bundle

    manifest = generate_small(client, "single")
    entry = run_profile.dataset_entry("T0", manifest, 12345, 1.5)
    assert entry["link_pairs"] and entry["rows"]
    written = bundle.write_bundle(
        tmp_path / "bundle", host={"arch": "x86_64"}, run={"schema_version": 1}, datasets=[entry], samples=[], latency=[],
    )
    assert "dataset.json" in written and "latency.csv" in written


def test_every_overview_count_equals_the_rows_of_the_types_default_list(client, admin_token):
    """The project overview counts a type with its provider's `count` hook, not by building the type's list. The hook must
    give what the list would: this compares them for every type that has both, on a generated project in which some
    records of every type are archived (the case a shortcut like this usually gets wrong)."""
    from app.models.user import User
    from app.modules.registry import RecordFilters, get_record_table_providers

    manifest = generate_small(client, "single")
    project_id = uuid.UUID(manifest["projects"][0]["id"])
    org = manifest["organisations"][0]
    db = SessionLocal()
    try:
        archivable = [r[0] for r in db.execute(text(
            "select table_name from information_schema.columns where column_name = 'is_archived' "
            "and table_name in (select table_name from information_schema.columns where column_name = 'project_id')"
        ))]
        for table in archivable:
            db.execute(text(f'update "{table}" set is_archived = true where id in (select id from "{table}" '  # noqa: S608
                            f"where project_id = :p and is_archived = false limit 2)"), {"p": project_id})
        db.commit()
        user = db.scalar(select(User).where(User.id == uuid.UUID(org["user_ids"][0])))
        checked, mismatches = [], []
        for artefact_type, provider in get_record_table_providers().items():
            if provider.count is None or not provider.in_overview:
                continue
            rows = provider.list_records(db, user, project_id, RecordFilters())
            owned = provider.organization_owned
            expected = sum(1 for row in rows if owned is None or not owned(row))
            got = provider.count(db, user, project_id)
            checked.append(artefact_type)
            if got != expected:
                mismatches.append(f"{artefact_type}: count hook {got}, default list {expected}")
        assert not mismatches, mismatches
        assert {"risk", "decision", "pain_point", "persona", "stakeholder", "engagement", "research_finding"} <= set(checked)
    finally:
        db.close()


def test_every_overview_type_has_a_count_hook(client):
    """Without one the overview builds the type's whole list to count it, on every dashboard view."""
    from app.modules.registry import get_record_table_providers

    missing = [t for t, p in get_record_table_providers().items() if p.in_overview and p.count is None]
    assert not missing, f"record types counted by building their whole list: {sorted(missing)}"


#: Sorts that give no generated record a value: the column is the same for every record of the type, or the generator makes
#: nothing for it to show (no record is hidden from a project, no list is grouped by a stakeholder group, and a generated
#: workflow has no pool, stage or call).
_NO_VALUE_GENERATED = {"kind", "visibility", "group-by", "pool", "stage", "calls"}


@needs_frontend_sources
def test_every_sort_of_a_list_reads_a_value_in_a_fixed_number_of_statements(client):
    """Each key a type's list sorts by is read for the records the generator wrote: it raises nothing, finds a value for
    at least one record, and runs as many statements for half the records as for all of them."""
    from app.models.user import User
    from app.modules.registry import RecordFilters, SortRequest, get_record_table_providers
    from app.services.record_tables import sort_value_reader

    manifest = generate_small(client, "single")
    statements: list[str] = []

    def record_statement(_conn, _cursor, statement, _params, _context, _many) -> None:
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record_statement)
    db = SessionLocal()
    try:
        project = db.get(Project, uuid.UUID(manifest["projects"][0]["id"]))
        user = db.scalar(select(User).where(User.id == uuid.UUID(manifest["organisations"][0]["user_ids"][0])))
        assert project is not None and user is not None
        problems = []
        for artefact_type, screens in SCREENS.items():
            provider = get_record_table_providers()[artefact_type]
            records = provider.list_records(db, user, project.id, RecordFilters())
            prepared = provider.prepare(db, project, records) if provider.prepare is not None else None
            columns = provider.columns(db, project)
            for key in sorted({k for screen in screens for k in screen_keys(screen)}):
                if provider.sort_aliases.get(key, key) in SHARED_COLUMNS:
                    continue  # added by the engine, not by the provider
                counts = []
                for held in (records[: len(records) // 2], records):
                    statements.clear()
                    reader = sort_value_reader(provider, columns, key, SortRequest(db, project, held, prepared, RecordFilters()))
                    values = [reader(prepared, record) for record in held] if reader is not None else []
                    counts.append(len(statements))
                if len(records) > 3 and counts[1] > counts[0]:
                    problems.append(f"{artefact_type}.{key}: {counts[0]} statements for half the records, {counts[1]} for all")
                if records and key in provider.sort_lookups and key not in _NO_VALUE_GENERATED and not any(v not in (None, "") for v in values):
                    problems.append(f"{artefact_type}.{key}: no record has a value")
        assert not problems, problems
    finally:
        db.close()
        event.remove(engine, "before_cursor_execute", record_statement)
