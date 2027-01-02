"""
Module: modules.decisions.comparisons.seed_demo

Seeds the options comparisons of the demonstration script (`scripts/seed_demo_data.py`) on Falcon-3.

Responsibilities:
- `seed_comparisons`: six comparisons, each showing another way to compare: linked architecture elements with a Decision,
  products that are recorded nowhere, a prioritisation weighted in pairs, a tender in moderation, a comparison whose scores are
  sealed, and an approved one. The organisation enforces a criterion for tenders, and the project one for products, which one of
  the two product selections still lacks.

Design decisions:
- Everything goes through the HTTP API, so the real create, score and conclude paths run, and a score an AI client proposes is
  sent as one.
- It runs in `late_records`, after the architecture elements it compares exist.

External dependencies: `app.seeding.demo_api`, `app.seeding.context`.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.seeding.context import SeedContext
from app.seeding.demo_api import BASE, h, login, web

MODULE_PATH = "modules/decisions"
#: How a request of an agent client through the MCP server names itself.
AI_CLIENT = {"X-Reqtrack-Client": "mcp-server"}

#: A row of values, one per criterion in order: a score, a result, the field of a text or number, or None for no value.
Row = tuple[int | str | dict[str, Any] | None, ...]


def text(words: str) -> dict[str, Any]:
    """The value of a Text criterion."""
    return {"text_value": words}


def number(figure: float) -> dict[str, Any]:
    """The value of a Number criterion."""
    return {"number_value": figure}


def cell_value(value: int | str | dict[str, Any]) -> dict[str, Any]:
    """The field of a request that stores one value of a row."""
    if isinstance(value, dict):
        return value
    return {"result" if isinstance(value, str) else "score": value}


def call(headers: dict, method: str, url: str, body: dict | None = None) -> Any:
    """One API request.

    Args:
        headers: The caller's authorization.
        method: The HTTP method.
        url: The address below the API base.
        body: The JSON body.

    Returns:
        The parsed answer.

    Raises:
        httpx.HTTPStatusError: The request was refused.
    """
    response = getattr(web, method.lower())(f"{BASE}/{url}", headers=headers, timeout=30, **({} if body is None else {"json": body}))
    response.raise_for_status()
    return response.json()


def record_ids(headers: dict, project_id: str, record_type: str) -> dict[str, str]:
    """The records of a type in a project, as `{title: id}`."""
    grid = call(headers, "GET", f"projects/{project_id}/records/{record_type}/grid")
    return {row["cells"][grid["title_column"]]: row["id"] for row in grid["rows"]}


class Seeded:
    """A comparison being filled: its criteria and options by name."""

    def __init__(self, headers: dict, project_id: str, type_id: str, title: str, question: str, **fields: Any) -> None:
        """Creates the comparison and starts it. It begins with the criteria its type enforces. `fields` are further fields of the
        create request."""
        self.headers = headers
        self.comparisons = f"projects/{project_id}/{MODULE_PATH}/comparisons"
        created = call(headers, "POST", self.comparisons, {
            "title": title, "question": question, "comparison_type_id": type_id, "apply_template": False, **fields,
        })
        self.id: str = created["id"]
        self.criteria: list[str] = [row["id"] for row in self.send("GET", "criteria")["items"]]
        self.options: list[str] = []
        self.versioned("POST", "start")

    def send(self, method: str, path: str, body: dict | None = None, headers: dict | None = None) -> Any:
        """A request below the comparison, as its owner unless `headers` names somebody else."""
        return call(headers or self.headers, method, f"{self.comparisons}/{self.id}/{path}", body)

    def versioned(self, method: str, path: str, **body: Any) -> Any:
        """A request that quotes the comparison's current version."""
        now = call(self.headers, "GET", f"{self.comparisons}/{self.id}")
        return self.send(method, path, {"row_version": now["row_version"], **body})

    def scoring(self, **changes: Any) -> None:
        """Sets how the comparison is scored, on a scale of 1 to 5 unless `changes` says otherwise."""
        self.versioned("PUT", "scoring", **{"scale_min": 1, "scale_max": 5, "weighting_method": "direct", **changes})

    def criterion(self, label: str, **fields: Any) -> None:
        """Adds an evaluation criterion, a weighted Scale unless `fields` says otherwise."""
        self.criteria.append(self.send("POST", "criteria", {"label": label, **fields})["criterion_id"])

    def option(self, label: str | None = None, **fields: Any) -> None:
        """Adds an option."""
        self.options.append(self.send("POST", "options", {"label": label, **fields})["option_id"])

    def score(self, *rows: Row, path: str = "scores", headers: dict | None = None, **shared: Any) -> None:
        """Stores one row of values for each option, in order.

        Args:
            rows: The values of each option.
            path: Where the scores belong; an evaluator's own are below the evaluator.
            headers: Who gives them.
            shared: Further fields of every cell.
        """
        self.send("PUT", path, headers=headers, body={"scores": [
            {"option_id": option, "criterion_id": criterion, **cell_value(value), **shared}
            for option, row in zip(self.options, rows, strict=False)
            for criterion, value in zip(self.criteria, row, strict=False) if value is not None
        ]})

    def explain(self, option: int, criterion: int, rationale: str, *evidence: tuple[str, str]) -> None:
        """Gives a value its rationale and the `(type, id)` of the records it rests on."""
        self.send("PUT", "scores", {"scores": [{
            "option_id": self.options[option], "criterion_id": self.criteria[criterion], "rationale": rationale,
            **({"evidence": [{"type": kind, "id": record} for kind, record in evidence]} if evidence else {}),
        }]})

    def judge(self, *answers: tuple[int, int, int, str | None]) -> None:
        """Compares criteria in pairs: `(preferred, other, strength, reason)` by position."""
        self.send("PUT", "weight-judgements", {"judgements": [
            {"preferred_id": self.criteria[a], "other_id": self.criteria[b], "strength": strength, "rationale": reason}
            for a, b, strength, reason in answers
        ]})

    def rank_criteria(self, *places: int) -> None:
        """Gives the criteria after the first, which has no weight, their place in the order of importance; equal places are a tie."""
        self.versioned("PUT", "weights", weights=[
            {"criterion_id": criterion, "importance_rank": place} for criterion, place in zip(self.criteria[1:], places, strict=True)
        ])

    def evaluator(self, user_id: str, criteria: tuple[int, ...] = ()) -> str:
        """Adds a person who scores separately, for the criteria at these positions or for all. Returns the evaluator's id."""
        return self.send("POST", "evaluators", {
            "evaluator": {"type": "user", "id": user_id}, "criterion_ids": [self.criteria[i] for i in criteria],
        })["evaluator_ids"][0]

    def conclude(self, *recommended: int, summary: str, recommendation: str, reason: str | None = None) -> None:
        """Concludes the comparison with the options at these positions recommended."""
        self.versioned(
            "POST", "conclude", recommended_option_ids=[self.options[i] for i in recommended], summary=summary,
            recommendation=recommendation, recommendation_reason=reason,
        )


