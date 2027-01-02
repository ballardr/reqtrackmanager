"""
Module: modules.decisions.comparisons.decision_drafts

A draft Decision written from a concluded options comparison, and the link that says the comparison supports it.

Responsibilities:
- `draft_decision`: creates the Decision and the link.

Design decisions:
- The comparison supports a choice and does not make it. The Decision is a draft with the comparison's words as its starting text;
  nothing here updates it afterwards, and no move of the comparison changes it.
- Anyone who may create a Decision may create one from a comparison they can read. The link needs the right to edit the
  comparison, or to link one of the two; without it, or where a link rule refuses, the Decision is made and the person is told.
- Text that does not fit a field of the Decision is left out whole, with a sentence that names the comparison, so no formula or
  diagram is cut in half.
- The comparison's pictures are its own attachments, so they become their alternative text.

Dependencies: `matrix`, `modules.decisions.edits.stage_decision`, `services.reference_links`.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from decimal import Decimal

from fastapi import HTTPException, status

from app.models.organization import Organization
from app.modules.decisions.comparisons import matrix, parts, service
from app.modules.decisions.comparisons.conclusion import recommended
from app.modules.decisions.comparisons.enums import ComparisonStatus
from app.modules.decisions.comparisons.models import ComparisonOption
from app.modules.decisions.comparisons.parts import Work
from app.modules.decisions.comparisons.references import record_codes
from app.modules.decisions.comparisons.version_marks import current_version
from app.modules.decisions.comparisons.version_schemas import DecisionCreated, DecisionFromComparison
from app.modules.decisions.edits import MARKDOWN_LIMITS, stage_decision
from app.modules.decisions.models import Decision
from app.modules.decisions.service import (
    COMPARISON_ARTEFACT_TYPE,
    DECISION_ARTEFACT_TYPE,
    DECISION_SUBCOMPONENT_KEY,
    DECISIONS_MODULE_KEY,
    SUPPORTS_LINK_TYPE_FORWARD_NAME,
)
from app.modules.registry import is_module_subcomponent_enabled, read_artefact_summary
from app.services.codes import display_code
from app.services.link_graph import ArtefactResolver
from app.services.markdown_images import replace_picture
from app.services.markdown_text import MarkdownLimitError, image_references, validate_markdown
from app.services.reference_links import add_links

_TITLE_LIMIT: int = Decision.title.type.length or 300
#: The most options one field lists.
_LISTED = 200
_MARKS = re.compile(r"([\\`*_\[\]<>#|!~$])")
_STATES = {"incomplete": "incomplete", "ruled_out": "ruled out", "passed": "meets every mandatory criterion"}


def _plain(text: str) -> str:
    """Text a person typed as a name, as Markdown that shows the same characters on one line."""
    return _MARKS.sub(r"\\\1", " ".join(text.split()))


def _without_pictures(text: str) -> str:
    for reference in image_references(text):
        text = replace_picture(text, reference.file_id, None)
    return text


def _joined(field: str, code: str, pieces: Iterable[str | None]) -> str | None:
    """The pieces as paragraphs of one field, leaving out a piece the field cannot hold.

    Args:
        field: The Decision's field.
        code: The comparison's code, for the sentence that stands for what is left out.
        pieces: Markdown texts; blank ones are skipped.
    """
    note = f"Part of the text is left out here because of its size. See {code}."
    room = MARKDOWN_LIMITS[field] - len(note) - 2
    text, left_out = "", False
    for piece in pieces:
        if not piece:
            continue
        longer = f"{text}\n\n{piece}" if text else piece
        try:
            text = validate_markdown(longer, max_chars=room)
        except MarkdownLimitError:
            left_out = True
    return (f"{text}\n\n{note}" if text else note) if left_out else text or None


def _listed(lines: Sequence[str], code: str) -> str | None:
    """Lines as a list, the first ones only where there are many."""
    shown = [f"- {line}" for line in lines[:_LISTED]]
    if len(lines) > _LISTED:
        shown.append(f"- {len(lines) - _LISTED} more in {code}")
    return "\n".join(shown) or None


def _shown_names(work: Work) -> Callable[[str], str]:
    """How the Decision's text writes a name that starts with the code of one of the project's records: as a report does, with the
    project code where the organisation shows it everywhere. The reader's preference cannot apply to stored text."""
    db, project, comparison = work.db, work.project, work.comparison
    organization = db.get(Organization, project.organization_id)
    enforced = organization is not None and organization.enforce_code_everywhere
    codes = {comparison.unique_code, *record_codes(db, [comparison.id]).get(comparison.id, [])}

    def shown(name: str) -> str:
        code, space, rest = name.partition(" ")
        return f"{display_code(code, project.code, own_project_code=project.code, enforced=enforced)}{space}{rest}" if code in codes else name

    return shown


