"""
Module: modules.architecture.mcp_tools

Declares the System Architecture module's MCP tools: read, create, change, retire and delete for elements, ports,
connections and state machine diagrams (states, transitions), reading block diagrams, and reading, checking and applying the
text of both diagram kinds.

Responsibilities: one `McpToolDefinition` per project-router endpoint an agent needs, named with the module key prefix
(`architecture_create_element`); `build_mcp_tool_manifest` checks every path and method against the real routes. The
report tools (`report_mcp_tools`) are added in `module.py`.

Design decisions:
- A tool is a plain proxy to the endpoint the screen calls, so the route's Architect role, module and sub-component
  gates, visibility resolver and audit event always apply.
- Allocation, constraint, risk and decision links are ordinary artefact links (`create_artefact_link`); only realisation
  between connections has its own endpoint and tool.
- Block diagrams are drawings (placements, routes, notes): an agent reads the elements and lines they show
  (`architecture_get_diagram_view`), edits the model, and changes what a diagram contains through its text. State machine
  diagrams are structure and are edited record by record or through their text.
- The text tools are the diagram text routes (`diagram_text_routes`): read the text with its `version`, check an edited text
  (a preview writes nothing), then apply it. A preview is a `POST`, so a deployment that disables writes hides it.
- No tool changes access (collections, grants, symbol upload).
- Each deletion tool says archiving is the reversible alternative; the route refuses an element with children or
  connections.

Dependencies: `app.modules.registry` (`McpToolDefinition`) only, so the module imports with nothing else loaded.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Literal

from app.modules.registry import McpToolDefinition

_STATUSES = (
    "One of draft, under_review, active, withdrawn, rejected, abandoned; the server refuses a move it does not allow. A move "
    "to withdrawn records the reason Retired and a move to abandoned the reason Other; use withdraw_record or abandon_record "
    "to choose another."
)


def _param(name: str, kind: str, description: str, *, where: str, required: bool = False, nullable: bool = False) -> dict:
    """One tool parameter in the manifest's shape."""
    return {
        "name": name, "type": kind, "required": required, "in": where, "description": description, "nullable": nullable,
    }


def _path(name: str, description: str) -> dict:
    """A required path parameter."""
    return _param(name, "uuid", description, where="path", required=True)


def _body(name: str, kind: str, description: str, *, required: bool = False, nullable: bool = False) -> dict:
    """A body field; a field left out of an update is kept, and a `nullable` one accepts `null` to clear it."""
    return _param(name, kind, description, where="body", required=required, nullable=nullable)


def _query(name: str, kind: str, description: str) -> dict:
    """An optional query filter."""
    return _param(name, kind, description, where="query")


_PROJECT = _path("project_id", "The project.")
_ELEMENT = _path("element_id", "The element.")
_CONNECTION = _path("connection_id", "The connection.")
_DIAGRAM = _path("diagram_id", "The diagram.")
_MACHINE = _path("diagram_id", "The state machine diagram.")
_STATE = _path("state_id", "The state.")
_PORT = _path("port_id", "The port.")
_TRANSITION = _path("transition_id", "The transition.")
_VERSION = _body("version", "integer", "The record's `version` as last read (409 when another change came first).", required=True)
_MACHINE_VERSION = _body(
    "version",
    "integer",
    "The state machine diagram's `version` as last read; every change to its states and " "transitions raises it (409 when stale).",
    required=True,
)
_INCLUDE_ARCHIVED = _query("include_archived", "boolean", "Also list withdrawn, abandoned and rejected records.")
_OPEN_ONLY = _query("open_only", "boolean", "Leave out withdrawn and rejected records.")
_SEARCH = _query("search", "string", "Text matched against the code, name and description.")
_STATUS_FILTER = _query("status", "string", "Only records with this status.")


def _tool(
    name: str,
    description: str,
    method: Literal["GET", "POST", "PUT", "DELETE"],
    path: str,
    params: list[dict],
) -> McpToolDefinition:
    """A tool whose path is relative to the project router; `build_mcp_tools` puts the router's prefix in front."""
    return McpToolDefinition(name=name, description=description, method=method, path_template=path, params=[_PROJECT, *params])


def _required(fields: list[dict], names: set[str]) -> list[dict]:
    """`fields` with the ones named in `names` marked required (a create form's needs, over an update's all-optional set)."""
    return [{**p, "required": p["name"] in names} for p in fields]


