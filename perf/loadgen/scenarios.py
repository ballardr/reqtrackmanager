"""
Module: loadgen.scenarios

The Locust user classes, one per scenario, that drive the application's HTTP API.

Responsibilities:
- Define what each simulated person does (browse, search, edit, export, report, bundle, attachment, the other record
  types and the links between them) against the generated dataset, addressing records through the dataset manifest
  rather than listing first.
- Name every request after its endpoint template, not its URL, so statistics aggregate per endpoint.

Design decisions:
- Authentication happens once per simulated person before the run (`run.py`), never in a task, so the numbers
  measure the API and not bcrypt (login is deliberately slow).
- A search answered `429` is recorded as a failure with the message `throttled`; the summary reports those apart
  from real failures, because the per-person search limit working as built is not an application fault.
- A scenario that creates data names it with a run-unique suffix, so repeated and concurrent runs never collide.
- `SCENARIOS` is the single registry; `perf/lib/catalog.py` (host side) lists the same names and a test keeps the
  two in step.

Dependencies: locust, gevent.
"""

from __future__ import annotations

import csv
import io
import random
import time
import uuid

import gevent
from gevent.lock import Semaphore
from locust import HttpUser, constant, constant_throughput, task

SEARCH_WORDS = ("controller", "sensor", "interface", "recover", "audit", "gateway", "firmware", "operator", "latency", "backup")
TAG_WORDS = ("safety", "security", "performance", "usability", "regulatory")
ATTACHMENT_BYTES = 256 * 1024
LONG_TIMEOUT = 600

#: The figures of the built-in overview layout (`services/overview_widgets.py`'s `default_layout`), one reference per widget.
OVERVIEW_SPECS = [
    {"id": widget_id, "metric": metric, "params": {}}
    for widget_id, metric in (
        ("percent-complete", "requirement_completed_percent"), ("file-count", "file_count"),
        ("cr-proposed", "change_requests_proposed"), ("cr-approved", "change_requests_approved"),
        ("cr-rejected", "change_requests_rejected"), ("requirements-by-status", "requirements_by_status"),
        ("change-requests", "change_requests_by_outcome"), ("stage-progress", "stage_progress"), ("record-totals", "records_by_type"),
    )
]
CAPACITY_TIMEOUT = 30
#: The failure message of a request the server throttled on purpose; `run.py` reports these apart from failures.
THROTTLED = "throttled"


def _linked(artefact_type: str, direction: str = "outgoing", **extra) -> dict:
    """A rule's link requirement: at least one link to a record of `artefact_type`."""
    return {"op": "link", "direction": direction, "targets": [{"artefact_type": artefact_type}], **extra}


#: The rules the traceability scenarios add to each project they act on, beside the dataset's own rule.
_PERF_RULES = (
    {"name": "Perf actions verify requirements", "source_type": "requirement", "level": "required",
     "requires": _linked("requirement_action", "incoming", link_types={"mode": "untyped"})},
    {"name": "Perf requirements have context", "source_type": "requirement", "level": "warning",
     "requires": {"op": "any", "children": [_linked("decision"), _linked("pain_point"), _linked("requirement", "incoming")]}},
    {"name": "Perf risks trace to requirements", "source_type": "risk", "level": "warning", "requires": _linked("requirement")},
)


def _column(artefact_type: str) -> dict:
    """A matrix column reached from the one before by a link of any type, in either direction."""
    return {"targets": [{"artefact_type": artefact_type}], "direction": "either"}


#: The matrices the traceability scenarios add: depth (paths multiply), several record types, a grid and one level.
_PERF_MATRICES = {
    "Perf chain": {"rows": {"artefact_type": "requirement"}, "levels": [_column("requirement")] * 3},
    "Perf across types": {"rows": {"artefact_type": "requirement"}, "levels": [_column("decision"), _column("risk"), _column("requirement")]},
    "Perf grid": {"rows": {"artefact_type": "requirement"}, "levels": [_column("persona")]},
    "Perf one level": {"rows": {"artefact_type": "requirement"}, "levels": [_column("requirement")]},
}

_SETUP: dict[str, dict] = {}
_SETUP_LOCK = Semaphore()


class PerfUser(HttpUser):
    """Shared behaviour: a signed-in persona acting on one project of the dataset.

    Attributes:
        abstract: Not a runnable scenario itself.
    """

    abstract = True
    wait_time = constant_throughput(2)

    def on_start(self) -> None:
        """Picks a persona and a project from the manifest and installs the persona's token."""
        shared = self.environment.shared
        self.persona = shared.next_persona(admin=self.needs_admin, tenant=self.tenant)
        self.client.headers["Authorization"] = f"Bearer {self.persona['token']}"
        self.project = shared.pick_project(self.persona, nested_root=self.needs_nested_root, governed=self.prefers_governed)
        self.created: list[str] = []

    needs_admin = False
    needs_nested_root = False
    #: Act in a project the run's governance policy reaches, where there is one.
    prefers_governed = False
    #: The position of the organisation this person belongs to, or None for any of them.
    tenant: int | None = None
    #: People of another organisation who work at the same time, as many as this scenario's own.
    neighbour: type[PerfUser] | None = None

    @property
    def base(self) -> str:
        """The project's API prefix."""
        return f"/api/v1/projects/{self.project['id']}"

    def requirement_id(self) -> str:
        """A sampled requirement of the project."""
        return random.choice(self.project["requirement_sample"])

    def hub_id(self) -> str:
        """A heavily linked requirement of the project (a random one if the project has no links)."""
        return random.choice(self.project["hubs"] or self.project["requirement_sample"])

    def get(self, path: str, name: str, **kwargs):
        """GET with the endpoint template as the statistics name."""
        return self.client.get(path, name=name, **kwargs)

    def bundle_file(self, exports: str, name: str) -> bytes:
        """Asks for a project or organisation export and waits for its file, the way the page does.

        A large export is prepared in the background. `name` (the statistics name) then carries the time from the request to
        the downloaded file, and the requests that wait for it are reported apart; a small one carries its direct download.

        Args:
            exports: The address the export is asked at (`POST .../exports`).
            name: The statistics name.

        Returns:
            The file, empty when the request, the preparation or the download failed.
        """
        started = time.monotonic()
        with self.client.post(exports, name=f"{name} asked", timeout=LONG_TIMEOUT, catch_response=True) as asked:
            if asked.status_code == 429:
                asked.failure(THROTTLED)
            if asked.status_code != 200:
                return b""
        answer = asked.json()
        run = answer["run"]
        if run is None:
            return self.get(answer["download_path"], name, timeout=LONG_TIMEOUT).content or b""
        while run["status"] in ("queued", "running") and time.monotonic() - started < LONG_TIMEOUT:
            gevent.sleep(1)
            response = self.get(f"/api/v1/report-runs/{run['id']}", f"{name} waiting")
            if response.status_code == 200:
                run = response.json()
        ready = run["status"] == "ready"
        content = self.get(f"/api/v1/report-runs/{run['id']}/download", f"{name} file", timeout=LONG_TIMEOUT).content if ready else b""
        self.environment.events.request.fire(
            request_type="GET", name=self.reported_name(name), response_time=(time.monotonic() - started) * 1000,
            response_length=len(content or b""), exception=None if ready else RuntimeError(f"export {run['status']}"), context={},
        )
        # The next request of the same person would be given this file again.
        self.client.delete(f"/api/v1/report-runs/{run['id']}", name=f"{name} deleted")
        return content or b""

    def reported_name(self, name: str) -> str:
        """The statistics name of a figure this scenario measures itself."""
        return name

    def overview(self, query: str, label: str, **kwargs) -> None:
        """Loads the project overview the way the page does: the layout, then every built-in widget's figure in one
        batched request (`routers/overview_widgets.py`)."""
        self.get(f"{self.base}/overview-layout", f"GET /projects/{{id}}/overview-layout {label}", **kwargs)
        self.client.post(
            f"{self.base}/overview-metrics{query}", json={"metrics": OVERVIEW_SPECS},
            name=f"POST /projects/{{id}}/overview-metrics {label}", **kwargs,
        )

    def typed(self, exclude: tuple = ("requirement",)) -> list[str]:
        """Record types this project has sampled records of (the manifest's `record_types`), except `exclude`."""
        samples = self.project.get("type_samples", {})
        return [t for t in self.environment.shared.record_types if samples.get(t) and t not in exclude]

    def linkable(self, exclude: tuple = ()) -> list[str]:
        """`typed` without the types that take no links."""
        return [t for t in self.typed(exclude) if self.environment.shared.record_types[t].get("linkable", True)]

    def record_of(self, artefact_type: str) -> str:
        """A sampled record of the type."""
        return random.choice(self.project["type_samples"][artefact_type])

    def hub_of(self, artefact_type: str) -> str:
        """One of the project's most-linked records of the type (a sampled one if none is recorded)."""
        return random.choice(self.project.get("type_hubs", {}).get(artefact_type) or self.project["type_samples"][artefact_type])

    def list_path(self, artefact_type: str) -> str:
        """The type's project list endpoint."""
        return f"{self.base}/{self.environment.shared.record_types[artefact_type]['list_path']}"


