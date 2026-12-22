"""
Module: modules.workflow_capture.seed_demo

Seeds the workflows, their steps and the workflow summary lines for the demonstration script (`scripts/seed_demo_data.py`).

Responsibilities:
- One function per phase of the script (`app.seeding.context.PHASES`), registered in `ModuleDefinition.seed_hooks`.
- Reads the projects, people and records the script created from the `SeedContext`, and publishes what a later step needs.

Design decisions:
- Every record is created through the HTTP API (`app.seeding.demo_api`), so the real create paths run.
- The script never imports this file; the registry names it and `run_phase` imports it when the phase runs.

External dependencies: `app.seeding.demo_api`, `app.seeding.context`.
"""

from __future__ import annotations

from datetime import date, timedelta

from app.seeding.context import SeedContext
from app.seeding.demo_api import (
    BASE,
    create_artefact_link,
    enable_module,
    grant_custom_role,
    h,
    login,
    require_separate_approver,
    set_review_date,
    tag_record,
    web,
)


def seed_workflows(
    headers: dict, org_id: str, project_id: str, pain_point_id: str, requirement_id: str, *,
    colleague_headers: dict, colleague_user_id: str,
) -> dict[str, int]:
    """Seeds Workflow Capture: a current Falcon-3 inspection workflow whose one step set has a pool of two lanes, three
    stages and a step with child steps; a second, draft workflow whose step calls an organisation workflow; the current
    workflow published to the organisation; the draft that replaces the current workflow; and links from a step to a
    Pain Point and a requirement, with a step
    description, a labelled failure connection, an attachment and a comment. The current workflow has a default failure
    mode handled by one of its steps; the organisation's is Approved; the second one stays a draft whose flow check finds
    failure paths missing. The project guards changes made during a review.
    Lanes name Personas, a Stakeholder group and an architecture element as their actors, written with the lane name on
    the current workflow, and the standard blueprint areas hold its two lanes.

    Each workflow has a type: one the project adds for itself, two of the organisation's, a rule that applies to the Data
    flow type only and a role that approves that type only.

    The project requires approval of its workflows by someone other than their creator, from the point the current
    workflow is submitted. Two people move the workflows through the real transitions: the current workflow's author
    submits it and the colleague approves it, so its first version is Approved and a revision of it is then pending
    (a draft over the active version 1); the colleague writes "Respond to a lost control link", submits it and the
    author approves it, so it stands Approved with no revision.

    Args:
        headers: The project manager, who authors the current workflow and approves the colleague's.
        org_id: The organisation.
        project_id: The project that holds the workflows.
        pain_point_id: The Pain Point the workflows link to.
        requirement_id: The requirement a step links to.
        colleague_headers: A second member of the project, holding the Workflow Author and Workflow Approver roles.
        colleague_user_id: That member's user id.

    Returns:
        The number of project workflows, organisation workflows and project steps."""
    enable_module(headers, org_id, "workflow_capture")
    base = f"{BASE}/projects/{project_id}/modules/workflow_capture"
    org_base = f"{BASE}/orgs/{org_id}/modules/workflow_capture"

    def post(url: str, body: dict, by: dict = headers) -> dict:
        response = web.post(url, json=body, headers=by, timeout=30)
        response.raise_for_status()
        return response.json()

    def outline(
        root: str, workflow_id: str, lanes: tuple[str, ...], steps: tuple[tuple, ...],
        *, pool: str | None = None, stages: tuple[str, ...] = (), by: dict = headers,
    ) -> list[dict]:
        """Adds the lanes (in a pool when one is named), the stages and the steps in order, as `by`. A step names its
        lane by position, or `None` to continue the previous step's lane; a fifth item adds fields to the step's payload (an event's
        trigger)."""
        workflow_url = f"{root}/workflows/{workflow_id}"
        pool_id = post(f"{workflow_url}/lanes", {"name": pool, "kind": "pool"}, by)["id"] if pool else None
        lane_ids = [post(f"{workflow_url}/lanes", {"name": name, "pool_id": pool_id}, by)["id"] for name in lanes]
        stage_ids = [post(f"{workflow_url}/stages", {"name": name}, by)["id"] for name in stages]
        return [
            post(f"{workflow_url}/steps", {
                "name": name, "step_type": step_type, "lane_id": None if lane is None else lane_ids[lane],
                "stage_id": stage_ids[stage] if stage is not None else None, **(extra[0] if extra else {}),
            }, by)
            for name, step_type, lane, stage, *extra in (
                (*step, None) if len(step) == 3 else step for step in steps
            )
        ]

    # The type list: the organisation's seeded types and one the project adds for itself.
    post(f"{base}/workflow-types", {
        "name": "Field operation", "definition": "A task done at the site of the asset, with a crew and equipment.",
    })
    type_ids = {
        entry["name"]: entry["id"]
        for entry in web.get(f"{base}/workflow-types", headers=headers, timeout=30).json()
    }
    org_type_ids = {
        entry["name"]: entry["id"]
        for entry in web.get(f"{org_base}/workflow-types", headers=headers, timeout=30).json()
    }

    # A rule that applies to Data flow workflows only: each should trace to a requirement.
    enable_module(headers, org_id, "traceability")
    post(f"{BASE}/projects/{project_id}/modules/traceability/rules", {
        "name": "Data flow workflows trace to a requirement",
        "description": "A workflow that moves data names the requirement it carries out.",
        "source_type": "workflow", "source_subtype": "Data flow", "level": "informational",
        "requires": {"op": "link", "targets": [{"artefact_type": "requirement"}]},
    })

    current = post(f"{base}/workflows", {
        "title": "Inspect a wind turbine", "workflow_type_id": type_ids["Field operation"],
        "purpose": "Record the condition of a turbine's blades without climbing it.",
        "description": "The **pilot** flies a fixed pattern and the *analyst* reviews the pictures the next day.",
        "default_failure_description": "Stop the work, make the aircraft safe and **plan the flight again**.",
        "lane_label": "name_and_actor",
    })
    set_review_date(headers, f"projects/{project_id}", "workflow", current["id"], (date.today() + timedelta(days=120)).isoformat())
    steps = outline(
        base, current["id"], ("Pilot", "Analyst"),
        (
            ("Request the inspection", "event", 0, 0), ("Plan the flight", "user_task", None),
            ("Fly the pattern", "manual_task", None, 1),
            ("Transfer the pictures from the memory card", "manual_task", None),
            ("Wait for the next working day", "event", None, None, {"trigger": "timer", "trigger_detail": "Next working day"}),
            ("Review the pictures", "user_task", 1, 2), ("Report sent", "event", None),
        ),
        pool="Inspection team", stages=("Book", "Inspect", "Report"),
    )
    # The service blueprint view: the standard areas, with the Pilot lane in the customer band and the Analyst lane backstage.
    areas = {area["name"]: area["id"] for area in post(f"{base}/workflows/{current['id']}/areas/standard", {})}
    seeded_lanes = web.get(f"{base}/workflows/{current['id']}", headers=headers, timeout=30)
    seeded_lanes.raise_for_status()
    for lane in seeded_lanes.json()["content"]["lanes"]:
        area = {"Pilot": "Customer actions", "Analyst": "Backstage actions"}.get(lane["name"])
        if area is not None:
            web.put(
                f"{base}/workflows/{current['id']}/lanes/{lane['id']}", json={"area_id": areas[area]}, headers=headers, timeout=30,
            ).raise_for_status()
    children = [
        post(f"{base}/workflows/{current['id']}/steps", {
            "name": name, "step_type": "user_task", "parent_step_id": steps[5]["id"],
        })
        for name in ("Check each blade", "Mark the damage")
    ]
    proposed = post(f"{base}/workflows", {
        "title": "Inspect a wind turbine with automatic upload", "workflow_type_id": type_ids["Data flow"],
        "purpose": "Give the analyst the pictures during the flight.", "connection_routing": "separate",
    })
    proposed_steps = outline(
        base, proposed["id"], ("Pilot", "Analyst"),
        (
            ("Request the inspection", "event", 0), ("Fly the pattern", "manual_task", None),
            ("Upload the pictures during the flight", "service_task", None), ("Review the pictures", "user_task", 1),
            ("Report sent", "event", None),
        ),
    )
    shared = post(f"{org_base}/workflows", {
        "title": "Report an airworthiness occurrence", "workflow_type_id": org_type_ids["People and systems"],
        "purpose": "Tell the authority about an occurrence within the required time.",
        "default_failure_description": "Telephone the safety manager.",
    })
    outline(
        org_base, shared["id"], ("Reporter",),
        (("Occurrence noticed", "event", 0), ("Record the occurrence", "user_task", None), ("Notified", "event", None)),
    )

    link_types = {
        row["forward_name"]: row["id"]
        for row in web.get(f"{BASE}/orgs/{org_id}/link-types", headers=headers, timeout=30).json()
    }
    copy_step = steps[3]
    described = web.get(f"{base}/steps/{copy_step['id']}", headers=headers, timeout=30)
    described.raise_for_status()
    web.put(
        f"{base}/steps/{copy_step['id']}", headers=headers, timeout=30,
        json={
            "row_version": described.json()["row_version"],
            "description": "The pilot copies the pictures from the **memory card** to a laptop after landing.",
        },
    ).raise_for_status()
    post(f"{base}/workflows/{current['id']}/flows", {
        "source_step_id": steps[5]["id"], "target_step_id": steps[2]["id"], "flow_kind": "failure",
        "label": "Pictures unusable",
    })
    create_artefact_link(
        headers, project_id, "pain_point", pain_point_id, link_type_id=link_types["Occurs at"],
        other_type="workflow_step", other_id=copy_step["id"],
    )
    create_artefact_link(
        headers, project_id, "requirement", requirement_id, link_type_id=link_types["Changes"],
        other_type="workflow_step", other_id=copy_step["id"],
    )
    tag_record(headers, project_id, "workflow_step", copy_step["id"], ["Fail point"])
    tag_record(headers, project_id, "workflow_step", children[1]["id"], ["Moment of truth"])
    post(
        f"{BASE}/projects/{project_id}/artefacts/workflow_step/{copy_step['id']}/comments",
        {"body": "Cards are the usual cause of a late report."},
    )
    uploaded = web.post(
        f"{base}/workflows/{current['id']}/files",
        files={"file": ("workshop-notes.txt", b"Notes from the field team workshop.", "text/plain")}, headers=headers,
        timeout=30,
    )
    uploaded.raise_for_status()

    handled = web.get(f"{base}/workflows/{current['id']}", headers=headers, timeout=30)
    handled.raise_for_status()
    web.put(
        f"{base}/workflows/{current['id']}", headers=headers, timeout=30,
        json={"row_version": handled.json()["row_version"], "default_failure_step_id": steps[1]["id"]},
    ).raise_for_status()

    def name_actors(root: str, workflow_id: str, wanted: tuple[tuple[str, str], ...]) -> None:
        """Names the actor of each lane in `wanted`, as `(lane name, record type)`."""
        options = web.get(f"{root}/workflows/{workflow_id}/actor-options", headers=headers, timeout=30)
        options.raise_for_status()
        shown = web.get(f"{root}/workflows/{workflow_id}", headers=headers, timeout=30)
        shown.raise_for_status()
        for lane_name, record_type in wanted:
            lane = next(lane for lane in shown.json()["content"]["lanes"] if lane["name"] == lane_name)
            record = next(record for record in options.json()["records"] if record["type"] == record_type)
            web.put(
                f"{root}/workflows/{workflow_id}/lanes/{lane['id']}/actor", headers=headers,
                json={"actor": {"type": record["type"], "id": record["id"]}}, timeout=30,
            ).raise_for_status()

    name_actors(base, current["id"], (("Pilot", "persona"), ("Analyst", "stakeholder_group")))
    name_actors(org_base, shared["id"], (("Reporter", "persona"),))

    def move(root: str, workflow_id: str, to: str, by: dict, comment: str = "") -> None:
        """Moves a workflow to `to` through the transition endpoint, as `by`."""
        found = web.get(f"{root}/workflows/{workflow_id}", headers=by, timeout=30)
        found.raise_for_status()
        post(
            f"{root}/workflows/{workflow_id}/transition",
            {"to": to, "row_version": found.json()["row_version"], "comment": comment}, by,
        )

    move(org_base, shared["id"], "under_review", headers)
    move(org_base, shared["id"], "approved", headers)
    # From here the project's workflows need an approver other than their creator. The seed uses the real transitions
    # with two people, so each approval is recorded as one and none is a self-approval.
    for role in ("workflow_author", "workflow_approver"):
        web.post(
            f"{BASE}/projects/{project_id}/members/{colleague_user_id}/module-roles",
            json={"module_key": "workflow_capture", "role_key": role}, headers=headers, timeout=30,
        ).raise_for_status()
    require_separate_approver(headers, project_id, "workflow")
    # A role that may approve only workflows of one type, held by the colleague on this project.
    web.post(
        f"{BASE}/orgs/{org_id}/custom-roles", headers=headers, timeout=30,
        json={
            "name": "Data flow approver", "description": "Approves workflows of the Data flow type only.", "scope": "project",
            "permissions": ["workflow:approve_baseline:Data flow"],
        },
    ).raise_for_status()
    grant_custom_role(headers, org_id, "Data flow approver", colleague_user_id, project_id)
    move(base, current["id"], "under_review", headers, "Ready for the flight safety review.")
    move(base, current["id"], "approved", colleague_headers, "Checked against the flight manual.")
    post(f"{base}/workflows/{proposed['id']}/steps", {
        "name": "Report any occurrence", "called_workflow_id": shared["id"], "after_step_id": proposed_steps[3]["id"],
    })
    # The draft with the automatic upload is meant to replace the current workflow once it is approved.
    post(f"{base}/workflows/{proposed['id']}/supersede", {"replaced_workflow_id": current["id"]})
    published = web.get(f"{base}/workflows/{current['id']}", headers=headers, timeout=30)
    published.raise_for_status()
    post(f"{base}/workflows/{current['id']}/publish", {
        "source": "approved", "mode": "new", "row_version": published.json()["row_version"],
    })
    web.put(f"{base}/review-settings", headers=headers, timeout=30, json={"review_guard": True}).raise_for_status()
    # An approved workflow is read-only, so the change to it is made in a revision that is started first.
    approved = web.get(f"{base}/workflows/{current['id']}", headers=headers, timeout=30)
    approved.raise_for_status()
    post(f"{base}/workflows/{current['id']}/start-revision", {"row_version": approved.json()["row_version"]})
    planned = web.get(f"{base}/steps/{steps[1]['id']}", headers=headers, timeout=30)
    planned.raise_for_status()
    web.put(
        f"{base}/steps/{steps[1]['id']}", headers=headers, timeout=30,
        json={"row_version": planned.json()["row_version"], "name": "Plan the flight and check the weather"},
    ).raise_for_status()
    # A second approved workflow, written by the colleague and approved by the project manager, with no revision.
    lost_link = post(f"{base}/workflows", {
        "title": "Respond to a lost control link", "workflow_type_id": type_ids["User interaction"],
        "purpose": "Bring the aircraft home safely when the pilot loses the control link.",
        "description": "The **pilot** waits for the link to return, then flies the stored return route.",
        "default_failure_description": "Stop the flight and **land at the nearest safe site**.",
    }, colleague_headers)
    lost_link_steps = outline(
        base, lost_link["id"], ("Pilot",),
        (
            ("Control link lost", "event", 0), ("Hold position", "manual_task", None),
            ("Fly the stored return route", "manual_task", None), ("Aircraft landed", "event", None),
        ),
        by=colleague_headers,
    )
    move(base, lost_link["id"], "under_review", colleague_headers, "Follows the lost link procedure of the flight manual.")
    move(base, lost_link["id"], "approved", headers, "Reviewed with the safety manager.")
    own_steps = len(steps) + len(children) + len(proposed_steps) + len(lost_link_steps) + 1
    return {"workflows": 3, "organization_workflows": 2, "steps": own_steps}


