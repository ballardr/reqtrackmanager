import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";

import type { ProjectDefinitionsApi } from "../api/projectDefinitions";
import { useProjectDefinition } from "../hooks/useProjectDefinition";
import { freshArgs } from "../testing/freshArgs";
import {
  buildDefinitionsApi, buildDefinitionStatus, buildProjectDefinitions, buildRefusedStatus,
} from "../testing/projectDefinitionFixtures";
import { ProjectDefinitionNotice } from "./ProjectDefinitionNotice";

/** The notice as a project screen draws it, with the position read through the hook. */
function Screen({ api }: { api: ProjectDefinitionsApi }) {
  return <ProjectDefinitionNotice definition={useProjectDefinition("project-1", "approval", api)} />;
}

const fakes = freshArgs({ api: () => buildDefinitionsApi(buildProjectDefinitions([buildRefusedStatus()])) });

const meta: Meta<typeof Screen> = {
  title: "Components/ProjectDefinitionNotice",
  component: Screen,
  beforeEach: fakes.beforeEach,
  args: fakes.args,
};
export default meta;

type Story = StoryObj<typeof Screen>;

export const SaysThePolicyIsNotAllowedAndKept: Story = {
  play: async ({ canvasElement }) => {
    const notice = await within(canvasElement).findByRole("status");
    await expect(notice).toHaveTextContent("does not allow this project to define its own approval policy");
    await expect(notice).toHaveTextContent("decided by the organisation setting");
    await expect(notice).toHaveTextContent("kept and are not in effect");
    await expect(within(canvasElement).queryByRole("checkbox")).not.toBeInTheDocument();
  },
};

export const SaysAParentsAreTaken: Story = {
  args: { api: buildDefinitionsApi(buildProjectDefinitions([buildRefusedStatus({ inherits: true, has_own: false })])) },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("status")).toHaveTextContent("takes those of a parent project");
  },
};

export const OffersSharingToAProjectWithChildProjects: Story = {
  args: { api: buildDefinitionsApi(buildProjectDefinitions([buildDefinitionStatus()], { has_children: true })) },
  play: async ({ canvasElement, args }) => {
    const share = await within(canvasElement).findByRole("checkbox", { name: "Share with child projects" });
    await expect(share).toBeChecked();
    await userEvent.click(share);
    await waitFor(() => expect(args.api.setShared).toHaveBeenCalledWith("project-1", "approval", false));
    await expect(share).not.toBeChecked();
  },
};

export const DrawsNothingForAnAllowedProjectWithNoChildren: Story = {
  args: { api: buildDefinitionsApi(buildProjectDefinitions([buildDefinitionStatus()])) },
  play: async ({ canvasElement, args }) => {
    await waitFor(() => expect(args.api.get).toHaveBeenCalled());
    await expect(within(canvasElement).queryByRole("status")).not.toBeInTheDocument();
    await expect(within(canvasElement).queryByRole("checkbox")).not.toBeInTheDocument();
  },
};