def _positioning(ctx: SeedContext, types: dict[str, str]) -> None:
    """Architecture elements compared, one ruled out by a requirement, concluded with a lower ranked option and a Decision."""
    headers, project_id = ctx.h_pm, ctx.drone["id"]
    architecture = f"projects/{project_id}/modules/architecture"
    element_types = {row["name"]: row["id"] for row in call(headers, "GET", f"{architecture}/element-types")}
    for name, description in (
        ("RTK GNSS receiver", "Centimetre positioning with corrections from the ground station."),
        ("Visual positioning camera", "Position from ground features, without a satellite signal."),
    ):
        call(headers, "POST", f"{architecture}/elements", {
            "name": name, "description": description, "element_type_id": element_types["Sensor"], "ports": [],
        })
    elements = record_ids(headers, project_id, "architecture_element")
    comparison = Seeded(
        headers, project_id, types["Architecture"], "Choose the positioning source for close inspection",
        "Which sensor should **Falcon-3** hold its position with when it inspects within 5 m of a structure?",
        due_date=(date.today() - timedelta(days=4)).isoformat(),
    )
    comparison.scoring(weighting_method="ranked")
    comparison.criterion(
        "Position known at launch and landing", criterion_type="pass_fail", sources=[{"type": "requirement", "id": ctx.gps_req["id"]}],
        description="The aircraft has an absolute position before it takes off and until it has landed.",
    )
    comparison.criterion("Accuracy near structures", lowest_meaning="Worse than 2 m", highest_meaning="Better than 5 cm")
    comparison.criterion("Mass and power", lowest_meaning="More than 150 g or 8 W", highest_meaning="Under 20 g and 1 W")
    comparison.criterion("Effort to integrate", lowest_meaning="A new bus and new firmware", highest_meaning="Fits the present link")
    comparison.rank_criteria(1, 2, 2)
    for name in ("GPS receiver", "RTK GNSS receiver", "Visual positioning camera"):
        comparison.option(record={"type": "architecture_element", "id": elements[name]})
    comparison.score(("pass", 2, 5, 5), ("pass", 5, 3, 3), ("fail", 4, 2, 1))
    comparison.explain(0, 1, "Measured drift of **1.4 m** beside the bridge truss.", ("requirement", ctx.gps_req["id"]))
    comparison.explain(2, 0, "It has no position until it sees known ground, which is not the case at a new launch site.")
    comparison.conclude(
        0, summary="The RTK receiver is the most accurate, and the camera cannot give a position at launch.",
        recommendation="Keep the **GPS receiver** for the first release and plan the RTK receiver for the second.",
        reason="The RTK base station is not certified for two of the customer's sites until next year.",
    )
    comparison.send("POST", "decision", {"decision_type_id": ctx.drone_decision_types["Engineering"]["id"]})


