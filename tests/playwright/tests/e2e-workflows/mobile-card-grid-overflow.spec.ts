import { expect, test } from "@playwright/test";

import { loginAs, openProject, PERSONAS, PROJECT_NAMES } from "./helpers";

/**
 * The tile and card views on Requirements, Change Requests, Project List and Favourites use a grid track minimum of
 * `min(280px, 100%)`, so at a 375px viewport (collapsed nav rail 56px plus 24px content padding each side leaves
 * less than 280px) a column is never forced wider than its container. Asserts only the absence of horizontal
 * overflow at that width; it is not a visual test.
 */
test.describe("mobile: card/tile grids never overflow the viewport width", () => {
  test.use({ viewport: { width: 375, height: 900 } });

  async function expectNoHorizontalOverflow(page: import("@playwright/test").Page) {
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth
    );
    expect(overflow).toBeLessThanOrEqual(0);
  }

  test("Requirements tile view", async ({ page }) => {
    await loginAs(page, PERSONAS.orgAdminAlphaBeta.email);
    await page.goto("/projects");
    await openProject(page, PROJECT_NAMES.alpha1);
    await page.getByRole("link", { name: "Requirements", exact: true }).click();
    await page.getByRole("button", { name: "Tile view" }).click();
    await expect(page.locator(".card").first()).toBeVisible();
    await expectNoHorizontalOverflow(page);

    // View mode is a server-persisted per-user preference (useViewMode),
    // not local to this page load — leaving it on "tiles" would affect
    // this shared persona in every later spec that assumes list view
    // (e.g. project-history.spec.ts's openRequirementByCode helper, which
    // isn't tile-view-safe). Restore it for any later spec.
    await page.getByRole("button", { name: "List view" }).click();
  });

  test("Change Requests tile view", async ({ page }) => {
    await loginAs(page, PERSONAS.orgAdminAlphaBeta.email);
    await page.goto("/projects");
    await openProject(page, PROJECT_NAMES.alpha1);
    await page.getByRole("link", { name: "Change requests", exact: true }).click();
    await page.getByRole("button", { name: "Tile view" }).click();
    await expect(page.locator(".card").first()).toBeVisible();
    await expectNoHorizontalOverflow(page);

    // Same server-persisted view-mode caveat as the Requirements test above.
    await page.getByRole("button", { name: "List view" }).click();
  });

  test("Project List tile view", async ({ page }) => {
    await loginAs(page, PERSONAS.orgAdminAlphaBeta.email);
    await page.goto("/projects");
    await expect(page.locator(".card").first()).toBeVisible();
    await expectNoHorizontalOverflow(page);
  });

  test("Favourites card grid", async ({ page }) => {
    await loginAs(page, PERSONAS.orgAdminAlphaBeta.email);
    await page.goto("/projects");
    // Favourites sort first, so the first star says whether the person already has one (a run stopped part way
    // leaves it set); clicking it then would remove it and leave the grid empty.
    const star = page.getByRole("button", { name: /favourite/i }).first();
    await expect(star).toBeVisible();
    if ((await star.getAttribute("aria-label")) !== "Remove from favourites") await star.click();
    // ProjectListPage's toggleFavorite is an async PUT followed by a
    // reload() — click() only waits for the click event to dispatch, not
    // for that handler's promise to settle, so navigating right away can
    // race the mutation (the goto below can even abort the in-flight
    // request). Wait for the button's own accessible name to flip to the
    // "remove" label, which only happens once reload() has re-fetched
    // is_favorite as true, before leaving the page.
    await expect(page.getByRole("button", { name: "Remove from favourites" }).first()).toBeVisible();
    // Layout's nav-rail "Favourites" link only appears once its own
    // `hasFavourites` probe re-fires on arrival at /projects or
    // /favourites — navigating directly is more reliable here than
    // waiting for a rail link that may not have appeared yet.
    await page.goto("/favourites");
    await expect(page.locator(".card").first()).toBeVisible();
    await expectNoHorizontalOverflow(page);

    // Restore state for any later spec that assumes a clean slate.
    await page.getByRole("button", { name: /favourite/i }).first().click();
  });
});