class Browse(PerfUser):
    """Reading a project the way the screens do: lists, a record, its links, comments, activity, the dashboard."""

    @task(5)
    def projects(self) -> None:
        self.get("/api/v1/projects", "GET /projects")

    @task(10)
    def requirements_page(self) -> None:
        offset = random.randrange(0, max(1, self.project["requirements"] - 50))
        self.get(f"{self.base}/requirements?limit=50&offset={offset}", "GET /projects/{id}/requirements (page of 50)")

    @task(10)
    def requirement(self) -> None:
        self.get(f"{self.base}/requirements/{self.requirement_id()}", "GET /projects/{id}/requirements/{id}")

    @task(5)
    def links(self) -> None:
        self.get(f"{self.base}/requirements/{self.requirement_id()}/links", "GET /requirements/{id}/links")

    @task(5)
    def comments(self) -> None:
        self.get(f"{self.base}/requirements/{self.requirement_id()}/comments", "GET /requirements/{id}/comments")

    @task(3)
    def activity(self) -> None:
        self.get(f"{self.base}/artefacts/requirement/{self.requirement_id()}/activity?limit=25", "GET /artefacts/{type}/{id}/activity")

    @task(3)
    def dashboard(self) -> None:
        self.overview("", "(dashboard)")

    @task(2)
    def tag_usage(self) -> None:
        self.get(f"{self.base}/tags/usage", "GET /projects/{id}/tags/usage")


class ListUnpaged(PerfUser):
    """The default requirement list, which returns every requirement in the project."""

    wait_time = constant(1)

    @task
    def unpaged(self) -> None:
        self.get(f"{self.base}/requirements", "GET /projects/{id}/requirements (unpaged)", timeout=LONG_TIMEOUT)


class ListFiltered(PerfUser):
    """Filter and sort combinations a person uses on the list."""

    @task(3)
    def by_status_sorted(self) -> None:
        self.get(f"{self.base}/requirements?status=approved&sort=name&order=desc&limit=50", "GET requirements (status + sort, page)")

    @task(3)
    def by_tag(self) -> None:
        self.get(f"{self.base}/requirements?tag={random.choice(TAG_WORDS)}&limit=50", "GET requirements (tag, page)")

    @task(3)
    def by_text(self) -> None:
        self.get(f"{self.base}/requirements?search={random.choice(SEARCH_WORDS)}&limit=50", "GET requirements (text search, page)")

    @task(1)
    def with_comments(self) -> None:
        self.get(f"{self.base}/requirements?has_comments=true&sort=created_at&limit=50", "GET requirements (has comments, page)")


class Search(PerfUser):
    """The global search, in one project and across every project the person can open."""

    wait_time = constant_throughput(0.5)

    def _search(self, body: dict, name: str) -> None:
        with self.client.post("/api/v1/search", json=body, name=name, catch_response=True) as response:
            if response.status_code == 429:
                response.failure(THROTTLED)
            elif response.status_code >= 400:
                response.failure(f"{response.status_code}")

    @task(3)
    def in_project(self) -> None:
        self._search({"q": random.choice(SEARCH_WORDS), "scope": "project", "project_id": self.project["id"], "limit": 25}, "POST /search (project)")

    @task(1)
    def everywhere(self) -> None:
        self._search({"q": random.choice(SEARCH_WORDS), "scope": "all", "limit": 25}, "POST /search (all projects)")


class Links(PerfUser):
    """The links finder and trace around a hub record: cost depends on degree, not on row count."""

    @task(3)
    def graph(self) -> None:
        self.get(f"{self.base}/artefacts/requirement/{self.hub_id()}/link-graph", "GET /artefacts/{type}/{id}/link-graph (hub)")

    @task(2)
    def hub_links(self) -> None:
        self.get(f"{self.base}/requirements/{self.hub_id()}/links", "GET /requirements/{id}/links (hub)")

    @task(2)
    def candidates(self) -> None:
        self.get(
            f"{self.base}/artefacts/requirement/{self.requirement_id()}/link-candidates?other_type=requirement&q={random.choice(SEARCH_WORDS)}",
            "GET /artefacts/{type}/{id}/link-candidates",
        )


class Edit(PerfUser):
    """Creating and changing records: counter allocation, a new version, the audit event, tags, comments, actions."""

    wait_time = constant_throughput(1)

    def _owner(self) -> dict:
        return {"type": "user", "id": self.persona["user_id"]}

    @task(3)
    def create(self) -> None:
        suffix = uuid.uuid4().hex[:8]
        with self.client.post(
            f"{self.base}/requirements", name="POST /projects/{id}/requirements (create)", catch_response=True,
            json={"name": f"Perf created {suffix}", "reasoning": "Created by the load generator.", "component_id": self.project["component_id"],
                  "category_id": self.project["category_id"], "keywords": [random.choice(TAG_WORDS)]},
        ) as response:
            if response.status_code == 201:
                self.created.append(response.json()["id"])
            else:
                response.failure(f"{response.status_code}: {response.text[:120]}")

    @task(4)
    def update(self) -> None:
        if not self.created:
            return
        requirement_id = random.choice(self.created)
        self.client.put(
            f"{self.base}/requirements/{requirement_id}", name="PUT /projects/{id}/requirements/{id} (edit)",
            json={"name": f"Perf edited {uuid.uuid4().hex[:6]}", "reasoning": "Edited.", "component_id": self.project["component_id"],
                  "category_id": self.project["category_id"], "owner": self._owner(), "change_note": "Load test edit."},
        )

    @task(2)
    def comment(self) -> None:
        target = random.choice(self.created) if self.created else self.requirement_id()
        self.client.post(f"{self.base}/requirements/{target}/comments", json={"body": "A comment from the load generator."},
                         name="POST /requirements/{id}/comments")

    @task(1)
    def action(self) -> None:
        if not self.created or not self.project.get("action_type_id"):
            return
        self.client.post(
            f"{self.base}/requirements/{random.choice(self.created)}/actions/create-and-link", name="POST /requirements/{id}/actions/create-and-link",
            json={"title": "Perf action", "description": "Created by the load generator.", "action_type_id": self.project["action_type_id"]},
        )