def _total(total: Decimal | None, highest: int) -> str:
    """A total with the highest possible one, as the screens write it: `3.8 / 5 (76%)`."""
    return "-" if total is None else f"{round(total, 2).normalize():f} / {highest} ({total * 100 / highest:.0f}%)"


def _considered(work: Work, grid: matrix.Matrix, shown: Callable[[str], str]) -> list[str]:
    """Each option with its supplier and result, in the order of the result."""
    ranked = grid.ranked_order()
    options = parts.options_by_id(work.db, work.comparison.id, {option.id for option in ranked[:_LISTED]})

    def line(row: matrix.OptionRow) -> str:
        option: ComparisonOption | None = options.get(row.id)
        result = grid.results[str(row.id)]
        said = f"rank {result.rank}, total {_total(result.total, work.comparison.scale_max)}" if result.rank is not None else _STATES[result.state]
        supplier = f" ({_plain(option.supplier)})" if option is not None and option.supplier else ""
        return f"**{_plain(shown(row.label))}**{supplier}: {said}"

    return [line(row) for row in ranked]


def draft_decision(work: Work, payload: DecisionFromComparison) -> DecisionCreated:
    """Creates a draft Decision from the comparison's conclusion. Does not commit, and changes nothing of the comparison.

    Args:
        work: The person and the comparison, which they may read and whose row is locked.
        payload: The Decision's type and, if wanted, its title.

    Raises:
        HTTPException: 404 while Decisions are off for the project; 409 for a comparison that is not concluded or approved; 400 for a
            type the project cannot use.
    """
    db, project, comparison = work.db, work.project, work.comparison
    if not is_module_subcomponent_enabled(db, project.id, DECISIONS_MODULE_KEY, DECISION_SUBCOMPONENT_KEY):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Decisions are not in use in this project.")
    if comparison.status not in (ComparisonStatus.CONCLUDED, ComparisonStatus.APPROVED):
        raise parts.conflict("A Decision can be created from a comparison that is Concluded or Approved.")
    grid = matrix.load(db, comparison)
    shown = _shown_names(work)
    chosen = [_plain(shown(option.label)) for option in recommended(grid)]
    version = current_version(db, comparison)
    code = shown(comparison.unique_code)
    origin = f"From options comparison {code}" + (f", version {version.version_number}." if version is not None else ".")
    words = {
        name: _without_pictures(getattr(comparison, name) or "") for name in ("question", "summary", "recommendation", "recommendation_reason")
    }
    statement = f"Select {chosen[0]}." if len(chosen) == 1 else "Select:\n\n" + (_listed(chosen, code) or "") if chosen else None
    decision = stage_decision(
        db, project, work.actor, title=payload.title or comparison.title[:_TITLE_LIMIT],
        decision_statement=statement or _plain(comparison.title), decision_type_id=payload.decision_type_id,
        context=_joined("context", code, [words["question"], origin]),
        options_considered=_joined("options_considered", code, [_listed(_considered(work, grid, shown), code)]),
        chosen_option=_joined("chosen_option", code, [_listed(chosen, code)]),
        rationale=_joined("rationale", code, [words["summary"], words["recommendation"], words["recommendation_reason"]]),
    )
    work.note("decision_created", {"decision": decision.unique_code, "decision_id": str(decision.id)})
    linked, notices = _link(work, decision)
    return DecisionCreated(decision_id=decision.id, unique_code=decision.unique_code, is_linked=linked, notices=notices)


def _link(work: Work, decision: Decision) -> tuple[bool, list[str]]:
    """Links the comparison to the Decision it supports, where the person and the link rules allow it.

    Returns:
        `(whether they are linked, notices)`.
    """
    db, project, comparison = work.db, work.project, work.comparison
    if not service.may_edit(db, work.actor, project, comparison):
        resolver = ArtefactResolver(db, project, work.actor.id)
        if not any(resolver.can_link(artefact_type) for artefact_type in (COMPARISON_ARTEFACT_TYPE, DECISION_ARTEFACT_TYPE)):
            return False, ["The Decision is not linked to the comparison, because you may not link either of them."]
    summary = read_artefact_summary(db, DECISION_ARTEFACT_TYPE, decision.id)
    assert summary is not None
    _, refused = add_links(
        db, project=project, actor_id=work.actor.id, source=(COMPARISON_ARTEFACT_TYPE, comparison.id),
        source_state=comparison.status.value, link_name=SUPPORTS_LINK_TYPE_FORWARD_NAME,
        targets=[(DECISION_ARTEFACT_TYPE, summary)], via=COMPARISON_ARTEFACT_TYPE,
    )
    return not refused, ["The Decision is not linked to the comparison, because a link rule does not allow it."] if refused else []