def seed_late_records(ctx: SeedContext) -> None:
    """Seeds the workflow capture module's own records in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    demo_engineer = ctx.demo_engineer
    drone = ctx.drone
    drone_reqs = ctx.drone_reqs
    h_pm = ctx.h_pm
    org = ctx.org
    pp_accepted = ctx.pp_accepted

    print("Seeding Workflow Capture — enabling the module, then a current and a proposed Falcon-3 inspection workflow,"
          " an organisation workflow and a published copy...")
    workflow_counts = seed_workflows(
        h_pm, org["id"], drone["id"], pp_accepted["id"], next(iter(drone_reqs.values()))["id"],
        colleague_headers=h(login("demo.engineer@example.com", ctx.password)), colleague_user_id=demo_engineer["user_id"],
    )

    ctx.workflow_counts = workflow_counts


def seed_summary(ctx: SeedContext) -> None:
    """Seeds the workflow capture module's summary lines in the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    workflow_counts = ctx.workflow_counts

    print(f"  Workflow Capture (enabled org-wide): {workflow_counts['workflows']} workflows on Falcon-3 (a current turbine"
          f" inspection, a draft variant with automatic upload, and a lost control link procedure) with"
          f" {workflow_counts['steps']} steps in lanes, and"
          f" {workflow_counts['organization_workflows']} organisation workflows; one step links to a Pain Point and a"
          f" requirement, and lanes name Personas, a Stakeholder group and an architecture element as actors")
    print("    Falcon-3 requires approval of workflows by someone other than their creator (Priya holds the Workflow Author"
          " and Approver roles): 'Respond to a lost control link' is Approved with no revision; 'Inspect a wind"
          " turbine' was approved by Priya and has a revision pending (a draft over the approved version); the"
          " variant is a draft")