class WriteSteps(PerfUser):
    """Records taken through their write steps one request at a time, as a person or a client loading records does:
    a decision is created, tagged, proposed for review and approved; a requirement created, edited, tagged, approved and
    completed; a change request created, submitted and decided (which notifies the project's members)."""

    needs_admin = True
    wait_time = constant_throughput(1)

    def on_start(self) -> None:
        """Reads the decision type new decisions take: one no governance policy of the profiles asks anything of, so the same
        steps succeed with and without a policy in force."""
        super().on_start()
        types = self.client.get(f"{self.base}/modules/decisions/decision-types", name="setup: read").json()
        self.decision_type = next(t["id"] for t in types if t["name"] not in ("Architecture", "Product"))

    def _step(self, method: str, path: str, name: str, **kwargs) -> dict | None:
        """One write; the response body, or `None` (recorded as a failure) when it is refused."""
        with self.client.request(method, path, name=name, catch_response=True, timeout=LONG_TIMEOUT, **kwargs) as response:
            if response.status_code >= 300:
                response.failure(f"{response.status_code}: {response.text[:120]}")
                return None
            return response.json() if response.content else {}

    def _tag(self, artefact_type: str, record_id: str) -> None:
        self._step("PUT", f"{self.base}/artefacts/{artefact_type}/{record_id}/tags", f"PUT /artefacts/{artefact_type}/{{id}}/tags (write step)",
                   json={"tags": [random.choice(TAG_WORDS)]})

    @task(3)
    def decision(self) -> None:
        url = f"{self.base}/modules/decisions"
        made = self._step("POST", url, "POST /decisions (create)", json={
            "title": f"Perf decision {uuid.uuid4().hex[:8]}", "decision_statement": "Decided by the load generator.",
            "decision_type_id": self.decision_type, "rationale": "Measured.",
        })
        if made is None:
            return
        self._tag("decision", made["id"])
        for step, body in (("submit-for-review", None), ("approve", {"comment": "Load test."})):
            if self._step("POST", f"{url}/{made['id']}/{step}", f"POST /decisions/{{id}}/{step}", json=body) is None:
                return

    def _requirement_body(self) -> dict:
        return {"name": f"Perf stepped {uuid.uuid4().hex[:8]}", "reasoning": "Created by the load generator.",
                "component_id": self.project["component_id"], "category_id": self.project["category_id"]}

    @task(2)
    def requirement(self) -> None:
        url = f"{self.base}/requirements"
        made = self._step("POST", url, "POST /projects/{id}/requirements (create)", json=self._requirement_body())
        if made is None:
            return
        owner = {"type": "user", "id": self.persona["user_id"]}
        self._step("PUT", f"{url}/{made['id']}", "PUT /projects/{id}/requirements/{id} (edit)",
                   json={**self._requirement_body(), "owner": owner, "change_note": "Load test edit."})
        self._tag("requirement", made["id"])
        if self._step("POST", f"{url}/{made['id']}/approve", "POST /requirements/{id}/approve") is not None:
            self._step("POST", f"{url}/{made['id']}/complete", "POST /requirements/{id}/complete")

    @task(1)
    def change_request(self) -> None:
        url = f"{self.base}/change-requests"
        made = self._step("POST", url, "POST /change-requests (create)", json={
            "kind": "new_requirement", "proposed_name": f"Perf change {uuid.uuid4().hex[:8]}", "reason": "Load test.",
            "proposed_component_id": self.project["component_id"], "proposed_category_id": self.project["category_id"],
        })
        if made is None or self._step("POST", f"{url}/{made['id']}/submit", "POST /change-requests/{id}/submit") is None:
            return
        self._step("POST", f"{url}/{made['id']}/decide", "POST /change-requests/{id}/decide", json={"approve": True, "comment": "Load test."})


class ExportCsv(PerfUser):
    """The list as a CSV (the file the list's Export button downloads)."""

    needs_admin = True
    wait_time = constant(1)

    @task
    def export(self) -> None:
        self.get(f"{self.base}/records/requirement/export", "GET /records/requirement/export (csv)", timeout=LONG_TIMEOUT)


#: The import accepts at most this many data rows and bytes (413 above; `services/record_tables.py`): a larger export is cut to fit.
IMPORT_CAP_ROWS = 4000
IMPORT_CAP_BYTES = 4 * 1024 * 1024


def _within_import_cap(data: bytes) -> bytes:
    """The first rows of an exported CSV that the import accepts, so a project larger than the cap still measures its preview.

    Args:
        data: The exported CSV (UTF-8, quoted multi-line cells allowed).

    Returns:
        `data` unchanged when it fits, else the header and as many leading rows as fit the row and byte caps.
    """
    if len(data) <= IMPORT_CAP_BYTES and data.count(b"\n") <= IMPORT_CAP_ROWS:
        return data
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    for row in rows[: IMPORT_CAP_ROWS + 1]:
        writer.writerow(row)
        if out.tell() > IMPORT_CAP_BYTES:
            break
    return out.getvalue().encode("utf-8")


class ImportPreview(PerfUser):
    """Previewing a CSV import of the project's own export (every row an update, validated and rolled back)."""

    needs_admin = True
    wait_time = constant(1)

    def on_start(self) -> None:
        super().on_start()
        self.csv = _within_import_cap(self.client.get(f"{self.base}/records/requirement/export", name="setup: export", timeout=LONG_TIMEOUT).content)

    @task
    def preview(self) -> None:
        self.client.post(
            f"{self.base}/records/requirement/import?dry_run=true", files={"file": ("requirements.csv", self.csv, "text/csv")},
            name="POST /records/requirement/import (preview)", timeout=LONG_TIMEOUT,
        )


class _Report(PerfUser):
    """A generated report document."""

    needs_admin = True
    wait_time = constant(1)
    format = "pdf"

    @task
    def report(self) -> None:
        self.client.post(f"{self.base}/reports", json={"format": self.format}, name=f"POST /projects/{{id}}/reports ({self.format})", timeout=LONG_TIMEOUT)


class ReportPdf(_Report):
    """A PDF report (peak memory is the risk)."""

    format = "pdf"


class ReportDocx(_Report):
    """A Word report."""

    format = "docx"


class BundleExport(PerfUser):
    """The full project export (structure and history) as a zip."""

    needs_admin = True
    wait_time = constant(1)

    @task
    def export(self) -> None:
        self.bundle_file(f"{self.base}/exports", "GET /projects/{id}/export (bundle)")


class BundleImport(PerfUser):
    """Importing a project bundle into a new project (grows the data: each run adds a copy)."""

    needs_admin = True
    wait_time = constant(1)

    def on_start(self) -> None:
        super().on_start()
        self.bundle = self.bundle_file(f"{self.base}/exports", "setup: export")

    @task
    def import_bundle(self) -> None:
        self.client.post(
            "/api/v1/projects/import", data={"organization_id": self.project["organization_id"], "name": f"Perf import {uuid.uuid4().hex[:8]}"},
            files={"file": ("bundle.zip", self.bundle, "application/zip")}, name="POST /projects/import (bundle)", timeout=LONG_TIMEOUT,
        )


class Attachment(PerfUser):
    """Uploading a file to a requirement."""

    wait_time = constant_throughput(0.5)

    def on_start(self) -> None:
        super().on_start()
        self.payload = random.Random(1).randbytes(ATTACHMENT_BYTES)
        # A direct attachment is refused (409) once a requirement is approved, and about half the generated ones are:
        # upload to a draft this user creates, so the scenario measures the upload and not the refusal.
        response = self.client.post(
            f"{self.base}/requirements", name="setup: create draft",
            json={"name": f"Perf attachments {uuid.uuid4().hex[:8]}", "reasoning": "Holds the load generator's uploads.",
                  "component_id": self.project["component_id"], "category_id": self.project["category_id"]},
        )
        self.draft_id = response.json()["id"]

    @task
    def upload(self) -> None:
        self.client.post(
            f"{self.base}/requirements/{self.draft_id}/files", files={"file": (f"perf-{uuid.uuid4().hex[:6]}.bin", io.BytesIO(self.payload), "application/octet-stream")},
            name="POST /requirements/{id}/files (256 KB)", timeout=LONG_TIMEOUT,
        )


class ProjectScope(PerfUser):
    """A parent project's widened list and dashboard, which read every descendant's records."""

    needs_nested_root = True
    wait_time = constant_throughput(0.5)

    @task(2)
    def widened_list(self) -> None:
        self.get(f"{self.base}/requirements?project_scope=children&limit=50", "GET requirements (project_scope=children, page)", timeout=LONG_TIMEOUT)

    @task(1)
    def widened_dashboard(self) -> None:
        self.overview("?project_scope=children", "(project_scope=children)", timeout=LONG_TIMEOUT)


