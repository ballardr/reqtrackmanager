"""Tests for `scripts/unauthenticated_openapi.py`: the operations the dynamic scan attacks are the ones the application
answers without a bearer token."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from app.main import app

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "unauthenticated_openapi.py"
pytestmark = pytest.mark.skipif(not _SCRIPT.exists(), reason="the repository's scripts folder is not in this container")


@pytest.fixture(scope="module")
def script():
    spec = importlib.util.spec_from_file_location("unauthenticated_openapi", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_scan_attacks_sign_in_and_scim_and_no_route_behind_a_bearer_token(script):
    reduced = script.reduce(app.openapi(), "http://localhost:8000")

    assert "post" in reduced["paths"]["/api/v1/auth/login"]
    assert "get" in reduced["paths"]["/scim/v2/Users"]
    assert "/api/v1/projects" not in reduced["paths"]
    assert reduced["servers"] == [{"url": "http://localhost:8000"}]


def test_a_method_behind_a_token_is_left_out_of_a_path_that_also_has_an_open_one(script):
    guarded = {"security": [{"BearerToken": []}]}
    description = {"paths": {"/a": {"parameters": [], "get": {}, "post": guarded}, "/b": {"get": guarded}}}

    assert script.reduce(description, "http://x")["paths"] == {"/a": {"parameters": [], "get": {}}}


def test_a_default_requirement_covers_an_operation_that_declares_none(script):
    description = {"security": [{"BearerToken": []}], "paths": {"/a": {"get": {}, "post": {"security": []}}}}

    assert script.reduce(description, "http://x")["paths"] == {"/a": {"post": {"security": []}}}


def test_a_description_with_nothing_to_attack_is_an_error(script):
    with pytest.raises(ValueError):
        script.reduce({"paths": {"/a": {"get": {"security": [{"BearerToken": []}]}}}}, "http://x")
