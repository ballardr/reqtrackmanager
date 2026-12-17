import type { Meta, StoryObj } from "@storybook/react-vite";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { expect, within } from "storybook/test";

import { StepRedirect } from "./StepRedirect";
import { fakeWorkflowApi, PROJECT_ID, WORKFLOW_ID } from "./workflowFixtures";

function Here() {
  const location = useLocation();
  return <p>{`${location.pathname}${location.search}`}</p>;
}

/** A step's address, which opens its workflow with the step chosen. */
const meta: Meta<typeof StepRedirect> = {
  title: "Modules/WorkflowCapture/StepRedirect",
  component: StepRedirect,
  render: (args) => (
    <MemoryRouter initialEntries={[`/projects/${PROJECT_ID}/modules/workflow_capture/steps/step-2`]}>
      <Routes>
        <Route path="/projects/:projectId/modules/workflow_capture/steps/:stepId" element={<StepRedirect {...args} />} />
        <Route path="/projects/:projectId/modules/workflow_capture/:workflowId" element={<Here />} />
      </Routes>
    </MemoryRouter>
  ),
};
export default meta;

type Story = StoryObj<typeof StepRedirect>;

export const OpensTheWorkflowWithTheStepMarked: Story = {
  args: { client: fakeWorkflowApi() },
  play: async ({ canvasElement }) => {
    await expect(
      await within(canvasElement).findByText(`/projects/${PROJECT_ID}/modules/workflow_capture/${WORKFLOW_ID}?step=step-2`),
    ).toBeInTheDocument();
  },
};

export const MissingStep: Story = {
  args: { client: fakeWorkflowApi({ step: async () => { throw new Error("Step not found."); } }) },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("Step not found.")).toBeInTheDocument();
  },
};
