"""
Module: schemas.configuration_lock

The API shape of a project setting a governance profile locks.

Responsibilities:
- `LockedSettingOut`: which setting, which profiles lock it and the value they require, so a screen can show a field as
  unavailable with its reason.
"""

from __future__ import annotations

from pydantic import BaseModel


class LockedSettingOut(BaseModel):
    """A setting a governance profile locks in a project.

    Attributes:
        key: The setting's registry key (`<module>:<setting>`).
        name: Its display name.
        sources: The names of the profiles that lock it.
        required: The value that must be held, in words.
        value: The value that must be held (text, a list, or a mapping whose entries are the ones locked).
    """

    key: str
    name: str
    sources: list[str]
    required: str
    value: str | list[str] | dict[str, str] | None = None
