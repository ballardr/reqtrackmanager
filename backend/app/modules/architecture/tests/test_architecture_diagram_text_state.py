"""Tests for the text view of a state machine diagram: reading it as text, previewing a text and applying it.

A state machine owns its content, so a removed state or transition line deletes the record after a confirmation. Covers the
canonical text, a text that changes nothing, creating (nested, handles, markers with no name), updating states and
transitions (a transition keeps its identity when its label is edited), deletions with their confirmation, names that swap or
are reused, notes with their leaders, settings, every kind of refusal and that a refusal half way leaves nothing behind. Every
test builds its own organisation."""

from __future__ import annotations

from app.modules.architecture import state_machines
from app.modules.architecture.records import RuleError
from app.modules.architecture.tests._helpers import (
    add_member,
    add_state,
    machine_model,
    make_element,
    project_base,
    setup,
    sound_machine,
)
from tests.conftest import auth_headers


def _url(project_id, machine_id, suffix="") -> str:
    return f"{project_base(project_id)}/state-machine-diagrams/{machine_id}/text{suffix}"


def _read(client, token, project_id, machine_id) -> dict:
    resp = client.get(_url(project_id, machine_id), headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _preview(client, token, project_id, machine_id, text, *, expect=200) -> dict:
    resp = client.post(_url(project_id, machine_id, "/preview"), json={"text": text}, headers=auth_headers(token))
    assert resp.status_code == expect, resp.text
    return resp.json()


def _apply(client, token, project_id, machine_id, text, version=None, *, confirm=False, expect=200) -> dict:
    version = version if version is not None else _read(client, token, project_id, machine_id)["version"]
    resp = client.post(
        _url(project_id, machine_id, "/apply"), json={"version": version, "text": text, "confirm_removals": confirm},
        headers=auth_headers(token),
    )
    assert resp.status_code == expect, resp.text
    return resp.json()


def _world(client, admin_token, name):
    """A state machine diagram with Start (initial), Running and Stop (final): `(project, token, machine, states)`."""
    _org, project, token = setup(client, admin_token, name)
    element = make_element(client, token, project["id"], "Pump")
    machine, states = sound_machine(client, token, project["id"], element["id"], "Modes")
    return project, token, machine, states


def _model(client, token, pid, mid) -> dict:
    return machine_model(client, token, pid, mid)


def _names(model) -> dict[str, dict]:
    return {s["name"]: s for s in model["states"]}


def test_a_state_machine_reads_as_its_canonical_text(client, admin_token):
    project, token, machine, states = _world(client, admin_token, "Arch state text read")
    body = _read(client, token, project["id"], machine["id"])
    code = {name: s["unique_code"] for name, s in states.items()}
    assert body["kind"] == "state"
    assert body["text"].splitlines() == [
        "@diagram state hops=off shape=straight",
        f'{code["Start"]} "Start" [initial]',
        f'{code["Running"]} "Running" entry="spin_up()"',
        f'{code["Stop"]} "Stop" [final]',
        f'{code["Start"]} -> {code["Running"]}',
        f'{code["Running"]} -> {code["Stop"]} : halt',
    ]


def test_the_text_changes_nothing_when_applied_as_it_is(client, admin_token):
    project, token, machine, _states = _world(client, admin_token, "Arch state text noop")
    pid, mid = project["id"], machine["id"]
    first = _read(client, token, pid, mid)
    preview = _preview(client, token, pid, mid, first["text"])
    assert preview["ok"] and preview["changes"] == [] and preview["requires_confirmation"] is False
    result = _apply(client, token, pid, mid, first["text"])
    assert result["changes"] == [] and result["version"] == first["version"]


def test_a_text_creates_nested_states_markers_and_transitions(client, admin_token):
    project, token, machine, states = _world(client, admin_token, "Arch state text create")
    pid, mid = project["id"], machine["id"]
    run = states["Running"]["unique_code"]
    text = _read(client, token, pid, mid)["text"] + (
        '+idle "Idle" entry="park()" do="poll" desc="Waiting"\n'
        '  +wait "Waiting"\n'
        '+pick [choice] label="Mode?" label-at=above\n'
        f'{run} -> +idle : stop [safe] / log\n'
        '+idle -> +pick\n'
        '+pick -> +wait desc="by default" : [default]\n'
    )
    preview = _preview(client, token, pid, mid, text)
    assert preview["ok"], preview["issues"]
    assert preview["counts"] == {"create:state": 3, "create:transition": 3}
    result = _apply(client, token, pid, mid, text)
    model = _model(client, token, pid, mid)
    by_name = _names(model)
    assert by_name["Waiting"]["parent_state_id"] == by_name["Idle"]["id"]
    assert (by_name["Idle"]["entry_action"], by_name["Idle"]["activity"], by_name["Idle"]["description"]) == ("park()", "poll", "Waiting")
    choice = by_name["Choice"]
    assert (choice["kind"], choice["label"], choice["label_position"]) == ("choice", "Mode?", "above")
    assert len(model["transitions"]) == 5
    stop = next(t for t in model["transitions"] if t["event"] == "stop")
    assert (stop["guard"], stop["action"], stop["source_state_code"]) == ("safe", "log", run)
    assert f'{by_name["Idle"]["unique_code"]} "Idle"' in result["text"] and "+idle" not in result["text"]
    assert _apply(client, token, pid, mid, result["text"])["changes"] == []


def test_an_edited_transition_label_is_an_update_that_keeps_the_transition(client, admin_token):
    project, token, machine, states = _world(client, admin_token, "Arch state text edit transition")
    pid, mid = project["id"], machine["id"]
    before = {t["event"]: t["id"] for t in _model(client, token, pid, mid)["transitions"]}
    text = _read(client, token, pid, mid)["text"].replace(": halt", ": shutdown [hot] / cool")
    preview = _preview(client, token, pid, mid, text)
    assert [(c["action"], c["record_type"]) for c in preview["changes"]] == [("update", "transition")]
    assert preview["requires_confirmation"] is False
    _apply(client, token, pid, mid, text)
    after = {t["event"]: t for t in _model(client, token, pid, mid)["transitions"]}
    assert after["shutdown"]["id"] == before["halt"] and (after["shutdown"]["guard"], after["shutdown"]["action"]) == ("hot", "cool")


def test_a_text_updates_states_and_settings(client, admin_token):
    project, token, machine, states = _world(client, admin_token, "Arch state text edit state")
    pid, mid = project["id"], machine["id"]
    run, stop = states["Running"]["unique_code"], states["Stop"]["unique_code"]
    text = (
        "@diagram state hops=on shape=curved\n"
        f'{states["Start"]["unique_code"]} "Start" [initial] label="Go"\n'
        f'{run} "Active" entry="" exit="cleanup()" do="spin" desc="Spinning"\n'
        f'{stop} "Stop" [final]\n'
        f'{states["Start"]["unique_code"]} -> {run}\n{run} -> {stop} : halt\n'
    )
    preview = _preview(client, token, pid, mid, text)
    changed = {c["code"]: {f["field"]: (f["before"], f["after"]) for f in c["fields"]} for c in preview["changes"] if c["record_type"] == "state"}
    assert changed[run]["name"] == ("Running", "Active") and changed[run]["entry"] == ("spin_up()", "")
    _apply(client, token, pid, mid, text)
    model = _model(client, token, pid, mid)
    active = _names(model)["Active"]
    assert (active["entry_action"], active["exit_action"], active["activity"], active["description"]) == ("", "cleanup()", "spin", "Spinning")
    assert _names(model)["Start"]["label"] == "Go"
    shown = model["diagram"]
    assert (shown["line_hops"], shown["line_shape"]) == (True, "curved")


def test_a_removed_state_line_deletes_the_state_after_a_confirmation(client, admin_token):
    project, token, machine, states = _world(client, admin_token, "Arch state text delete state")
    pid, mid = project["id"], machine["id"]
    stop = states["Stop"]["unique_code"]
    lines = [ln for ln in _read(client, token, pid, mid)["text"].splitlines() if stop not in ln]
    text = "\n".join(lines) + "\n"
    preview = _preview(client, token, pid, mid, text)
    assert preview["ok"] and preview["requires_confirmation"] is True
    removal = [c for c in preview["changes"] if c["action"] == "remove"]
    assert sorted((c["record_type"], c["code"], c["destructive"]) for c in removal) == [("state", stop, True), ("transition", "", True)]
    _apply(client, token, pid, mid, text, expect=409)
    assert "Stop" in _names(_model(client, token, pid, mid))
    _apply(client, token, pid, mid, text, confirm=True)
    model = _model(client, token, pid, mid)
    assert "Stop" not in _names(model) and len(model["transitions"]) == 1


def test_a_removed_transition_line_deletes_it_after_a_confirmation(client, admin_token):
    project, token, machine, _states = _world(client, admin_token, "Arch state text delete transition")
    pid, mid = project["id"], machine["id"]
    text = "\n".join(_read(client, token, pid, mid)["text"].splitlines()[:-1]) + "\n"
    preview = _preview(client, token, pid, mid, text)
    assert [(c["action"], c["record_type"], c["destructive"]) for c in preview["changes"]] == [("remove", "transition", True)]
    _apply(client, token, pid, mid, text, expect=409)
    _apply(client, token, pid, mid, text, confirm=True)
    assert len(_model(client, token, pid, mid)["transitions"]) == 1


def test_names_can_swap_and_a_removed_states_name_can_be_reused(client, admin_token):
    project, token, machine, states = _world(client, admin_token, "Arch state text names")
    pid, mid = project["id"], machine["id"]
    start, run, stop = (states[n]["unique_code"] for n in ("Start", "Running", "Stop"))
    swapped = (
        f'@diagram state\n{start} "Start" [initial]\n{run} "Stop" entry="spin_up()"\n{stop} "Running" [final]\n'
        f'{start} -> {run}\n{run} -> {stop} : halt\n'
    )
    _apply(client, token, pid, mid, swapped)
    by_name = _names(_model(client, token, pid, mid))
    assert (by_name["Stop"]["unique_code"], by_name["Running"]["unique_code"]) == (run, stop)
    reused = f'@diagram state\n{start} "Start" [initial]\n{run} "Stop" entry="spin_up()"\n{start} -> {run}\n'
    _apply(client, token, pid, mid, reused, confirm=True)
    model = _model(client, token, pid, mid)
    assert sorted(_names(model)) == ["Start", "Stop"] and _names(model)["Stop"]["unique_code"] == run


def test_nesting_in_the_text_moves_a_state_and_a_new_composite_can_take_it(client, admin_token):
    project, token, machine, states = _world(client, admin_token, "Arch state text move")
    pid, mid = project["id"], machine["id"]
    start, run, stop = (states[n]["unique_code"] for n in ("Start", "Running", "Stop"))
    text = (
        f'@diagram state\n{start} "Start" [initial]\n+group "Group"\n  {run} "Running" entry="spin_up()"\n{stop} "Stop" [final]\n'
        f'{start} -> {run}\n{run} -> {stop} : halt\n'
    )
    nested = _apply(client, token, pid, mid, text)
    by_name = _names(_model(client, token, pid, mid))
    assert by_name["Running"]["parent_state_id"] == by_name["Group"]["id"]
    out = _apply(client, token, pid, mid, nested["text"].replace(f"  {run}", run))
    assert _names(_model(client, token, pid, mid))["Running"]["parent_state_id"] is None
    assert out["counts"] == {"update:state": 1}


def test_notes_keep_the_leaders_the_text_cannot_say(client, admin_token):
    project, token, machine, states = _world(client, admin_token, "Arch state text notes")
    pid, mid = project["id"], machine["id"]
    model = _model(client, token, pid, mid)
    transition = model["transitions"][0]
    layout = {
        "version": model["diagram"]["version"], "states": [], "transitions": [],
        "notes": [{
            "title": "Existing", "text": "Kept", "x": 5, "y": 5, "width": 160, "height": 60,
            "leaders": [{"kind": "transition", "transition_id": transition["id"]}, {"kind": "state", "state_id": states["Start"]["id"]}],
        }],
    }
    assert client.put(f"{project_base(pid)}/state-machine-diagrams/{mid}/layout", json=layout, headers=auth_headers(token)).status_code == 200
    text = _read(client, token, pid, mid)["text"]
    assert f'note title="Existing" text="Kept" to={states["Start"]["unique_code"]}' in text
    run = states["Running"]["unique_code"]
    edited = text.replace(f'to={states["Start"]["unique_code"]}', f"to={run}")
    _apply(client, token, pid, mid, edited)
    (note,) = _model(client, token, pid, mid)["notes"]
    assert sorted(leader["kind"] for leader in note["leaders"]) == ["state", "transition"]
    assert next(leader for leader in note["leaders"] if leader["kind"] == "state")["state_id"] == states["Running"]["id"]
    assert (note["x"], note["y"]) == (5, 5)


def test_problems_come_back_by_line(client, admin_token):
    project, token, machine, states = _world(client, admin_token, "Arch state text problems")
    pid, mid = project["id"], machine["id"]
    run = states["Running"]["unique_code"]
    first = _preview(client, token, pid, mid, '@diagram state\nSTE-999 "Ghost"\n+a "Dup"\n+b "dup"\n')
    messages = {i["line"]: i["message"] for i in first["issues"]}
    assert "STE-999 is not a state of this diagram" in messages[2]
    assert "already used on line 3" in messages[4]
    second = _preview(client, token, pid, mid, f'@diagram state\n{run} "Running" label="not for a state"\n+a "A"\n+a -> +b\n')
    assert [i["line"] for i in second["issues"]] == [4] and "+b is not defined" in second["issues"][0]["message"]
    third = _preview(client, token, pid, mid, f'@diagram state\n{run} "Running" label="not for a state"\n')
    assert "Only an initial, final or choice state carries a label" in third["issues"][0]["message"] and third["issues"][0]["line"] == 2
    version = _read(client, token, pid, mid)["version"]
    body = {"version": version, "text": '@diagram state\nSTE-999 "Ghost"\n'}
    refused = client.post(_url(pid, mid, "/apply"), json=body, headers=auth_headers(token))
    assert refused.status_code == 422 and refused.json()["detail"]["issues"][0]["line"] == 2
    unknown = _preview(client, token, pid, mid, f'@diagram state\n{run} "Running" entry="spin_up()"\n{run} -> {states["Stop"]["unique_code"]}\n')
    assert any("is not a state in this text" in i["message"] for i in unknown["issues"])


def test_a_state_machine_text_needs_its_own_kind_and_a_current_version(client, admin_token):
    project, token, machine, _states = _world(client, admin_token, "Arch state text kind")
    pid, mid = project["id"], machine["id"]
    wrong = _preview(client, token, pid, mid, '@diagram block\nELM-001 "A" [Component]\n')
    assert wrong["ok"] is False and "state machine diagram" in wrong["issues"][0]["message"]
    text = _read(client, token, pid, mid)["text"]
    add_state(client, token, pid, mid, "Extra")
    _apply(client, token, pid, mid, text, version=machine["version"], expect=409)


def test_a_refusal_half_way_rolls_the_whole_text_back(client, admin_token, monkeypatch):
    project, token, machine, states = _world(client, admin_token, "Arch state text rollback")
    pid, mid = project["id"], machine["id"]
    start, run = states["Start"]["unique_code"], states["Running"]["unique_code"]
    text = _read(client, token, pid, mid)["text"].replace(f'{run} "Running"', f'{run} "Renamed"') + f'+extra "Extra"\n+extra -> {start}\n'

    def refuse(*_args, **_kwargs):
        raise RuleError("A rule refuses this transition.", 400)

    monkeypatch.setattr(state_machines, "add_transition", refuse)
    version = _read(client, token, pid, mid)["version"]
    resp = client.post(_url(pid, mid, "/apply"), json={"version": version, "text": text}, headers=auth_headers(token))
    assert resp.status_code == 400 and resp.json()["detail"].startswith("Line ") and "A rule refuses" in resp.json()["detail"]
    monkeypatch.undo()
    model = _model(client, token, pid, mid)
    assert sorted(_names(model)) == ["Running", "Start", "Stop"] and len(model["transitions"]) == 2
    assert model["diagram"]["version"] == version


def test_a_person_who_cannot_manage_state_machines_may_read_the_text_but_not_change_it(client, admin_token):
    project, token, machine, _states = _world(client, admin_token, "Arch state text rights")
    pid, mid = project["id"], machine["id"]
    _user_id, member = add_member(client, token, project["organization_id"], pid, "reader@arch-state-text-rights.example.com")
    assert client.get(_url(pid, mid), headers=auth_headers(member)).status_code == 200
    text = _read(client, token, pid, mid)["text"]
    assert client.post(_url(pid, mid, "/preview"), json={"text": text}, headers=auth_headers(member)).status_code == 403
    assert client.post(
        _url(pid, mid, "/apply"), json={"version": machine["version"], "text": text}, headers=auth_headers(member),
    ).status_code == 403


def test_a_transition_between_new_states_in_one_text(client, admin_token):
    project, token, machine, _states = _world(client, admin_token, "Arch state text new pair")
    pid, mid = project["id"], machine["id"]
    text = _read(client, token, pid, mid)["text"] + '+a "A"\n+b "B"\n+a -> +b : go\n+b -> +b : tick\n'
    result = _apply(client, token, pid, mid, text)
    assert result["counts"] == {"create:state": 2, "create:transition": 2}
    events = {t["event"] for t in _model(client, token, pid, mid)["transitions"]}
    assert {"go", "tick"} <= events