class _TypeReads(PerfUser):
    """Reading each record type the way its screens do: the list, a record, its comment thread. The lists are the
    unpaged defaults, so a type whose list reads the whole project shows as cost growing with the data."""

    abstract = True

    @task(6)
    def type_list(self) -> None:
        types = self.typed()
        if types:
            t = random.choice(types)
            self.get(self.list_path(t), f"GET {t} (list)", timeout=LONG_TIMEOUT)

    @task(6)
    def type_record(self) -> None:
        types = [t for t in self.typed() if self.environment.shared.record_types[t]["has_detail"]]
        if types:
            t = random.choice(types)
            self.get(f"{self.list_path(t)}/{self.record_of(t)}", f"GET {t} (record)")

    @task(3)
    def type_comments(self) -> None:
        types = [t for t in self.typed() if self.environment.shared.record_types[t]["has_comments"]]
        if types:
            t = random.choice(types)
            shared = self.environment.shared.record_types[t]["shared_comments"]
            root = f"{self.base}/artefacts/{t}" if shared else self.list_path(t)
            self.get(f"{root}/{self.record_of(t)}/comments", f"GET {t} (comments)")


class ListsByType(_TypeReads):
    """Every record type's list, a record and its comments, equally weighted across the types the dataset holds."""


class GovernanceHealth(PerfUser):
    """Reading a project's governance health computed on demand (the default mode), which counts every governed type and
    runs the enabled baseline checks as the caller, and its settings. The figure that sets the guidance in the health
    settings (`ON_DEMAND_GUIDANCE_RECORDS`) is where this request leaves the list budget."""

    wait_time = constant_throughput(1)

    @task(4)
    def health(self) -> None:
        self.get(f"{self.base}/modules/traceability/health", "GET /projects/{id}/modules/traceability/health (on demand)", timeout=LONG_TIMEOUT)

    @task(1)
    def settings(self) -> None:
        self.get(f"{self.base}/modules/traceability/health/settings", "GET /projects/{id}/modules/traceability/health/settings")


class _Traceability(PerfUser):
    """The shared setup of the traceability and governance scenarios: an organisation administrator and, once per
    project, the rules, matrices and baseline policy the reads are measured against, written through the public API.

    The setup is idempotent by name, so scenarios run one after another against one dataset share it.
    """

    abstract = True
    needs_admin = True
    wait_time = constant_throughput(1)

    def on_start(self) -> None:
        super().on_start()
        try:
            with _SETUP_LOCK:
                if self.project["id"] not in _SETUP:
                    _SETUP[self.project["id"]] = self._configure()
            self.setup = _SETUP[self.project["id"]]
            self.prepare()
        except Exception as exc:
            self.environment.shared.setup_failure = repr(exc)
            raise

    def prepare(self) -> None:
        """A scenario's own setup after the shared one."""

    @property
    def trace(self) -> str:
        """The project's traceability API prefix."""
        return f"{self.base}/modules/traceability"

    def _checked(self, response):
        """The JSON body of a setup request; a failed one stops the scenario rather than measuring an unset project."""
        if response.status_code >= 400:
            raise RuntimeError(f"setup failed with {response.status_code}: {response.text[:200]}")
        return response.json() if response.content else None

    def _setup_get(self, path: str):
        return self._checked(self.client.get(path, name="setup: read", timeout=LONG_TIMEOUT))

    def _configure(self) -> dict:
        """Writes what is missing of the project's rules, matrices and baseline policy.

        Returns:
            `{"rules": {name: id}, "matrices": {name: id}, "locked_phase": (stage id, phase id) or None}`.
        """
        rules = {r["name"]: r["id"] for r in self._setup_get(f"{self.trace}/rules")["rules"]}
        for body in _PERF_RULES:
            if body["name"] not in rules:
                created = self._checked(self.client.post(f"{self.trace}/rules", json=body, name="setup: write"))
                rules[body["name"]] = created["id"]
        matrices = {m["name"]: m["id"] for m in self._setup_get(f"{self.trace}/matrices")["matrices"]}
        for name, definition in _PERF_MATRICES.items():
            if name not in matrices:
                created = self._checked(
                    self.client.post(f"{self.trace}/matrices", json={"name": name, "definition": definition}, name="setup: write")
                )
                matrices[name] = created["id"]
        policy = self._setup_get(f"{self.trace}/baseline-policy")
        fields = [f["key"] for f in policy["field_options"].get("requirement", [])]
        self._checked(self.client.put(
            f"{self.trace}/baseline-policy", name="setup: write", timeout=LONG_TIMEOUT,
            json={"settings": {
                "applies_to_stage": True, "applies_to_manual": True, "approval_checks": "manual", "notify_managers": False,
                "checks": ["traceability:required_fields", "traceability:required_approvals", "traceability:traceability_rules"],
                "required_fields": [{"artefact_type": "requirement", "field_key": key} for key in fields[:2]],
            }},
        ))
        return {"rules": rules, "matrices": matrices, "locked_phase": self._locked_phase()}

    def _locked_phase(self) -> tuple[str, str] | None:
        """A stage of the project and a locked phase of its workflow, for the refused stage baseline."""
        workflows = {w["id"]: w for w in self._setup_get(f"{self.base}/stage-workflows")}
        for stage in self._setup_get(f"{self.base}/stages"):
            for phase in workflows.get(stage["workflow_id"], {}).get("phases", []):
                if phase["kind"] == "locked" and phase["id"] != stage["phase_id"]:
                    return stage["id"], phase["id"]
        return None

    def sample(self, count: int) -> str:
        """`record_id=` query parameters naming `count` requirements (fewer when the sample is smaller)."""
        ids = self.project["requirement_sample"]
        return "&".join(f"record_id={i}" for i in random.sample(ids, min(count, len(ids))))

    def record_status_of(self, requirement_id: str, name: str) -> None:
        """A requirement's status. The dataset archives a few requirements, and an archived record has none (404)."""
        self.expect("GET", f"{self.trace}/status/requirement/{requirement_id}", name, (200, 404))

    def expect(self, method: str, path: str, name: str, statuses: tuple[int, ...], **kwargs):
        """A request whose designed answer is one of `statuses` (a refusal is the path being measured)."""
        with self.client.request(method, path, name=name, catch_response=True, timeout=LONG_TIMEOUT, **kwargs) as response:
            if response.status_code in statuses:
                response.success()
            else:
                response.failure(f"{response.status_code}: {response.text[:120]}")
            return response


class TraceabilityStatus(_Traceability):
    """The reads behind a requirement list that shows traceability: the page, its statuses and link columns, a record's
    leaf results, the orphan filter, and the whole type's status."""

    @task(4)
    def page_status(self) -> None:
        self.get(f"{self.trace}/status/requirement?{self.sample(50)}", "GET traceability status (page of 50)")

    @task(4)
    def page_columns(self) -> None:
        self.get(f"{self.base}/records/requirement/extensions?{self.sample(50)}", "GET records extensions (page of 50)")

    @task(1)
    def many_columns(self) -> None:
        self.get(
            f"{self.base}/records/requirement/extensions?{self.sample(500)}", "GET records extensions (500 records)",
            timeout=LONG_TIMEOUT,
        )

    @task(4)
    def record_status(self) -> None:
        self.record_status_of(self.requirement_id(), "GET traceability status (record)")

    @task(2)
    def hub_status(self) -> None:
        self.record_status_of(self.hub_id(), "GET traceability status (hub record)")

    @task(3)
    def orphans(self) -> None:
        self.get(f"{self.base}/requirements?record_filter=orphans&limit=50", "GET requirements (orphans filter, page)", timeout=LONG_TIMEOUT)

    @task(2)
    def status_table(self) -> None:
        self.get(f"{self.trace}/status/requirement?limit=100", "GET traceability status (table page)", timeout=LONG_TIMEOUT)

    @task(1)
    def status_table_filtered(self) -> None:
        self.get(
            f"{self.trace}/status/requirement?limit=100&status=incomplete", "GET traceability status (filtered, whole type)",
            timeout=LONG_TIMEOUT,
        )

    @task(1)
    def type_status(self) -> None:
        self.get(f"{self.trace}/status/requirement", "GET traceability status (whole type)", timeout=LONG_TIMEOUT)

    @task(1)
    def exceptions(self) -> None:
        self.get(f"{self.trace}/exceptions?open_only=true", "GET traceability exceptions (list)", timeout=LONG_TIMEOUT)


