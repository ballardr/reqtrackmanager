"""Tests for optional `limit`/`offset` pagination (U-P-06) on the
requirements, projects, change-request, project-changes, system-users, and
my-reviews-due list endpoints. Omitting both must still return every match
(C-G-05: no artificial limit is ever imposed unless the caller asks for a
page)."""

from datetime import UTC, datetime, timedelta

from tests.conftest import auth_headers, create_component_and_category, create_org_user, create_project, login


def test_requirements_list_paginates_and_reports_total(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id)
    component_id, category_id = create_component_and_category(client, admin_token, project["id"])
    for i in range(5):
        client.post(
            f"/api/v1/projects/{project['id']}/requirements",
            json={"name": f"Req {i}", "component_id": component_id, "category_id": category_id},
            headers=auth_headers(admin_token),
        )

    unpaginated = client.get(f"/api/v1/projects/{project['id']}/requirements", headers=auth_headers(admin_token))
    assert len(unpaginated.json()) == 5
    assert unpaginated.headers["x-total-count"] == "5"

    page1 = client.get(
        f"/api/v1/projects/{project['id']}/requirements?limit=2&offset=0", headers=auth_headers(admin_token)
    )
    assert len(page1.json()) == 2
    assert page1.headers["x-total-count"] == "5"

    page2 = client.get(
        f"/api/v1/projects/{project['id']}/requirements?limit=2&offset=2", headers=auth_headers(admin_token)
    )
    assert len(page2.json()) == 2
    assert {r["id"] for r in page1.json()} & {r["id"] for r in page2.json()} == set()

    page3 = client.get(
        f"/api/v1/projects/{project['id']}/requirements?limit=2&offset=4", headers=auth_headers(admin_token)
    )
    assert len(page3.json()) == 1


def test_requirements_list_reports_unfiltered_count_alongside_filtered_total(client, admin_token, org_id):
    """`X-Total-Unfiltered-Count` must
    stay fixed at the mandatory project + default archived-visibility scope
    regardless of `search`/`status` filters, while the existing
    `X-Total-Count` continues to reflect them — this is what lets the
    frontend show "Showing N matching · M total" instead of a single
    ambiguous number."""
    project = create_project(client, admin_token, org_id)
    component_id, category_id = create_component_and_category(client, admin_token, project["id"])
    for name in ["Alpha widget", "Beta widget", "Gamma widget"]:
        client.post(
            f"/api/v1/projects/{project['id']}/requirements",
            json={"name": name, "component_id": component_id, "category_id": category_id},
            headers=auth_headers(admin_token),
        )

    unfiltered = client.get(f"/api/v1/projects/{project['id']}/requirements", headers=auth_headers(admin_token))
    assert unfiltered.headers["x-total-count"] == "3"
    assert unfiltered.headers["x-total-unfiltered-count"] == "3"

    searched = client.get(
        f"/api/v1/projects/{project['id']}/requirements?search=Alpha", headers=auth_headers(admin_token)
    )
    assert searched.headers["x-total-count"] == "1"
    # The unfiltered count is unchanged by the search term — it's still the
    # whole project's mandatory-scope total, not the search-narrowed one.
    assert searched.headers["x-total-unfiltered-count"] == "3"

    by_status = client.get(
        f"/api/v1/projects/{project['id']}/requirements?status=draft", headers=auth_headers(admin_token)
    )
    assert by_status.headers["x-total-count"] == "3"
    assert by_status.headers["x-total-unfiltered-count"] == "3"

    by_category = client.get(
        f"/api/v1/projects/{project['id']}/requirements?category_id={category_id}", headers=auth_headers(admin_token)
    )
    assert by_category.headers["x-total-count"] == "3"
    assert by_category.headers["x-total-unfiltered-count"] == "3"


def test_projects_list_paginates_and_reports_total(client, admin_token, org_id):
    for i in range(3):
        create_project(client, admin_token, org_id, f"Paged Project {i}")

    page = client.get("/api/v1/projects?archived=false&limit=1&offset=0", headers=auth_headers(admin_token))
    assert len(page.json()) == 1
    assert int(page.headers["x-total-count"]) >= 3


