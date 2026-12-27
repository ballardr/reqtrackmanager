"""
Module: schemas.combined_reads

Response shape of the combined reads (`routers.combined_reads`), for the API description. The routes write the body
themselves from the parts' own answers.
"""

from typing import Any

from pydantic import BaseModel


class CombinedReadPart(BaseModel):
    """The answer of one GET route.

    Attributes:
        path: The address, with its query, that returns this answer on its own.
        live: The answer can change without anything the person does, so a client uses it once.
        headers: The route's `X-` headers, lower case (`x-total-count`).
        body: The route's own response body.
    """

    path: str
    live: bool
    headers: dict[str, str]
    body: Any


class CombinedReadOut(BaseModel):
    """The parts that answered; one the caller may not read is absent."""

    parts: list[CombinedReadPart]
