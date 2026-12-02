import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, userEvent, waitFor, within } from "storybook/test";

import { freshArgs } from "../testing/freshArgs";
import { buildLayoutApi } from "../testing/reportLayoutFixtures";
import { expectHeaderOrdersText } from "../testing/sortHelpers";
import { buildSavedSnippets, buildSnippetStoreApi } from "../testing/reportSnippetStoreFixtures";
import { buildUser, withStatefulAuth, withToast } from "../testing/storybook-helpers";
import { ReportSnippetsPanel } from "./ReportSnippetsPanel";

const fakes = freshArgs({ api: () => buildSnippetStoreApi(), layoutApi: () => buildLayoutApi([], { stateful: false }) });

/**
 * The Report snippets section of Report setup: the snippets saved from the designer, with where each comes from, its blocks and
 * what it carries. A project hides an inherited snippet (and restores it); an owner renames or deletes its own; a copy goes to the
 * scope or up to the organisation.
 */
const meta: Meta<typeof ReportSnippetsPanel> = {
  title: "Components/Reports/ReportSnippetsPanel",
  component: ReportSnippetsPanel,
  decorators: [withToast(), withStatefulAuth(buildUser({ ui_preferences: {} }))],
  beforeEach: fakes.beforeEach,
  args: { ...fakes.args },
  // Each replay builds its own fake so a hide or a delete never changes what the next story reads.
  render: (args) => <ReportSnippetsPanel {...args} api={args.api ?? buildSnippetStoreApi()} />,
};
export default meta;

type Story = StoryObj<typeof ReportSnippetsPanel>;

const table = async (canvasElement: HTMLElement) => within(await within(canvasElement).findByRole("table", { name: "Saved snippets" }));
const menuOf = async (name: string) => {
  await userEvent.click(await screen.findByRole("button", { name: `Actions for ${name}` }));
  return within(await screen.findByRole("menu"));
};

export const ListsTheSnippetsWithTheirSourceBlocksAndWhatTheyCarry: Story = {
  args: { api: buildSnippetStoreApi() },
  play: async ({ canvasElement }) => {
    const t = await table(canvasElement);
    const rows = t.getAllByRole("row").slice(1);
    await expect(rows).toHaveLength(3);
    await expect(rows[0]).toHaveTextContent("House risk table");
    await expect(rows[0]).toHaveTextContent("This project");
    await expect(rows[1]).toHaveTextContent("The organisation");
    await expect(rows[1]).toHaveTextContent("style Wide");
    await expect(rows[2]).toHaveTextContent("A parent project");
    await expect(rows[2]).toHaveTextContent("Hidden here");
    await expect(rows[2]).toHaveTextContent("variable audience");
  },
};

export const SearchNarrowsTheList: Story = {
  args: { api: buildSnippetStoreApi() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await table(canvasElement);
    await userEvent.type(await canvas.findByRole("textbox", { name: "Search saved snippets" }), "approval");
    const t = await table(canvasElement);
    await expect(t.getAllByRole("row").slice(1)).toHaveLength(1);
    await userEvent.clear(canvas.getByRole("textbox", { name: "Search saved snippets" }));
    await userEvent.type(canvas.getByRole("textbox", { name: "Search saved snippets" }), "zzz");
    await expect(await canvas.findByText("No saved snippet matches.")).toBeInTheDocument();
  },
};

export const AnEmptyListSaysHowToSaveOne: Story = {
  args: { api: buildSnippetStoreApi([]) },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText(/No snippets saved yet/)).toBeInTheDocument();
  },
};

export const AnOwnSnippetCanBeEditedCopiedAndDeletedButNotHidden: Story = {
  args: { api: buildSnippetStoreApi() },
  play: async ({ canvasElement }) => {
    await table(canvasElement);
    const menu = await menuOf("House risk table");
    await expect(menu.getAllByRole("menuitem").map((i) => i.textContent?.trim())).toEqual([
      "Edit", "Make a copy", "Copy to the organisation", "Delete",
    ]);
  },
};

export const AnInheritedSnippetCanBeCopiedAndHiddenButNotChanged: Story = {
  args: { api: buildSnippetStoreApi() },
  play: async ({ canvasElement }) => {
    await table(canvasElement);
    const menu = await menuOf("Approval footer");
    await expect(menu.getAllByRole("menuitem").map((i) => i.textContent?.trim())).toEqual([
      "Make a copy", "Copy to the organisation", "Hide in this project",
    ]);
  },
};