_PORT_FIELDS = [
    _body("name", "string", "The port's name, unique on its element."),
    _body("direction", "string", "in, out or both, seen from the element."),
    _body(
        "connection_type_id", "uuid",
        "The connection type the port carries (from `architecture_list_connection_types`); null clears it.", nullable=True,
    ),
]

_ELEMENT_FIELDS = [
    _body("description", "string", "What the element is and does."),
    _body("display_note", "string", "A short note drawn inside the element's box (up to 500 characters)."),
    _body("element_type_id", "uuid", "The element type (from `architecture_list_element_types`)."),
    _body("parent_id", "uuid", "The element this one sits inside; null on an update makes it a top-level element.", nullable=True),
    _body("owner", "object", 'Who owns it: {"type": "user" | "org_group" | "project_group", "id": uuid}.'),
    _body("folder_id", "uuid", "The folder the element is listed in."),
]

_CONNECTION_FIELDS = [
    _body("name", "string", "A short name; may be empty."),
    _body("connection_type_id", "uuid", "The connection type (from `architecture_list_connection_types`)."),
    _body("source_element_id", "uuid", "The element the connection starts at."),
    _body("source_port_id", "uuid", "A port on the source element; null clears it.", nullable=True),
    _body("target_element_id", "uuid", "The element the connection ends at."),
    _body("target_port_id", "uuid", "A port on the target element; null clears it.", nullable=True),
    _body("protocol", "string", "The protocol or detail; left out takes the connection type's default, an empty string means none."),
    _body("description", "string", "What the connection carries and why."),
    _body("folder_id", "uuid", "The folder the connection is listed in."),
]

_STATE_FIELDS = [
    _body("description", "string", "What the state means."),
    _body("kind", "string", "state, initial, final or choice (initial is the single start marker of a level)."),
    _body("parent_state_id", "uuid", "The composite state this one is inside; null on an update makes it top level.", nullable=True),
    _body("entry_action", "string", "What happens on entering the state."),
    _body("exit_action", "string", "What happens on leaving the state."),
    _body("activity", "string", "What continues while in the state."),
    _body("label", "string", "Text drawn beside the symbol of an initial, final or choice marker."),
]

_TRANSITION_FIELDS = [
    _body("event", "string", "The trigger."),
    _body("guard", "string", "The condition that must hold."),
    _body("action", "string", "What happens on the transition."),
    _body("description", "string", "Notes on the transition."),
]


