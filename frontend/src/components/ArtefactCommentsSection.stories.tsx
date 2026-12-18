import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { buildFileAsset } from "../testing/storybook-helpers";
import { type ArtefactComment, ArtefactCommentsSection } from "./ArtefactCommentsSection";

/** A generic comment fixture; any module comment type with these fields renders identically. */
function comment(overrides: Partial<ArtefactComment> = {}): ArtefactComment {
  return {
    id: "comment-1", author_id: "user-1", author_display_name: "Alex Morgan",
    body: "Worth double-checking the target date against the roadmap before we approve.",
    created_at: "2026-02-02T10:00:00Z", edited_at: null, attachments: [],
    ...overrides,
  };
}

const meta: Meta<typeof ArtefactCommentsSection> = {
  title: "Components/ArtefactCommentsSection",
  component: ArtefactCommentsSection,
  args: { onPost: fn(async (body: string) => comment({ id: "comment-new", body })) },
};
export default meta;

type Story = StoryObj<typeof ArtefactCommentsSection>;

export const EmptyThread: Story = {
  args: { comments: [] },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("No comments yet.")).toBeInTheDocument();
  },
};

export const WithComments: Story = {
  args: {
    comments: [
      comment(),
      comment({ id: "comment-2", author_display_name: "Jordan Lee", body: "Agreed, flagging to the steering group.", edited_at: "2026-02-02T11:00:00Z" }),
    ],
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Alex Morgan")).toBeInTheDocument();
    await expect(canvas.getByText("Jordan Lee")).toBeInTheDocument();
    await expect(canvas.getByText(/\(edited\)/)).toBeInTheDocument();
  },
};

export const PostComment: Story = {
  args: { comments: [] },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.type(canvas.getByLabelText("Add a comment"), "Looks good to me.");
    await userEvent.click(canvas.getByRole("button", { name: "Add comment" }));
    await waitFor(() => expect(args.onPost).toHaveBeenCalledWith("Looks good to me."));
  },
};

export const AuthorCanEdit: Story = {
  args: { comments: [comment()], currentUserId: "user-1", onEdit: fn() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", { name: "Edit comment" })).toBeInTheDocument();
  },
};

/** Delete is offered to the comment's author (or where the server says so) and asks for confirmation first. */
export const AuthorCanDelete: Story = {
  args: {
    comments: [comment(), comment({ id: "comment-2", author_id: "user-2", author_display_name: "Jordan Lee", body: "Someone else's note." })],
    currentUserId: "user-1", onDelete: fn(async () => undefined),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getAllByRole("button", { name: "Delete comment" })).toHaveLength(1);
    await userEvent.click(canvas.getByRole("button", { name: "Delete comment" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Delete comment" }));
    await expect(args.onDelete).not.toHaveBeenCalled();
    await userEvent.click(dialog.getByRole("button", { name: "Delete comment" }));
    await waitFor(() => expect(args.onDelete).toHaveBeenCalledWith("comment-1"));
  },
};

/** A manager is offered Delete on another person's comment: the server marks it with `can_delete`. */
export const ManagerCanDeleteOthers: Story = {
  args: {
    comments: [comment({ id: "comment-2", author_id: "user-2", author_display_name: "Jordan Lee", can_delete: true })],
    currentUserId: "user-1", onDelete: fn(async () => undefined),
  },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByRole("button", { name: "Delete comment" })).toBeInTheDocument();
  },
};

/** A cancelled confirmation deletes nothing. */
export const CancelledDeleteKeepsTheComment: Story = {
  args: { comments: [comment()], currentUserId: "user-1", onDelete: fn(async () => undefined) },
  play: async ({ args, canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Delete comment" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Delete comment" }));
    await userEvent.click(dialog.getByRole("button", { name: "Cancel" }));
    await expect(args.onDelete).not.toHaveBeenCalled();
  },
};

/** A comment shows its files, and its author may add or remove them. */
export const WithAttachments: Story = {
  args: {
    comments: [comment({ attachments: [buildFileAsset({ id: "f1", filename: "trace.txt" })] })],
    currentUserId: "user-1", onEdit: fn(), onUploadAttachment: fn(async () => undefined), onRemoveAttachment: fn(async () => undefined),
  },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("trace.txt")).toBeInTheDocument();
  },
};

/** A heart toggles the viewer's reaction and shows how many people reacted. */
export const Reactions: Story = {
  args: {
    comments: [comment({ reaction_count: 2, reacted_by_me: true }), comment({ id: "comment-2", reaction_count: 0 })],
    onToggleReaction: fn(async () => undefined),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const hearts = canvas.getAllByRole("button", { name: "Like this comment" });
    await expect(hearts[0]).toHaveAttribute("aria-pressed", "true");
    await expect(hearts[0]).toHaveTextContent("2");
    await expect(hearts[1]).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(hearts[1]);
    await waitFor(() => expect(args.onToggleReaction).toHaveBeenCalledWith("comment-2", false));
  },
};

/** No heart is drawn where the host passes no `onToggleReaction`. */
export const NoReactionsWhereNotOffered: Story = {
  args: { comments: [comment()] },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("button", { name: "Like this comment" })).toBeNull();
  },
};

/** Editing saves the new text and uploads the files staged while editing. */
export const EditAddsAttachments: Story = {
  args: {
    comments: [comment()], currentUserId: "user-1",
    onEdit: fn(async () => undefined), onUploadAttachment: fn(async () => undefined), onRemoveAttachment: fn(async () => undefined),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Edit comment" }));
    const row = canvasElement.querySelector(".comment-row") as HTMLElement;
    const file = new File(["proof"], "second.txt", { type: "text/plain" });
    await userEvent.upload(row.querySelector('input[type="file"]') as HTMLInputElement, file);
    await expect(within(row).getByText("second.txt")).toBeInTheDocument();
    await userEvent.click(within(row).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.onUploadAttachment).toHaveBeenCalledWith("comment-1", file));
    await expect(args.onEdit).toHaveBeenCalled();
  },
};

/** `bare` draws the rows and the composer with no card or heading of their own, for a host that is a card already. */
export const Bare: Story = {
  args: { comments: [comment()], bare: true },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Alex Morgan")).toBeInTheDocument();
    await expect(canvas.getByLabelText("Add a comment")).toBeInTheDocument();
    await expect(canvas.queryByRole("heading", { name: "Comments" })).toBeNull();
    await expect(canvas.queryByRole("region", { name: "Comments" })).toBeNull();
  },
};

export const LightTheme: Story = { ...WithComments };
export const DarkTheme: Story = { ...WithComments, globals: { theme: "dark" } };