export const HidingAnInheritedSnippetAsksFirstThenFlagsIt: Story = {
  args: { api: buildSnippetStoreApi() },
  play: async ({ args, canvasElement }) => {
    await table(canvasElement);
    await userEvent.click(await (await menuOf("Approval footer")).findByRole("menuitem", { name: "Hide in this project" }));
    const confirm = within(await screen.findByRole("dialog"));
    await expect(confirm.getByText(/no longer offered when inserting a snippet in this project/)).toBeInTheDocument();
    await userEvent.click(confirm.getByRole("button", { name: "Hide" }));
    await waitFor(() => expect(args.api?.setHidden).toHaveBeenCalledWith("snippet-2", true));
    await waitFor(async () => expect((await table(canvasElement)).getAllByRole("row")[2]).toHaveTextContent("Hidden here"));
  },
};

export const AddOrganisationDefaultsRestoresTheHiddenOnes: Story = {
  args: { api: buildSnippetStoreApi() },
  play: async ({ args, canvasElement }) => {
    await table(canvasElement);
    await userEvent.click(await within(canvasElement).findByRole("button", { name: /Add organisation defaults/ }));
    const dialog = within(await screen.findByRole("dialog"));
    await expect(dialog.getByText("Audience note")).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: /Add|Restore|Show/ }));
    await waitFor(() => expect(args.api?.restore).toHaveBeenCalledWith(["snippet-3"]));
  },
};

export const ASnippetHiddenHereCanBeShownAgainFromItsMenu: Story = {
  args: { api: buildSnippetStoreApi() },
  play: async ({ args, canvasElement }) => {
    await table(canvasElement);
    await userEvent.click(await (await menuOf("Audience note")).findByRole("menuitem", { name: "Show in this project" }));
    await waitFor(() => expect(args.api?.setHidden).toHaveBeenCalledWith("snippet-3", false));
  },
};

export const DeletingAnOwnSnippetNeedsItsNameTyped: Story = {
  args: { api: buildSnippetStoreApi() },
  play: async ({ args, canvasElement }) => {
    await table(canvasElement);
    await userEvent.click(await (await menuOf("House risk table")).findByRole("menuitem", { name: "Delete" }));
    const confirm = within(await screen.findByRole("dialog"));
    await expect(confirm.getByText(/Layouts already built from it keep their blocks/)).toBeInTheDocument();
    const go = confirm.getByRole("button", { name: "Delete" });
    await expect(go).toBeDisabled();
    await userEvent.type(confirm.getByRole("textbox"), "House risk table");
    await userEvent.click(go);
    await waitFor(() => expect(args.api?.remove).toHaveBeenCalledWith("snippet-1"));
    await waitFor(async () => expect((await table(canvasElement)).getAllByRole("row").slice(1)).toHaveLength(2));
  },
};

export const NewSnippetOpensTheEditorOnAnEmptySnippet: Story = {
  args: { api: buildSnippetStoreApi() },
  play: async ({ canvasElement }) => {
    await table(canvasElement);
    await userEvent.click(within(canvasElement).getByRole("button", { name: "New snippet" }));
    const dialog = within(await screen.findByRole("dialog", { name: "New snippet" }));
    await expect(await dialog.findByText("Add at least one block to save the snippet.")).toBeInTheDocument();
  },
};

