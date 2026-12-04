import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../../api/client";
import { stressText, expectStressStable } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { withToast } from "../../testing/storybook-helpers";
import { buildDiagramText, buildDiagramTextPreview } from "./architectureFixtures";
import { appliedSummary, previewSummary, type DiagramTextDraft } from "./diagramTextModel";
import { DiagramTextPanel } from "./DiagramTextPanel";
import type { DiagramTextApi, DiagramTextApplied, DiagramTextChange } from "./types";

const meta: Meta<typeof DiagramTextPanel> = {
  title: "Modules/Architecture/DiagramTextPanel",
  component: DiagramTextPanel,
  decorators: [withToast()],
};
export default meta;

type Story = StoryObj<typeof DiagramTextPanel>;

/** Calls that answer from the fixtures; a story replaces the ones it exercises. */
function fakeApi(overrides: Partial<DiagramTextApi> = {}): DiagramTextApi {
  return {
    read: fn(async () => buildDiagramText()),
    preview: fn(async () => buildDiagramTextPreview()),
    apply: fn(async (): Promise<DiagramTextApplied> => ({
      version: 4, kind: "block", changes: [], counts: { "create:element": 1 }, text: "@diagram block\nELM-001 \"Gateway\" [Service]\nELM-003 \"Cache\" [Service]\n",
    })),
    ...overrides,
  };
}

/** The page's part: it holds the draft across the panel's life. */
function Host({ api, editable = true, onApplied = () => {} }: { api: DiagramTextApi; editable?: boolean; onApplied?: () => void }) {
  const [draft, setDraft] = useState<DiagramTextDraft | null>(null);
  return <DiagramTextPanel api={api} kind="block" editable={editable} draft={draft} onDraftChange={setDraft} onApplied={onApplied} />;
}

const change = (overrides: Partial<DiagramTextChange> = {}): DiagramTextChange => ({
  action: "create", record_type: "element", code: "", label: "new Cache", line: 5, fields: [], note: "", destructive: false, ...overrides,
});

/** The stored text is read into the box, and Apply stays off until a text has been previewed. */
export const ReadsTheStoredTextAndKeepsApplyOffUntilPreviewed: Story = {
  render: () => <Host api={fakeApi()} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const box = await canvas.findByRole("textbox", { name: "Diagram text" });
    await expect(box).toHaveValue(buildDiagramText().text);
    await expect(canvas.getByRole("button", { name: "Apply" })).toBeDisabled();
    await expect(canvas.getByRole("button", { name: "Revert changes" })).toBeDisabled();
  },
};

/** A preview lists each change; Apply then stores it, replaces the text with the stored one and tells the page. */
export const PreviewListsTheChangesAndApplyStoresThem: Story = {
  render: () => {
    const api = fakeApi({
      preview: fn(async () => buildDiagramTextPreview({
        changes: [
          change(),
          change({ action: "update", record_type: "connection", label: "CON-001", line: 4, fields: [{ field: "protocol", before: "HTTP", after: "HTTPS" }] }),
        ],
        counts: { "create:element": 1, "update:connection": 1 },
      })),
    });
    return <Host api={api} onApplied={fn()} />;
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const box = await canvas.findByRole("textbox", { name: "Diagram text" });
    await userEvent.type(box, '+cache "Cache" [Service]');
    await userEvent.click(canvas.getByRole("button", { name: "Preview changes" }));
    await expect(await canvas.findByText("This text will create 1 element and update 1 connection.")).toBeInTheDocument();
    const list = canvas.getByRole("list", { name: "Changes this text makes" });
    await expect(within(list).getByText("new Cache")).toBeInTheDocument();
    await expect(within(list).getByText("HTTPS")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Apply" }));
    await waitFor(() => expect((box as HTMLTextAreaElement).value).toContain("ELM-003"));
    // The stored text is the new baseline, so nothing is left to revert and Apply is off again.
    await expect(canvas.getByRole("button", { name: "Revert changes" })).toBeDisabled();
    await expect(canvas.getByRole("button", { name: "Apply" })).toBeDisabled();
  },
};

/** An edit after a preview makes it out of date: its changes are no longer shown and Apply is off. */
export const AnEditAfterAPreviewMakesItOutOfDate: Story = {
  render: () => <Host api={fakeApi()} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const box = await canvas.findByRole("textbox", { name: "Diagram text" });
    await userEvent.click(canvas.getByRole("button", { name: "Preview changes" }));
    await expect(await canvas.findByRole("list", { name: "Changes this text makes" })).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Apply" })).toBeEnabled();
    await userEvent.type(box, "x");
    await expect(canvas.queryByRole("list", { name: "Changes this text makes" })).toBeNull();
    await expect(canvas.getByRole("button", { name: "Apply" })).toBeDisabled();
  },
};

/** Problems are listed by line and column, each puts the caret on its line, and nothing can be applied. */
export const ProblemsAreListedByLineAndColumnAndJumpToTheLine: Story = {
  render: () => (
    <Host
      api={fakeApi({
        preview: fn(async () => buildDiagramTextPreview({
          ok: false, changes: [],
          issues: [{ line: 3, column: 5, message: "There is no element type named Widget.", severity: "error" }],
        })),
      })}
    />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const box = (await canvas.findByRole("textbox", { name: "Diagram text" })) as HTMLTextAreaElement;
    await userEvent.click(canvas.getByRole("button", { name: "Preview changes" }));
    await expect(await canvas.findByText("1 problem to fix")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: /Line 3, column 5: There is no element type named Widget\./ }));
    const text = buildDiagramText().text;
    await expect(box).toHaveFocus();
    await expect(box.selectionStart).toBe(text.split("\n").slice(0, 2).join("\n").length + 1);
    await expect(canvas.getByRole("button", { name: "Apply" })).toBeDisabled();
  },
};

