"""
Module: schemas.record_subscription

The response of the generic record subscription state (`routers.record_subscriptions`): whether the caller follows a
record and what the record's Watching tab may offer them.
"""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel


class RecordSubscriptionOut(BaseModel):
    """The caller's relation to one record's watchers.

    Attributes:
        subscribed: True when the caller follows the record themselves (a group they belong to that watches it is
            listed with the other watchers).
        can_manage_watchers: True when the caller may add and remove other users and groups as watchers.
        organization_id: The project's organisation, for the picker of users and groups.
    """

    subscribed: bool
    can_manage_watchers: bool
    organization_id: UUID
