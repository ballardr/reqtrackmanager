/**
 * Module: modules/workflow_capture/drawingPlaces.stories
 *
 * The places of the automatic and boundary events of the BPMN view: set, cleared per level, named by the ids the server
 * gave to new records, and compared.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { buildContent } from "./workflowFixtures";
import { autoKey, boundaryKey, clearLevel, hasPlaces, samePlaces, setPlace, storedPlaces } from "./drawingPlaces";

const meta: Meta = { title: "Modules/WorkflowCapture/DrawingPlaces" };
export default meta;

const render = () => <p>Places of the automatic and boundary events.</p>;
const A = "11111111-1111-4111-8111-111111111111";
const B = "22222222-2222-4222-8222-222222222222";
const POOL = "33333333-3333-4333-8333-333333333333";

export const SetAndClearByLevel: StoryObj = {
  render,
  play: async () => {
    const base = buildContent();
    const [first, second] = base.steps;
    let content = setPlace(base, autoKey("start", null, null), { x: 5, y: 6 });
    content = setPlace(content, boundaryKey(first.id, second.id), { side: "left", offset: 12 });
    content = setPlace(content, autoKey("end", first.id, null), { x: 1, y: 2 });
    await expect(Object.keys(content.drawing_places)).toHaveLength(3);
    await expect(hasPlaces(content, null)).toBe(true);
    const arranged = clearLevel(content, null);
    await expect(Object.keys(arranged.drawing_places)).toEqual([autoKey("end", first.id, null)]);
    await expect(hasPlaces(arranged, null)).toBe(false);
    await expect(setPlace(content, autoKey("start", null, null), null).drawing_places[autoKey("start", null, null)]).toBeUndefined();
  },
};

export const StoredPlacesUseTheServersIds: StoryObj = {
  render,
  play: async () => {
    const base = buildContent();
    const [first] = base.steps;
    const made = { ...first, id: "new:0123456789abcdef" };
    const content = {
      ...base, steps: [made, ...base.steps.slice(1)],
      drawing_places: {
        [boundaryKey(made.id, made.id)]: { side: "top" as const, offset: 4 },
        [autoKey("start", null, POOL)]: { x: 1, y: 2 },
        [boundaryKey("new:ffffffffffffffff", made.id)]: { side: "top" as const, offset: 4 },
      },
      lanes: [...base.lanes, { ...base.lanes[0], id: POOL }],
    };
    const stored = storedPlaces(content, new Map([[made.id, A]]));
    await expect(stored).toEqual({
      [boundaryKey(A, A)]: { side: "top", offset: 4 },
      [autoKey("start", null, POOL)]: { x: 1, y: 2 },
    });
    await expect(Object.keys(storedPlaces(content, new Map()))).toEqual([autoKey("start", null, POOL)]);
  },
};

export const PlacesAreComparedWhateverTheKeyOrder: StoryObj = {
  render,
  play: async () => {
    const one = { [boundaryKey(A, B)]: { side: "top" as const, offset: 1 }, [autoKey("end", null, null)]: { x: 1, y: 2 } };
    const reordered = { [autoKey("end", null, null)]: { y: 2, x: 1 }, [boundaryKey(A, B)]: { offset: 1, side: "top" as const } };
    await expect(samePlaces(one, reordered)).toBe(true);
    await expect(samePlaces(one, { ...reordered, [boundaryKey(A, B)]: { side: "left" as const, offset: 1 } })).toBe(false);
    await expect(samePlaces(one, {})).toBe(false);
  },
};
