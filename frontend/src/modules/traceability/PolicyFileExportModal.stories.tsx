import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { withToast } from "../../testing/storybook-helpers";
import { POLICY_FILE } from "./policyFileFixtures";
import { PolicyFileExportModal } from "./PolicyFileExportModal";
import { DEFAULT_PROFILE, ENFORCED_PROFILE, ORG_ID } from "./profileFixtures";

const ORG_URL = `/api/v1/orgs/${ORG_ID}/modules/traceability/policy-files/export`;

const meta: Meta<typeof PolicyFileExportModal> = {
  title: "Modules/Governance/PolicyFileExportModal",
  component: PolicyFileExportModal,
  args: { scope: { kind: "organisation", organizationId: ORG_ID }, profiles: [ENFORCED_PROFILE, DEFAULT_PROFILE], onClose: fn() },
  decorators: [withToast()],
  beforeEach: () => {
    // The browser's download needs no real URL in a story.
    spyOn(URL, "createObjectURL").mockReturnValue("blob:story");
    spyOn(URL, "revokeObjectURL").mockReturnValue(undefined);
  },
};
export default meta;

type Story = StoryObj<typeof PolicyFileExportModal>;

const dialog = () => within(document.body).findByRole("dialog", { name: "Export policies" });

/** Every profile starts chosen, so exporting all of them asks the server for the whole set and saves the file. */
export const ExportsEveryProfile: Story = {
  play: async ({ args }) => {
    const get = spyOn(api, "get").mockResolvedValue(POLICY_FILE);
    const form = within(await dialog());
    await expect(form.getByRole("checkbox", { name: ENFORCED_PROFILE.name })).toBeChecked();
    await expect(requiredCaptions(await dialog())).toEqual([]);
    await userEvent.click(form.getByRole("button", { name: "Export" }));
    await waitFor(() => expect(get).toHaveBeenCalledWith(ORG_URL));
    await waitFor(() => expect(URL.createObjectURL).toHaveBeenCalledWith(expect.any(Blob)));
    const saved = (URL.createObjectURL as unknown as { mock: { calls: Blob[][] } }).mock.calls[0][0];
    await expect(JSON.parse(await saved.text())).toEqual(POLICY_FILE);
    await waitFor(() => expect(args.onClose).toHaveBeenCalled());
  },
};

/** Clearing a profile names the others in the request; clearing all of them leaves nothing to export. */
export const ExportsTheChosenProfiles: Story = {
  play: async () => {
    const get = spyOn(api, "get").mockResolvedValue(POLICY_FILE);
    const form = within(await dialog());
    await userEvent.click(form.getByRole("checkbox", { name: DEFAULT_PROFILE.name }));
    await userEvent.click(form.getByRole("button", { name: "Export" }));
    await waitFor(() => expect(get).toHaveBeenCalledWith(`${ORG_URL}?profile_id=${ENFORCED_PROFILE.id}`));
  },
};

export const NothingChosen: Story = {
  play: async () => {
    const form = within(await dialog());
    await userEvent.click(form.getByRole("checkbox", { name: ENFORCED_PROFILE.name }));
    await userEvent.click(form.getByRole("checkbox", { name: DEFAULT_PROFILE.name }));
    await expect(form.getByRole("button", { name: "Export" })).toBeDisabled();
  },
};

/** A project's export can carry the project's own policy, and asks for it unless the box is cleared. */
export const ProjectExportCarriesOwnPolicy: Story = {
  args: { scope: { kind: "project", projectId: "proj-1" }, profiles: [] },
  play: async () => {
    const get = spyOn(api, "get").mockResolvedValue(POLICY_FILE);
    const form = within(await dialog());
    await expect(form.getByText("There are no profiles to export.")).toBeInTheDocument();
    await userEvent.click(form.getByRole("button", { name: "Export" }));
    await waitFor(() => expect(get).toHaveBeenCalledWith("/api/v1/projects/proj-1/modules/traceability/policy-files/export?include_own_policies=true"));
  },
};

/** The policy-in-effect box exports every row the project follows, whatever owns it, and leaves the profile boxes unavailable. */
export const ProjectExportInEffect: Story = {
  args: { scope: { kind: "project", projectId: "proj-1" }, profiles: [ENFORCED_PROFILE] },
  play: async () => {
    const get = spyOn(api, "get").mockResolvedValue(POLICY_FILE);
    const form = within(await dialog());
    await userEvent.click(form.getByRole("checkbox", { name: "Policy in effect for the project" }));
    await expect(form.getByRole("checkbox", { name: ENFORCED_PROFILE.name })).toBeDisabled();
    await userEvent.click(form.getByRole("button", { name: "Export" }));
    await waitFor(() => expect(get).toHaveBeenCalledWith("/api/v1/projects/proj-1/modules/traceability/policy-files/export?include_own_policies=true&scope=in_effect"));
  },
};

/** A refused export reports the server's message in a toast and keeps the dialog open. */
export const FailureStaysOpen: Story = {
  play: async ({ args }) => {
    spyOn(api, "get").mockRejectedValue(new Error("Not allowed."));
    const form = within(await dialog());
    await userEvent.click(form.getByRole("button", { name: "Export" }));
    await expect(await within(document.body).findByText("Not allowed.")).toBeInTheDocument();
    await expect(args.onClose).not.toHaveBeenCalled();
  },
};

export const DarkTheme: Story = { globals: { theme: "dark" } };
