import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { expectTextRows } from "../testing/menuRows";
import { buildComment, buildPin, fakeRecordComments } from "../testing/recordCommentsFake";
import { CanvasCommentLayer } from "./CanvasCommentLayer.fixture";

/**
 * Comments on the shared graph canvas for a record that is not an architecture diagram: the layer needs only the record and
 * how its anchors map to canvas ids, so another module's canvas gets the same comment mode, markers and pop-over.
 */
const meta: Meta<typeof CanvasCommentLayer> = {
  title: "Components/CanvasCommentLayer",
  component: CanvasCommentLayer,
  parameters: { layout: "padded" },
  loaders: [async () => { await import("./GraphCanvasView"); return {}; }],
};
export default meta;

type Story = StoryObj<typeof CanvasCommentLayer>;

const SECOND = buildComment({ id: "c-2", pin_id: "p-1", author_id: "user-2", author_display_name: "Sam Owner", body: "Agreed, adding it.", can_edit: false, can_delete: false });

/** A thread's marker shows the first author's initials and a count; clicking it opens the thread with its replies. */
export const MarkersOpenTheirThread: Story = {
  args: {
    client: fakeRecordComments({
      pins: [buildPin({ id: "p-1", anchor_kind: "node", anchor_key: "gateway", comment_count: 2 })],
      comments: [buildComment({ id: "c-1", pin_id: "p-1", body: "Missing the retry path." }), SECOND],
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const marker = await canvas.findByRole("button", { name: /Comment thread by Alex Reviewer, 2 comments/ });
    expect(marker).toHaveTextContent("AR");
    await userEvent.click(marker);
    const thread = within(await within(document.body).findByRole("dialog", { name: "Comment thread" }));
    expect(thread.getByText("Missing the retry path.")).toBeInTheDocument();
    expect(thread.getByText("Agreed, adding it.")).toBeInTheDocument();
    // Another person's comment offers neither Edit nor Delete.
    expect(thread.getAllByRole("button", { name: "Edit" })).toHaveLength(1);
  },
};

/** In comment mode a click on the canvas opens a composer; posting leaves a marker and the layout stays unchanged. */
export const CommentModePlacesAComment: Story = {
  args: { client: fakeRecordComments() },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Comment" }));
    await userEvent.click(canvasElement.querySelector(".react-flow__pane") as HTMLElement);
    const composer = within(await within(document.body).findByRole("dialog", { name: "New comment" }));
    await userEvent.type(composer.getByRole("textbox", { name: "New comment" }), "A gap in the design");
    await userEvent.click(composer.getByRole("button", { name: "Comment" }));
    await waitFor(() => expect(canvas.getByRole("button", { name: /Comment thread by Alex Reviewer, 1 comment/ })).toBeInTheDocument());
    const stored = (args.client as ReturnType<typeof fakeRecordComments>).state();
    expect(stored.pins[0]).toMatchObject({ anchor_kind: "none" });
    expect(stored.comments[0].body).toBe("A gap in the design");
  },
};

/** A click on a box anchors the comment to it, by the module's key for that box. */
export const AClickOnABoxAnchorsTheComment: Story = {
  args: { client: fakeRecordComments() },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Comment" }));
    await userEvent.click(await canvas.findByLabelText("Gateway, node"));
    const composer = within(await within(document.body).findByRole("dialog", { name: "New comment" }));
    await userEvent.type(composer.getByRole("textbox", { name: "New comment" }), "Rename this");
    await userEvent.click(composer.getByRole("button", { name: "Comment" }));
    await waitFor(() => expect((args.client as ReturnType<typeof fakeRecordComments>).state().pins).toHaveLength(1));
    expect((args.client as ReturnType<typeof fakeRecordComments>).state().pins[0]).toMatchObject({ anchor_kind: "node", anchor_key: "key:gateway" });
  },
};

