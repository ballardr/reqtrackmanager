/**
 * Module: testing/personCardFixtures
 *
 * Builders and a network fake for the stories of the person hover card: a card as the server returns it, and `api.get`
 * answered by path for the project and organisation card routes, with the card cache emptied so no story reads another's.
 */
import { spyOn } from "storybook/test";

import { api, ApiError } from "../api/client";
import { personCardPath, resetPersonCards, type PersonCard, type PersonCardScope } from "../api/personCard";

export function buildPersonCard(overrides: Partial<PersonCard> = {}): PersonCard {
  return {
    user_id: "u-alex", display_name: "Alex Morgan", handle: "morgana", email: "alex.morgan@example.com",
    is_service_account: false, is_archived: false, roles: ["project_manager", "member"], module_roles: ["Compliance officer"],
    ...overrides,
  };
}

/**
 * Answers the card routes from `cards` (a person missing from it is 404) and every other read with an empty list.
 *
 * @param scope The scope the story renders in.
 * @param cards The cards by person id.
 * @returns The spy on `api.get`, to assert which paths were read.
 */
export function mockPersonCards(scope: PersonCardScope, cards: PersonCard[]) {
  resetPersonCards();
  return spyOn(api, "get").mockImplementation(async (path: string): Promise<unknown> => {
    const card = cards.find((c) => personCardPath(scope, c.user_id) === path);
    if (card) return card;
    if (path.includes("/people/")) throw new ApiError(404, "Person not found.");
    return [];
  });
}
