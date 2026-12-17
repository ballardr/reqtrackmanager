import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { FormActions } from "./FormActions";
import { SidePanel } from "./SidePanel";

const meta: Meta<typeof SidePanel> = {
  title: "Components/SidePanel",
  component: SidePanel,
  args: { title: "New change request", onClose: fn(), children: "Change request fields go here." },
};
export default meta;

type Story = StoryObj<typeof SidePanel>;

export const Default: Story = {
  play: async ({ args }) => {
    // Rendered through a portal into document.body, not canvasElement.
    const body = within(document.body);
    await expect(body.getByRole("dialog", { name: "New change request" })).toBeInTheDocument();
    await expect(body.getByText("Change request fields go here.")).toBeInTheDocument();
    await userEvent.click(body.getByLabelText("Close"));
    await expect(args.onClose).toHaveBeenCalledOnce();
  },
};

export const ClosesOnEscape: Story = {
  play: async ({ args }) => {
    await userEvent.keyboard("{Escape}");
    await expect(args.onClose).toHaveBeenCalledOnce();
  },
};

/** A panel with no form still closes on a backdrop click. */
export const ClosesOnBackdropClick: Story = {
  play: async ({ args }) => {
    const body = within(document.body);
    await userEvent.click(body.getByRole("presentation"));
    await expect(args.onClose).toHaveBeenCalledOnce();
  },
};

/** A script that scrolls an element into view behind the open panel leaves the page where it was, and the page's body is not a scroll container. */
export const HoldsThePageWhileOpen: Story = {
  decorators: [
    (Story) => (
      <>
        <div style={{ height: 3000 }}>Tall page</div>
        <p id="far-row">A row far below the fold</p>
        <Story />
      </>
    ),
  ],
  play: async () => {
    const before = window.scrollY;
    await expect(getComputedStyle(document.body).overflowY).toBe("visible");
    document.getElementById("far-row")?.scrollIntoView({ block: "center" });
    await waitFor(() => expect(window.scrollY).toBe(before));
    await expect(document.body.scrollTop).toBe(0);
  },
};

const FORM_BODY = (
  <>
    <label className="stack">
      Title
      <input className="input" defaultValue="Original" />
    </label>
    <FormActions onCancel={fn()} onSave={fn()} />
  </>
);

/** A panel that holds a form ignores the backdrop and asks before closing with an unsaved change. */
export const FormIgnoresBackdropAndAsksBeforeDiscarding: Story = {
  args: { children: FORM_BODY },
  play: async ({ args }) => {
    const body = within(document.body);
    await userEvent.click(body.getByRole("presentation"));
    await expect(args.onClose).not.toHaveBeenCalled();
    await userEvent.type(body.getByLabelText("Title"), "x");
    await userEvent.click(body.getByLabelText("Close"));
    await expect(await body.findByText("Discard unsaved changes?")).toBeInTheDocument();
    await expect(args.onClose).not.toHaveBeenCalled();
    await userEvent.click(body.getByRole("button", { name: "Discard changes" }));
    await expect(args.onClose).toHaveBeenCalledOnce();
  },
};

/** Unchanged: Close leaves at once. */
export const UnchangedFormClosesAtOnce: Story = {
  args: { children: FORM_BODY },
  play: async ({ args }) => {
    await userEvent.click(within(document.body).getByLabelText("Close"));
    await expect(args.onClose).toHaveBeenCalledOnce();
  },
};

/** The panel itself stops click propagation, so clicking inside it must
 * NOT trigger the backdrop's close handler. */
export const ClickInsideDoesNotClose: Story = {
  play: async ({ args }) => {
    const body = within(document.body);
    await userEvent.click(body.getByText("Change request fields go here."));
    await expect(args.onClose).not.toHaveBeenCalled();
  },
};

/** Same focus-trap and restoration behaviour as `Modal` (shared via `dialogA11y.ts`; see `Modal.stories.tsx` for
 * `AutoFocusChildWins` and `TabTrapCycles`); this file re-proves only the open and restore lifecycle. */
export const FocusMovesIntoDialogOnOpen: Story = {
  play: async () => {
    const body = within(document.body);
    await expect(body.getByLabelText("Close")).toHaveFocus();
  },
};

function RestoresFocusOnCloseHarness() {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <button onClick={() => setOpen(true)}>Open the panel</button>
      {open && (
        <SidePanel title="New change request" onClose={() => setOpen(false)}>
          Change request fields go here.
        </SidePanel>
      )}
    </div>
  );
}

/** Closing the panel (Escape, here) returns focus to whatever triggered
 * it — a keyboard user isn't dropped at the top of the page. */
export const RestoresFocusOnClose: Story = {
  render: () => <RestoresFocusOnCloseHarness />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const trigger = canvas.getByRole("button", { name: "Open the panel" });
    await userEvent.click(trigger);
    await expect(within(document.body).getByRole("dialog")).toBeInTheDocument();

    await userEvent.keyboard("{Escape}");
    await expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument();
    await expect(trigger).toHaveFocus();
  },
};