def _maintenance(ctx: SeedContext, types: dict[str, str]) -> None:
    """Products that are recorded nowhere, with every type of criterion: one has its own scale, a price counts in
    proportion, a minimum rules one option out, and one value is missing."""
    comparison = Seeded(
        ctx.h_pm, ctx.drone["id"], types["Product selection"], "Choose a fleet maintenance system",
        "Which off-the-shelf system should record the maintenance of the fleet?", due_date=(date.today() + timedelta(days=14)).isoformat(),
    )
    comparison.criterion("Data stays in the country", criterion_type="pass_fail")
    comparison.criterion(
        "Fit with the maintenance process", weight=5, importance_rationale="A poor fit means a second record on paper.",
        is_mandatory=True, minimum_score=4, scale_min=1, scale_max=10,
        lowest_meaning="Most steps are recorded elsewhere", highest_meaning="Every step is covered",
    )
    comparison.criterion("Cost over five years", weight=3, lowest_meaning="Over 200,000", highest_meaning="Under 50,000")
    comparison.criterion("Ease of use offline", weight=2)
    comparison.criterion(
        "Licence for the first year", criterion_type="number", unit="EUR", is_weighted=True, weight=2,
        number_scoring={"method": "proportion", "lowest_at": 20000, "highest_at": 0},
    )
    comparison.criterion("Support offered", criterion_type="text")
    for label, supplier, reference, url in (
        ("HangarLog Cloud", "Example Aviation Software", "Quote Q-2291", "https://example.com/hangarlog"),
        ("OpenMaintain, self-hosted", None, "Version 8", "https://example.org/openmaintain"),
        ("FleetCare Enterprise", "Example Fleet Systems", "Quote 77-104", "https://example.net/fleetcare"),
        ("Extend the present spreadsheet", None, None, None),
    ):
        comparison.option(label, supplier=supplier, external_reference=reference, url=url)
    comparison.score(
        ("pass", 8, 3, 4, number(8400), text("Telephone support on **working days**, answered within 4 hours.")),
        ("pass", 6, 4, 2, number(0), text("Community forum. A support contract is sold by *two* local companies.")),
        ("pass", 9, 1, None, number(31250.5), text("A named contact and one visit each year.")),
        ("pass", 2, 5),
    )
    comparison.score(
        (), (), (), (None, None, None, 3), headers={**ctx.h_pm, **AI_CLIENT}, basis="proposed",
        rationale="A spreadsheet opens offline, but changes made by two people have to be merged manually.",
    )
    comparison.explain(0, 2, "Licence for 12 aircraft, hosting included; **training is extra**.")
    call(ctx.h_pm, "POST", f"projects/{ctx.drone['id']}/artefacts/options_comparison/{comparison.id}/comments", {
        "body": "FleetCare have not confirmed whether their tablet application works **without a connection**.",
    })


