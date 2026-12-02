import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { withToast } from "../../testing/storybook-helpers";
import { ORG_ID } from "./profileFixtures";
import { POLICY_FILE } from "./policyFileFixtures";
import { SETUP_FILE, SETUP_PLAN, SETUP_REPLACE_PLAN, SETUP_SECTIONS } from "./setupFileFixtures";
import { SetupFileImportModal } from "./SetupFileImportModal";
import type { SetupPlan } from "./types";

const BASE = `/api/v1/orgs/${ORG_ID}/modules/traceability/setup-files`;
const POLICY_KEY = "traceability:policy";
/** The request body of a default preview of `SETUP_FILE`: every available section, the unavailable one left out. */
const DEFAULT_BODY = {
  file: SETUP_FILE,
  include: { "traceability:switches": true, [POLICY_KEY]: true, "traceability:project_control": false },
  replace: false,
  options: { [POLICY_KEY]: { selections: [], include_own_policies: true } },
};

const meta: Meta<typeof SetupFileImportModal> = {
  title: "Modules/Governance/SetupFileImportModal",
  component: SetupFileImportModal,
  args: {
    scope: { kind: "organisation", organizationId: ORG_ID }, existingNames: ["Safety critical", "Legacy"], onClose: fn(), onApplied: fn(),
  },
  decorators: [withToast()],
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(SETUP_SECTIONS);
  },
};
export default meta;

type Story = StoryObj<typeof SetupFileImportModal>;

const dialog = () => within(document.body).findByRole("dialog", { name: "Import setup" });

/** @returns A chosen setup file as the browser reads it. */
function jsonFile(body: unknown = SETUP_FILE): File {
  return new File([JSON.stringify(body)], "setup.json", { type: "application/json" });
}

/** Chooses a file in the open dialog. */
async function choose(body?: unknown) {
  const form = within(await dialog());
  await userEvent.upload(form.getByLabelText("Setup file"), jsonFile(body));
  return form;
}

/** Choosing a file shows the server's plan; Import stays unavailable until there is one that writes something. */
export const PreviewsTheFile: Story = {
  play: async () => {
    const post = spyOn(api, "post").mockResolvedValue(SETUP_PLAN);
    const form = within(await dialog());
    await expect(requiredCaptions(await dialog())).toEqual(["Setup file"]);
    await expect(form.getByRole("button", { name: "Import" })).toBeDisabled();
    await userEvent.upload(form.getByLabelText("Setup file"), jsonFile());
    await expect(await form.findByText("on: false → true")).toBeInTheDocument();
    await expect(post).toHaveBeenCalledWith(`${BASE}/preview`, DEFAULT_BODY);
    await expect(form.getByRole("button", { name: "Import" })).toBeEnabled();
    await expect(form.getByRole("combobox", { name: "Import mode" })).toHaveValue("merge");
  },
};

/** An unavailable section is unchecked and unavailable, and the others can be cleared to leave them out of the preview. */
export const SectionsCanBeLeftOut: Story = {
  play: async () => {
    const post = spyOn(api, "post").mockResolvedValue(SETUP_PLAN);
    const form = await choose();
    await form.findByText("on: false → true");
    await expect(form.getByRole("checkbox", { name: "Control of what projects define" })).toBeDisabled();
    await expect(form.getByRole("checkbox", { name: "Control of what projects define" })).not.toBeChecked();
    await userEvent.click(form.getByRole("checkbox", { name: "Governance policy" }));
    await waitFor(() => expect(post).toHaveBeenLastCalledWith(`${BASE}/preview`, {
      ...DEFAULT_BODY, include: { ...DEFAULT_BODY.include, [POLICY_KEY]: false }, options: {},
    }));
    await expect(form.queryByRole("combobox", { name: "Import into" })).toBeNull();
  },
};

/** A plan that writes nothing leaves Import unavailable and says so. */
export const NothingToImport: Story = {
  play: async () => {
    const plan: SetupPlan = { ...SETUP_PLAN, can_apply: false, counts: { section_unchanged: 3 } };
    spyOn(api, "post").mockResolvedValue(plan);
    const form = await choose();
    await expect(await form.findByText("Nothing in this file would change anything here.")).toBeInTheDocument();
    await expect(form.getByRole("button", { name: "Import" })).toBeDisabled();
  },
};

/** A Merge import applies the plan that was shown, by its fingerprint, toasts the result and reloads the page. */
export const AppliesTheMerge: Story = {
  play: async ({ args }) => {
    const post = spyOn(api, "post").mockResolvedValue(SETUP_PLAN);
    const form = await choose();
    await form.findByText("on: false → true");
    await userEvent.click(form.getByRole("button", { name: "Import" }));
    await waitFor(() => expect(post).toHaveBeenLastCalledWith(`${BASE}/apply`, { ...DEFAULT_BODY, preview_digest: SETUP_PLAN.digest }));
    await waitFor(() => expect(args.onApplied).toHaveBeenCalled());
    await expect(await within(document.body).findByText("The setup file was imported: 2 sections changed.")).toBeInTheDocument();
    await expect(within(document.body).queryByRole("dialog", { name: "Replace setup" })).toBeNull();
  },
};

