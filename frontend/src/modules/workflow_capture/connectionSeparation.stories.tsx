/**
 * Module: modules/workflow_capture/connectionSeparation.stories
 *
 * A connection that returns along the shapes of an earlier one leaves and arrives on other sides where there is room, and
 * keeps the same sides where there is none or another shape is in the way (the server's tests run the same geometry).
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { type Box, type Connection, type Point, separate } from "./connectionSeparation";

const meta: Meta = { title: "Modules/WorkflowCapture/ConnectionSeparation" };
export default meta;

/** A connection and its return, both routed along the left and right sides, with `extra` beside them. */
function pair(b: Box, extra: Connection[] = []): Map<string, Point[]> {
  const a: Box = [0, 0, 100, 40];
  const y = b[1] + Math.floor(b[3] / 2);
  const forward: Connection = { id: "ab", source: "a", target: "b", points: [[100, 20], [110, 20], [110, y], [b[0], y]], origin: a, destination: b, originKey: "a", destinationKey: "b" };
  const back: Connection = { id: "ba", source: "b", target: "a", points: [[b[0], y], [110, y], [110, 20], [100, 20]], origin: b, destination: a, originKey: "b", destinationKey: "a" };
  return separate([forward, back, ...extra], "merge");
}

const render = () => <p>Connections between one pair of shapes.</p>;

export const ReturnUsesOtherSidesWhereThereIsRoom: StoryObj = {
  render,
  play: async () => {
    const paths = pair([120, 200, 100, 40]);
    const back = paths.get("ba")!;
    await expect(back[0]).toEqual([170, 200]);
    await expect(back[back.length - 1]).toEqual([50, 40]);
  },
};

export const ReturnKeepsTheSidesWithoutRoomOrWithAShapeInTheWay: StoryObj = {
  render,
  play: async () => {
    const near = pair([120, 50, 100, 40]).get("ba")!;
    await expect([near[0][0], near[near.length - 1][0]]).toEqual([120, 100]);
    const blocker: Connection = {
      id: "cd", source: "c", target: "d", points: [[0, 80], [0, 90]], origin: [40, 80, 100, 100], destination: [40, 190, 10, 10], originKey: "c", destinationKey: "d",
    };
    const blocked = pair([120, 200, 100, 40], [blocker]).get("ba")!;
    await expect([blocked[0][0], blocked[blocked.length - 1][0]]).toEqual([120, 100]);
  },
};