def _reads() -> list[McpToolDefinition]:
    """The read tools."""
    return [
        _tool(
            "list_element_types",
            "Lists the element types the project can use (the organisation's defaults it has not hidden, then its own).",
            "GET",
            "/element-types",
            [],
        ),
        _tool(
            "list_connection_types",
            "Lists the connection types, a tree: a type names its `parent_ids` and `default_protocol`.",
            "GET",
            "/connection-types",
            [],
        ),
        _tool(
            "list_elements",
            "Lists the project's elements (code, name, type, parent, status, ports, connection count). `parent_id` lists one "
            "element's children, `roots_only` the top level.",
            "GET",
            "/elements",
            [
                _INCLUDE_ARCHIVED,
                _OPEN_ONLY,
                _SEARCH,
                _STATUS_FILTER,
                _query("element_type_id", "uuid", "Only elements of this type."),
                _query("parent_id", "uuid", "Only the children of this element."),
                _query("roots_only", "boolean", "Only top-level elements."),
            ],
        ),
        _tool(
            "list_shared_elements",
            "Lists the elements other owners share with this project (read only here).",
            "GET",
            "/elements/shared",
            [_INCLUDE_ARCHIVED, _OPEN_ONLY, _SEARCH],
        ),
        _tool(
            "get_element",
            "Fetches one element with its ports: the project's own, or one shared with it.",
            "GET",
            "/elements/{element_id}",
            [_ELEMENT],
        ),
        _tool(
            "list_connections",
            "Lists the project's connections with both ends, type, protocol and status. `element_id` lists those at either end of an element.",
            "GET",
            "/connections",
            [
                _INCLUDE_ARCHIVED,
                _OPEN_ONLY,
                _SEARCH,
                _STATUS_FILTER,
                _query("connection_type_id", "uuid", "Only connections of this type or one below it in the tree."),
                _query("element_id", "uuid", "Only connections with this element at either end."),
            ],
        ),
        _tool("get_connection", "Fetches one connection.", "GET", "/connections/{connection_id}", [_CONNECTION]),
        _tool(
            "list_diagrams",
            "Lists the project's block diagrams (code, name, scope element, status).",
            "GET",
            "/diagrams",
            [_INCLUDE_ARCHIVED, _OPEN_ONLY, _SEARCH, _STATUS_FILTER],
        ),
        _tool("get_diagram", "Fetches one block diagram's record.", "GET", "/diagrams/{diagram_id}", [_DIAGRAM]),
        _tool(
            "get_diagram_view",
            "The elements and lines one block diagram shows, resolved for the diagram's scope and view switches (no layout or drawing).",
            "GET",
            "/diagrams/{diagram_id}/view",
            [_DIAGRAM],
        ),
        _tool(
            "list_state_machine_diagrams",
            "Lists the project's state machine diagrams (code, name, the element described, status, counts and validation counts).",
            "GET",
            "/state-machine-diagrams",
            [
                _INCLUDE_ARCHIVED,
                _OPEN_ONLY,
                _SEARCH,
                _STATUS_FILTER,
                _query("element_id", "uuid", "Only the diagrams that describe this element."),
            ],
        ),
        _tool("get_state_machine_diagram", "Fetches one state machine diagram's record.", "GET", "/state-machine-diagrams/{diagram_id}", [_MACHINE]),
        _tool(
            "get_state_machine_model",
            "A state machine diagram with all its states and transitions and its validation issues (the whole behaviour in one call).",
            "GET",
            "/state-machine-diagrams/{diagram_id}/model",
            [_MACHINE],
        ),
        _tool(
            "get_state_machine_mermaid",
            "A state machine diagram as Mermaid `stateDiagram-v2` text.",
            "GET",
            "/state-machine-diagrams/{diagram_id}/mermaid",
            [_MACHINE],
        ),
        _tool(
            "list_states",
            "Lists the states of the project's state machine diagrams.",
            "GET",
            "/states",
            [
                _INCLUDE_ARCHIVED,
                _SEARCH,
                _query("state_machine_diagram_id", "uuid", "Only the states of this diagram."),
                _query("kind", "string", "state, initial, final or choice."),
            ],
        ),
        _tool("get_state", "Fetches one state.", "GET", "/states/{state_id}", [_STATE]),
    ]


def _element_writes() -> list[McpToolDefinition]:
    """Create, change, retire and delete for elements and their ports."""
    return [
        _tool(
            "create_element",
            "Creates an element (a draft, or active with `activate`). `ports` creates its ports in the same call. Needs the Architect role.",
            "POST",
            "/elements",
            [
                _body("name", "string", "The element's name.", required=True),
                *_required(_ELEMENT_FIELDS, {"element_type_id"}),
                _body("activate", "boolean", "Create it active instead of draft."),
                _body("ports", "array", "Ports to create: a list of {name, direction, connection_type_id}."),
            ],
        ),
        _tool(
            "update_element",
            "Edits an element; a field left out is kept. Needs the Architect role.",
            "PUT",
            "/elements/{element_id}",
            [_ELEMENT, _VERSION, _body("name", "string", "The new name."), *_ELEMENT_FIELDS],
        ),
        _tool(
            "change_element_status",
            "Moves an element to another status. Withdrawing needs every child withdrawn, abandoned or rejected. " + _STATUSES,
            "POST",
            "/elements/{element_id}/status",
            [_ELEMENT, _VERSION, _body("status", "string", _STATUSES, required=True)],
        ),
        _tool(
            "archive_element",
            "Ends an element: an active one is withdrawn (reason Retired) and a working one abandoned (reason Other); "
            "every child must already be ended.",
            "POST",
            "/elements/{element_id}/archive",
            [_ELEMENT],
        ),
        _tool(
            "unarchive_element", "Reinstates a withdrawn element or restarts an abandoned one.", "POST",
            "/elements/{element_id}/unarchive", [_ELEMENT],
        ),
        _tool(
            "delete_element",
            "Permanently deletes an element with no children and no connection (409 otherwise), with its links, tags and places. "
            "Withdraw or abandon it instead when it may be needed again.",
            "DELETE",
            "/elements/{element_id}",
            [_ELEMENT],
        ),
        _tool(
            "create_port",
            "Adds a port to an element. Needs the Architect role.",
            "POST",
            "/elements/{element_id}/ports",
            [_ELEMENT, *_required(_PORT_FIELDS, {"name"})],
        ),
        _tool(
            "update_port",
            "Edits a port; `connection_type_id` null clears its type.",
            "PUT",
            "/elements/{element_id}/ports/{port_id}",
            [_ELEMENT, _PORT, *_PORT_FIELDS],
        ),
        _tool("delete_port", "Deletes a port.", "DELETE", "/elements/{element_id}/ports/{port_id}", [_ELEMENT, _PORT]),
    ]


