"""
Module: modules.decisions.tests.comparison_helpers

A `Comparisons` world with the endpoints of a comparison's parts, records of other types made through their scaling probes, and
a counter of the statements one request runs. Used by the tests of the matrix, the named records and the bundle.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from sqlalchemy import event

from app.database import engine
from app.modules.decisions.tests.test_comparisons import Comparisons
from app.modules.registry import ScalingProbeApi, get_module_registry, get_scaling_probes
from tests.conftest import auth_headers

Cell = tuple[str, str]
#: The settings an edit sends to make a criterion a weighted score, or a rule that has to be passed.
SCALE = {"criterion_type": "scale", "is_mandatory": False, "is_weighted": True}
RULE = {"criterion_type": "pass_fail", "is_mandatory": True, "is_weighted": False}


#: A score; "pass", "fail" or "not_assessed"; or the field and value of a text or number, such as `{"text_value": "Good"}`.
Value = float | str | dict[str, Any] | None


def entries(cells: Mapping[Cell, Value], **shared: Any) -> list[dict[str, Any]]:
    """The cells of a request that writes values, each with the `shared` fields."""
    return [
        {"option_id": o, "criterion_id": c, **shared,
         **(value if isinstance(value, dict) else {"result" if isinstance(value, str) else "score": value})}
        for (o, c), value in cells.items()
    ]


class _Api(ScalingProbeApi):
    """A probe's view of the API as one person."""

    def __init__(self, world: Matrix) -> None:
        self._world = world

    def post(self, path: str, body: dict[str, Any] | None = None) -> Any:
        return self._world.ok(self._world.client.post(f"/api/v1{path}", json=body or {}, headers=self._world.headers))

    def put(self, path: str, body: dict[str, Any] | None = None) -> Any:
        return self._world.ok(self._world.client.put(f"/api/v1{path}", json=body or {}, headers=self._world.headers))

    def get(self, path: str) -> Any:
        return self._world.ok(self._world.client.get(f"/api/v1{path}", headers=self._world.headers))


class Matrix(Comparisons):
    """A `Comparisons` with helpers over the parts. Every helper raises on a refusal; `call` returns the response."""

    def call(self, method: str, comparison_id: str, path: str, body: Any = None, *, token: str | None = None, **query: Any):
        """The response to a request below the comparison."""
        return self.client.request(
            method, self.url(f"/{comparison_id}{path}"), json=body, params=query, headers=auth_headers(token or self.token),
        )

    def ai(self, method: str, comparison_id: str, path: str, body: Any = None, *, token: str | None = None):
        """`call` as an AI client working through the MCP server."""
        return self.client.request(
            method, self.url(f"/{comparison_id}{path}"), json=body,
            headers={**auth_headers(token or self.token), "X-Reqtrack-Client": "mcp-server"},
        )

    def read(self, comparison_id: str, path: str, *, token: str | None = None, **query: Any) -> Any:
        return self.ok(self.call("GET", comparison_id, path, token=token, **query))

    def versioned(self, method: str, comparison_id: str, path: str, **body: Any):
        """The response to a write that quotes the comparison's current version."""
        return self.call(method, comparison_id, path, {"row_version": self.get(comparison_id)["row_version"], **body})

    def option(self, comparison_id: str, label: str | None = None, **values: Any) -> str:
        return self.ok(self.call("POST", comparison_id, "/options", {"label": label, **values}))["option_id"]

    def criterion(self, comparison_id: str, label: str | None = None, **values: Any) -> str:
        return self.ok(self.call("POST", comparison_id, "/criteria", {"label": label, **values}))["criterion_id"]

    def change(self, comparison_id: str, criterion_id: str, *, token: str | None = None, **values: Any):
        """The response to an edit of a criterion, everything not named kept."""
        now = next(c for c in self.read(comparison_id, "/criteria")["items"] if c["id"] == criterion_id)
        keep = {key: now[key] for key in (
            "label", "description", "criterion_type", "is_mandatory", "minimum_score", "is_weighted", "given_by_evaluators", "unit",
            "scale_min", "scale_max", "pass_score", "fail_score", "number_scoring", "score_method", "lowest_meaning", "highest_meaning",
        )}
        return self.call("PUT", comparison_id, f"/criteria/{criterion_id}", {**keep, **values}, token=token)

    def score(self, comparison_id: str, cells: Mapping[Cell, Value], *, token: str | None = None, **shared: Any):
        """The response to writing `{(option, criterion): value}`."""
        return self.call("PUT", comparison_id, "/scores", {"scores": entries(cells, **shared)}, token=token)

    def judge(self, comparison_id: str, path: str, *answers: tuple[str, str, int], remove: tuple[Cell, ...] = ()):
        """The response to pairwise answers `(preferred, other, strength)`."""
        return self.call("PUT", comparison_id, path, {
            "judgements": [{"preferred_id": a, "other_id": b, "strength": n} for a, b, n in answers],
            "remove": [{"first_id": a, "second_id": b} for a, b in remove],
        })

    def scoring(self, comparison_id: str, **changes: Any):
        """The response to changing the scale or the weighting method, the rest kept."""
        now = self.get(comparison_id)
        keep = {key: now[key] for key in ("row_version", "scale_min", "scale_max", "weighting_method")}
        return self.call("PUT", comparison_id, "/scoring", {**keep, **changes})

    def ranking(self, comparison_id: str) -> dict[str, Any]:
        return self.read(comparison_id, "/ranking")

    def results(self, comparison_id: str) -> dict[str, tuple[str, float | None, int | None]]:
        """`{option name: (state, total, rank)}`."""
        return {
            o["label"]: (o["state"], None if o["total"] is None else round(float(o["total"]), 4), o["rank"])
            for o in self.ranking(comparison_id)["options"]
        }

    def shares(self, comparison_id: str) -> dict[str, float | None]:
        return {
            c["label"]: None if c["share"] is None else round(c["share"], 2)
            for c in self.read(comparison_id, "/criteria")["items"]
        }

    def enable(self, *keys: str) -> None:
        """Switches modules on for the organisation with all their parts."""
        for key in keys:
            base = f"/api/v1/orgs/{self.org['id']}/modules/{key}"
            parts = [f"{base}/subcomponents/{part.key}" for part in get_module_registry()[key].sub_components]
            for path in (base, *parts):
                self.ok(self.client.put(path, json={"enabled": True}, headers=self.headers))

    def records(self, artefact_type: str, count: int = 1, *, start: int = 0, project_id: str | None = None) -> list[dict[str, str]]:
        """New records of a type, as a request names them."""
        ids = get_scaling_probes()[artefact_type].create(_Api(self), project_id or self.project["id"], start, count)
        return [{"type": artefact_type, "id": record_id} for record_id in ids]


@contextmanager
def statements() -> Iterator[list[str]]:
    """The statements run inside the block, apart from the report job loop's polling."""
    seen: list[str] = []

    def record(_conn: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        if "generated_reports" not in statement:
            seen.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", record)
