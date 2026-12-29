"""
Module: models.column_info

Marks a mapped column with a fact its database type does not carry, through SQLAlchemy's `info`.

Responsibilities:
- `OPTIONAL_NAME`: a name or label a record may be stored without (a connection drawn with no text on its line), which a
  bundle import therefore leaves blank (`services.import_names`).

Design decisions: the owner of the table sets the mark, so core code holds no list of a module's columns.
"""

from __future__ import annotations

from typing import Any

OPTIONAL_NAME_KEY = "optional_name"
OPTIONAL_NAME: dict[Any, Any] = {OPTIONAL_NAME_KEY: True}
