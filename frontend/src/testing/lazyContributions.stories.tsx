/**
 * Stories for module contributions that can draw nothing: while their code loads they must draw nothing too, or the page
 * shows a row that disappears and everything below it moves.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import type { ReactNode } from "react";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import { expect } from "storybook/test";

import { moduleDefinition as architecture } from "../modules/architecture/module";
import { moduleDefinition as compliance } from "../modules/compliance/module";

const meta: Meta = { title: "Testing/Contributions that can be empty", render: () => <p>Module parts that draw nothing while loading.</p> };
export default meta;

type Story = StoryObj;

/** What `element` draws in its first commit, before any of its code or data has arrived. */
function firstDrawing(element: ReactNode): string {
  const container = document.createElement("div");
  const root = createRoot(container);
  flushSync(() => root.render(element));
  const drawn = container.innerHTML;
  root.unmount();
  return drawn;
}

export const NothingWhileLoading: Story = {
  play: async () => {
    const props = { projectId: "p", projectScope: "this" as const, title: "", config: {} };
    const contributions = [
      compliance.overviewWidgets![0].render(props),
      architecture.overviewWidgets![0].render(props),
      architecture.requirementDetailSections![0].render({ projectId: "p", requirementId: "r", organizationId: "o", refreshToken: 0 }),
    ];
    for (const contribution of contributions) {
      const text = document.createElement("div");
      text.innerHTML = firstDrawing(contribution);
      await expect(text.textContent).toBe("");
      await expect(text.querySelector("svg, [role=status], .card")).toBeNull();
    }
  },
};
