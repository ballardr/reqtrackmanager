import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { withToast } from "../../testing/storybook-helpers";
import { POLICY_FILE, POLICY_PLAN } from "./policyFileFixtures";
import { PolicyFileImportModal } from "./PolicyFileImportModal";
import { ORG_ID } from "./profileFixtures";
import type { PolicyPlan } from "./types";

const BASE = `/api/v1/orgs/${ORG_ID}/modules/traceability/policy-files`;

const meta: Meta<typeof PolicyFileImportModal> = {
  title: "Modules/Governance/PolicyFileImportModal",
  component: PolicyFileImportModal,
  args: {
    scope: { kind: "organisation", organizationId: ORG_ID }, existingNames: ["Safety critical", "Legacy"], onClose: fn(), onApplied: fn(),
  },
  decorators: [withToast()],
};
export default meta;

type Story = StoryObj<typeof PolicyFileImportModal>;

const dialog = () => within(document.body).findByRole("dialog", { name: "Import policies" });

/** @returns The file chooser's JSON file, as the browser reads it. */
function jsonFile(body: unknown = POLICY_FILE): File {
  return new File([JSON.stringify(body)], "policies.json", { type: "application/json" });
}

/** Chooses a file in the open dialog. */
async function choose(body?: unknown) {
  const form = within(await dialog());
  await userEvent.upload(form.getByLabelText("Policy file"), jsonFile(body));
  return form;
}

/** Choosing a file shows the server's plan; Import stays unavailable until there is one that writes something. */
export const PreviewsTheFile: Story = {
  play: async () => {
    const post = spyOn(api, "post").mockResolvedValue(POLICY_PLAN);
    const form = within(await dialog());
    await expect(requiredCaptions(await dialog())).toEqual(["Policy file"]);
    await expect(form.getByRole("button", { name: "Import" })).toBeDisabled();
    await userEvent.upload(form.getByLabelText("Policy file"), jsonFile());
    await expect(await form.findByText("interval_days: 30 → 14")).toBeInTheDocument();
    await expect(post).toHaveBeenCalledWith(`${BASE}/preview`, { file: POLICY_FILE, selections: [], include_own_policies: true });
    await expect(form.getByRole("button", { name: "Import" })).toBeEnabled();
  },
};

/** A plan that writes nothing leaves Import unavailable and says so. */
export const NothingToImport: Story = {
  play: async () => {
    const plan: PolicyPlan = { ...POLICY_PLAN, can_apply: false, counts: { profile_unchanged: 2 } };
    spyOn(api, "post").mockResolvedValue(plan);
    const form = await choose();
    await expect(await form.findByText("Nothing in this file would change anything here.")).toBeInTheDocument();
    await expect(form.getByRole("button", { name: "Import" })).toBeDisabled();
  },
};

/** Choosing a destination or leaving a profile out asks for the plan again with the choice. */
export const DestinationChoicesRePreview: Story = {
  play: async () => {
    const post = spyOn(api, "post").mockResolvedValue(POLICY_PLAN);
    const form = await choose();
    await form.findByText("interval_days: 30 → 14");
    await userEvent.selectOptions(form.getAllByRole("combobox", { name: "Import into" })[0], "Legacy");
    await waitFor(() => expect(post).toHaveBeenLastCalledWith(`${BASE}/preview`, {
      file: POLICY_FILE, selections: [{ file_name: "Safety critical", target_name: "Legacy", include: true }], include_own_policies: true,
    }));
    await userEvent.click(form.getByRole("checkbox", { name: "Standard review" }));
    await waitFor(() => expect(post).toHaveBeenLastCalledWith(`${BASE}/preview`, {
      file: POLICY_FILE,
      selections: [
        { file_name: "Safety critical", target_name: "Legacy", include: true },
        { file_name: "Standard review", target_name: null, include: false },
      ],
      include_own_policies: true,
    }));
  },
};