def test_projects_list_reports_unfiltered_count_alongside_filtered_total(client, admin_token, org_id):
    """Same contract as the requirements-list test above, but for
    `ProjectListPage` — `organization_id`/`search`/`role`/`stage_phase_kind`/
    `favorite_only` all narrow `X-Total-Count` without moving
    `X-Total-Unfiltered-Count`, which stays at the caller's full
    accessible/`archived`-scope count."""
    for i in range(3):
        create_project(client, admin_token, org_id, f"Unfiltered Count Project {i}")

    baseline = client.get("/api/v1/projects?archived=false", headers=auth_headers(admin_token))
    baseline_total = int(baseline.headers["x-total-count"])
    assert baseline.headers["x-total-unfiltered-count"] == str(baseline_total)

    searched = client.get(
        "/api/v1/projects?archived=false&search=Unfiltered+Count+Project+0", headers=auth_headers(admin_token)
    )
    assert searched.headers["x-total-count"] == "1"
    # Same mandatory scope as the unfiltered baseline above — the search
    # term must not move this header.
    assert searched.headers["x-total-unfiltered-count"] == str(baseline_total)

    # Archived scope is part of the *mandatory* scope (parenthetically
    # named in the router docstring), so it's expected to differ from the
    # active-scope baseline above, unlike a plain filter.
    archived = client.get("/api/v1/projects?archived=true", headers=auth_headers(admin_token))
    assert archived.headers["x-total-unfiltered-count"] == archived.headers["x-total-count"]


def test_change_requests_list_reports_unfiltered_count_alongside_filtered_total(client, admin_token, org_id):
    """Same contract, for `ChangeRequestsPage` — `cr_status`/`active_only`/
    `target_stage_id` narrow `X-Total-Count` without moving
    `X-Total-Unfiltered-Count`, which stays at the project's full count
    (change requests have no archived-visibility concept)."""
    project = create_project(client, admin_token, org_id)
    for i in range(3):
        client.post(
            f"/api/v1/projects/{project['id']}/change-requests",
            json={"kind": "new_requirement", "proposed_name": f"Unfiltered CR {i}", "reason": "because"},
            headers=auth_headers(admin_token),
        )

    unfiltered = client.get(f"/api/v1/projects/{project['id']}/change-requests", headers=auth_headers(admin_token))
    assert unfiltered.headers["x-total-count"] == "3"
    assert unfiltered.headers["x-total-unfiltered-count"] == "3"

    active_only = client.get(
        f"/api/v1/projects/{project['id']}/change-requests?active_only=true", headers=auth_headers(admin_token)
    )
    # Every CR created above is DRAFT (a non-terminal status), so
    # `active_only` doesn't narrow `X-Total-Count` here — submit one so the
    # two counts can actually diverge and pin the real behaviour.
    assert active_only.headers["x-total-count"] == "3"
    assert active_only.headers["x-total-unfiltered-count"] == "3"

    crs = client.get(f"/api/v1/projects/{project['id']}/change-requests", headers=auth_headers(admin_token)).json()
    client.post(
        f"/api/v1/projects/{project['id']}/change-requests/{crs[0]['id']}/submit", headers=auth_headers(admin_token)
    )
    by_status = client.get(
        f"/api/v1/projects/{project['id']}/change-requests?cr_status=draft", headers=auth_headers(admin_token)
    )
    assert by_status.headers["x-total-count"] == "2"
    assert by_status.headers["x-total-unfiltered-count"] == "3"


def test_change_requests_list_paginates_and_reports_total(client, admin_token, org_id):
    project = create_project(client, admin_token, org_id)
    for i in range(3):
        client.post(
            f"/api/v1/projects/{project['id']}/change-requests",
            json={"kind": "new_requirement", "proposed_name": f"CR {i}", "reason": "because"},
            headers=auth_headers(admin_token),
        )

    page = client.get(
        f"/api/v1/projects/{project['id']}/change-requests?limit=2&offset=0", headers=auth_headers(admin_token)
    )
    assert len(page.json()) == 2
    assert page.headers["x-total-count"] == "3"