def _pain_points(ctx: SeedContext, types: dict[str, str]) -> None:
    """Pain Points prioritised under criteria weighted in pairs, with one answer that contradicts the others."""
    pain_points = record_ids(ctx.h_pm, ctx.drone["id"], "pain_point")
    comparison = Seeded(
        ctx.h_pm, ctx.drone["id"], types["Prioritisation"], "Prioritise the Pain Points for the next release",
        "Which Pain Points should the next Falcon-3 release address first?",
    )
    comparison.scoring(weighting_method="pairwise")
    for label in ("Effect on flight safety", "Customers affected", "Cost of delay", "Effort to address"):
        comparison.criterion(label)
    comparison.judge(
        (0, 1, 3, "A safety effect stops a contract; a wide one delays it."), (0, 2, 5, None), (0, 3, 7, None),
        (1, 2, 3, None), (3, 1, 4, "Agreed in the planning meeting, to be reviewed."),
    )
    added = comparison.send("POST", "options/from-records", {
        "records": [{"type": "pain_point", "id": record} for record in pain_points.values()][:8],
    })
    comparison.options = added["option_ids"]
    values: list[Row] = [(2, 5, 4, 3), (4, 3, 3, 2), (1, 2, 5, 4), (3, 4, 2, 5), (5, 2, 3, 1), (2, 3, 2, 4), (1, 4, 3, 3), (3, 1, 1, 5)]
    comparison.score(*values[:len(comparison.options)])


def _tender(ctx: SeedContext, types: dict[str, str]) -> None:
    """A tender that three people scored separately, opened and partly agreed. Its first criterion is the one its type enforces."""
    people = {
        ctx.demo_admin["user_id"]: ctx.h_pm,
        ctx.demo_engineer["user_id"]: h(login("demo.engineer@example.com", ctx.password)),
        ctx.demo_stakeholder["user_id"]: h(login("demo.stakeholder@example.com", ctx.password)),
    }
    comparison = Seeded(
        ctx.h_pm, ctx.drone["id"], types["Tender evaluation"], "Evaluate the battery supply tender",
        "Which tender should be awarded the supply of flight batteries for three years?",
        moderator={"type": "user", "id": ctx.demo_admin["user_id"]},
    )
    comparison.scoring(scoring_mode="independent", spread_threshold=2)
    comparison.criterion("Energy density", weight=3, lowest_meaning="Under 180 Wh/kg", highest_meaning="Over 260 Wh/kg")
    comparison.criterion("Price per flight hour", weight=4)
    comparison.criterion("Security of supply", weight=3)
    comparison.criterion(
        "Tendered price of one battery pack", criterion_type="number", unit="EUR", is_weighted=True, weight=2,
        number_scoring={"method": "order", "best": "lowest", "top": 5, "middle": 3, "bottom": 1},
    )
    comparison.criterion("Delivery offered", criterion_type="text")
    for name, supplier in (("Tender A", "Example Cells"), ("Tender B", "Example Power"), ("Tender C", "Example Energy")):
        comparison.option(f"{name}: {supplier}", supplier=supplier)
    given: tuple[tuple[Row, ...], ...] = (
        (("pass", 4, 3, 4), ("pass", 3, 5, 2), ("pass", 5, 2, 4)),
        (("pass", 4, 3, 1), ("pass", 3, 4, 3), ("fail", 5, 2, 4)),
        (("pass", 3, 3, 5), ("pass", 3, 5, 2), ("pass", 4, 2, 3)),
    )
    for (user_id, headers), rows in zip(people.items(), given, strict=True):
        evaluator = comparison.evaluator(user_id)
        comparison.score(*rows, path=f"evaluators/{evaluator}/scores", headers=headers)
        comparison.send("POST", f"evaluators/{evaluator}/submit", {}, headers)
    comparison.versioned("POST", "scoring/open")
    comparison.score(
        ("pass", 4, 3, None, number(412.5), text("First delivery after **6 weeks**, then monthly.")),
        ("pass", 3, 5, None, number(365), text("First delivery after **14 weeks**.")),
        (None, None, None, None, number(540), text("From stock, within 2 weeks.")),
    )