class TraceabilityMatrix(_Traceability):
    """Matrix views at depth and breadth and the coverage view, all generated from the links on each request."""

    wait_time = constant(1)

    def _view(self, name: str, query: str, label: str) -> None:
        matrix_id = self.setup["matrices"][name]
        self.get(f"{self.trace}/matrices/{matrix_id}/view?{query}", f"GET matrix view ({label})", timeout=LONG_TIMEOUT)

    @task(3)
    def chain(self) -> None:
        self._view("Perf chain", "layout=chain&limit=100", "chain, depth 3")

    @task(2)
    def chain_deep_page(self) -> None:
        self._view("Perf chain", "layout=chain&limit=100&offset=5000", "chain, deep page")

    @task(2)
    def across_types(self) -> None:
        self._view("Perf across types", "layout=chain&limit=100", "chain, across types")

    @task(2)
    def grid(self) -> None:
        self._view("Perf grid", "layout=grid&limit=100", "grid")

    @task(1)
    def coverage(self) -> None:
        for part in ("types", "matrices"):  # as the Coverage tab asks for them
            self.get(f"{self.trace}/coverage?include={part}", f"GET traceability coverage ({part})", timeout=LONG_TIMEOUT)


class TraceabilityMatrixExport(_Traceability):
    """Matrix files, which unlike a page enumerate every row. A matrix too large for one file is refused with 413."""

    wait_time = constant(1)

    def _export(self, name: str, layout: str, label: str) -> None:
        matrix_id = self.setup["matrices"][name]
        self.expect(
            "GET", f"{self.trace}/matrices/{matrix_id}/export?layout={layout}&format=csv", f"GET matrix export ({label})", (200, 413),
        )

    @task(1)
    def chain(self) -> None:
        self._export("Perf one level", "chain", "chain csv")

    @task(1)
    def grid(self) -> None:
        self._export("Perf grid", "grid", "grid csv")

    @task(1)
    def deep_chain(self) -> None:
        self._export("Perf chain", "chain", "deep chain csv")


class TraceabilityChanges(_Traceability):
    """Writes the traceability rules react to: a link made and the status read after it, an exception request, and an
    approval the project's checks refuse."""

    def prepare(self) -> None:
        options = self._setup_get(f"{self.base}/artefacts/requirement/{self.requirement_id()}/link-types?other_type=requirement")
        self.option = options[0] if options else None

    @task(3)
    def link_then_status(self) -> None:
        if self.option is None:
            return
        source, target = random.sample(self.project["requirement_sample"], 2)
        links = f"{self.base}/artefacts/requirement/{source}/links"
        body = {"link_type_id": self.option["link_type_id"], "direction": self.option["direction"],
                "other_type": "requirement", "other_id": target}
        with self.client.post(links, json=body, name="POST link (for status)", catch_response=True) as made:
            if made.status_code in (400, 409):
                made.success()  # already linked, or the record is locked: not a fault
                return
            if made.status_code != 201:
                made.failure(f"{made.status_code}: {made.text[:120]}")
                return
        self.record_status_of(source, "GET traceability status (after link change)")
        self.client.delete(f"{links}/{made.json()['id']}", name="DELETE link (for status)")

    @task(2)
    def request_exception(self) -> None:
        rule_id = self.setup["rules"]["Perf actions verify requirements"]
        self.expect(
            "POST", f"{self.trace}/exceptions", "POST traceability exception request", (201, 409, 422),  # 422: an archived sample
            json={"artefact_type": "requirement", "artefact_id": self.requirement_id(), "rule_id": rule_id,
                  "reason": "Requested by the load generator."},
        )

    @task(2)
    def refused_approval(self) -> None:
        self.expect(
            "POST", f"{self.base}/requirements/{self.requirement_id()}/approve", "POST requirement approve (checked)",
            (200, 403, 404, 409), json={},
        )


class TraceabilityBaseline(_Traceability):
    """The baseline checks over a whole project: both previews, and a manual and a stage baseline the checks refuse
    (nothing is stored)."""

    wait_time = constant(1)

    @task(1)
    def preview_manual(self) -> None:
        self.get(f"{self.trace}/baseline-checks?kind=manual", "GET baseline checks preview (manual)", timeout=LONG_TIMEOUT)

    @task(1)
    def preview_stage(self) -> None:
        if self.setup["locked_phase"]:
            stage_id, _ = self.setup["locked_phase"]
            self.get(
                f"{self.trace}/baseline-checks?kind=stage&stage_id={stage_id}", "GET baseline checks preview (stage)",
                timeout=LONG_TIMEOUT,
            )

    @task(1)
    def refused_manual(self) -> None:
        self.expect(
            "POST", f"{self.base}/baselines", "POST baseline (manual, refused)", (409,),
            json={"label": f"Perf refused {uuid.uuid4().hex[:8]}"},
        )

    @task(1)
    def refused_stage(self) -> None:
        if self.setup["locked_phase"]:
            stage_id, phase_id = self.setup["locked_phase"]
            self.expect(
                "POST", f"{self.base}/stages/{stage_id}/transition", "POST stage transition (refused baseline)", (409,),
                json={"phase_id": phase_id},
            )


class GovernanceHealthChecks(_Traceability):
    """On-demand governance health with every baseline check enabled: what a project that blocks on checks reads."""

    wait_time = constant(1)

    def prepare(self) -> None:
        self._checked(self.client.put(f"{self.trace}/health/settings", json={"mode": "on_demand"}, name="setup: write"))

    @task
    def health(self) -> None:
        self.get(f"{self.trace}/health", "GET governance health (on demand, checks)", timeout=LONG_TIMEOUT)


class GovernanceHealthSnapshot(_Traceability):
    """Reading a stored governance health snapshot, and recomputing it, with every baseline check enabled."""

    def prepare(self) -> None:
        self._checked(self.client.put(
            f"{self.trace}/health/settings", name="setup: write",
            json={"mode": "snapshot_interval", "interval_hours": 24, "checks_runner_id": self.persona["user_id"]},
        ))
        self.expect("POST", f"{self.trace}/health/refresh", "setup: refresh", (200, 409))

    @task(9)
    def read(self) -> None:
        self.get(f"{self.trace}/health", "GET governance health (snapshot)")

    @task(1)
    def refresh(self) -> None:
        self.expect("POST", f"{self.trace}/health/refresh", "POST governance health refresh (checks)", (200, 409))


class TraceabilityCrossProject(_Traceability):
    """A parent project's traceability over its descendants (a nested breadth profile)."""

    needs_nested_root = True
    wait_time = constant(1)

    @task(2)
    def statuses(self) -> None:
        self.get(
            f"{self.trace}/status/requirement?project_scope=children&limit=100",
            "GET traceability status (table page, project_scope=children)", timeout=LONG_TIMEOUT,
        )

    @task(1)
    def statuses_filtered(self) -> None:
        self.get(
            f"{self.trace}/status/requirement?project_scope=children&limit=100&status=incomplete",
            "GET traceability status (filtered, whole type, project_scope=children)", timeout=LONG_TIMEOUT,
        )

    @task(2)
    def matrix(self) -> None:
        matrix_id = self.setup["matrices"]["Perf chain"]
        self.get(
            f"{self.trace}/matrices/{matrix_id}/view?layout=chain&limit=100&project_scope=children",
            "GET matrix view (project_scope=children)", timeout=LONG_TIMEOUT,
        )

    @task(2)
    def coverage(self) -> None:
        for part in ("types", "matrices"):
            self.get(f"{self.trace}/coverage?include={part}", f"GET traceability coverage (parent project, {part})", timeout=LONG_TIMEOUT)

    @task(2)
    def record(self) -> None:
        self.record_status_of(self.hub_id(), "GET traceability status (parent hub record)")

    @task(1)
    def columns(self) -> None:
        self.get(f"{self.base}/records/requirement/extensions?{self.sample(50)}", "GET records extensions (parent, page of 50)")


