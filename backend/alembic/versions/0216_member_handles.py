"""Member handles: name parts on users, the handle rule on organisations and the handles themselves

Revision ID: 0216
Revises: 0215
Create Date: 2026-12-03

Adds `users.given_name` / `users.family_name`, `organizations.handles_enabled` / `handles_self_service` / `handle_rule` and the
`organization_handles` table, then gives every existing member a handle from the default rule (the display name split
into first and last word, as no name parts are stored yet). Guarded so a database built from the current models passes.
"""

import hashlib
import hmac
import uuid
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app import handle_rules
from app.config import get_settings
from app.handle_rules import NameParts

revision: str = "0216"
down_revision: str | None = "0215"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _hash(organization_id: uuid.UUID, handle: str) -> str:
    """The keyed hash `services.handles.hash_handle` stores, repeated here so the migration needs no service."""
    message = f"handle:{organization_id}:{handle}".encode()
    return hmac.new(get_settings().app_secret_encryption_key.encode(), message, hashlib.sha256).hexdigest()


def upgrade() -> None:
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS given_name VARCHAR(255)")
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS family_name VARCHAR(255)")
    op.execute("ALTER TABLE organizations ADD COLUMN IF NOT EXISTS handles_enabled BOOLEAN NOT NULL DEFAULT true")
    op.execute("ALTER TABLE organizations ADD COLUMN IF NOT EXISTS handles_self_service BOOLEAN NOT NULL DEFAULT true")
    op.execute(
        "ALTER TABLE organizations ADD COLUMN IF NOT EXISTS handle_rule VARCHAR(100) NOT NULL DEFAULT '{family}{given:1}'"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS organization_handles (
            id UUID PRIMARY KEY,
            organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            user_id UUID REFERENCES users(id) ON DELETE SET NULL,
            handle VARCHAR(32),
            handle_hash VARCHAR(64) NOT NULL,
            source VARCHAR(12) NOT NULL,
            released_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_organization_handles_hash UNIQUE (organization_id, handle_hash)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_organization_handles_organization_id ON organization_handles (organization_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_organization_handles_user ON organization_handles (user_id)")
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_organization_handles_current ON organization_handles (organization_id, user_id) "
        "WHERE released_at IS NULL AND user_id IS NOT NULL"
    )
    _backfill()


def _backfill() -> None:
    """Numbers existing members in the order they joined, so the same people get the same handles on every run."""
    bind = op.get_bind()
    rows = bind.execute(sa.text(
        """
        SELECT r.organization_id, u.id, u.display_name, u.email, u.given_name, u.family_name, o.handle_rule
        FROM (SELECT organization_id, user_id, MIN(created_at) AS joined FROM user_org_roles GROUP BY organization_id, user_id) r
        JOIN users u ON u.id = r.user_id
        JOIN organizations o ON o.id = r.organization_id
        WHERE NOT EXISTS (
            SELECT 1 FROM organization_handles h
            WHERE h.organization_id = r.organization_id AND h.user_id = r.user_id AND h.released_at IS NULL
        )
        ORDER BY r.organization_id, r.joined, u.id
        """
    )).all()
    taken: dict[uuid.UUID, set[str]] = {}
    for organization_id, user_id, display_name, email, given, family, rule in rows:
        if given or family:
            parts, source = NameParts(given or "", family or "", email), "generated"
        else:
            first, last = handle_rules.split_display_name(display_name)
            parts, source = NameParts(first, last, email), "guessed"
        if organization_id not in taken:
            taken[organization_id] = {h for (h,) in bind.execute(
                sa.text("SELECT handle_hash FROM organization_handles WHERE organization_id = :o"), {"o": organization_id}
            )}
        used = taken[organization_id]
        for candidate in handle_rules.candidates(rule, parts):
            digest = _hash(organization_id, candidate)
            if digest in used:
                continue
            used.add(digest)
            bind.execute(
                sa.text(
                    "INSERT INTO organization_handles (id, organization_id, user_id, handle, handle_hash, source, created_at, updated_at) "
                    "VALUES (:id, :o, :u, :h, :d, :s, now(), now())"
                ),
                {"id": uuid.uuid4(), "o": organization_id, "u": user_id, "h": candidate, "d": digest, "s": source},
            )
            break


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS organization_handles")
    op.execute("ALTER TABLE organizations DROP COLUMN IF EXISTS handle_rule")
    op.execute("ALTER TABLE organizations DROP COLUMN IF EXISTS handles_self_service")
    op.execute("ALTER TABLE organizations DROP COLUMN IF EXISTS handles_enabled")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS family_name")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS given_name")