def test_project_changes_paginates_and_reports_total(client, admin_token, org_id):
    """The project changes-over-time timeline (C-A-10) — one of the audit's
    two flagged unbounded lists ("Scale: two
    unbounded lists"). Each created requirement writes a "created"
    RequirementVersion entry (services/changes.py), so five requirements
    guarantee at least five timeline entries to page through."""
    project = create_project(client, admin_token, org_id)
    component_id, category_id = create_component_and_category(client, admin_token, project["id"])
    for i in range(5):
        client.post(
            f"/api/v1/projects/{project['id']}/requirements",
            json={"name": f"Change Req {i}", "component_id": component_id, "category_id": category_id},
            headers=auth_headers(admin_token),
        )

    unpaginated = client.get(f"/api/v1/projects/{project['id']}/changes", headers=auth_headers(admin_token))
    total = len(unpaginated.json())
    assert total >= 5
    assert int(unpaginated.headers["x-total-count"]) == total

    page1 = client.get(
        f"/api/v1/projects/{project['id']}/changes?limit=2&offset=0", headers=auth_headers(admin_token)
    )
    assert len(page1.json()) == 2
    assert int(page1.headers["x-total-count"]) == total

    page2 = client.get(
        f"/api/v1/projects/{project['id']}/changes?limit=2&offset=2", headers=auth_headers(admin_token)
    )
    assert len(page2.json()) == 2
    # No cross-page disjointness assertion (unlike the requirements-list test
    # above): entries sort by `timestamp`, and requirements created in a tight
    # loop can share a microsecond, so tied entries have no stable relative
    # order across requests. Per-page length and total count are the contract.


def test_projects_list_favorite_only_filters_to_favourited_projects(client, admin_token, org_id):
    """Powers `FavouritesPage` ("unify the three
    aggregate list pages" item) — a `favorite_only` filter on the same
    paginated endpoint `ProjectListPage` already uses, rather than a
    separate one, so favouriting gets the same search/pagination for free."""
    kept = create_project(client, admin_token, org_id, "Favourite Project")
    create_project(client, admin_token, org_id, "Not Favourited Project")
    client.put(f"/api/v1/projects/{kept['id']}/favorite", headers=auth_headers(admin_token))

    resp = client.get("/api/v1/projects?archived=false&favorite_only=true", headers=auth_headers(admin_token))
    assert resp.status_code == 200
    names = [p["name"] for p in resp.json()]
    assert names == ["Favourite Project"]


def test_my_reviews_due_paginates_reports_total_and_includes_project_name(client, admin_token, org_id):
    """The cross-project "my reviews due" listing (C-R-09) — unlike its
    project-scoped sibling, this spans every project the reviewer has a
    role on, so each row needs its own `project_name` to be usable at all
    ("unify the three aggregate list pages")."""
    reviewer_id = create_org_user(client, admin_token, org_id, "paged_reviewer@example.com", role="member")
    reviewer_token = login(client, "paged_reviewer@example.com", "Password123!")

    for i in range(3):
        project = create_project(client, admin_token, org_id, f"Due Review Project {i}")
        client.post(
            f"/api/v1/projects/{project['id']}/roles",
            json={"user_id": reviewer_id, "role": "stakeholder"}, headers=auth_headers(admin_token),
        )
        component_id, category_id = create_component_and_category(client, admin_token, project["id"])
        client.post(
            f"/api/v1/projects/{project['id']}/requirements",
            json={
                "name": f"Req {i}", "component_id": component_id, "category_id": category_id,
                "review_date": str(datetime.now(UTC).date() - timedelta(days=1)), "reviewer": {"type": "user", "id": reviewer_id},
            },
            headers=auth_headers(admin_token),
        )

    unpaginated = client.get("/api/v1/me/reviews/due", headers=auth_headers(reviewer_token))
    assert len(unpaginated.json()) == 3
    assert unpaginated.headers["x-total-count"] == "3"
    assert all(row["project_name"] for row in unpaginated.json())

    page1 = client.get("/api/v1/me/reviews/due?limit=2&offset=0", headers=auth_headers(reviewer_token))
    assert len(page1.json()) == 2
    assert page1.headers["x-total-count"] == "3"

    page2 = client.get("/api/v1/me/reviews/due?limit=2&offset=2", headers=auth_headers(reviewer_token))
    assert len(page2.json()) == 1
    assert {r["requirement_id"] for r in page1.json()} & {r["requirement_id"] for r in page2.json()} == set()

    # The navigation asks for one row to learn whether anything is due; the total still counts every row.
    probe = client.get("/api/v1/me/reviews/due?limit=1", headers=auth_headers(reviewer_token))
    assert len(probe.json()) == 1
    assert probe.headers["x-total-count"] == "3"