export const LightTheme: Story = { globals: { theme: "light" } };
export const DarkTheme: Story = { globals: { theme: "dark" } };

/** The width of the open panel as drawn. */
const drawnWidth = () => within(document.body).getByRole("dialog").getBoundingClientRect().width;
/** The width the handle reports, and the limits it names. */
function reported(handle: HTMLElement) {
  return {
    now: Number(handle.getAttribute("aria-valuenow")), min: Number(handle.getAttribute("aria-valuemin")), max: Number(handle.getAttribute("aria-valuemax")),
  };
}
const KEPT = "reqtrack.sidePanelWidth.story-panel";

/** A panel with a resize handle; the width kept from an earlier story is cleared first. */
const resizableMeta = {
  args: { wide: true, resizable: "story-panel" },
  beforeEach: () => { window.sessionStorage.removeItem(KEPT); },
};

/** The handle is a vertical separator with a name and limits; it starts at the panel's default width within the window. */
export const ResizableHasAnAnnouncedHandle: Story = {
  ...resizableMeta,
  play: async () => {
    const handle = within(document.body).getByRole("separator", { name: "Resize panel" });
    await expect(handle).toHaveAttribute("aria-orientation", "vertical");
    const { now, min, max } = reported(handle);
    await expect(now).toBe(Math.min(760, max));
    await expect(min).toBeLessThanOrEqual(now);
    await expect(handle).toHaveAttribute("aria-valuetext", `${now} pixels wide`);
    await expect(Math.round(drawnWidth())).toBe(now);
  },
};

/** The arrow keys on the focused handle change the width in steps (the left edge moves left to widen), Home and End go to the limits. */
export const ResizableKeysChangeTheWidthWithinTheLimits: Story = {
  ...resizableMeta,
  play: async () => {
    const handle = within(document.body).getByRole("separator", { name: "Resize panel" });
    handle.focus();
    await userEvent.keyboard("{Home}");
    const { min, max } = reported(handle);
    await waitFor(() => expect(reported(handle).now).toBe(min));
    await userEvent.keyboard("{ArrowLeft}");
    await waitFor(() => expect(reported(handle).now).toBe(Math.min(min + 24, max)));
    await userEvent.keyboard("{Shift>}{ArrowLeft}{/Shift}");
    await waitFor(() => expect(reported(handle).now).toBe(Math.min(min + 24 + 96, max)));
    await userEvent.keyboard("{ArrowRight}");
    await waitFor(() => expect(reported(handle).now).toBe(Math.max(Math.min(min + 24 + 96, max) - 24, min)));
    await userEvent.keyboard("{End}");
    await waitFor(() => expect(reported(handle).now).toBe(max));
    await userEvent.keyboard("{ArrowLeft}");
    await expect(reported(handle).now).toBe(max);
    await userEvent.keyboard("{Home}{ArrowRight}");
    await waitFor(() => expect(reported(handle).now).toBe(min));
    await expect(Math.round(drawnWidth())).toBe(min);
  },
};

/** Dragging the left edge to the left widens the panel by the distance moved, and the width is kept. */
export const ResizableDragChangesTheWidth: Story = {
  ...resizableMeta,
  play: async () => {
    const handle = within(document.body).getByRole("separator", { name: "Resize panel" });
    handle.focus();
    await userEvent.keyboard("{Home}");
    const { min, max } = reported(handle);
    await userEvent.pointer([
      { keys: "[MouseLeft>]", target: handle, coords: { clientX: 300 } },
      { target: handle, coords: { clientX: 280 } },
      { target: handle, coords: { clientX: 260 } },
      { keys: "[/MouseLeft]", target: handle, coords: { clientX: 260 } },
    ]);
    const expected = Math.min(min + 40, max);
    await waitFor(() => expect(reported(handle).now).toBe(expected));
    await expect(window.sessionStorage.getItem(KEPT)).toBe(String(expected));
  },
};

function ReopensHarness() {
  const [open, setOpen] = useState(true);
  return (
    <div>
      <button onClick={() => setOpen(true)}>Open the panel</button>
      {open && <SidePanel title="Resizable" onClose={() => setOpen(false)} wide resizable="story-panel">Content</SidePanel>}
    </div>
  );
}

/** The width chosen is used again when the panel is closed and opened. */
export const ResizableWidthIsKeptForTheSession: Story = {
  beforeEach: resizableMeta.beforeEach,
  render: () => <ReopensHarness />,
  play: async ({ canvasElement }) => {
    const body = within(document.body);
    body.getByRole("separator", { name: "Resize panel" }).focus();
    await userEvent.keyboard("{Home}");
    const { min } = reported(body.getByRole("separator", { name: "Resize panel" }));
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(body.queryByRole("dialog")).toBeNull());
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Open the panel" }));
    await waitFor(() => expect(reported(body.getByRole("separator", { name: "Resize panel" })).now).toBe(min));
  },
};

/** A panel that is not resizable has no handle. */
export const NotResizableHasNoHandle: Story = {
  play: async () => {
    await expect(within(document.body).queryByRole("separator")).toBeNull();
  },
};
