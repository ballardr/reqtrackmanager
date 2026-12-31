import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";

import { OrgFutureStateRedirect, ProjectFutureStateRedirect, ProjectFutureStatesRedirect } from "./FutureStateRedirects";

/** Shows the address a redirect arrived at, so a story asserts the destination. */
function Where() {
  const location = useLocation();
  return <p data-testid="where">{location.pathname + location.search}</p>;
}

function Harness({ start }: { start: string }) {
  return (
    <MemoryRouter initialEntries={[start]}>
      <Routes>
        <Route path="/projects/:projectId/modules/context_strategy/future-states" element={<ProjectFutureStatesRedirect />} />
        <Route path="/projects/:projectId/modules/context_strategy/future-states/:futureStateId" element={<ProjectFutureStateRedirect />} />
        <Route path="/orgs/:organizationId/modules/context_strategy/future-states/:futureStateId" element={<OrgFutureStateRedirect />} />
        <Route path="*" element={<Where />} />
      </Routes>
    </MemoryRouter>
  );
}

const meta: Meta<typeof Harness> = {
  title: "Modules/ContextStrategy/FutureStateRedirects",
  component: Harness,
};
export default meta;

type Story = StoryObj<typeof Harness>;

/** The former project list opens the Strategy list of the type Future state. */
export const ProjectListOpensTheStrategyListOfThatType: Story = {
  args: { start: "/projects/p-1/modules/context_strategy/future-states" },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByTestId("where")).toHaveTextContent("/projects/p-1/modules/context_strategy/strategies?type=future_state");
  },
};

/** A former project record address opens the Strategy with the same id. */
export const ProjectRecordOpensAsAStrategy: Story = {
  args: { start: "/projects/p-1/modules/context_strategy/future-states/fs-9" },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByTestId("where")).toHaveTextContent("/projects/p-1/modules/context_strategy/strategies/fs-9");
  },
};

/** A former organisation record address opens the Strategy with the same id. */
export const OrganisationRecordOpensAsAStrategy: Story = {
  args: { start: "/orgs/o-1/modules/context_strategy/future-states/fs-9" },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByTestId("where")).toHaveTextContent("/orgs/o-1/modules/context_strategy/strategies/fs-9");
  },
};