/** Reply, resolve and reopen: the marker is outlined and labelled resolved, and Show resolved hides it. */
export const ReplyResolveAndHide: Story = {
  args: {
    client: fakeRecordComments({ pins: [buildPin({ id: "p-1" })], comments: [buildComment({ id: "c-1", pin_id: "p-1" })] }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /Comment thread by Alex Reviewer, 1 comment/ }));
    const thread = within(await within(document.body).findByRole("dialog", { name: "Comment thread" }));
    await userEvent.type(thread.getByRole("textbox", { name: "Reply" }), "Done");
    await userEvent.click(thread.getByRole("button", { name: "Reply" }));
    await waitFor(() => expect(thread.getByText("Done")).toBeInTheDocument());
    await userEvent.click(thread.getByRole("button", { name: "Resolve" }));
    await waitFor(() => expect(thread.getByRole("button", { name: "Reopen" })).toBeInTheDocument());
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(canvas.getByRole("button", { name: /Resolved comment thread/ })).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("checkbox", { name: "Show resolved" }));
    await waitFor(() => expect(canvas.queryByRole("button", { name: /Resolved comment thread/ })).toBeNull());
  },
};

/** A thread whose box is not on the canvas stays at its last place and says so. */
export const ADetachedThreadSaysItsBoxIsGone: Story = {
  args: {
    client: fakeRecordComments({
      pins: [buildPin({ id: "p-1", anchor_kind: "node", anchor_key: "removed-box" })],
      comments: [buildComment({ id: "c-1", pin_id: "p-1" })],
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /Comment thread/ }));
    expect(await within(document.body).findAllByText(/no longer on the drawing/)).not.toHaveLength(0);
  },
};

/** Comments can be hidden altogether; the thread's own data is untouched. */
export const ShowCommentsHidesEveryMarker: Story = {
  args: {
    client: fakeRecordComments({ pins: [buildPin({ id: "p-1" })], comments: [buildComment({ id: "c-1", pin_id: "p-1" })] }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("button", { name: /Comment thread/ });
    await userEvent.click(canvas.getByRole("checkbox", { name: "Show comments" }));
    await waitFor(() => expect(canvas.queryByRole("button", { name: /Comment thread/ })).toBeNull());
  },
};

/** Answering a delete confirmation does not count as a click outside the pop-over: the thread stays open and the comment goes. */
export const DeleteIsConfirmedInsideThePopover: Story = {
  args: {
    client: fakeRecordComments({
      pins: [buildPin({ id: "p-1", comment_count: 2 })],
      comments: [buildComment({ id: "c-1", pin_id: "p-1", body: "First note." }), buildComment({ id: "c-2", pin_id: "p-1", body: "Second note." })],
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /Comment thread by Alex Reviewer, 2 comments/ }));
    const thread = within(await within(document.body).findByRole("dialog", { name: "Comment thread" }));
    await userEvent.click(thread.getAllByRole("button", { name: "Delete comment" })[0]);
    const confirm = within(await within(document.body).findByRole("dialog", { name: "Delete comment" }));
    await userEvent.click(confirm.getByRole("button", { name: "Delete comment" }));
    await waitFor(() => expect(thread.queryByText("First note.")).toBeNull());
    expect(thread.getByText("Second note.")).toBeInTheDocument();
  },
};

const LINKED = fakeRecordComments({
  pins: [buildPin({ id: "p-1", anchor_kind: "node", anchor_key: "gateway", comment_count: 1 })],
  comments: [buildComment({ id: "c-1", pin_id: "p-1", body: "Missing the retry path." })],
});

/** A canvas never starts with a thread open: a record that has threads shows only their markers. */
export const NoThreadOpensWithoutALink: Story = {
  args: { client: LINKED },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("button", { name: /Comment thread by Alex Reviewer/ });
    expect(within(document.body).queryByRole("dialog", { name: "Comment thread" })).toBeNull();
    expect(canvas.getByLabelText("Address search")).toBeEmptyDOMElement();
  },
};

