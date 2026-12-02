import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { IDS_PER_REQUEST, inIdBatches } from "./idBatches";

/** Pure-function checks for batched record id reads, run as stories like the other helpers. */
const meta: Meta = { title: "Utils/IdBatches" };
export default meta;

type Story = StoryObj;

const ids = (count: number) => Array.from({ length: count }, (_, n) => `00000000-0000-0000-0000-${String(n).padStart(12, "0")}`);

export const EveryIdIsAskedOnceInOrder: Story = {
  render: () => <div>Batches</div>,
  play: async () => {
    const asked: string[][] = [];
    const answers = await inIdBatches(ids(950), async (batch) => {
      asked.push(batch);
      return batch;
    });
    await expect(answers.flat()).toEqual(ids(950));
    await expect(Math.max(...asked.map((batch) => batch.length))).toBe(IDS_PER_REQUEST);
    await expect(asked).toHaveLength(10);
  },
};

export const ARequestLineStaysUnderAProxysLimit: Story = {
  render: () => <div>Length</div>,
  play: async () => {
    const [query] = await inIdBatches(ids(500), async (batch) => new URLSearchParams(batch.map((id) => ["record_id", id])).toString());
    // A default reverse proxy accepts a request line of 8 KB, path and other parameters included.
    await expect(query.length).toBeLessThan(6000);
  },
};

export const NoIdsAsksNothingAndAtMostFourRunAtOnce: Story = {
  render: () => <div>Concurrency</div>,
  play: async () => {
    let asked = 0;
    await expect(await inIdBatches([], async () => ++asked)).toEqual([]);
    await expect(asked).toBe(0);
    let running = 0;
    let most = 0;
    await inIdBatches(ids(1200), async () => {
      most = Math.max(most, ++running);
      await new Promise((resolve) => setTimeout(resolve, 0));
      running -= 1;
    });
    await expect(most).toBe(4);
  },
};