def _tablet(ctx: SeedContext, types: dict[str, str]) -> None:
    """A comparison whose scores are still sealed: one evaluator has submitted and the other has not begun."""
    comparison = Seeded(
        ctx.h_pm, ctx.drone["id"], types["Product selection"], "Choose the ground crew tablet",
        "Which tablet should the ground crew use in rain and direct sunlight?", due_date=(date.today() + timedelta(days=7)).isoformat(),
    )
    comparison.scoring(scoring_mode="independent", spread_threshold=2)
    comparison.criterion("Readable in sunlight", weight=3)
    comparison.criterion("Usable with gloves", weight=2)
    comparison.criterion("Battery life", weight=1)
    comparison.criterion("Mass with the case", criterion_type="number", unit="g")
    comparison.criterion(
        "Spare parts in stock", criterion_type="pass_fail", is_mandatory=False, is_weighted=True, weight=1, pass_score=4, fail_score=2,
    )
    for label in ("Rugged tablet, 10 inch", "Consumer tablet in a case", "Handheld controller with a screen"):
        comparison.option(label)
    comparison.score(*((None, None, None, number(mass)) for mass in (1180, 860, 690)))
    comparison.evaluator(ctx.demo_admin["user_id"])
    engineer = h(login("demo.engineer@example.com", ctx.password))
    evaluator = comparison.evaluator(ctx.demo_engineer["user_id"])
    comparison.score(
        (5, 4, 4, None, "pass"), (2, 2, 3, None, "pass"), (3, 5, 5, None, "fail"), path=f"evaluators/{evaluator}/scores", headers=engineer,
    )
    comparison.send("POST", f"evaluators/{evaluator}/submit", {}, engineer)


def _landing_gear(ctx: SeedContext, types: dict[str, str]) -> None:
    """A small comparison that is approved."""
    comparison = Seeded(
        ctx.h_pm, ctx.drone["id"], types["Solution selection"], "Choose the landing gear material",
        "Which material should the landing gear be made of?",
    )
    comparison.criterion("Mass", weight=2)
    comparison.criterion("Impact strength", weight=3)
    for label in ("Carbon fibre tube", "Glass-filled nylon", "Aluminium"):
        comparison.option(label)
    comparison.score((5, 3), (4, 5), (2, 4))
    comparison.conclude(
        1, summary="Glass-filled nylon absorbs a hard landing best and is only 12 g heavier than carbon fibre.",
        recommendation="Use **glass-filled nylon**.",
    )
    comparison.versioned("POST", "approve", comment="Agreed at the design review.")


def _enforce_for_tenders(ctx: SeedContext) -> None:
    """The organisation enforces a criterion for every tender evaluation."""
    types = f"orgs/{ctx.org['id']}/{MODULE_PATH}/comparison-types"
    tender = next(row for row in call(ctx.h_pm, "GET", types) if row["name"] == "Tender evaluation")
    first, *others = tender["template"]["criteria"]
    call(ctx.h_pm, "PATCH", f"{types}/{tender['id']}", {"template": {
        **tender["template"], "criteria": [{**first, "is_enforced": True}, *others],
    }})


def _enforce_for_products(ctx: SeedContext) -> None:
    """The project enforces a criterion for product selections that are in progress: one has it, and one is asked for it."""
    listed = f"projects/{ctx.drone['id']}/{MODULE_PATH}/comparison-types"
    # By name: a type has another id in the project once a comparison uses it.
    products = next(row for row in call(ctx.h_pm, "GET", listed) if row["name"] == "Product selection")
    rule = {
        "label": "Data stays in the country", "criterion_type": "pass_fail", "is_enforced": True,
        "description": "Flight and maintenance records are stored in the country of operation.",
    }
    call(ctx.h_pm, "PUT", f"{listed}/{products['id']}", {
        "template": {**products["template"], "criteria": [rule, *products["template"]["criteria"]]},
    })


def seed_comparisons(ctx: SeedContext) -> None:
    """Seeds the options comparisons of the demonstration organisation.

    Args:
        ctx: The run's shared records; the steps this one needs have set their names on it.
    """
    print("Seeding Options comparisons on Falcon-3: architecture elements with a Decision, products, Pain Points weighted in"
          " pairs, a tender in moderation, a comparison with sealed scores and an approved one, with enforced criteria...")
    _enforce_for_tenders(ctx)
    listed = call(ctx.h_pm, "GET", f"projects/{ctx.drone['id']}/{MODULE_PATH}/comparison-types")
    types = {row["name"]: row["id"] for row in listed}
    for seed in (_positioning, _maintenance, _pain_points, _tender, _tablet, _landing_gear):
        seed(ctx, types)
    _enforce_for_products(ctx)
