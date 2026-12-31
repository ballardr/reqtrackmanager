"""
Pins how the API page (`/docs`) asks for credentials: the Authorize dialog takes a bearer token. Sign-in takes JSON and may
ask for a second factor, so an OAuth2 password form could never complete.
"""

from tests.conftest import auth_headers


def test_the_api_page_asks_for_a_bearer_token(client):
    document = client.get("/openapi.json").json()
    schemes = document["components"]["securitySchemes"]
    assert [(scheme["type"], scheme["scheme"]) for scheme in schemes.values()] == [("http", "bearer")]
    assert document["paths"]["/api/v1/projects"]["get"]["security"] == [{name: []} for name in schemes]


def test_only_a_bearer_header_signs_in(client, admin_token):
    assert client.get("/api/v1/auth/me", headers=auth_headers(admin_token)).status_code == 200
    for header in ("", "Bearer", "Bearer ", f"Basic {admin_token}", admin_token):
        assert client.get("/api/v1/auth/me", headers={"Authorization": header}).status_code == 401, header
