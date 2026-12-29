"""System Architecture: stored link types name the element type

Revision ID: 0259
Revises: 0258
Create Date: 2026-12-29

Replaces the unregistered type name `system_element` with `architecture_element` in the source and target restrictions
of every link type, organisation-wide and project-local. An organisation's link types are created from a seed once and
never rewritten from it, so the corrected seeds reach only organisations that have not created the types yet. The order
of the list is kept and a name already present is not doubled.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0259"
down_revision: str | None = "0258"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS = ("allowed_source_types", "allowed_target_types")


def _replace(old: str, new: str, where: str = "") -> None:
    """Replaces one type name in both restriction columns.

    Args:
        old: The name to replace.
        new: The name to store.
        where: A further SQL condition on the rows, starting with `AND`.
    """
    for column in _COLUMNS:
        op.execute(
            f"""
            UPDATE requirement_link_type_definitions AS t
            SET {column} = (
                SELECT jsonb_agg(name ORDER BY position)
                FROM (
                    SELECT CASE WHEN value = '{old}' THEN '{new}' ELSE value END AS name, min(ordinality) AS position
                    FROM jsonb_array_elements_text(t.{column}) WITH ORDINALITY
                    GROUP BY 1
                ) AS names
            )
            WHERE t.{column} @> '["{old}"]'::jsonb {where}
            """
        )


def upgrade() -> None:
    """Names the registered type in every stored restriction."""
    _replace("system_element", "architecture_element")


def downgrade() -> None:
    """Restores the reserved name on the two link types seeded with it."""
    _replace("architecture_element", "system_element", "AND t.forward_name IN ('Impacts', 'Uses')")