def test_my_reviews_due_orders_the_whole_list_before_paging(client, admin_token, org_id):
    """The earliest review date is first, `sort` orders every page by a column, and an unknown key changes nothing."""
    reviewer_id = create_org_user(client, admin_token, org_id, "sorting_reviewer@example.com", role="member")
    reviewer = auth_headers(login(client, "sorting_reviewer@example.com", "Password123!"))
    today = datetime.now(UTC).date()
    # Project name, requirement name, days overdue: every column orders the three rows differently.
    for project_name, name, days in [("Sort B", "Alpha", 2), ("Sort C", "Gamma", 9), ("Sort A", "Beta", 5)]:
        project = create_project(client, admin_token, org_id, project_name)
        client.post(
            f"/api/v1/projects/{project['id']}/roles",
            json={"user_id": reviewer_id, "role": "stakeholder"}, headers=auth_headers(admin_token),
        )
        component_id, category_id = create_component_and_category(client, admin_token, project["id"])
        created = client.post(
            f"/api/v1/projects/{project['id']}/requirements",
            json={
                "name": name, "component_id": component_id, "category_id": category_id,
                "review_date": str(today - timedelta(days=days)), "reviewer": {"type": "user", "id": reviewer_id},
            },
            headers=auth_headers(admin_token),
        )
        assert created.status_code == 201, created.text

    def names(query: str = "") -> list[str]:
        """The requirement names in the order the endpoint returns them."""
        resp = client.get(f"/api/v1/me/reviews/due{query}", headers=reviewer)
        assert resp.status_code == 200, resp.text
        assert resp.headers["x-total-count"] == "3"
        return [row["name"] for row in resp.json()]

    assert names() == ["Gamma", "Beta", "Alpha"]
    assert names("?sort=not_a_column") == ["Gamma", "Beta", "Alpha"]
    assert names("?sort=review_date&order=desc") == ["Alpha", "Beta", "Gamma"]
    assert names("?sort=name") == ["Alpha", "Beta", "Gamma"]
    assert names("?sort=name&order=desc") == ["Gamma", "Beta", "Alpha"]
    assert names("?sort=project") == ["Beta", "Alpha", "Gamma"]
    # Equal codes keep the review date's order.
    assert names("?sort=code") == ["Gamma", "Beta", "Alpha"]
    assert names("?sort=project&limit=2") + names("?sort=project&limit=2&offset=2") == ["Beta", "Alpha", "Gamma"]


def test_system_users_paginates_and_reports_total(client, admin_token, org_id):
    """The server-admin cross-org user directory (C-A-13) — the other of
    the audit's two flagged unbounded lists."""
    for i in range(3):
        create_org_user(client, admin_token, org_id, f"paged_user_{i}@example.com", role="member")

    unpaginated = client.get("/api/v1/system/users", headers=auth_headers(admin_token))
    total = len(unpaginated.json())
    assert total >= 3
    assert int(unpaginated.headers["x-total-count"]) == total

    page = client.get("/api/v1/system/users?limit=2&offset=0", headers=auth_headers(admin_token))
    assert len(page.json()) == 2
    assert int(page.headers["x-total-count"]) == total


def test_org_users_search_and_paginate(client, admin_token, org_id):
    """Org Admin's Users directory — a plain member/project-creator can call this
    unfiltered (existing behaviour), and `search`/`limit`/`offset` stay
    available to them too, unlike the access-review filters."""
    create_org_user(client, admin_token, org_id, "priya.patel@example.com")
    create_org_user(client, admin_token, org_id, "quinn.oshea@example.com")
    for i in range(3):
        create_org_user(client, admin_token, org_id, f"paged_orguser_{i}@example.com")

    unpaginated = client.get(f"/api/v1/orgs/{org_id}/users", headers=auth_headers(admin_token))
    total = len(unpaginated.json())
    assert total >= 5
    assert int(unpaginated.headers["x-total-count"]) == total

    page1 = client.get(f"/api/v1/orgs/{org_id}/users?limit=2&offset=0", headers=auth_headers(admin_token))
    assert len(page1.json()) == 2
    assert int(page1.headers["x-total-count"]) == total
    page2 = client.get(f"/api/v1/orgs/{org_id}/users?limit=2&offset=2", headers=auth_headers(admin_token))
    assert {u["user_id"] for u in page1.json()} & {u["user_id"] for u in page2.json()} == set()

    by_name = client.get(f"/api/v1/orgs/{org_id}/users?search=priya", headers=auth_headers(admin_token))
    assert [u["email"] for u in by_name.json()] == ["priya.patel@example.com"]
    by_email_fragment = client.get(f"/api/v1/orgs/{org_id}/users?search=oshea", headers=auth_headers(admin_token))
    assert [u["email"] for u in by_email_fragment.json()] == ["quinn.oshea@example.com"]


