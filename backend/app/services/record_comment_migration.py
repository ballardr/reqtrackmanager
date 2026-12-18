"""
Module: services.record_comment_migration

The SQL a module's migration runs to move a record type's own comment tables onto the shared `record_comments` and
`record_comment_files` tables, and to move them back on a downgrade.

Responsibilities:
- `move_comments_up`: copy the type's comments, comment files and reactions into the shared tables keeping every id,
  author, time and edit stamp, then drop the type's own tables.
- `move_comments_down`: recreate the type's own tables, copy back the type's ordinary comments, and remove them from the
  shared tables.

Design decisions:
- Plain SQL against table names, never ORM models: a migration must not depend on models that later changes remove.
- A comment's owner is read from its record: the record's project, else its organisation (`has_organization`).
- A downgrade restores only ordinary comments with an author (a pinned thread and an unknown author have no home in the
  own tables), so it is lossy for types that never had them, which is none.

Dependencies: `alembic.op`.
"""

from __future__ import annotations

from dataclasses import dataclass

from alembic import op


@dataclass(frozen=True)
class OwnComments:
    """One record type's own comment tables.

    Attributes:
        artefact_type: The registered artefact type the shared rows carry.
        record_table: The record's table.
        fk: The comment table's column naming the record.
        comment_table: The type's own comment table.
        file_table: The type's own comment-file table.
        has_organization: Whether the record table has an `organization_id` column (an organisation-owned record).
        row_filter: SQL condition on the comment table (alias `c`) selecting this type's rows when several types share
            one comment table.
        reaction_table: The own reaction table (columns `comment_id`, `user_id`), copied when set.
        drop: Whether to drop the own tables after the copy (the last of several types sharing them passes `True`).
    """

    artefact_type: str
    record_table: str
    fk: str
    comment_table: str
    file_table: str
    has_organization: bool = False
    row_filter: str = ""
    reaction_table: str | None = None
    drop: bool = True


def move_comments_up(spec: OwnComments) -> None:
    """Copies the type's comments and files into the shared tables and drops the own tables. Safe to run when the own
    tables are already gone."""
    owner_org = "CASE WHEN r.project_id IS NULL THEN r.organization_id END" if spec.has_organization else "NULL"
    reaction_copy = (
        f"""IF to_regclass('{spec.reaction_table}') IS NOT NULL THEN
                INSERT INTO record_comment_reactions (id, comment_id, user_id, created_at, updated_at)
                SELECT x.id, x.comment_id, x.user_id, x.created_at, x.updated_at
                FROM {spec.reaction_table} x WHERE x.comment_id IN (SELECT id FROM record_comments)
                ON CONFLICT DO NOTHING;
            END IF;"""
        if spec.reaction_table else ""
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF to_regclass('{spec.comment_table}') IS NOT NULL THEN
                INSERT INTO record_comments (
                    id, project_id, organization_id, artefact_type, record_id, pin_id, author_id, body, edited_at,
                    created_at, updated_at
                )
                SELECT c.id, r.project_id, {owner_org}, '{spec.artefact_type}', c.{spec.fk}, NULL, c.author_id, c.body,
                       c.edited_at, c.created_at, c.updated_at
                FROM {spec.comment_table} c JOIN {spec.record_table} r ON r.id = c.{spec.fk}
                WHERE (r.project_id IS NOT NULL {"OR r.organization_id IS NOT NULL" if spec.has_organization else ""})
                {f"AND {spec.row_filter}" if spec.row_filter else ""}
                ON CONFLICT (id) DO NOTHING;
            END IF;
            IF to_regclass('{spec.file_table}') IS NOT NULL THEN
                INSERT INTO record_comment_files (id, comment_id, file_id, uploaded_by, created_at, updated_at)
                SELECT f.id, f.comment_id, f.file_id, f.uploaded_by, f.created_at, f.updated_at
                FROM {spec.file_table} f WHERE f.comment_id IN (SELECT id FROM record_comments)
                ON CONFLICT (id) DO NOTHING;
            END IF;
            {reaction_copy}
        END $$
        """
    )
    if spec.drop:
        if spec.reaction_table:
            op.execute(f"DROP TABLE IF EXISTS {spec.reaction_table}")
        op.execute(f"DROP TABLE IF EXISTS {spec.file_table}")
        op.execute(f"DROP TABLE IF EXISTS {spec.comment_table}")


def move_comments_down(spec: OwnComments) -> None:
    """Recreates the type's own tables, copies its ordinary comments and their files back, and removes them from the
    shared tables."""
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {spec.comment_table} (
            id UUID PRIMARY KEY,
            {spec.fk} UUID NOT NULL REFERENCES {spec.record_table}(id) ON DELETE CASCADE,
            author_id UUID NOT NULL REFERENCES users(id),
            body TEXT NOT NULL,
            edited_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {spec.file_table} (
            id UUID PRIMARY KEY,
            comment_id UUID NOT NULL REFERENCES {spec.comment_table}(id) ON DELETE CASCADE,
            file_id UUID NOT NULL REFERENCES file_assets(id) ON DELETE CASCADE,
            uploaded_by UUID NOT NULL REFERENCES users(id),
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL
        )
        """
    )
    op.execute(f"CREATE INDEX IF NOT EXISTS ix_{spec.file_table}_comment_id ON {spec.file_table} (comment_id)")
    op.execute(
        f"""
        INSERT INTO {spec.comment_table} (id, {spec.fk}, author_id, body, edited_at, created_at, updated_at)
        SELECT id, record_id, author_id, body, edited_at, created_at, updated_at FROM record_comments
        WHERE artefact_type = '{spec.artefact_type}' AND pin_id IS NULL AND author_id IS NOT NULL
        ON CONFLICT (id) DO NOTHING
        """
    )
    op.execute(
        f"""
        INSERT INTO {spec.file_table} (id, comment_id, file_id, uploaded_by, created_at, updated_at)
        SELECT f.id, f.comment_id, f.file_id, f.uploaded_by, f.created_at, f.updated_at
        FROM record_comment_files f WHERE f.comment_id IN (SELECT id FROM {spec.comment_table}) AND f.uploaded_by IS NOT NULL
        ON CONFLICT (id) DO NOTHING
        """
    )
    op.execute(f"DELETE FROM record_comments WHERE artefact_type = '{spec.artefact_type}'")