def _connection_writes() -> list[McpToolDefinition]:
    """Create, change, retire and delete for connections."""
    return [
        _tool(
            "create_connection",
            "Creates a connection between two elements (a draft, or active with `activate`); a port on each end is optional. "
            "Needs the Architect role.",
            "POST",
            "/connections",
            [
                *_required(_CONNECTION_FIELDS, {"connection_type_id", "source_element_id", "target_element_id"}),
                _body("activate", "boolean", "Create it active instead of draft."),
            ],
        ),
        _tool(
            "update_connection",
            "Edits a connection; a field left out is kept, a port set to null is cleared.",
            "PUT",
            "/connections/{connection_id}",
            [_CONNECTION, _VERSION, *_CONNECTION_FIELDS],
        ),
        _tool(
            "set_connection_realisations",
            "Sets which outer connections an inner connection realises (the given list replaces the old one; an empty list clears it).",
            "PUT",
            "/connections/{connection_id}/realisations",
            [_CONNECTION, _VERSION, _body("outer_connection_ids", "array", "The ids of the outer connections it realises.", required=True)],
        ),
        _tool(
            "change_connection_status",
            "Moves a connection to another status. " + _STATUSES,
            "POST",
            "/connections/{connection_id}/status",
            [_CONNECTION, _VERSION, _body("status", "string", _STATUSES, required=True)],
        ),
        _tool(
            "archive_connection",
            "Ends a connection: an active one is withdrawn (reason Retired) and a working one abandoned (reason Other).",
            "POST", "/connections/{connection_id}/archive", [_CONNECTION],
        ),
        _tool(
            "unarchive_connection", "Reinstates a withdrawn connection or restarts an abandoned one.", "POST",
            "/connections/{connection_id}/unarchive", [_CONNECTION],
        ),
        _tool(
            "delete_connection",
            "Permanently deletes a connection with its links. Withdraw or abandon it instead when it may be needed again.",
            "DELETE",
            "/connections/{connection_id}",
            [_CONNECTION],
        ),
    ]