def test_org_groups_search_and_paginate(client, admin_token, org_id):
    """Org Admin's Groups section — same finding, one section down. Also
    checks that a caller who omits `limit` (e.g. Project Admin's own
    org-group nesting picker) still gets every group unpaginated, so
    adding pagination here can't silently break that existing caller."""
    client.post(f"/api/v1/orgs/{org_id}/groups", json={"name": "Finance Reviewers"}, headers=auth_headers(admin_token))
    client.post(f"/api/v1/orgs/{org_id}/groups", json={"name": "Field Engineers"}, headers=auth_headers(admin_token))
    for i in range(3):
        client.post(
            f"/api/v1/orgs/{org_id}/groups", json={"name": f"Paged Group {i}"}, headers=auth_headers(admin_token)
        )

    unpaginated = client.get(f"/api/v1/orgs/{org_id}/groups", headers=auth_headers(admin_token))
    total = len(unpaginated.json())
    assert total >= 5
    assert "x-total-count" not in unpaginated.headers or int(unpaginated.headers["x-total-count"]) == total

    page = client.get(f"/api/v1/orgs/{org_id}/groups?limit=2&offset=0", headers=auth_headers(admin_token))
    assert len(page.json()) == 2
    assert int(page.headers["x-total-count"]) == total

    by_search = client.get(f"/api/v1/orgs/{org_id}/groups?search=finance", headers=auth_headers(admin_token))
    assert [g["name"] for g in by_search.json()] == ["Finance Reviewers"]

    # `order`: `DirectoryTable`'s Name column sort refetches with it instead of
    # sorting only the loaded page, since the list pages via limit/offset (style
    # guide "Pattern: sortable column header").
    ascending = client.get(f"/api/v1/orgs/{org_id}/groups?order=asc", headers=auth_headers(admin_token)).json()
    descending = client.get(f"/api/v1/orgs/{org_id}/groups?order=desc", headers=auth_headers(admin_token)).json()
    assert [g["name"] for g in ascending] == sorted(g["name"] for g in ascending)
    assert descending == list(reversed(ascending))


def test_project_groups_search_and_paginate(client, admin_token, org_id):
    """Project Admin's Groups tab — the same finding, one level further
    down (a project's own groups rather than an org's)."""
    project = create_project(client, admin_token, org_id)
    client.post(
        f"/api/v1/projects/{project['id']}/groups",
        json={"name": "Safety Reviewers", "role": "stakeholder"}, headers=auth_headers(admin_token),
    )
    for i in range(4):
        client.post(
            f"/api/v1/projects/{project['id']}/groups",
            json={"name": f"Paged Project Group {i}", "role": "member"}, headers=auth_headers(admin_token),
        )

    unpaginated = client.get(f"/api/v1/projects/{project['id']}/groups", headers=auth_headers(admin_token))
    total = len(unpaginated.json())
    # No groups are auto-created on project creation, so only the 5 created
    # above exist.
    assert total >= 5
    assert int(unpaginated.headers["x-total-count"]) == total

    page = client.get(f"/api/v1/projects/{project['id']}/groups?limit=2&offset=0", headers=auth_headers(admin_token))
    assert len(page.json()) == 2
    assert int(page.headers["x-total-count"]) == total

    by_search = client.get(
        f"/api/v1/projects/{project['id']}/groups?search=safety", headers=auth_headers(admin_token)
    )
    assert [g["name"] for g in by_search.json()] == ["Safety Reviewers"]

    # `order` — same reasoning as
    # `test_org_groups_search_and_paginate`'s own `order` assertions.
    ascending = client.get(f"/api/v1/projects/{project['id']}/groups?order=asc", headers=auth_headers(admin_token)).json()
    descending = client.get(f"/api/v1/projects/{project['id']}/groups?order=desc", headers=auth_headers(admin_token)).json()
    assert [g["name"] for g in ascending] == sorted(g["name"] for g in ascending)
    assert descending == list(reversed(ascending))
