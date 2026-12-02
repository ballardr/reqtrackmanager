import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { Badge } from "./Badge";
import { HeadedSection } from "./HeadedSection";
import { sidewaysOverflow } from "../testing/containerFits";
import { orphanedControlViolations } from "../testing/orphanedControls";
import { stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";

/** One headed group of settings: a heading row (title, help, pill, actions), the body, and a rule above each following group. */
const meta: Meta<typeof HeadedSection> = {
  title: "Components/HeadedSection", component: HeadedSection,
  args: { title: "Details", children: <p>The group's fields.</p> },
};
export default meta;

type Story = StoryObj<typeof HeadedSection>;

export const NamesItsRegionByTheHeading: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("region", { name: "Details" })).toBeVisible();
    await expect(canvas.getByRole("heading", { level: 3, name: "Details" })).toBeVisible();
  },
};

export const HelpPillAndActionsShareTheHeadingRow: Story = {
  args: {
    help: "What the group covers.", titleExtra: <Badge>Inherited</Badge>,
    actions: <button type="button" className="btn">Add exemption</button>,
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const heading = canvas.getByRole("heading", { name: "Details" });
    const head = heading.closest(".headed-section__head")!;
    await expect(within(head as HTMLElement).getByRole("button", { name: "Help: Details" })).toBeVisible();
    await expect(within(head as HTMLElement).getByText("Inherited")).toBeVisible();
    await expect(within(head as HTMLElement).getByRole("button", { name: "Add exemption" })).toBeVisible();
  },
};

export const ANestedGroupIsALevelFourHeading: Story = {
  render: () => (
    <HeadedSection title="Project policy">
      <HeadedSection title="Checks" level={4}><p>Inner.</p></HeadedSection>
    </HeadedSection>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("heading", { level: 3, name: "Project policy" })).toBeVisible();
    await expect(canvas.getByRole("heading", { level: 4, name: "Checks" })).toBeVisible();
  },
};

export const FollowingGroupsAreSeparatedByARule: Story = {
  render: () => (
    <div className="stack">
      <HeadedSection title="Details"><p>One.</p></HeadedSection>
      <HeadedSection title="Reach"><p>Two.</p></HeadedSection>
    </div>
  ),
  play: async ({ canvasElement }) => {
    const [first, second] = Array.from(canvasElement.querySelectorAll<HTMLElement>(".headed-section"));
    await expect(getComputedStyle(first).borderTopWidth).toBe("0px");
    await expect(getComputedStyle(second).borderTopWidth).toBe("1px");
  },
};

/** A long title and a long pill wrap inside the heading row: no control leaves its line and nothing sticks out of the group. */
export const LongText: Story = {
  render: () => (
    <TextStress
      render={(long) => (
        <HeadedSection
          title={stressText(long, "Details")} help="What the group covers." titleExtra={<Badge>{stressText(long, "Inherited", "word")}</Badge>}
          actions={<button type="button" className="btn">Add exemption</button>}
        >
          <p>{stressText(long, "The group's fields.", "summary")}</p>
        </HeadedSection>
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    for (const side of ["short", "long"]) {
      const box = canvasElement.querySelector<HTMLElement>(`[data-stress="${side}"]`)!;
      await expect(orphanedControlViolations(box), side).toEqual([]);
      await expect(sidewaysOverflow(box, side), side).toEqual([]);
    }
  },
};

export const DarkTheme: Story = { globals: { theme: "dark" } };