def _state_machine_writes() -> list[McpToolDefinition]:
    """Create, change, retire and delete for state machine diagrams, their states and transitions."""
    transition_ends = [
        _body("source_state_id", "uuid", "The state the transition leaves."),
        _body("target_state_id", "uuid", "The state it enters."),
    ]
    return [
        _tool(
            "create_state_machine_diagram",
            "Creates a state machine diagram for an element (a draft). `activate` is refused while the validation finds an error, "
            "and a new diagram has no initial state. Needs the Architect role.",
            "POST",
            "/state-machine-diagrams",
            [
                _body("name", "string", "The diagram's name.", required=True),
                _body("element_id", "uuid", "The element whose behaviour it describes.", required=True),
                _body("description", "string", "What the diagram covers."),
                _body("activate", "boolean", "Create it active instead of draft."),
            ],
        ),
        _tool(
            "update_state_machine_diagram",
            "Edits a state machine diagram's own fields; a field left out is kept.",
            "PUT",
            "/state-machine-diagrams/{diagram_id}",
            [
                _MACHINE,
                _VERSION,
                _body("name", "string", "The new name."),
                _body("description", "string", "The new description."),
                _body("element_id", "uuid", "The element it describes."),
            ],
        ),
        _tool(
            "change_state_machine_status",
            "Moves a state machine diagram to another status; `active` is refused (409) while the validation finds an error. "
            "With `cascade_parts` the move to `active` also approves the element the diagram describes and that element's "
            "connections (`list_lifecycle_parts` lists them first); one part the caller may not move stops the whole move. " + _STATUSES,
            "POST",
            "/state-machine-diagrams/{diagram_id}/status",
            [
                _MACHINE, _VERSION, _body("status", "string", _STATUSES, required=True),
                _body("cascade_parts", "boolean", "True to approve the diagram's parts with it (only for a move to `active`)."),
            ],
        ),
        _tool(
            "archive_state_machine_diagram",
            "Ends a state machine diagram: an approved one is withdrawn (reason Retired) and a working one abandoned (reason Other).",
            "POST",
            "/state-machine-diagrams/{diagram_id}/archive",
            [_MACHINE],
        ),
        _tool(
            "unarchive_state_machine_diagram",
            "Reinstates a withdrawn state machine diagram or restarts an abandoned one.",
            "POST",
            "/state-machine-diagrams/{diagram_id}/unarchive",
            [_MACHINE],
        ),
        _tool(
            "delete_state_machine_diagram",
            "Permanently deletes a state machine diagram with its states and transitions (the element is untouched). "
            "Withdraw or abandon it instead when it may be needed again.",
            "DELETE",
            "/state-machine-diagrams/{diagram_id}",
            [_MACHINE],
        ),
        _tool(
            "add_state",
            "Adds a state, or an initial, final or choice marker, to a diagram and answers the state. Needs the Architect role.",
            "POST",
            "/state-machine-diagrams/{diagram_id}/states",
            [_MACHINE, _MACHINE_VERSION, _body("name", "string", "The state's name.", required=True), *_STATE_FIELDS],
        ),
        _tool(
            "update_state",
            "Edits a state; a field left out is kept, `parent_state_id` null moves it to the top level.",
            "PUT",
            "/states/{state_id}",
            [_STATE, _MACHINE_VERSION, _body("name", "string", "The new name."), *_STATE_FIELDS],
        ),
        _tool(
            "delete_state",
            "Deletes a state with its transitions and links (409 while it contains other states); answers what went with it "
            "and the diagram's new `version`.",
            "DELETE",
            "/states/{state_id}",
            [_STATE, _param("version", "integer", "The diagram's `version` as last read.", where="query", required=True)],
        ),
        _tool(
            "add_transition",
            "Adds a transition between two states of a diagram; the answer carries the diagram's new `version`.",
            "POST",
            "/state-machine-diagrams/{diagram_id}/transitions",
            [
                _MACHINE,
                _MACHINE_VERSION,
                *_required(transition_ends, {"source_state_id", "target_state_id"}),
                *_TRANSITION_FIELDS,
            ],
        ),
        _tool(
            "update_transition",
            "Edits a transition; a field left out is kept.",
            "PUT",
            "/state-machine-diagrams/{diagram_id}/transitions/{transition_id}",
            [_MACHINE, _TRANSITION, _MACHINE_VERSION, *transition_ends, *_TRANSITION_FIELDS],
        ),
        _tool(
            "delete_transition",
            "Deletes a transition; answers the diagram's new `version`.",
            "DELETE",
            "/state-machine-diagrams/{diagram_id}/transitions/{transition_id}",
            [_MACHINE, _TRANSITION, _param("version", "integer", "The diagram's `version` as last read.", where="query", required=True)],
        ),
    ]


_TEXT_FORMAT_BLOCK = (
    "The first line is the header `@diagram block`. One line per record: an element is `ELM-001 \"Name\" [Element type]` with "
    "optional `note=`, `desc=` and `parent=` attributes, indented two spaces below its parent; a connection is "
    "`CON-004: ELM-001 -> ELM-002 [Connection type] name=\"..\" protocol=\"..\"`; a note is `note title=\"..\" text=\"..\" to=ELM-001`. "
    "A line that starts with `+` creates a record: a new element is declared on its own line (`+store \"Name\" [Type]`), and a "
    "new connection is `+: ELM-001 -> +store [Type]`, which names the new element by its alias alone, never with its name or "
    "type. A line states the whole record, so an optional attribute left out is "
    "emptied, except the layout attributes `via`, `bends` and `shape`, which are kept. Start from the current text read with "
    "`architecture_get_diagram_text` and change it; never write it from nothing. Removing an element line takes the element "
    "off the diagram and keeps the element, so the lines of its connections go too; removing a connection line changes "
    "nothing, because a connection is drawn whenever both ends are on the diagram."
)