export const EditingChangesTheDetailsAndTheBlocksThroughTheEditorsOfALayout: Story = {
  args: { api: buildSnippetStoreApi() },
  play: async ({ args, canvasElement }) => {
    await table(canvasElement);
    await userEvent.click(await (await menuOf("House risk table")).findByRole("menuitem", { name: "Edit" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Edit House risk table" }));
    const name = dialog.getByRole("textbox", { name: "Name" });
    await expect(name).toHaveValue("House risk table");
    await userEvent.clear(name);
    await userEvent.type(name, "Risk table");
    const save = dialog.getByRole("button", { name: "Save" });
    await waitFor(() => expect(save).toBeEnabled());
    await userEvent.click(save);
    await waitFor(() => expect(args.api?.update).toHaveBeenCalledWith("snippet-1", expect.objectContaining({
      name: "Risk table", description: "Heading and a table of risks in the house style.", category: "House style",
      tree: expect.objectContaining({ nodes: [{ type: "heading", text: "House risk table", level: 1 }] }),
    })));
    await expect(await within(canvasElement).findByText("Risk table")).toBeInTheDocument();
  },
};

export const ATakenNameWhenEditingIsReportedInTheDialog: Story = {
  args: { api: buildSnippetStoreApi(undefined, { taken: ["approval footer"] }) },
  play: async ({ canvasElement }) => {
    await table(canvasElement);
    await userEvent.click(await (await menuOf("House risk table")).findByRole("menuitem", { name: "Edit" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Edit House risk table" }));
    const name = dialog.getByRole("textbox", { name: "Name" });
    await userEvent.clear(name);
    await userEvent.type(name, "Approval footer");
    const save = dialog.getByRole("button", { name: "Save" });
    await waitFor(() => expect(save).toBeEnabled());
    await userEvent.click(save);
    await expect(await dialog.findByText("A saved snippet with this name already exists here.")).toBeInTheDocument();
  },
};

export const CopyingUpWithAProjectPictureIsRefusedAndNamed: Story = {
  args: { api: buildSnippetStoreApi(undefined, { copyUpRefused: ["snippet-1"] }) },
  play: async ({ canvasElement }) => {
    await table(canvasElement);
    await userEvent.click(await (await menuOf("House risk table")).findByRole("menuitem", { name: "Copy to the organisation" }));
    const alert = await within(canvasElement).findByRole("alert");
    await expect(alert).toHaveTextContent("cannot be shared with the whole organisation");
    await expect(alert).toHaveTextContent("site-logo.png");
  },
};

export const MakingACopyAddsItToTheList: Story = {
  args: { api: buildSnippetStoreApi() },
  play: async ({ args, canvasElement }) => {
    await table(canvasElement);
    await userEvent.click(await (await menuOf("House risk table")).findByRole("menuitem", { name: "Make a copy" }));
    await waitFor(() => expect(args.api?.copy).toHaveBeenCalledWith("snippet-1", { target: "project" }));
    await expect(await within(canvasElement).findByText("House risk table (copy)")).toBeInTheDocument();
  },
};

export const AnOrganisationListHasNoHideOrCopyUp: Story = {
  args: {
    api: buildSnippetStoreApi(
      buildSavedSnippets().filter((s) => s.origin === "organization").map((s) => ({ ...s, editable: true })),
      { scope: { kind: "organization", id: "org-1" } },
    ),
  },
  play: async ({ canvasElement }) => {
    await table(canvasElement);
    const menu = await menuOf("Approval footer");
    await expect(menu.getAllByRole("menuitem").map((i) => i.textContent?.trim())).toEqual(["Edit", "Make a copy", "Delete"]);
    await expect(within(canvasElement).queryByRole("button", { name: /Add organisation defaults/ })).not.toBeInTheDocument();
  },
};

export const ALoadFailureIsShown: Story = {
  args: { api: { ...buildSnippetStoreApi(), list: fn(async () => { throw new Error("nope"); }) } },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("alert")).toHaveTextContent("The saved snippets could not be loaded.");
  },
};

/** The Name header orders the snippets, ascending then descending. */
export const NameHeaderSortsTheSnippets: Story = {
  args: { api: buildSnippetStoreApi() },
  play: async ({ canvasElement }) => {
    const t = await within(canvasElement).findByRole("table", { name: "Saved snippets" });
    await expectHeaderOrdersText(t, "Name");
  },
};
/** The Carries header orders the snippets by what they carry (a snippet carrying nothing last when ascending). */
export const CarriesHeaderSortsTheSnippets: Story = {
  args: { api: buildSnippetStoreApi() },
  play: async ({ canvasElement }) => {
    const t = await within(canvasElement).findByRole("table", { name: "Saved snippets" });
    const rows = () => within(t).getAllByRole("row").slice(1);
    await userEvent.click(within(t).getByRole("button", { name: "Carries" }));
    await waitFor(() => expect(rows()[0]).toHaveTextContent("style Wide"));
    await expect(rows()[1]).toHaveTextContent("variable audience");
    await expect(rows()[2]).toHaveTextContent("House risk table");
    await expect(within(t).getByRole("columnheader", { name: "Carries" })).toHaveAttribute("aria-sort", "ascending");
    await userEvent.click(within(t).getByRole("button", { name: "Carries" }));
    await waitFor(() => expect(rows()[0]).toHaveTextContent("House risk table"));
    await expect(rows()[2]).toHaveTextContent("style Wide");
  },
};

/** Category, Source, Blocks and Carries are optional and on by default; the column chooser hides one and the reset shows it again. */
export const ColumnChooserHidesAndRestoresAColumn: Story = {
  args: { api: buildSnippetStoreApi() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const t = await table(canvasElement);
    for (const name of ["Name", "Category", "Source", "Blocks", "Carries"]) {
      await expect(t.getByRole("columnheader", { name })).toBeInTheDocument();
    }
    await userEvent.click(canvas.getByRole("button", { name: "Choose columns" }));
    const dialog = await screen.findByRole("dialog", { name: "Columns" });
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Blocks" }));
    await expect(t.queryByRole("columnheader", { name: "Blocks" })).not.toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Show the default columns" }));
    await expect(t.getByRole("columnheader", { name: "Blocks" })).toBeInTheDocument();
  },
};
