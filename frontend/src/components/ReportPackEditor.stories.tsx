import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, screen, spyOn, userEvent, waitFor, within } from "storybook/test";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import { ApiError, api } from "../api/client";
import { saveVersion } from "../testing/saveVersionHelpers";
import { buildFieldCatalogue, buildLayoutSummary } from "../testing/reportLayoutFixtures";
import { buildDuplicateApi } from "../testing/reportDuplicateFixtures";
import { buildDefinition, buildForm, buildPackApi, buildPackSummary } from "../testing/reportPackFixtures";
import { keptDraft } from "../testing/draftHelpers";
import { pressSaveKey } from "../testing/saveShortcut";
import { withEditorChoices, withToast } from "../testing/storybook-helpers";
import { clearEditorDrafts, writeEditorDraft } from "../utils/editorDrafts";
import { ReportPackEditor } from "./ReportPackEditor";

/** The editor of one pack: its reports, variables, saved sets and history. */
const meta: Meta<typeof ReportPackEditor> = {
  title: "Components/Reports/ReportPackEditor",
  component: ReportPackEditor,
  args: { packId: "pack-1", backTo: "/back" },
  decorators: [
    withToast(),
    withEditorChoices(false),
    (Story) => (
      <MemoryRouter initialEntries={["/pack"]}>
        <Routes>
          <Route path="/pack" element={<Story />} />
          <Route path="/back" element={<p>Back at the list</p>} />
        </Routes>
      </MemoryRouter>
    ),
  ],
  beforeEach: () => {
    clearEditorDrafts();
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/report-layouts")) return [buildLayoutSummary({ name: "Requirements overview" }), buildLayoutSummary({ id: "l2", name: "Requirement rows", family: "table" })];
      if (path.endsWith("/report-layouts/fields")) return buildFieldCatalogue();
      if (path.endsWith("/report-catalogue")) return [];
      if (path.endsWith("/form")) return buildForm();
      throw new Error(`unmocked path: ${path}`);
    });
  },
};
export default meta;

type Story = StoryObj<typeof ReportPackEditor>;

const DRAFT_KEY = "report-pack.project.project-1.pack-1";
const sharedPack = buildPackSummary({ origin: "organization", editable: false, project_id: null });

export const ShowsThePackAndItsReports: Story = {
  args: { api: buildPackApi([buildPackSummary()], { stateful: false }) },
  play: async ({ canvasElement }) => {
    const view = within(canvasElement);
    await expect(await view.findByRole("heading", { name: "Handover pack" })).toBeInTheDocument();
    await expect(await view.findByRole("region", { name: "Report 1" })).toBeInTheDocument();
    await expect(view.getByRole("button", { name: "Save new version" })).toBeDisabled();
  },
};

export const DuplicateOpensTheDialogForThePack: Story = {
  args: { api: buildPackApi([buildPackSummary()], { stateful: false }), duplicateApi: buildDuplicateApi({ sourceName: "Handover pack" }) },
  play: async ({ canvasElement }) => {
    const view = within(canvasElement);
    await view.findByRole("heading", { name: "Handover pack" });
    await userEvent.click(view.getByRole("button", { name: "Report pack actions" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Duplicate…" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Duplicate pack" }));
    await waitFor(() => expect(dialog.getByRole("textbox", { name: "Name" })).toHaveValue("Handover pack (copy)"));
    await userEvent.click(dialog.getByRole("button", { name: "Close" }));
  },
};

export const EditingAReportEnablesSavingAsANewVersion: Story = {
  args: { api: buildPackApi([buildPackSummary()], { stateful: false }) },
  play: async ({ canvasElement, args }) => {
    const view = within(canvasElement);
    const first = within(await view.findByRole("region", { name: "Report 1" }));
    await userEvent.type(first.getByRole("textbox", { name: "File name" }), "-v2");
    await expect(await view.findByText("Unsaved changes")).toBeInTheDocument();
    await saveVersion(view.getByRole("button", { name: "Save new version" }), "Renamed the file");
    await waitFor(() => expect(args.api!.save).toHaveBeenCalledWith("pack-1", expect.objectContaining({
      base_version: 2, comment: "Renamed the file",
      definition: expect.objectContaining({ entries: expect.arrayContaining([expect.objectContaining({ filename: "overview-v2" })]) }),
    })));
    await expect(await within(document.body).findByText("Saved as version 3.")).toBeInTheDocument();
  },
};