/** A new profile needs a name before the plan is asked for. */
export const NewProfileNeedsAName: Story = {
  play: async () => {
    const post = spyOn(api, "post").mockResolvedValue(POLICY_PLAN);
    const form = await choose();
    await form.findByText("interval_days: 30 → 14");
    await userEvent.selectOptions(form.getAllByRole("combobox", { name: "Import into" })[0], "__new__");
    await expect(form.getByRole("button", { name: "Import" })).toBeDisabled();
    await expect(requiredCaptions(await dialog())).toContain("New profile name");
    await userEvent.type(form.getByRole("textbox", { name: "New profile name" }), "Copy");
    await waitFor(() => expect(post).toHaveBeenLastCalledWith(`${BASE}/preview`, {
      file: POLICY_FILE, selections: [{ file_name: "Safety critical", target_name: "Copy", include: true }], include_own_policies: true,
    }));
  },
};

/** Import applies the plan that was shown, by its fingerprint, toasts the result and reloads the list. */
export const AppliesThePreview: Story = {
  play: async ({ args }) => {
    const post = spyOn(api, "post").mockResolvedValue(POLICY_PLAN);
    const form = await choose();
    await form.findByText("interval_days: 30 → 14");
    await userEvent.click(form.getByRole("button", { name: "Import" }));
    await waitFor(() => expect(post).toHaveBeenLastCalledWith(`${BASE}/apply`, {
      file: POLICY_FILE, selections: [], include_own_policies: true, preview_digest: POLICY_PLAN.digest,
    }));
    await waitFor(() => expect(args.onApplied).toHaveBeenCalled());
    await expect(await within(document.body).findByText("The policy file was imported: 1 new and 1 changed profiles.")).toBeInTheDocument();
  },
};

/** A policy that changed since the preview is refused with the server's message and the plan is read again. */
export const StalePreviewIsRefreshed: Story = {
  play: async ({ args }) => {
    const post = spyOn(api, "post").mockImplementation(async (path: string) => {
      if (path.endsWith("/apply")) throw new Error("The policy has changed since the preview. Preview the import again.");
      return POLICY_PLAN;
    });
    const form = await choose();
    await form.findByText("interval_days: 30 → 14");
    await userEvent.click(form.getByRole("button", { name: "Import" }));
    await expect(await within(document.body).findByText("The policy has changed since the preview. Preview the import again.")).toBeInTheDocument();
    await waitFor(() => expect(post.mock.calls.filter(([path]) => String(path).endsWith("/preview")).length).toBe(2));
    await expect(args.onApplied).not.toHaveBeenCalled();
  },
};

/** A file that is not a policy file is refused in the browser, with no request. */
export const RefusesAFileOfAnotherFormat: Story = {
  play: async () => {
    const post = spyOn(api, "post").mockResolvedValue(POLICY_PLAN);
    await choose({ hello: "world" });
    await expect(await within(document.body).findByText("The file is not a governance policy file.")).toBeInTheDocument();
    await expect(post).not.toHaveBeenCalled();
  },
};

/** A project import offers the file's own policy as a choice and sends it. */
export const ProjectImportOffersOwnPolicy: Story = {
  args: { scope: { kind: "project", projectId: "proj-1" } },
  play: async () => {
    const post = spyOn(api, "post").mockResolvedValue(POLICY_PLAN);
    const form = await choose({ ...POLICY_FILE, source: { level: "project", project_code: "HBR" }, own_policies: { "traceability:baseline": [] } });
    await form.findByText("interval_days: 30 → 14");
    await userEvent.click(form.getByRole("checkbox", { name: "Import the file's own policy into this project" }));
    await waitFor(() => expect(post).toHaveBeenLastCalledWith(
      "/api/v1/projects/proj-1/modules/traceability/policy-files/preview", expect.objectContaining({ include_own_policies: false }),
    ));
  },
};

export const DarkTheme: Story = { globals: { theme: "dark" } };