class _Governed(_Traceability):
    """The shared setup of the scenarios about a governance policy in force: an organisation administrator in a project the
    policy reaches, where the run has one, without the rules and matrices the other traceability scenarios add."""

    abstract = True
    prefers_governed = True

    def _configure(self) -> dict:
        """Nothing to write: what is measured is the policy the run put in force."""
        return {}

    def named(self, path: str, name: str) -> dict | None:
        """The row of a list called `name`, or `None`."""
        return next((row for row in self._setup_get(path) if row["name"] == name), None)

    def option(self, source: tuple[str, str], other_type: str, forward_name: str | None = None) -> dict:
        """A link type a record may be linked to `other_type` with, from the record: the one named, or the first."""
        found = self._setup_get(f"{self.base}/artefacts/{source[0]}/{source[1]}/link-types?other_type={other_type}")
        return next(o for o in found if o["direction"] == "outgoing" and forward_name in (None, o["forward_name"]))


class PolicyMoves(_Governed):
    """Changes of status a rule checks: an Architecture decision approved once it names a Product Requirement and an
    engagement that covers the people the policy names, one refused because it names neither, and an open question completed by
    a decision. In a project no policy reaches, the same changes are made and the refused ones are left out."""

    def prepare(self) -> None:
        types = {t["name"]: t["id"] for t in self._setup_get(f"{self.base}/modules/decisions/decision-types")}
        requirement_types = {t["name"]: t["id"] for t in self._setup_get(f"{self.base}/requirement-types")}
        self.decision_type = types["Architecture"]
        requirement = self._made(f"{self.base}/requirements", {
            "name": f"Perf product {uuid.uuid4().hex[:8]}", "reasoning": "Linked by the load generator.",
            "component_id": self.project["component_id"], "category_id": self.project["category_id"],
            "type_id": requirement_types["Product Requirement"],
        })
        persona = self.named(f"/api/v1/orgs/{self.persona['org_id']}/modules/stakeholders/personas", "Field Inspector")
        engagement = self._made(f"{self.base}/modules/stakeholders/engagements", {
            "title": f"Perf briefing {uuid.uuid4().hex[:8]}", "channel": "meeting", "engagement_date": "2026-01-15",
            "persona_ids": [persona["id"]],
        })
        self.linked = (("requirement", requirement["id"]), ("engagement", engagement["id"]))
        sample = ("decision", self._decision("setup: write")["id"])
        self.options = {
            other: self.option(sample, other, name)
            for other, name in (("requirement", None), ("engagement", None), ("open_question", "Resolves"))
        }

    def _made(self, path: str, body: dict) -> dict:
        return self._checked(self.client.post(path, json=body, name="setup: write", timeout=LONG_TIMEOUT))

    def _step(self, path: str, name: str, statuses: tuple[int, ...] = (200, 201), body: dict | None = None) -> dict | None:
        """One write, or `None` when its answer is not one of `statuses`."""
        response = self.expect("POST", path, name, statuses, json=body)
        return response.json() if response.status_code in statuses else None

    def _decision(self, name: str) -> dict:
        return self._step(f"{self.base}/modules/decisions", name, body={
            "title": f"Perf governed {uuid.uuid4().hex[:8]}", "decision_statement": "Decided by the load generator.",
            "decision_type_id": self.decision_type, "rationale": "Measured.",
        }) or {}

    def _in_review(self) -> str | None:
        """A new Architecture decision in review."""
        made = self._decision("POST /decisions (create, governed type)")
        if not made or self._step(f"{self.base}/modules/decisions/{made['id']}/submit-for-review", "POST /decisions/{id}/submit-for-review") is None:
            return None
        return made["id"]

    def _link(self, decision_id: str, other_type: str, other_id: str) -> None:
        option = self.options[other_type]
        self._step(f"{self.base}/artefacts/decision/{decision_id}/links", f"POST link (decision to {other_type})", (201, 409), {
            "link_type_id": option["link_type_id"], "direction": option["direction"], "other_type": other_type, "other_id": other_id,
        })

    @task(3)
    def approve_and_resolve(self) -> None:
        decision_id = self._in_review()
        if decision_id is None:
            return
        for other_type, other_id in self.linked:
            self._link(decision_id, other_type, other_id)
        approved = self._step(
            f"{self.base}/modules/decisions/{decision_id}/approve", "POST /decisions/{id}/approve (rules met)", body={"comment": "Load test."},
        )
        if approved is None:
            return
        questions = f"{self.base}/modules/context_strategy/open-questions"
        question = self._step(questions, "POST /open-questions (create)", body={"question": f"Perf question {uuid.uuid4().hex[:8]}?"})
        if question is None:
            return
        self._step(f"{questions}/{question['id']}/investigate", "POST /open-questions/{id}/investigate", body={})
        self._link(decision_id, "open_question", question["id"])
        self._step(f"{questions}/{question['id']}/resolve", "POST /open-questions/{id}/resolve (rules met)", body={})

    @task(1)
    def refused(self) -> None:
        if not self.project.get("governed"):
            return
        decision_id = self._in_review()
        if decision_id is not None:
            self._step(
                f"{self.base}/modules/decisions/{decision_id}/approve", "POST /decisions/{id}/approve (refused by a rule)", (409,),
                {"comment": "Load test."},
            )


class PolicyReads(_Governed):
    """What the policy's screens and a governed type's lists read: the rules in force and the editor's options, from which the
    diagram is drawn; the profiles and the overview; and, for each type, a page's statuses, link columns and a record's results."""

    def prepare(self) -> None:
        rules = self._setup_get(f"{self.trace}/rules")["rules"]
        judged = sorted({r["source_type"] for r in rules})
        self.judged = [t for t in judged if self.project["type_samples"].get(t)]

    @task(3)
    def diagram(self) -> None:
        self.get(f"{self.trace}/rules", "GET traceability rules (project)")
        self.get(f"{self.trace}/rules/options", "GET traceability rule options")
        self.get(f"{self.trace}/rules/hierarchy", "GET traceability rules hierarchy")

    @task(2)
    def overview(self) -> None:
        self.get(f"{self.trace}/profiles", "GET governance profiles (project)")
        self.get(f"{self.trace}/governance-overview", "GET governance overview (project)")
        self.get(f"{self.trace}/configuration-requirements", "GET configuration requirements (project)")

    def _page(self, artefact_type: str) -> str:
        """`record_id=` query parameters naming up to 50 records of the type."""
        ids = self.project["type_samples"][artefact_type]
        return "&".join(f"record_id={i}" for i in random.sample(ids, min(50, len(ids))))

    @task(6)
    def governed_page(self) -> None:
        artefact_type = random.choice(self.judged)
        self.get(f"{self.trace}/status/{artefact_type}?{self._page(artefact_type)}", f"GET {artefact_type} traceability status (page)")
        self.get(f"{self.base}/records/{artefact_type}/extensions?{self._page(artefact_type)}", f"GET {artefact_type} extensions (page)")

    @task(4)
    def governed_record(self) -> None:
        artefact_type = random.choice(self.judged)
        self.expect(
            "GET", f"{self.trace}/status/{artefact_type}/{self.record_of(artefact_type)}", f"GET {artefact_type} traceability status (record)",
            (200, 404),  # 404: an archived sample has no status
        )


