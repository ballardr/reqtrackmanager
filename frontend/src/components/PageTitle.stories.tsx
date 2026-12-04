import type { Meta, StoryObj } from "@storybook/react-vite";
import { MemoryRouter } from "react-router-dom";
import { expect, within } from "storybook/test";

import { Badge } from "./Badge";
import { PageTitle } from "./PageTitle";
import { STRESS_TEXT } from "../testing/stressFixtures";

/** The title of a page scoped to one organisation, project or standard: name, switcher, badge, subtitle, actions. */
const meta: Meta<typeof PageTitle> = {
  title: "Components/PageTitle",
  component: PageTitle,
  decorators: [(Story) => <MemoryRouter><div style={{ width: 640 }}><Story /></div></MemoryRouter>],
  args: {
    title: "Atlas Platform",
    switcher: <button type="button" className="entity-switcher-trigger" aria-label="Switch project">▾</button>,
    badge: <Badge>Template</Badge>,
    subtitle: "Project admin",
    actions: <button type="button" className="btn">Add sub-project</button>,
  },
};
export default meta;
type Story = StoryObj<typeof PageTitle>;

/** The switcher follows the name on the same row; the actions sit at the right edge. */
export const Default: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const heading = canvas.getByRole("heading", { level: 1, name: "Atlas Platform" });
    const switcher = canvas.getByRole("button", { name: "Switch project" });
    const action = canvas.getByRole("button", { name: "Add sub-project" });
    await expect(Math.abs(heading.getBoundingClientRect().top - switcher.getBoundingClientRect().top)).toBeLessThan(20);
    await expect(action.getBoundingClientRect().right).toBeGreaterThan(switcher.getBoundingClientRect().right);
    await expect(canvas.getByText("Project admin")).toBeInTheDocument();
  },
};

/** A view inside a page that has its own headings draws a lower heading level. */
export const InsideAPage: Story = {
  args: { headingLevel: "h3", badge: undefined, subtitle: undefined },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByRole("heading", { level: 3, name: "Atlas Platform" })).toBeInTheDocument();
  },
};

/** A long unbroken name wraps inside its own column and the actions never leave the row's width. */
export const LongText: Story = {
  args: { title: `${STRESS_TEXT.name} ${STRESS_TEXT.word}` },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const root = canvasElement.querySelector<HTMLElement>(".page-title")!;
    await expect(root.scrollWidth).toBeLessThanOrEqual(root.clientWidth + 1);
    const action = canvas.getByRole("button", { name: "Add sub-project" });
    await expect(action.getBoundingClientRect().right).toBeLessThanOrEqual(root.getBoundingClientRect().right + 1);
    // The action keeps its own single line however long the name is.
    await expect(action.getBoundingClientRect().height).toBeLessThan(48);
  },
};