/** A link naming a thread opens it, and Escape closes it and drops the link from the address. */
export const ALinkedThreadClosesWithEscape: Story = {
  args: { client: LINKED, initialPath: "/?pin=p-1" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const thread = await within(document.body).findByRole("dialog", { name: "Comment thread" });
    expect(within(thread).getByText("Missing the retry path.")).toBeInTheDocument();
    expect(canvas.getByLabelText("Address search")).toHaveTextContent("?pin=p-1");
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(within(document.body).queryByRole("dialog", { name: "Comment thread" })).toBeNull());
    expect(canvas.getByLabelText("Address search")).toBeEmptyDOMElement();
  },
};

/** A click on empty canvas closes a linked thread and drops the link from the address. */
export const ALinkedThreadClosesWithAClickOnEmptyCanvas: Story = {
  args: { client: LINKED, initialPath: "/?pin=p-1" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await within(document.body).findByRole("dialog", { name: "Comment thread" });
    await userEvent.click(canvasElement.querySelector(".react-flow__pane") as HTMLElement);
    await waitFor(() => expect(within(document.body).queryByRole("dialog", { name: "Comment thread" })).toBeNull());
    expect(canvas.getByLabelText("Address search")).toBeEmptyDOMElement();
  },
};

/** The thread's own marker closes a linked thread and drops the link from the address. */
export const ALinkedThreadClosesWithItsMarker: Story = {
  args: { client: LINKED, initialPath: "/?pin=p-1" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await within(document.body).findByRole("dialog", { name: "Comment thread" });
    await userEvent.click(await canvas.findByRole("button", { name: /Comment thread by Alex Reviewer/ }));
    await waitFor(() => expect(within(document.body).queryByRole("dialog", { name: "Comment thread" })).toBeNull());
    expect(canvas.getByLabelText("Address search")).toBeEmptyDOMElement();
  },
};

/** A link naming a thread that no longer exists opens nothing and is dropped from the address. */
export const AStaleLinkIsDropped: Story = {
  args: { client: LINKED, initialPath: "/?pin=gone" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("button", { name: /Comment thread by Alex Reviewer/ });
    await waitFor(() => expect(canvas.getByLabelText("Address search")).toBeEmptyDOMElement());
    expect(within(document.body).queryByRole("dialog", { name: "Comment thread" })).toBeNull();
  },
};

/** `count` threads at free places `step` canvas units apart along a row, each with one comment. */
function crowd(count: number, step: number, overrides: { resolved?: boolean; body?: (n: number) => string; author?: string } = {}) {
  const numbers = Array.from({ length: count }, (_, i) => i + 1);
  return fakeRecordComments({
    pins: numbers.map((n) => buildPin({ id: `p-${n}`, x: 1 + (n - 1) * step, y: 10, resolved: overrides.resolved ?? false })),
    comments: numbers.map((n) => buildComment({
      id: `c-${n}`, pin_id: `p-${n}`, body: overrides.body?.(n) ?? `Note number ${n}.`, author_display_name: overrides.author ?? "Alex Reviewer",
    })),
  });
}

/** The count a cluster marker's name states, or 0 for a single pin: the threads a canvas shows are the sum of them. */
function threadsShown(root: HTMLElement): number {
  let total = 0;
  for (const button of Array.from(root.querySelectorAll<HTMLElement>(".comment-marker"))) {
    const name = button.getAttribute("aria-label") ?? "";
    const group = /^(\d+) comment threads close together/.exec(name);
    total += group ? Number(group[1]) : 1;
  }
  return total;
}

/** One thread is drawn as its own pin, never as a group of one. */
export const OneCommentIsNotAGroup: Story = {
  args: { client: crowd(1, 1) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("button", { name: /Comment thread by Alex Reviewer, 1 comment/ });
    expect(canvas.queryByRole("button", { name: /close together/ })).toBeNull();
  },
};

