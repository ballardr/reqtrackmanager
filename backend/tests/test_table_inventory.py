"""
Pins scripts/generate_table_inventory.py: the table inventory in the architecture document lists every table and is current.

Skipped when the documentation tree is not visible (the backend container mounts only backend/).
"""

import sys
from pathlib import Path

import pytest

from app.database import Base

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "generate_table_inventory.py"
DOCUMENT = Path(__file__).resolve().parents[2] / "docs" / "solution-architecture.md"

pytestmark = pytest.mark.skipif(not (SCRIPT.is_file() and DOCUMENT.is_file()), reason="documentation tree not available")

sys.path.insert(0, str(SCRIPT.parent))
generator = pytest.importorskip("generate_table_inventory")


def test_every_table_has_one_owner():
    listed = [table for tables in generator.owners().values() for table in tables]
    assert sorted(listed) == sorted(Base.metadata.tables)


def test_the_committed_inventory_is_current():
    current = DOCUMENT.read_text()
    assert generator.merged(current, generator.render()) == current, (
        "run python scripts/generate_table_inventory.py from backend/"
    )