_TEXT_FORMAT_STATE = (
    "The first line is the header `@diagram state`. One line per record: a state is `STE-001 \"Name\" entry=\"..\" exit=\"..\" "
    "do=\"..\"`, indented two spaces inside its composite state; an initial, final or choice marker is `+start [initial]`; a "
    "transition is `STE-001 -> STE-002 : event [guard] / action`, with no code; a note is `note title=\"..\" to=STE-001`. A line "
    "that starts with `+` creates a record, and other lines may name it as `+start`. A line states the whole record, so an "
    "optional attribute left out is emptied, except the layout attributes `via`, `bends` and `shape`, which are kept. Start "
    "from the current text read with `architecture_get_state_machine_text` and change it; never write it from nothing. "
    "Removing a state, transition or note line deletes it, which needs `confirm_removals`."
)

_TEXT = _body("text", "string", "The whole diagram text, in the diagram text format.", required=True)
_CONFIRM_REMOVALS = _body(
    "confirm_removals",
    "boolean",
    "True when the person has agreed to the removals the preview listed (`requires_confirmation`); an apply that deletes "
    "records is refused (409) without it.",
)
_TEXT_VERSION = _body(
    "version", "integer", "The diagram's `version` as read with the text (409 when another change came first).", required=True
)


def _diagram_writes() -> list[McpToolDefinition]:
    """Creating a block diagram, the one block diagram change that the diagram text cannot make."""
    return [
        _tool(
            "create_diagram",
            "Creates a block diagram (a draft) showing the inside of one element, or the system context. `populate` places the "
            "scope's child elements on it; otherwise it starts empty and its content is set by editing its text "
            "(`get_diagram_text`, `preview_diagram_text`, `apply_diagram_text`). Needs the Architect role.",
            "POST",
            "/diagrams",
            [
                _body("name", "string", "The diagram's name.", required=True),
                _body("purpose", "string", "What the diagram shows and who it is for."),
                _body("scope_element_id", "uuid", "The element whose inside the diagram shows; left out is the system context."),
                _body("connection_detail", "boolean", "Draw typed, labelled connections instead of plain lines."),
                _body("show_connection_names", "boolean", "Label each line with the names of its connections."),
                _body("activate", "boolean", "Create it active instead of draft."),
                _body("populate", "boolean", "Place the scope's child elements (the root elements for the system context)."),
            ],
        ),
    ]


def _text_tools() -> list[McpToolDefinition]:
    """Read, check and apply the text of a block diagram and of a state machine diagram."""
    kinds = (
        ("diagram", "block diagram", "/diagrams", _DIAGRAM, _TEXT_FORMAT_BLOCK),
        ("state_machine", "state machine diagram", "/state-machine-diagrams", _MACHINE, _TEXT_FORMAT_STATE),
    )
    tools = []
    for key, noun, base, path_param, format_text in kinds:
        tools += [
            _tool(
                f"get_{key}_text",
                f"The {noun} as text in the diagram text format, with its `version`; one line per record. Edit this text and send it "
                f"to `preview_{key}_text`, then `apply_{key}_text`.",
                "GET",
                f"{base}/{{diagram_id}}/text",
                [path_param],
            ),
            _tool(
                f"preview_{key}_text",
                f"Checks an edited {noun} text without writing anything. It answers either the problems found, each with a line "
                f"and column, or every change the text would make in order (create, update, remove), with the removals flagged "
                f"(`requires_confirmation`). Needs the Architect role. {format_text}",
                "POST",
                f"{base}/{{diagram_id}}/text/preview",
                [path_param, _TEXT],
            ),
            _tool(
                f"apply_{key}_text",
                f"Applies an edited {noun} text in one transaction, through each record's own rules: a refused change applies "
                f"nothing. Preview the text first and show the person what it removes. The answer carries the new `version` and "
                f"the text as it now reads, with the codes of new records. Needs the Architect role.",
                "POST",
                f"{base}/{{diagram_id}}/text/apply",
                [path_param, _TEXT_VERSION, _TEXT, _CONFIRM_REMOVALS],
            ),
        ]
    return tools


def build_mcp_tools(project_router_prefix: str) -> tuple[McpToolDefinition, ...]:
    """Every tool this module declares apart from its report tools.

    Args:
        project_router_prefix: The project router's mount prefix, e.g. `/api/v1/projects/{project_id}/modules/<key>`.

    Returns:
        The read tools first, then the element, connection, diagram, state machine and diagram text tools, in declaration order.
    """
    relative = [*_reads(), *_element_writes(), *_connection_writes(), *_diagram_writes(), *_state_machine_writes(), *_text_tools()]
    return tuple(replace(t, path_template=f"{project_router_prefix}{t.path_template}") for t in relative)