/** Pins that overlap are one counted marker; its list names each thread, a row opens that thread and the open thread is its own pin again. */
export const CloseCommentsAreOneClusterThatOpensAList: Story = {
  args: { client: crowd(3, 1) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const cluster = await canvas.findByRole("button", { name: "3 comment threads close together, 3 open" });
    expect(cluster).toHaveTextContent("3");
    expect(canvas.queryByRole("button", { name: /Comment thread by/ })).toBeNull();
    await userEvent.click(cluster);
    const list = await within(document.body).findByRole("dialog", { name: "Comment threads" });
    await expectTextRows(list, 3);
    expect(within(list).getByRole("menuitem", { name: "Alex Reviewer: Note number 1." })).toBeInTheDocument();
    await userEvent.click(within(list).getByRole("menuitem", { name: /Note number 2\./ }));
    const thread = within(await within(document.body).findByRole("dialog", { name: "Comment thread" }));
    expect(thread.getByText("Note number 2.")).toBeInTheDocument();
    // The open thread leaves the group; the other two stay one.
    expect(canvas.getByRole("button", { name: "2 comment threads close together, 2 open" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(canvas.getByRole("button", { name: "3 comment threads close together, 3 open" })).toBeInTheDocument());
  },
};

/** The list opens from the keyboard and a row is chosen with Enter. */
export const AClusterIsReachableByKeyboard: Story = {
  args: { client: crowd(2, 1) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const cluster = await canvas.findByRole("button", { name: "2 comment threads close together, 2 open" });
    cluster.focus();
    await userEvent.keyboard("{Enter}");
    await within(document.body).findByRole("dialog", { name: "Comment threads" });
    await userEvent.keyboard("{ArrowDown}{Enter}");
    await within(document.body).findByRole("dialog", { name: "Comment thread" });
  },
};

/** A group of resolved threads is outlined and muted, as a resolved pin is, and a mixed group counts only the open ones. */
export const AGroupOfResolvedThreadsIsMuted: Story = {
  args: { client: crowd(2, 1, { resolved: true }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const cluster = await canvas.findByRole("button", { name: "2 comment threads close together, 0 open" });
    expect(cluster).toHaveClass("comment-marker-resolved");
    await userEvent.click(cluster);
    const list = await within(document.body).findByRole("dialog", { name: "Comment threads" });
    expect(within(list).getAllByText("Resolved")).toHaveLength(2);
  },
};

/** Twenty comments in a row all stay reachable: every thread is a pin or a member of a group, whatever the zoom. */
export const TwentyCommentsAreAllReachable: Story = {
  args: { client: crowd(20, 6) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findAllByRole("button", { name: /comment threads close together/ });
    expect(threadsShown(canvasElement)).toBe(20);
    expect(canvas.queryAllByRole("button", { name: /^Comment thread by/ }).length + canvas.getAllByRole("button", { name: /close together/ }).length).toBeLessThan(20);
  },
};

/** Zooming in splits a group (pins 30 canvas units apart share a cell below about 0.8 zoom); zooming out joins them again. */
export const ZoomingInSeparatesAGroup: Story = {
  args: { client: crowd(2, 30) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const zoomOut = await canvas.findByRole("button", { name: "Zoom Out" });
    for (let i = 0; i < 12 && canvas.queryByRole("button", { name: /close together/ }) === null; i++) await userEvent.click(zoomOut);
    await canvas.findByRole("button", { name: "2 comment threads close together, 2 open" });
    const zoomIn = canvas.getByRole("button", { name: "Zoom In" });
    for (let i = 0; i < 20 && canvas.queryByRole("button", { name: /close together/ }) !== null; i++) await userEvent.click(zoomIn);
    expect(canvas.getAllByRole("button", { name: /^Comment thread by/ })).toHaveLength(2);
  },
};

/** A long author name and a long unbroken comment never widen the list past its panel or push a row onto another line of the marker. */
export const LongText: Story = {
  args: { client: crowd(3, 1, { author: "A".repeat(60), body: (n) => `${n}${"x".repeat(200)}` }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /3 comment threads close together/ }));
    const list = await within(document.body).findByRole("dialog", { name: "Comment threads" });
    for (const row of Array.from(list.querySelectorAll<HTMLElement>(".menu-item"))) {
      expect(row.scrollWidth).toBeLessThanOrEqual(row.clientWidth + 1);
    }
    expect(list.scrollWidth).toBeLessThanOrEqual(list.clientWidth + 1);
  },
};