/** A text that deletes records asks first, naming them; confirming sends `confirm_removals`. */
export const DeletionsAreListedAndConfirmedBeforeTheApply: Story = {
  render: () => {
    const api = fakeApi({
      preview: fn(async () => buildDiagramTextPreview({
        changes: [change({ action: "remove", record_type: "state", label: "STE-002 Running", line: null, destructive: true })],
        counts: { "remove:state": 1 }, requires_confirmation: true,
      })),
    });
    return <Host api={api} />;
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("textbox", { name: "Diagram text" });
    await userEvent.click(canvas.getByRole("button", { name: "Preview changes" }));
    await expect(await canvas.findByText("This text will delete 1 state.")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Apply" }));
    const dialog = await within(document.body).findByRole("dialog");
    await expect(within(dialog).getByText("STE-002 Running")).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Apply and delete" }));
    await waitFor(() => expect(canvas.queryByRole("list", { name: "Changes this text makes" })).toBeNull());
  },
};

/** A stale version is not an error to retry: the person is offered the current text instead, and their edit is replaced only on confirming. */
export const AStaleVersionOffersTheCurrentText: Story = {
  render: () => {
    // Someone else's save is what makes the stored text newer: the refusal is also when the stored text moves on.
    let stored = buildDiagramText();
    const api = fakeApi({
      read: fn(async () => stored),
      apply: fn(async () => {
        stored = buildDiagramText({ version: 7, text: '@diagram block\nELM-001 "Gateway" [Service]\n' });
        throw new ApiError(409, "This record was changed by someone else. Reload and try again.");
      }),
    });
    return <Host api={api} />;
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("textbox", { name: "Diagram text" });
    await userEvent.click(canvas.getByRole("button", { name: "Preview changes" }));
    await userEvent.click(await canvas.findByRole("button", { name: "Apply" }));
    await userEvent.click(await canvas.findByRole("button", { name: "Replace with the current text" }));
    await userEvent.click(await within(document.body).findByRole("button", { name: "Replace" }));
    // The text box is drawn again once the current text has been read.
    await waitFor(async () => expect(await canvas.findByRole("textbox", { name: "Diagram text" })).toHaveValue('@diagram block\nELM-001 "Gateway" [Service]\n'));
    await expect(canvas.queryByRole("alert")).toBeNull();
  },
};

/** Revert puts the text back to the stored one. */
export const RevertRestoresTheStoredText: Story = {
  render: () => <Host api={fakeApi()} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const box = await canvas.findByRole("textbox", { name: "Diagram text" });
    await userEvent.type(box, "extra");
    await expect(canvas.getByRole("button", { name: "Revert changes" })).toBeEnabled();
    await userEvent.click(canvas.getByRole("button", { name: "Revert changes" }));
    await expect(box).toHaveValue(buildDiagramText().text);
  },
};

/** An archived diagram's text is read-only and cannot be previewed or applied. */
export const AnArchivedDiagramIsReadOnly: Story = {
  render: () => <Host api={fakeApi()} editable={false} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("textbox", { name: "Diagram text" })).toHaveAttribute("readonly");
    await expect(canvas.getByRole("button", { name: "Preview changes" })).toBeDisabled();
    await expect(canvas.getByRole("button", { name: "Apply" })).toBeDisabled();
  },
};

/** A text that cannot be read says so. */
export const AReadFailureIsShown: Story = {
  render: () => <Host api={fakeApi({ read: fn(async () => { throw new ApiError(404, "Diagram not found."); }) })} />,
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("alert")).toHaveTextContent("Diagram not found.");
  },
};

/** The summaries read as sentences, in the order create, update, delete, take off the diagram. */
export const SummariesReadAsSentences: Story = {
  render: () => <span />,
  play: async () => {
    await expect(previewSummary({})).toBe("This text makes no change.");
    await expect(previewSummary({ "create:element": 2, "update:connection": 1, "remove:note": 1 })).toBe(
      "This text will create 2 elements and update 1 connection and delete 1 note.",
    );
    await expect(appliedSummary({ "create:element": 2, "unplace:element": 1 })).toBe(
      "Text applied: created 2 elements and taken off the diagram 1 element.",
    );
  },
};

/** Long record names and an unbroken word keep every change row the shape of its short version. */
export const LongText: Story = {
  render: () => (
    <TextStress
      render={(long) => {
        const label = stressText(long, "new Cache");
        const word = stressText(long, "x", "word");
        const api = fakeApi({
          preview: fn(async () => buildDiagramTextPreview({
            changes: [
              change({ label }),
              change({ action: "update", record_type: "connection", label: word, fields: [{ field: "name", before: label, after: word }] }),
              change({ action: "unplace", label: `ELM-001 ${label}`, line: null, note: label }),
            ],
            counts: { "create:element": 1, "update:connection": 1, "unplace:element": 1 },
          })),
        });
        return <Host api={api} />;
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    for (const button of await canvas.findAllByRole("button", { name: "Preview changes" })) await userEvent.click(button);
    await waitFor(() => expect(canvas.getAllByRole("list", { name: "Changes this text makes" })).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};
