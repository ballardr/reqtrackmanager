"""
Module: modules.workflow_capture.errors

The refusals the module's rules raise. A router answers each with the HTTP status it carries, and a file import reports
it against the row.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any


class RuleError(Exception):
    """A change the rules refuse.

    Attributes:
        status_code: The HTTP status the router answers with (400 for a bad reference, 404 for a missing record, 409 for a
            conflict with the record's state or version).
    """

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class VersionConflict(RuleError):
    """The record changed since the version the caller based the save on."""

    def __init__(self) -> None:
        super().__init__("This record was changed by someone else. Reload it and apply your change again.", 409)


class WorkflowInvalid(RuleError):
    """The workflow's content has errors, so it cannot be submitted or approved.

    Attributes:
        problems: Everything the flow check found (`validation.Problem`).
    """

    def __init__(self, problems: Sequence[Any]) -> None:
        errors = sum(1 for problem in problems if problem.severity == "error")
        noun = "error" if errors == 1 else "errors"
        super().__init__(f"The flow check found {errors} {noun}. Check the workflow and correct them first.", 409)
        self.problems = list(problems)


class WorkflowLocked(RuleError):
    """A change to an Approved workflow, which is read-only until a revision is started."""

    def __init__(self) -> None:
        super().__init__("This workflow is approved. Start a revision to change it.", 409)


class WorkflowCalled(RuleError):
    """A change would take away a workflow that something else calls.

    Attributes:
        used_by: The callers the person may be told about, and how many more there are (`schemas.UsedByOut`).
    """

    def __init__(self, used_by: Any, remedy: str, *, noun: str = "a workflow this would remove") -> None:
        count = len(used_by.callers) + used_by.hidden
        called = "1 step calls" if count == 1 else f"{count} steps call"
        super().__init__(f"{called} {noun}. Remove those calls before {remedy}.", 409)
        self.used_by = used_by


class StepsInUse(RuleError):
    """A change would remove steps that have links or comments, and the caller did not say what to do with them.

    Attributes:
        steps: `(step id, code)` of each affected step.
    """

    def __init__(
        self, steps: Sequence[tuple[uuid.UUID, str]],
        remedy: str = "Delete again, choosing to remove their links, to continue.",
    ) -> None:
        codes = ", ".join(code for _, code in steps)
        super().__init__(f"These steps have links or comments: {codes}. {remedy}", 409)
        self.steps = list(steps)
