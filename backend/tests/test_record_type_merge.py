"""Tests for `services.record_type_merge`: the completeness of the table lists a record type merge relies on, and the
rewrite of a record type named inside a rule's JSON."""

from __future__ import annotations

from app.database import Base, engine
from app.modules import registry
from app.services import record_type_merge as merge


def test_every_column_that_names_a_record_type_is_listed_or_excused():
    """A table that names a record type and is neither retyped nor excused would keep pointing at a retired type."""
    missing = sorted(merge.type_string_columns() - merge.covered_columns())
    assert not missing, f"Add each of these to record_type_merge (ID_RETYPES, NAME_RETYPES) or NOT_RECORD_TYPE_COLUMNS: {missing}"


def test_every_listed_column_exists():
    """A listed table or column that no longer exists would make the merge fail at upgrade time."""
    registry.import_all_module_models()
    for spec in merge.ID_RETYPES:
        table = Base.metadata.tables[spec.table]
        assert spec.type_column in table.c and spec.id_column in table.c, spec
    for name_spec in merge.NAME_RETYPES:
        table = Base.metadata.tables[name_spec.table]
        assert name_spec.type_column in table.c, name_spec
        assert all(column in table.c for column in name_spec.key), name_spec
        if name_spec.subtype_column:
            assert name_spec.subtype_column in table.c, name_spec
    for column in merge.NOT_RECORD_TYPE_COLUMNS:
        table_name, _, column_name = column.partition(".")
        assert column_name in Base.metadata.tables[table_name].c, column


def test_every_merge_spec_has_a_merge_function():
    """`retype_names` raises for a `merge` spec without a callable."""
    with engine.connect() as conn:
        functions = merge.config_merges(merge.MergeLog(conn, "old", "new"))
    wanted = {spec.table for spec in merge.NAME_RETYPES if spec.rule == "merge"}
    assert wanted == set(functions)


def test_a_rule_names_the_target_type_and_sub_type_after_the_rewrite():
    rule = {"all": [{"artefact_type": "future_state", "link": "x"}, {"artefact_type": "risk", "subtype": "Operational"}]}
    rewritten = merge.retype_json(rule, "future_state", "strategy", "Future state")
    assert rewritten["all"][0] == {"artefact_type": "strategy", "link": "x", "subtype": "Future state"}
    assert rewritten["all"][1] == {"artefact_type": "risk", "subtype": "Operational"}
    assert rule["all"][0]["artefact_type"] == "future_state"


_LAYOUT_CHANGE = merge.LayoutRetype(
    "future_state", "strategy", {"desired_state": "desired_future_state", "outcomes": "expected_outcomes"},
    {"field": "strategy_type", "op": "eq", "value": "Future state"},
)


def _layout_tree() -> dict:
    """A document layout with a block over the old type, an unrelated block and a sheet with a join."""
    return {
        "type": "document",
        "children": [
            {
                "type": "each", "as": "fs",
                "source": {"record_type": "future_state", "where": [{"field": "status", "op": "eq", "value": "draft"}],
                           "sort": [{"field": "outcomes"}]},
                "children": [
                    {"type": "text", "text": "{{fs.title}}: {{fs.desired_state}} / {{other.desired_state}}"},
                    {"type": "if", "when": {"ref": "fs.outcomes", "op": "present"}, "children": []},
                ],
            },
            {"type": "each", "source": {"record_type": "risk"}, "children": [{"type": "text", "text": "{{record.outcomes}}"}]},
            {
                "type": "sheet", "name": "S", "source": {"record_type": "requirement"}, "as": "req",
                "joins": [{"as": "state", "source": {"record_type": "future_state", "linked_from": "req"}}],
                "columns": [{"field": "title"}, {"field": "desired_state", "from": "state"}, {"field": "outcomes", "from": "req"}],
            },
        ],
    }


def test_layout_retype_moves_sources_fields_and_references_and_reverses():
    """A source of the old type becomes the new type with the type condition and renamed fields wherever it is read; sources of other
    types are untouched; the reverse rewrite restores the original tree."""
    tree = _layout_tree()
    changed = merge.retype_layout_tree(tree, _LAYOUT_CHANGE)
    each, other, sheet = changed["children"]
    assert each["source"]["record_type"] == "strategy"
    assert each["source"]["where"] == [{"field": "status", "op": "eq", "value": "draft"}, _LAYOUT_CHANGE.condition]
    assert each["source"]["sort"] == [{"field": "expected_outcomes"}]
    assert each["children"][0]["text"] == "{{fs.title}}: {{fs.desired_future_state}} / {{other.desired_state}}"
    assert each["children"][1]["when"]["ref"] == "fs.expected_outcomes"
    assert other == tree["children"][1]
    assert sheet["joins"][0]["source"]["record_type"] == "strategy"
    assert sheet["columns"] == [{"field": "title"}, {"field": "desired_future_state", "from": "state"}, {"field": "outcomes", "from": "req"}]
    assert tree == _layout_tree()
    assert merge.retype_layout_tree(changed, _LAYOUT_CHANGE.reversed()) == tree


def test_layout_reverse_leaves_a_source_that_has_no_type_condition():
    """A strategy source that reads every type cannot become a future-state source, so it stays."""
    tree = {"type": "each", "source": {"record_type": "strategy"}, "children": []}
    assert merge.retype_layout_tree(tree, _LAYOUT_CHANGE.reversed()) == tree
