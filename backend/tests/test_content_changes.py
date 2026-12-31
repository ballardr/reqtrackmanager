"""Announcing an edit of a record's title or text to the modules with something resting on it (`services.content_changes`)."""
# module-ownership-ok: announcing edits is a core mechanism for every record type; a risk is the sample record with versions

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import event

from app.database import SessionLocal, engine, hold_commits
from app.models.requirement import RequirementVersion
from app.models.requirement_action import RequirementAction
from app.modules.registry import ArtefactChange, get_search_providers
from app.modules.risk_management.tests._helpers import create_action, create_risk, project_base, setup
from app.services import artefact_changes
from app.services.content_changes import content_sources
from tests.conftest import auth_headers


@pytest.fixture
def announced(monkeypatch) -> Iterator[list[ArtefactChange]]:
    """Every change announced while the test runs, as if one module had something resting on every record."""
    changes: list[ArtefactChange] = []
    monkeypatch.setattr(artefact_changes, "modules_affected", lambda _db, refs: {"test": refs})
    monkeypatch.setattr(artefact_changes, "notify_artefact_changed", lambda _db, change, only=None: changes.append(change))
    yield changes


@pytest.fixture
def world(client, admin_token):
    """`(org, project, token)` of an organisation with Risk Management on."""
    return setup(client, admin_token, f"Content Changes {uuid.uuid4().hex[:8]}")


def _edit_action(client, token, project, action_id, **fields):
    url = f"/api/v1/projects/{project['id']}/actions/{action_id}"
    type_id = client.get(url, headers=auth_headers(token)).json()["action_type_id"]
    resp = client.patch(url, json={"action_type_id": type_id, **fields}, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text


def test_every_searchable_type_has_its_text_watched():
    watched = {source.artefact_type for sources in content_sources().values() for source in sources}
    assert set(get_search_providers()) - watched == {"requirement"}, "requirements announce their own edits"


def test_a_version_table_speaks_for_its_own_record_only():
    """A requirement version names the change request it came from, and a new one is not an edit of that request."""
    assert RequirementVersion not in content_sources()
    for model, sources in content_sources().items():
        assert len({source.record_key for source in sources if source.versioned}) <= 1, model


def test_an_edit_of_text_is_announced_once_and_nothing_else_is(client, world, announced):
    _org, project, token = world
    action_id = create_action(client, token, project["id"])
    assert announced == [], "a new record changes nothing"
    _edit_action(client, token, project, action_id, title="Treatment action", description="First text")
    _edit_action(client, token, project, action_id, title="Treatment action", description="First text")
    [change] = announced
    assert (change.artefact_type, str(change.artefact_id), change.kind) == ("requirement_action", action_id, "content_changed")
    assert str(change.project_id) == project["id"] and change.actor_id is not None
    assert change.summary.startswith("ACT-") and change.summary.endswith(" changed description")


def test_a_new_version_is_compared_with_the_one_it_replaces(client, world, announced):
    _org, project, token = world
    risk = create_risk(client, token, project["id"])
    assert announced == []
    url = f"{project_base(project['id'])}/risks/{risk['id']}"
    resp = client.put(url, json={"title": "Renamed risk"}, headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    [change] = announced
    assert change.artefact_type == "risk" and change.summary.endswith(" changed title")


def test_a_rolled_back_edit_is_not_announced(client, world, announced):
    _org, project, token = world
    kept, undone = (create_action(client, token, project["id"], title) for title in ("Kept", "Undone"))
    with SessionLocal() as db:
        with pytest.raises(RuntimeError), db.begin_nested():
            db.get_one(RequirementAction, uuid.UUID(undone)).title = "Undone twice"
            db.flush()
            raise RuntimeError
        with db.begin_nested():
            db.get_one(RequirementAction, uuid.UUID(kept)).title = "Kept and edited"
        db.commit()
        assert [str(change.artefact_id) for change in announced] == [kept]
        db.get_one(RequirementAction, uuid.UUID(kept)).title = "Never stored"
        db.flush()
        db.rollback()
        db.commit()
    assert len(announced) == 1


def test_a_held_commit_announces_when_the_transaction_really_ends(client, world, announced):
    _org, project, token = world
    action_id = create_action(client, token, project["id"])
    with SessionLocal() as db:
        with hold_commits(db):
            db.get_one(RequirementAction, uuid.UUID(action_id)).title = "Held"
            db.commit()
            assert announced == []
        db.commit()
    assert len(announced) == 1


def test_many_edits_ask_each_module_once(client, world):
    _org, project, token = world
    ids = [uuid.UUID(create_action(client, token, project["id"], f"Action {n}")) for n in range(12)]

    def statements(edited: list[uuid.UUID], title: str) -> int:
        seen: list[str] = []

        def record(_conn, _cursor, statement, *_rest) -> None:
            if statement.lstrip().upper().startswith("SELECT"):
                seen.append(statement)

        with SessionLocal() as db:
            rows = [db.get_one(RequirementAction, action_id) for action_id in edited]
            for row in rows:
                row.title = title
            event.listen(engine, "before_cursor_execute", record)
            try:
                db.commit()
            finally:
                event.remove(engine, "before_cursor_execute", record)
        return len(seen)

    assert statements(ids[:1], "One") == statements(ids, "Many")