class PolicyFiles(_Governed):
    """A whole policy as a file: exported, previewed unchanged, and imported as a new profile that reaches no project, which is
    then deleted."""

    wait_time = constant(1)

    def prepare(self) -> None:
        self.files = f"/api/v1/orgs/{self.persona['org_id']}/modules/traceability/policy-files"
        self.profiles = f"/api/v1/orgs/{self.persona['org_id']}/modules/traceability/profiles"

    @task
    def round_trip(self) -> None:
        file = self.get(f"{self.files}/export", "GET policy file (export)", timeout=LONG_TIMEOUT).json()
        self.client.post(f"{self.files}/preview", json={"file": file}, name="POST policy file (preview, unchanged)", timeout=LONG_TIMEOUT)
        name = f"Perf imported {uuid.uuid4().hex[:8]}"
        copied = {**file, "profiles": [
            {**file["profiles"][0], "name": name, "target_kind": "selected_projects", "targets": [], "exemptions": []},
        ]}
        plan = self.client.post(f"{self.files}/preview", json={"file": copied}, name="POST policy file (preview, new)", timeout=LONG_TIMEOUT).json()
        self.client.post(
            f"{self.files}/apply", json={"file": copied, "preview_digest": plan["digest"]}, name="POST policy file (apply, new)",
            timeout=LONG_TIMEOUT,
        )
        for profile in self.client.get(self.profiles, name="GET governance profiles (organisation)").json():
            if profile["name"] == name:
                self.client.delete(f"{self.profiles}/{profile['id']}", name="DELETE governance profile", timeout=LONG_TIMEOUT)


class PageReads(PerfUser):
    """The combined reads a page makes when it opens: the application shell, a project's shell and a record's panels."""

    @task(1)
    def shell(self) -> None:
        self.get("/api/v1/me/page-shell", "GET /me/page-shell")

    @task(2)
    def project_shell(self) -> None:
        self.get(f"{self.base}/page-shell", "GET /projects/{id}/page-shell")

    @task(5)
    def panels(self) -> None:
        types = [t for t in self.typed(exclude=()) if self.environment.shared.record_types[t]["has_detail"]]
        artefact_type = random.choice(types)
        self.get(f"{self.base}/artefacts/{artefact_type}/{self.record_of(artefact_type)}/page-panels", f"GET {artefact_type} page-panels")

    @task(1)
    def hub_panels(self) -> None:
        self.get(f"{self.base}/artefacts/requirement/{self.hub_id()}/page-panels", "GET requirement page-panels (hub)")


class _LinkReads(PerfUser):
    """The link system's reads across types: the graph from a hub or an ordinary record at depth 1 to 3, link candidates
    and the browse step for a type pair, the link types a record offers, and the activity timeline (which reads the
    project's link events)."""

    abstract = True

    @task(4)
    def graph_from_hub(self) -> None:
        types = self.linkable()
        if types:
            t, depth = random.choice(types), random.choice((1, 2, 3))
            self.get(f"{self.base}/artefacts/{t}/{self.hub_of(t)}/link-graph?depth={depth}", f"GET link-graph depth={depth} (hub)")

    @task(2)
    def graph_from_record(self) -> None:
        types = self.linkable()
        if types:
            t = random.choice(types)
            self.get(f"{self.base}/artefacts/{t}/{self.record_of(t)}/link-graph?depth=2", "GET link-graph depth=2 (record)")

    @task(3)
    def candidates(self) -> None:
        types = self.linkable()
        if len(types) > 1:
            t, other = random.sample(types, 2)
            self.get(
                f"{self.base}/artefacts/{t}/{self.record_of(t)}/link-candidates?other_type={other}&q={random.choice(SEARCH_WORDS)}",
                f"GET link-candidates ({other})", timeout=LONG_TIMEOUT,
            )

    @task(2)
    def browse(self) -> None:
        types = self.linkable()
        if len(types) > 1:
            t, other = random.sample(types, 2)
            self.get(f"{self.base}/artefacts/{t}/{self.record_of(t)}/link-browse?other_type={other}", f"GET link-browse ({other})")

    @task(1)
    def link_types(self) -> None:
        types = self.linkable()
        if types:
            t = random.choice(types)
            self.get(f"{self.base}/artefacts/{t}/{self.record_of(t)}/link-types?other_type=requirement", "GET link-types")

    @task(2)
    def hub_activity(self) -> None:
        types = self.typed(exclude=())
        if types:
            t = random.choice(types)
            self.get(f"{self.base}/artefacts/{t}/{self.hub_of(t)}/activity?limit=25", "GET activity (hub)")


class LinksMixed(_LinkReads):
    """The link reads above, plus creating and removing a link (which takes locks and writes an audit event). An
    organisation administrator, so every type's link permission is held."""

    needs_admin = True

    def on_start(self) -> None:
        super().on_start()
        self.options: dict[str, dict | None] = {}

    def _option(self, artefact_type: str, record_id: str) -> dict | None:
        """A link type usable from the type to a requirement, looked up once per type."""
        if artefact_type not in self.options:
            response = self.client.get(
                f"{self.base}/artefacts/{artefact_type}/{record_id}/link-types?other_type=requirement", name="setup: link-types"
            )
            found = response.json() if response.status_code == 200 else []
            self.options[artefact_type] = found[0] if found else None
        return self.options[artefact_type]

    @task(2)
    def link_and_unlink(self) -> None:
        types = self.linkable(exclude=("requirement",))
        if not types:
            return
        t = random.choice(types)
        record_id = self.record_of(t)
        option = self._option(t, record_id)
        if option is None:
            return
        body = {"link_type_id": option["link_type_id"], "direction": option["direction"], "other_type": "requirement",
                "other_id": self.requirement_id()}
        with self.client.post(
            f"{self.base}/artefacts/{t}/{record_id}/links", json=body, name="POST /artefacts/{type}/{id}/links (create)", catch_response=True,
        ) as response:
            if response.status_code == 201:
                link_id = response.json()["id"]
            elif response.status_code in (400, 409):
                response.success()  # the pair is already linked, or the type refuses it: not a fault
                return
            else:
                response.failure(f"{response.status_code}")
                return
        self.client.delete(f"{self.base}/artefacts/{t}/{record_id}/links/{link_id}", name="DELETE /artefacts/{type}/{id}/links/{id}")


class SearchAllTypes(PerfUser):
    """The global search across every record type: all types in a project, a single type, a few types, and every
    project. The per-person search limit (`429`) is recorded as throttled, not as a failure."""

    wait_time = constant_throughput(0.5)

    def _search(self, body: dict, name: str) -> None:
        with self.client.post("/api/v1/search", json=body, name=name, catch_response=True) as response:
            if response.status_code == 429:
                response.failure(THROTTLED)
            elif response.status_code >= 400:
                response.failure(f"{response.status_code}")

    @task(3)
    def all_types_in_project(self) -> None:
        self._search({"q": random.choice(SEARCH_WORDS), "scope": "project", "project_id": self.project["id"], "limit": 25}, "POST /search (all types, project)")

    @task(3)
    def one_type(self) -> None:
        types = self.typed(exclude=())
        if types:
            self._search(
                {"q": random.choice(SEARCH_WORDS), "scope": "project", "project_id": self.project["id"], "types": [random.choice(types)], "limit": 25},
                "POST /search (one type)",
            )

    @task(2)
    def several_types(self) -> None:
        types = self.typed(exclude=())
        if len(types) >= 3:
            self._search(
                {"q": random.choice(SEARCH_WORDS), "scope": "project", "project_id": self.project["id"], "types": random.sample(types, 3), "limit": 25},
                "POST /search (three types)",
            )

    @task(1)
    def every_project(self) -> None:
        self._search({"q": random.choice(SEARCH_WORDS), "scope": "all", "limit": 25}, "POST /search (all types, all projects)")


class ExportByType(PerfUser):
    """Each type's list as a CSV (the file its list's Export button downloads)."""

    needs_admin = True
    wait_time = constant(1)

    @task
    def export(self) -> None:
        types = self.typed()  # requirements have their own scenario (`export_csv`)
        if types:
            t = random.choice(types)
            self.get(f"{self.base}/records/{t}/export", f"GET /records/{t}/export (csv)", timeout=LONG_TIMEOUT)