export const AnInvalidJsonBoxHoldsSaveBack: Story = {
  args: { api: buildPackApi([buildPackSummary()], { stateful: false }) },
  play: async ({ canvasElement }) => {
    const view = within(canvasElement);
    const first = within(await view.findByRole("region", { name: "Report 1" }));
    const box = first.getByRole("textbox", { name: "Fixed values (JSON)" });
    await userEvent.clear(box);
    await userEvent.type(box, "{{\"a\"");
    await expect(await view.findByText("Fix the JSON boxes marked in red before saving.")).toBeInTheDocument();
    await expect(view.getByRole("button", { name: "Save new version" })).toBeDisabled();
  },
};

export const TheServersProblemsAreListed: Story = {
  args: {
    api: buildPackApi([buildPackSummary()], {
      stateful: false,
      save: async () => { throw new ApiError(422, "The pack is not valid.", { errors: [{ path: "entries[0].format", message: "Must be one of: pdf, docx." }] }); },
    }),
  },
  play: async ({ canvasElement }) => {
    const view = within(canvasElement);
    const first = within(await view.findByRole("region", { name: "Report 1" }));
    await userEvent.type(first.getByRole("textbox", { name: "File name" }), "x");
    await saveVersion(view.getByRole("button", { name: "Save new version" }));
    await expect(await view.findByText("entries[0].format: Must be one of: pdf, docx.")).toBeInTheDocument();
  },
};

export const AConflictAsksForAReload: Story = {
  args: {
    api: buildPackApi([buildPackSummary()], {
      stateful: false,
      save: async () => { throw new ApiError(409, "moved on", { current_version: 5 }); },
    }),
  },
  play: async ({ canvasElement }) => {
    const view = within(canvasElement);
    const first = within(await view.findByRole("region", { name: "Report 1" }));
    await userEvent.type(first.getByRole("textbox", { name: "File name" }), "x");
    await saveVersion(view.getByRole("button", { name: "Save new version" }));
    await expect(await view.findByText(/This report pack was changed by someone else/)).toBeInTheDocument();
    await expect(view.getByRole("button", { name: "Save new version" })).toBeDisabled();
  },
};

export const ASharedPackIsReadOnlyButItsSetsCanBeOverridden: Story = {
  args: { api: buildPackApi([sharedPack], { stateful: false }) },
  play: async ({ canvasElement }) => {
    const view = within(canvasElement);
    await expect(await view.findByText(/is read-only here/)).toBeInTheDocument();
    await expect(view.queryByRole("button", { name: "Save new version" })).not.toBeInTheDocument();
    await userEvent.click(view.getByRole("tab", { name: "Saved sets" }));
    await expect(await view.findByRole("region", { name: "Team Alpha" })).toBeInTheDocument();
  },
};

export const TheVariablesTabEditsDeclarations: Story = {
  args: { api: buildPackApi([buildPackSummary()], { stateful: false }) },
  play: async ({ canvasElement }) => {
    const view = within(canvasElement);
    await userEvent.click(await view.findByRole("tab", { name: "Variables" }));
    await expect(await view.findByRole("region", { name: "Variable 1" })).toBeInTheDocument();
  },
};

export const TheHistoryTabListsVersions: Story = {
  args: { api: buildPackApi([buildPackSummary()], { stateful: false }) },
  play: async ({ canvasElement }) => {
    const view = within(canvasElement);
    await userEvent.click(await view.findByRole("tab", { name: "History" }));
    const table = await view.findByRole("table", { name: "History" });
    await expect(within(table).getByText("First draft")).toBeInTheDocument();
  },
};

export const AnEmptyPackInvitesAddingReports: Story = {
  args: {
    api: buildPackApi([buildPackSummary({ entries: 0 })], { stateful: false, get: async () => ({
      ...buildPackSummary({ entries: 0 }),
      current: { version: 1, schema_version: 1, definition: buildDefinition({ entries: [], variables: undefined }), definition_hash: "h", comment: "", created_by: null, created_at: "2026-10-12T09:00:00Z" },
    }) }),
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("No reports in this pack yet.")).toBeInTheDocument();
  },
};

/** The unsaved changes are kept as a browser draft, so leaving loses nothing and asks nothing. */
export const LeavingKeepsTheChangesAsADraft: Story = {
  args: { api: buildPackApi([buildPackSummary()], { stateful: false }) },
  play: async ({ canvasElement }) => {
    const view = within(canvasElement);
    const first = within(await view.findByRole("region", { name: "Report 1" }));
    await userEvent.type(first.getByRole("textbox", { name: "File name" }), "x");
    await waitFor(() => expect(keptDraft(DRAFT_KEY)).not.toBeNull());
    await userEvent.click(view.getByRole("button", { name: /Report packs/ }));
    await expect(await screen.findByText("Back at the list")).toBeInTheDocument();
    await expect(screen.queryByRole("dialog", { name: "Leave without saving?" })).not.toBeInTheDocument();
  },
};

