import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../../api/client";
import { withToast } from "../../../testing/storybook-helpers";
import { expectStressStable, stressText } from "../../../testing/stressFixtures";
import { TextStress } from "../../../testing/TextStress";
import { OrgComparisonTypesPanel, ProjectComparisonTypesPanel } from "./ComparisonTypesPanel";
import { COMPARISON_TYPES, EMPTY_TEMPLATE_WITH_RULE, TEMPLATE } from "./fixtures";

const meta: Meta<typeof ProjectComparisonTypesPanel> = {
  title: "Modules/Decisions/Comparisons/ComparisonTypesPanel",
  component: ProjectComparisonTypesPanel,
  args: { projectId: "project-1" },
  decorators: [withToast()],
};
export default meta;

type Story = StoryObj<typeof ProjectComparisonTypesPanel>;

/** Each type says how many criteria its template brings; a template of none is stored as one without criteria. */
export const ProjectTypes: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/hidden") ? [] : COMPARISON_TYPES));
    spyOn(api, "put").mockResolvedValue({});
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("2 criteria")).toBeInTheDocument();
    await expect(canvas.getAllByText("None")).toHaveLength(2);
    await userEvent.click(canvas.getByRole("button", { name: "Edit template of Solution selection" }));
    const dialog = within(await screen.findByRole("dialog"));
    await expect(dialog.getByRole("radio", { name: "The organisation's template" })).toBeChecked();
    await userEvent.click(dialog.getByRole("radio", { name: "No template" }));
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(
      "/api/v1/projects/project-1/modules/decisions/comparison-types/ct-1", { template: { criteria: [] } },
    ));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  },
};

/** A project that chose no template keeps the organisation's rule, and the choice still reads as none. */
export const NoTemplateKeepsTheOrganisationsRule: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/hidden") ? [] : [
      { ...COMPARISON_TYPES[0], own_extras: ["template"], template: EMPTY_TEMPLATE_WITH_RULE },
    ]));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("1 criterion, 1 enforced")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Edit template of Solution selection" }));
    await expect(within(await screen.findByRole("dialog")).getByRole("radio", { name: "No template" })).toBeChecked();
  },
};

/** A project-only type has no organisation template to follow, so no template is stored as null. */
export const AProjectOnlyTypeHasTwoChoices: Story = {
  ...ProjectTypes,
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Edit template of Tool trial" }));
    const dialog = within(await screen.findByRole("dialog"));
    await expect(dialog.getAllByRole("radio")).toHaveLength(2);
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(expect.stringMatching(/ct-3$/), { template: null }));
  },
};

export const OrganisationTypes: Story = {
  render: () => <OrgComparisonTypesPanel orgId="org-1" />,
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([{ id: "ct-1", name: "Solution selection", is_active: true, template: TEMPLATE }]);
    spyOn(api, "patch").mockRejectedValue(new Error("The template was refused."));
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Edit template of Solution selection" }));
    const dialog = within(await screen.findByRole("dialog"));
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(await dialog.findByText("The template was refused.")).toBeInTheDocument();
    await expect(api.patch).toHaveBeenCalledWith("/api/v1/orgs/org-1/modules/decisions/comparison-types/ct-1", { template: TEMPLATE });
  },
};

export const LongText: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/hidden") ? []
      : COMPARISON_TYPES.map((t) => ({ ...t, name: stressText(path.includes("/long/"), t.name) }))));
  },
  render: () => <TextStress render={(long) => <ProjectComparisonTypesPanel projectId={long ? "long" : "short"} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("button", { name: /^Edit template/ })).toHaveLength(6));
    await expectStressStable(canvasElement);
  },
};
