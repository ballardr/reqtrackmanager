"""
Module: modules.architecture.diagram_text_fields

The account of every stored column the diagram text format can say something about: the grammar element that carries it, or
the reason it is left out.

Responsibilities:
- Name, for each table behind a drawn diagram, every column as `covered` (and by which part of the text) or `excluded` (and
  why), so a column added later cannot be missed silently.
- Keep a test (`test_architecture_diagram_text_fields`) that fails when a column of a listed table is in neither list.

Design decisions:
- A column that is excluded keeps its stored value when a line for the record is applied; only the columns the grammar names
  are ever written by a text.
- System columns (identifiers, timestamps, the version) are one shared list, not repeated per table.
- A table whose rows the text never reads or writes is listed whole (`UNREAD_TABLES`) with its reason.

Dependencies: none (data only); the test reads it against the models.
"""

from __future__ import annotations

#: Columns every record has and the text never carries (the version is the lock of the apply, not a field of a line).
SYSTEM_COLUMNS = frozenset({"id", "created_at", "updated_at", "creator_id", "version"})

#: `{table: ({column: where it is written}, {column: why it is left out})}` for the tables the text reads or writes.
FIELDS: dict[str, tuple[dict[str, str], dict[str, str]]] = {
    "architecture_elements": (
        {
            "unique_code": "the record code", "name": 'the quoted name', "description": "desc=", "display_note": "note=",
            "element_type_id": "[type]", "parent_id": "indentation or parent=", "project_id": "who owns it (a qualified code)",
            "organization_id": "who owns it (a qualified code)",
        },
        {
            "owner_type": "the accountable person or group is set on the record's page, where a picker lists who can be named",
            "owner_id": "the accountable person or group is set on the record's page, where a picker lists who can be named",
            "symbol_id": "a drawing chosen from the symbol library, which a picture shows better than a name",
            "folder_id": "where the list files the record, not part of the drawing",
            "status": "a status move has its own rules and permissions",
        },
    ),
    "architecture_connections": (
        {
            "unique_code": "the record code", "name": "name=", "connection_type_id": "[type]", "source_element_id": "the source of ->",
            "target_element_id": "the target of ->", "source_port_id": "src-port=", "target_port_id": "dst-port=", "protocol": "protocol=",
            "description": "desc=", "project_id": "the project of the diagram",
        },
        {
            "folder_id": "where the list files the record, not part of the drawing",
            "status": "a status move has its own rules and permissions",
        },
    ),
    "architecture_diagrams": (
        {
            "connection_detail": "detail= in the header", "line_hops": "hops= in the header", "show_connection_names": "names= in the header",
            "line_shape": "shape= in the header", "unique_code": "the diagram itself", "project_id": "the diagram itself",
        },
        {
            "name": "the diagram's title is edited on its page",
            "purpose": "the diagram's description is edited on its page",
            "scope_element_id": "changing the scope removes the boundary boxes, so it is an explicit change on the page",
            "folder_id": "where the list files the diagram, not part of the drawing",
            "status": "a status move has its own rules and permissions",
        },
    ),
    "architecture_diagram_placements": (
        {"diagram_id": "the diagram itself", "element_id": "an element line (its presence places it)"},
        {
            "x": "positions are not in the text: a box keeps its place and a new one takes a free place",
            "y": "positions are not in the text: a box keeps its place and a new one takes a free place",
            "width": "sizes are not in the text: a box keeps its size",
            "height": "sizes are not in the text: a box keeps its size",
            "collapsed": "a view state of the editor, not a property of the model",
        },
    ),
    "architecture_diagram_anchors": (
        {
            "connection_id": "the connection line a route belongs to", "source_element_id": "the connection's source",
            "target_element_id": "the connection's target", "source_point": "via= (first end)", "target_point": "via= (second end)",
            "points": "bends=", "line_shape": "shape=",
        },
        {"diagram_id": "the diagram itself"},
    ),
    "architecture_diagram_notes": (
        {
            "title": "title=", "text": "text=", "tone": "tone=", "text_align": "align=", "size_mode": "size=",
            "sort_order": "the order of the note lines", "diagram_id": "the diagram itself", "state_machine_diagram_id": "the diagram itself",
        },
        {
            "x": "positions are not in the text: a note keeps its place and a new one takes a free place",
            "y": "positions are not in the text: a note keeps its place and a new one takes a free place",
            "width": "sizes are not in the text: a note keeps its size",
            "height": "sizes are not in the text: a note keeps its size",
        },
    ),
    "architecture_note_leaders": (
        {
            "note_id": "the note itself", "kind": "to= (an element, a connection or a state)", "element_id": "to=",
            "connection_id": "to=", "state_id": "to=", "sort_order": "the order of the targets in to=",
        },
        {
            "transition_id": "a transition has no code to name it by, so a leader to one is kept as drawn",
            "x": "a leader to a free point is kept as drawn",
            "y": "a leader to a free point is kept as drawn",
            "start_point": "how a leader is drawn is appearance, kept as drawn",
            "points": "how a leader is drawn is appearance, kept as drawn",
            "line_shape": "how a leader is drawn is appearance, kept as drawn",
            "start_style": "how a leader is drawn is appearance, kept as drawn",
            "end_style": "how a leader is drawn is appearance, kept as drawn",
        },
    ),
    "architecture_state_machine_diagrams": (
        {
            "line_hops": "hops= in the header", "line_shape": "shape= in the header", "unique_code": "the diagram itself",
            "project_id": "the diagram itself",
        },
        {
            "name": "the diagram's title is edited on its page",
            "description": "the diagram's description is edited on its page",
            "element_id": "the element a state machine describes is chosen when it is created",
            "folder_id": "where the list files the diagram, not part of the drawing",
            "status": "a status move has its own rules and permissions",
        },
    ),
    "architecture_states": (
        {
            "unique_code": "the record code", "name": "the quoted name", "description": "desc=", "kind": "[initial], [final] or [choice]",
            "parent_state_id": "indentation", "entry_action": "entry=", "exit_action": "exit=", "activity": "do=", "label": "label=",
            "label_position": "label-at=", "state_machine_diagram_id": "the diagram itself", "project_id": "the project of the diagram",
        },
        {
            "x": "positions are not in the text: a state keeps its place and a new one takes a free place",
            "y": "positions are not in the text: a state keeps its place and a new one takes a free place",
            "width": "sizes are not in the text: a state keeps its size",
            "height": "sizes are not in the text: a state keeps its size",
            "collapsed": "a view state of the editor, not a property of the model",
        },
    ),
    "architecture_transitions": (
        {
            "source_state_id": "the source of ->", "target_state_id": "the target of ->", "event": "the event after the colon",
            "guard": "the guard in square brackets", "action": "the action after the slash", "description": "desc=",
            "source_point": "via= (first end)", "target_point": "via= (second end)", "points": "bends=", "line_shape": "shape=",
            "state_machine_diagram_id": "the diagram itself",
        },
        {"sort_order": "a new transition is added last; the order of the lines is not a stored order"},
    ),
}

#: Tables behind a diagram that the text neither reads nor writes, and why.
UNREAD_TABLES: dict[str, str] = {
    "architecture_ports": "a port is named only by a connection line (src-port=, dst-port=); ports are added on the element's page",
    "architecture_diagram_boundaries": "a boundary box follows the diagram's scope, which is changed on the diagram's page",
    "architecture_diagram_toggles": "a view toggle filters what is drawn, by a rule over types, domains and tags, and has its own editor",
    "architecture_diagram_toggle_members": "a view toggle filters what is drawn, by a rule over types, domains and tags, and has its own editor",
    "architecture_connection_realisations": "a realisation joins two connections across layers and is edited on the connection's page",
}