/** When the browser cannot keep the draft, leaving asks first and the status line says so. */
export const LeavingAsksWhenTheDraftCouldNotBeKept: Story = {
  args: { api: buildPackApi([buildPackSummary()], { stateful: false }) },
  beforeEach: () => {
    spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("full"); });
  },
  play: async ({ canvasElement }) => {
    const view = within(canvasElement);
    const first = within(await view.findByRole("region", { name: "Report 1" }));
    await userEvent.type(first.getByRole("textbox", { name: "File name" }), "x");
    await expect(await view.findByRole("status", { name: "Save status" })).toHaveTextContent("Unsaved changes could not be kept in this browser");
    await userEvent.click(view.getByRole("button", { name: /Report packs/ }));
    await expect(await screen.findByRole("dialog", { name: "Leave without saving?" })).toBeInTheDocument();
  },
};

/** A draft kept from an earlier visit is put back; Discard changes drops it. */
export const AKeptDraftIsRestoredAndCanBeDiscarded: Story = {
  args: { api: buildPackApi([buildPackSummary()], { stateful: false }) },
  beforeEach: () => {
    const pack = buildPackSummary();
    const definition = buildDefinition();
    writeEditorDraft("user-1", DRAFT_KEY, {
      baseVersion: pack.current_version,
      value: { entries: definition.entries.map((entry, index) => ({ uid: `kept-${index}`, entry: { ...entry, filename: "kept-name" } })), variables: [], fileName: "" },
    });
  },
  play: async ({ canvasElement }) => {
    const view = within(canvasElement);
    const first = within(await view.findByRole("region", { name: "Report 1" }));
    await expect(first.getByRole("textbox", { name: "File name" })).toHaveValue("kept-name");
    await expect(await view.findByText("Unsaved changes")).toBeInTheDocument();
    await userEvent.click(view.getByRole("button", { name: "Discard changes" }));
    await userEvent.click(within(await screen.findByRole("dialog", { name: "Discard your changes?" })).getByRole("button", { name: "Discard changes" }));
    await waitFor(() => expect(within(view.getByRole("region", { name: "Report 1" })).getByRole("textbox", { name: "File name" })).not.toHaveValue("kept-name"));
    await expect(keptDraft(DRAFT_KEY)).toBeNull();
  },
};

/** A draft made against an older version is restored with the conflict notice and cannot be saved. */
export const ADraftOfAnOlderVersionShowsTheConflictNotice: Story = {
  args: { api: buildPackApi([buildPackSummary()], { stateful: false }) },
  beforeEach: () => {
    const definition = buildDefinition();
    writeEditorDraft("user-1", DRAFT_KEY, {
      baseVersion: 1,
      value: { entries: definition.entries.map((entry, index) => ({ uid: `kept-${index}`, entry: { ...entry, filename: "kept-name" } })), variables: [], fileName: "" },
    });
  },
  play: async ({ canvasElement }) => {
    const view = within(canvasElement);
    await expect(await view.findByText(/This report pack was changed by someone else/)).toBeInTheDocument();
    await expect(view.getByRole("button", { name: "Save new version" })).toBeDisabled();
    await userEvent.click(view.getByRole("button", { name: "Reload report pack" }));
    await waitFor(() => expect(view.queryByText(/changed by someone else/)).not.toBeInTheDocument());
    await expect(keptDraft(DRAFT_KEY)).toBeNull();
  },
};

/** The Save key opens the note popover of Save new version; saving from it stores a version. */
export const TheSaveKeyOpensTheNotePopover: Story = {
  args: { api: buildPackApi([buildPackSummary()], { stateful: false }) },
  play: async ({ canvasElement, args }) => {
    const view = within(canvasElement);
    const first = within(await view.findByRole("region", { name: "Report 1" }));
    await userEvent.type(first.getByRole("textbox", { name: "File name" }), "-v2");
    await userEvent.click(canvasElement.ownerDocument.body);
    await pressSaveKey();
    const popover = await screen.findByRole("dialog");
    await userEvent.type(within(popover).getByRole("textbox"), "From the key");
    await userEvent.keyboard("{Enter}");
    await waitFor(() => expect(args.api!.save).toHaveBeenCalledWith("pack-1", expect.objectContaining({ comment: "From the key" })));
  },
};
