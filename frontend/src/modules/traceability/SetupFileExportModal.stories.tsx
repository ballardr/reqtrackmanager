import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { withToast } from "../../testing/storybook-helpers";
import { localToday } from "../../utils/localDate";
import { ORG_ID } from "./profileFixtures";
import { SETUP_FILE, SETUP_SECTIONS } from "./setupFileFixtures";
import { SetupFileExportModal } from "./SetupFileExportModal";

const BASE = `/api/v1/orgs/${ORG_ID}/modules/traceability/setup-files`;
const SWITCHES = "section=traceability%3Aswitches";
const POLICY = "section=traceability%3Apolicy";

/** Serves the section list for the sections route and the file for the export route. */
function serve() {
  return spyOn(api, "get").mockImplementation(async (path: string) => (path.includes("/sections") ? SETUP_SECTIONS : SETUP_FILE));
}

const meta: Meta<typeof SetupFileExportModal> = {
  title: "Modules/Governance/SetupFileExportModal",
  component: SetupFileExportModal,
  args: { scope: { kind: "organisation", organizationId: ORG_ID }, onClose: fn() },
  decorators: [withToast()],
  beforeEach: () => {
    // The dialog reads its sections when it opens, so the read is served before the play function runs.
    serve();
    // The browser's download needs no real URL in a story.
    spyOn(URL, "createObjectURL").mockReturnValue("blob:story");
    spyOn(URL, "revokeObjectURL").mockReturnValue(undefined);
  },
};
export default meta;

type Story = StoryObj<typeof SetupFileExportModal>;

const dialog = () => within(document.body).findByRole("dialog", { name: "Export setup" });

/** Every available section starts chosen, the unavailable one is unchecked with its reason, and Export saves the file the server returns. */
export const ExportsEverySection: Story = {
  play: async ({ args }) => {
    const get = spyOn(api, "get");
    const saved: string[] = [];
    spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { saved.push(this.download); });
    const form = within(await dialog());
    await expect(await form.findByRole("checkbox", { name: "Governance policy" })).toBeChecked();
    await expect(form.getByRole("checkbox", { name: "Control of what projects define" })).not.toBeChecked();
    await expect(form.getByRole("checkbox", { name: "Control of what projects define" })).toBeDisabled();
    await expect(requiredCaptions(await dialog())).toEqual([]);
    await userEvent.click(form.getByRole("button", { name: "Export" }));
    await waitFor(() => expect(get).toHaveBeenCalledWith(`${BASE}/export?${SWITCHES}&${POLICY}`));
    await waitFor(() => expect(URL.createObjectURL).toHaveBeenCalledWith(expect.any(Blob)));
    const blob = (URL.createObjectURL as unknown as { mock: { calls: Blob[][] } }).mock.calls[0][0];
    await expect(JSON.parse(await blob.text())).toEqual(SETUP_FILE);
    await expect(saved).toEqual([`setup-organisation-${localToday()}.json`]);
    await expect(await within(document.body).findByText("The setup file was exported.")).toBeInTheDocument();
    await waitFor(() => expect(args.onClose).toHaveBeenCalled());
  },
};

/** Clearing a section names only the others in the request; clearing every one leaves nothing to export. */
export const ExportsTheChosenSections: Story = {
  play: async () => {
    const get = spyOn(api, "get");
    const form = within(await dialog());
    await userEvent.click(await form.findByRole("checkbox", { name: "Module and part switches" }));
    await userEvent.click(form.getByRole("button", { name: "Export" }));
    await waitFor(() => expect(get).toHaveBeenCalledWith(`${BASE}/export?${POLICY}`));
  },
};

export const NothingChosen: Story = {
  play: async () => {
    const form = within(await dialog());
    await userEvent.click(await form.findByRole("checkbox", { name: "Module and part switches" }));
    await userEvent.click(form.getByRole("checkbox", { name: "Governance policy" }));
    await expect(form.getByRole("button", { name: "Export" })).toBeDisabled();
  },
};

/** A project's export reads the project's sections and names its file after the project's code. */
export const ProjectExport: Story = {
  args: { scope: { kind: "project", projectId: "proj-1" } },
  play: async () => {
    const get = spyOn(api, "get").mockImplementation(async (path: string) => (
      path.includes("/sections") ? SETUP_SECTIONS : { ...SETUP_FILE, source: { level: "project", project_code: "HBR" } }
    ));
    const saved: string[] = [];
    spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { saved.push(this.download); });
    const form = within(await dialog());
    await form.findByRole("checkbox", { name: "Governance policy" });
    await userEvent.click(form.getByRole("button", { name: "Export" }));
    await waitFor(() => expect(saved).toEqual([`setup-project-HBR-${localToday()}.json`]));
    await waitFor(() => expect(get).toHaveBeenCalledWith(
      `/api/v1/projects/proj-1/modules/traceability/setup-files/export?${SWITCHES}&${POLICY}`,
    ));
  },
};

/** A refused export reports the server's message in a toast and keeps the dialog open. */
export const FailureStaysOpen: Story = {
  play: async ({ args }) => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.includes("/sections")) return SETUP_SECTIONS;
      throw new Error("Not allowed.");
    });
    const form = within(await dialog());
    await form.findByRole("checkbox", { name: "Governance policy" });
    await userEvent.click(form.getByRole("button", { name: "Export" }));
    await expect(await within(document.body).findByText("Not allowed.")).toBeInTheDocument();
    await expect(args.onClose).not.toHaveBeenCalled();
  },
};

/** When the sections cannot be read the dialog says so and offers a retry. */
export const SectionsFailToLoad: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("Offline."));
  },
  play: async () => {
    const form = within(await dialog());
    await expect(await form.findByRole("button", { name: "Retry" })).toBeInTheDocument();
  },
};

export const DarkTheme: Story = { globals: { theme: "dark" } };
