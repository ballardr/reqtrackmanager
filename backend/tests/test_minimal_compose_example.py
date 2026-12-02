"""
Pins the minimal example stack (`deployments/minimal/`): the application's own services and nothing else, with the
production stack's protections kept.

Skipped when the repository root is not visible (the backend container mounts only backend/).
"""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "deployments" / "minimal"
COMPOSE = EXAMPLE / "docker-compose.yml"

pytestmark = pytest.mark.skipif(not COMPOSE.exists(), reason="repository root not visible")

APPLICATION_SERVICES = {"db", "storage", "backend", "converter", "frontend", "mcp-server"}


class _ComposeLoader(yaml.SafeLoader):
    """Reads a compose file, passing over the merge tags (`!reset`, `!override`) that only Docker Compose understands."""


def _compose() -> dict:
    """The example compose file as a mapping."""
    return yaml.load(COMPOSE.read_text(), Loader=_ComposeLoader)  # noqa: S506 - SafeLoader subclass


def test_runs_the_application_services_and_no_extras() -> None:
    """The stack is exactly the six application services, none behind a profile, with no observability service."""
    services = _compose()["services"]
    assert set(services) == APPLICATION_SERVICES
    assert not [name for name, body in services.items() if body.get("profiles")]


def test_database_and_storage_publish_no_port() -> None:
    """Only the backend, frontend and MCP server are reachable from the host; the data services are not."""
    services = _compose()["services"]
    assert "ports" not in services["db"]
    assert "ports" not in services["storage"]
    assert "ports" not in services["converter"]
    # The API serves an unauthenticated /metrics and /docs, so it binds loopback unless told otherwise.
    assert services["backend"]["ports"] == ["${BACKEND_BIND_ADDRESS:-127.0.0.1}:8000:8000"]


def test_mcp_server_binds_loopback_and_trusts_only_listed_proxies() -> None:
    """The MCP server is published on loopback unless `MCP_BIND_ADDRESS` widens it, and reads the trusted proxy list."""
    services = _compose()["services"]
    assert services["mcp-server"]["ports"] == ["${MCP_BIND_ADDRESS:-127.0.0.1}:8100:8100"]
    for name in ("backend", "mcp-server"):
        assert services[name]["environment"]["FORWARDED_ALLOW_IPS"] == "${FORWARDED_ALLOW_IPS:-127.0.0.1}"
    assert "MCP_SERVER_PUBLIC_URL" in services["mcp-server"]["environment"]


def test_full_stack_publishes_the_mcp_server_like_the_minimal_one() -> None:
    """The full deployment makes the same choices for the MCP server as the minimal example."""
    full = yaml.load((ROOT / "deployments" / "full" / "docker-compose.yml").read_text(), Loader=_ComposeLoader)  # noqa: S506 - SafeLoader subclass
    minimal = _compose()["services"]["mcp-server"]
    published = full["services"]["mcp-server"]
    assert published["ports"] == minimal["ports"]
    assert published["environment"]["FORWARDED_ALLOW_IPS"] == minimal["environment"]["FORWARDED_ALLOW_IPS"]
    assert published["environment"]["MCP_SERVER_PUBLIC_URL"] == minimal["environment"]["MCP_SERVER_PUBLIC_URL"]
    assert full["services"]["backend"]["environment"]["FORWARDED_ALLOW_IPS"] == "${FORWARDED_ALLOW_IPS:-127.0.0.1}"


def test_keeps_the_strong_secret_check_and_requires_every_secret() -> None:
    """No insecure default: each secret is required, and the backend refuses placeholders."""
    backend = _compose()["services"]["backend"]["environment"]
    assert backend["REQUIRE_STRONG_SECRETS"] == "true"
    for name in ("JWT_SECRET", "APP_SECRET_ENCRYPTION_KEY", "SERVER_ADMIN_PASSWORD", "STORAGE_S3_SECRET_KEY"):
        assert ":?" in str(backend[name]), name
    assert ":?" in COMPOSE.read_text().split("POSTGRES_PASSWORD: ")[1].splitlines()[0]


def test_converter_stays_in_its_sandbox() -> None:
    """The converter shares an internal network with the backend alone and keeps its hardening."""
    compose = _compose()
    assert compose["networks"]["converter"]["internal"] is True
    members = {name for name, body in compose["services"].items() if "converter" in (body.get("networks") or [])}
    assert members == {"backend", "converter"}
    converter = compose["services"]["converter"]
    assert converter["read_only"] is True
    assert converter["cap_drop"] == ["ALL"]


def test_mail_is_off_until_configured() -> None:
    """Delivery defaults to disabled, so the stack starts with no SMTP provider."""
    assert _compose()["services"]["backend"]["environment"]["EMAIL_DELIVERY"] == "${EMAIL_DELIVERY:-disabled}"


def test_storage_identity_is_limited_to_the_application_bucket() -> None:
    """The one S3 identity can act on the application bucket only, with no wildcard action."""
    content = _compose()["configs"]["storage_identity"]["content"]
    actions = re.findall(r'"actions":\[(.*?)\]', content, re.S)[0]
    assert all(a.strip().strip('"').endswith(":reqtrackmanager") for a in actions.split(","))


def test_env_example_lists_every_required_variable() -> None:
    """`.env.example` names each variable the compose file refuses to start without."""
    required = set(re.findall(r"\$\{(\w+):\?", COMPOSE.read_text()))
    listed = set(re.findall(r"^([A-Z_]+)=", (EXAMPLE / ".env.example").read_text(), re.M))
    assert required <= listed, required - listed