/** Replace previews with the removals and asks for a confirmation, stating how many settings go, before it applies. */
export const ReplaceAsksToConfirm: Story = {
  play: async ({ args }) => {
    const post = spyOn(api, "post").mockImplementation(async (_path: string, body?: unknown) =>
      (body as { replace: boolean }).replace ? SETUP_REPLACE_PLAN : SETUP_PLAN);
    const form = await choose();
    await form.findByText("on: false → true");
    await userEvent.selectOptions(form.getByRole("combobox", { name: "Import mode" }), "replace");
    await expect(await form.findByText("Removed")).toBeInTheDocument();
    await waitFor(() => expect(post).toHaveBeenLastCalledWith(`${BASE}/preview`, { ...DEFAULT_BODY, replace: true }));
    await userEvent.click(form.getByRole("button", { name: "Import" }));
    const confirm = within(await within(document.body).findByRole("dialog", { name: "Replace setup" }));
    await expect(confirm.getByText(/This import removes 1 setting\./)).toBeInTheDocument();
    await expect(post.mock.calls.some(([path]) => String(path).endsWith("/apply"))).toBe(false);
    await userEvent.click(confirm.getByRole("button", { name: "Cancel" }));
    await expect(within(document.body).queryByRole("dialog", { name: "Replace setup" })).toBeNull();
    await expect(args.onApplied).not.toHaveBeenCalled();
    await userEvent.click(form.getByRole("button", { name: "Import" }));
    await userEvent.click(within(await within(document.body).findByRole("dialog", { name: "Replace setup" })).getByRole("button", { name: "Replace and import" }));
    await waitFor(() => expect(post).toHaveBeenLastCalledWith(`${BASE}/apply`, {
      ...DEFAULT_BODY, replace: true, preview_digest: SETUP_REPLACE_PLAN.digest,
    }));
    await waitFor(() => expect(args.onApplied).toHaveBeenCalled());
  },
};

/** The policy section's destinations are the policy import dialog's: choosing one asks for the plan again with it. */
export const PolicyDestinationsRePreview: Story = {
  play: async () => {
    const post = spyOn(api, "post").mockResolvedValue(SETUP_PLAN);
    const form = await choose();
    await form.findByText("on: false → true");
    await userEvent.selectOptions(form.getAllByRole("combobox", { name: "Import into" })[0], "Legacy");
    await waitFor(() => expect(post).toHaveBeenLastCalledWith(`${BASE}/preview`, {
      ...DEFAULT_BODY,
      options: { [POLICY_KEY]: { selections: [{ file_name: "Safety critical", target_name: "Legacy", include: true }], include_own_policies: true } },
    }));
    await userEvent.selectOptions(form.getAllByRole("combobox", { name: "Import into" })[1], "__new__");
    await expect(form.getByRole("button", { name: "Import" })).toBeDisabled();
    await expect(requiredCaptions(await dialog())).toContain("New profile name");
  },
};

/** A project import offers the file's own policy as a choice and sends it. */
export const ProjectImportOffersOwnPolicy: Story = {
  args: { scope: { kind: "project", projectId: "proj-1" } },
  play: async () => {
    const post = spyOn(api, "post").mockResolvedValue(SETUP_PLAN);
    const body = { ...SETUP_FILE, sections: { ...SETUP_FILE.sections, [POLICY_KEY]: { ...POLICY_FILE, own_policies: { "traceability:baseline": [] } } } };
    const form = await choose(body);
    await form.findByText("on: false → true");
    await userEvent.click(form.getByRole("checkbox", { name: "Import the file's own policy into this project" }));
    await waitFor(() => expect(post).toHaveBeenLastCalledWith(
      "/api/v1/projects/proj-1/modules/traceability/setup-files/preview",
      expect.objectContaining({ options: { [POLICY_KEY]: { selections: [], include_own_policies: false } } }),
    ));
  },
};

/** A policy that changed since the preview is refused with the server's message and the plan is read again. */
export const StalePreviewIsRefreshed: Story = {
  play: async ({ args }) => {
    const post = spyOn(api, "post").mockImplementation(async (path: string) => {
      if (path.endsWith("/apply")) throw new Error("The setup has changed since the preview. Preview the import again.");
      return SETUP_PLAN;
    });
    const form = await choose();
    await form.findByText("on: false → true");
    await userEvent.click(form.getByRole("button", { name: "Import" }));
    await expect(await within(document.body).findByText("The setup has changed since the preview. Preview the import again.")).toBeInTheDocument();
    await waitFor(() => expect(post.mock.calls.filter(([path]) => String(path).endsWith("/preview")).length).toBe(2));
    await expect(args.onApplied).not.toHaveBeenCalled();
  },
};

/** A file that is not a setup file, is for another module or is of another version is refused in the browser, with no request. */
export const RefusesAnUnsuitableFile: Story = {
  play: async () => {
    const post = spyOn(api, "post").mockResolvedValue(SETUP_PLAN);
    await choose({ hello: "world" });
    await expect(await within(document.body).findByText("The file is not a module setup file.")).toBeInTheDocument();
    await choose({ ...SETUP_FILE, module: "decisions" });
    await expect(await within(document.body).findByText("The setup file is for another module.")).toBeInTheDocument();
    await choose({ ...SETUP_FILE, version: 9 });
    await expect(await within(document.body).findByText(/Setup file version 9 is not supported/)).toBeInTheDocument();
    await expect(post).not.toHaveBeenCalled();
  },
};

export const DarkTheme: Story = { globals: { theme: "dark" } };