class ImportPreviewByType(PerfUser):
    """Previewing a CSV import of each importable type's own export (every row an update, validated and rolled back)."""

    needs_admin = True
    wait_time = constant(1)

    def on_start(self) -> None:
        super().on_start()
        self.files: dict[str, bytes] = {}

    @task
    def preview(self) -> None:
        types = [t for t in self.typed() if self.environment.shared.record_types[t]["importable"]]  # requirements: `import_preview`
        if not types:
            return
        t = random.choice(types)
        if t not in self.files:
            self.files[t] = self.client.get(f"{self.base}/records/{t}/export", name=f"setup: export {t}", timeout=LONG_TIMEOUT).content
        self.client.post(
            f"{self.base}/records/{t}/import?dry_run=true", files={"file": (f"{t}.csv", self.files[t], "text/csv")},
            name=f"POST /records/{t}/import (preview)", timeout=LONG_TIMEOUT,
        )


class OrgBundleExport(PerfUser):
    """The whole organisation's export bundle (every project, with the links), which a backup or a move relies on."""

    needs_admin = True
    wait_time = constant(1)

    @task
    def export(self) -> None:
        self.bundle_file(f"/api/v1/orgs/{self.persona['org_id']}/exports", "GET /orgs/{id}/export (bundle)")


class Soak(Browse):
    """A steady mix at a fixed request rate, to see whether memory keeps growing after warm-up."""

    wait_time = constant_throughput(1)

    @task(2)
    def search(self) -> None:
        with self.client.post(
            "/api/v1/search", json={"q": random.choice(SEARCH_WORDS), "scope": "project", "project_id": self.project["id"], "limit": 25},
            name="POST /search (project)", catch_response=True,
        ) as response:
            if response.status_code == 429:
                response.failure(THROTTLED)

    @task(1)
    def edit(self) -> None:
        with self.client.post(
            f"{self.base}/requirements", name="POST /projects/{id}/requirements (create)", catch_response=True,
            json={"name": f"Soak created {uuid.uuid4().hex[:8]}", "reasoning": "Soak.", "component_id": self.project["component_id"],
                  "category_id": self.project["category_id"], "keywords": []},
        ) as response:
            if response.status_code != 201:
                response.failure(f"{response.status_code}")


class Capacity(Browse, Edit):
    """How many connections one stack serves: the browse mix plus writes (about one request in five), each connection
    issuing `CAPACITY_REQUESTS_PER_SECOND` (`perf/lib/catalog.py` names the same constant). The runner steps
    the number of connections up until the stack saturates or starts failing; a real person makes a request every 5-10
    seconds, so one connection stands for 5-10 active people."""

    wait_time = constant_throughput(1)

    def on_start(self) -> None:
        """As any scenario, plus a request timeout: a request the stack never answers is counted as a failure after
        `CAPACITY_TIMEOUT` seconds, so a stalled stack shows as failures instead of as no requests at all (Locust only
        counts a request when it finishes)."""
        super().on_start()
        request = self.client.request
        self.client.request = lambda method, url, **kwargs: request(method, url, **{"timeout": CAPACITY_TIMEOUT, **kwargs})


class CapacityMixed(Browse, Edit, _TypeReads, _LinkReads):
    """`Capacity` with the other record types and the link system in the mix: roughly a third of the requests are other
    types' lists, records and comments or the link graph, candidates and browse. Kept apart from `Capacity` so that
    scenario's numbers stay comparable with earlier runs."""

    wait_time = constant_throughput(1)

    def on_start(self) -> None:
        """As `Capacity`: a request timeout, so a stalled stack shows as failures."""
        super().on_start()
        request = self.client.request
        self.client.request = lambda method, url, **kwargs: request(method, url, **{"timeout": CAPACITY_TIMEOUT, **kwargs})


class TenantAlone(Browse, Edit, _TypeReads, _LinkReads):
    """One organisation's people at work (the `capacity_mixed` mix) while the other organisation on the server is idle: what the
    two scenarios below are compared with. One request in about thirty asks for a project of the other organisation, which the
    server must refuse."""

    tenant = 0
    wait_time = constant_throughput(1)

    @task(3)
    def other_tenant_is_closed(self) -> None:
        """Asks for a project of another organisation; any answer but a refusal is a failure."""
        other = self.environment.shared.project_of_another_tenant(self.persona)
        with self.client.get(f"/api/v1/projects/{other['id']}", name="GET another organisation's project (refused)", catch_response=True) as response:
            if response.status_code in (403, 404):
                response.success()
            else:
                response.failure(f"{response.status_code}")


class _Neighbour(PerfUser):
    """People of the second organisation; their requests are reported apart, with `(neighbour)` after the name."""

    abstract = True
    tenant = 1

    def on_start(self) -> None:
        super().on_start()
        request = self.client.request
        self.client.request = lambda method, url, name=None, **kwargs: request(
            method, url, name=name if name is None or name.startswith("setup:") else f"{name} (neighbour)", **kwargs,
        )

    def reported_name(self, name: str) -> str:
        """The name with `(neighbour)`, as the wrapped client reports it."""
        return f"{name} (neighbour)"


class _BusyNeighbour(_Neighbour, TenantAlone):
    """The second organisation doing the same work as the first."""


class _HeavyNeighbour(_Neighbour, _TypeReads):
    """The second organisation running what costs most: whole lists as files, a project bundle and an unpaged list, without pause."""

    needs_admin = True
    wait_time = constant(0.5)

    @task(6)
    def export(self) -> None:
        self.get(f"{self.base}/records/requirement/export", "GET /records/requirement/export (csv)", timeout=LONG_TIMEOUT)

    @task(4)
    def bundle(self) -> None:
        self.bundle_file(f"{self.base}/exports", "GET /projects/{id}/export (bundle)")

    @task(6)
    def unpaged(self) -> None:
        self.get(f"{self.base}/requirements", "GET /projects/{id}/requirements (unpaged)", timeout=LONG_TIMEOUT)


class TenantBesideBusy(TenantAlone):
    """The first organisation's work with as many people of the second organisation doing the same."""

    neighbour = _BusyNeighbour


class TenantBesideHeavy(TenantAlone):
    """The first organisation's work with as many people of the second organisation exporting without pause."""

    neighbour = _HeavyNeighbour


SCENARIOS: dict[str, type[PerfUser]] = {
    "browse": Browse,
    "list_unpaged": ListUnpaged,
    "list_filtered": ListFiltered,
    "search": Search,
    "links": Links,
    "edit": Edit,
    "write_steps": WriteSteps,
    "export_csv": ExportCsv,
    "import_preview": ImportPreview,
    "report_pdf": ReportPdf,
    "report_docx": ReportDocx,
    "bundle_export": BundleExport,
    "bundle_import": BundleImport,
    "attachment": Attachment,
    "project_scope": ProjectScope,
    "soak": Soak,
    "capacity": Capacity,
    "lists_by_type": ListsByType,
    "links_mixed": LinksMixed,
    "search_all_types": SearchAllTypes,
    "export_by_type": ExportByType,
    "import_preview_by_type": ImportPreviewByType,
    "org_bundle_export": OrgBundleExport,
    "capacity_mixed": CapacityMixed,
    "governance_health": GovernanceHealth,
    "traceability_status": TraceabilityStatus,
    "traceability_matrix": TraceabilityMatrix,
    "traceability_matrix_export": TraceabilityMatrixExport,
    "traceability_changes": TraceabilityChanges,
    "traceability_baseline": TraceabilityBaseline,
    "governance_health_checks": GovernanceHealthChecks,
    "governance_health_snapshot": GovernanceHealthSnapshot,
    "traceability_cross_project": TraceabilityCrossProject,
    "policy_moves": PolicyMoves,
    "policy_reads": PolicyReads,
    "policy_files": PolicyFiles,
    "page_reads": PageReads,
    "tenant_alone": TenantAlone,
    "tenant_beside_busy": TenantBesideBusy,
    "tenant_beside_heavy": TenantBesideHeavy,
}
