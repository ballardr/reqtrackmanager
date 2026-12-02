import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { CountingNotice } from "./CountingNotice";

const withProject = (project: { parent_project_id: string | null; can_be_parent: boolean }) => () => {
  spyOn(api, "get").mockResolvedValue(project);
};

const meta: Meta<typeof CountingNotice> = {
  title: "Modules/Traceability/CountingNotice",
  component: CountingNotice,
  args: { projectId: "p-1" },
};
export default meta;

type Story = StoryObj<typeof CountingNotice>;

export const CountsWhatTheViewerCanOpen: Story = {
  args: { counting: "viewer" },
  beforeEach: withProject({ parent_project_id: "p-0", can_be_parent: false }),
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText(/Baseline and approval checks count every link/)).toBeInTheDocument();
  },
};

/** A project with no parent that cannot be a parent has nothing the two counts could differ on. */
export const SilentForAStandaloneProject: Story = {
  args: { counting: "viewer" },
  beforeEach: withProject({ parent_project_id: null, can_be_parent: false }),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(api.get).toHaveBeenCalled());
    await expect(within(canvasElement).queryByText(/count every link/)).not.toBeInTheDocument();
  },
};

/** Where everyone sees the same count there is nothing to warn about. */
export const SilentWhenEveryoneSeesTheSame: Story = {
  args: { counting: "everyone" },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByText(/count every link/)).not.toBeInTheDocument();
  },
};
