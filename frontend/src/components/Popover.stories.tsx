import type { Meta, StoryObj } from "@storybook/react-vite";
import { useEffect, useRef, useState } from "react";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { FilterSelect } from "./FilterSelect";
import { Modal } from "./Modal";
import { Popover } from "./Popover";

/** `Popover` takes a live `anchorRef` to position against and has no header chrome, so every story drives it
 * through this harness (a trigger button and the "New group" popover body from the style guide) rather than
 * static `args`; it cannot render without a mounted anchor element. */
function PopoverHarness({ onClose, initialOpen = true }: { onClose: () => void; initialOpen?: boolean }) {
  const [open, setOpen] = useState(initialOpen);
  const anchorRef = useRef<HTMLButtonElement>(null);

  function close() {
    setOpen(false);
    onClose();
  }

  return (
    <div style={{ padding: "4rem" }}>
      <button ref={anchorRef} onClick={() => setOpen((o) => !o)}>
        + New group
      </button>
      {open && (
        <Popover anchorRef={anchorRef} title="New group" onClose={close}>
          <label className="stack" style={{ gap: "var(--space-1)" }}>
            Group name
            <input className="input" placeholder="e.g. Firmware" />
          </label>
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button type="button" onClick={close}>
              Cancel
            </button>
            <button type="button" className="btn-primary">
              Create
            </button>
          </div>
        </Popover>
      )}
    </div>
  );
}

const meta: Meta<typeof PopoverHarness> = {
  title: "Components/Popover",
  component: PopoverHarness,
  args: { onClose: fn() },
};
export default meta;

type Story = StoryObj<typeof PopoverHarness>;

export const Default: Story = {
  play: async () => {
    // Rendered through a portal into document.body, not canvasElement.
    const body = within(document.body);
    await expect(body.getByRole("dialog", { name: "New group" })).toBeInTheDocument();
    await expect(body.getByPlaceholderText("e.g. Firmware")).toBeInTheDocument();
  },
};

export const ClosesOnEscape: Story = {
  play: async ({ args }) => {
    await userEvent.keyboard("{Escape}");
    await expect(args.onClose).toHaveBeenCalledOnce();
    await expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument();
  },
};

/** A control that disables itself when changed drops the focus to the page; Escape still closes the popover. */
export const ClosesOnEscapeAfterTheFocusedControlIsDisabled: Story = {
  render: ({ onClose }) => {
    function Harness() {
      const [busy, setBusy] = useState(false);
      const anchorRef = useRef<HTMLButtonElement>(null);
      const [open, setOpen] = useState(true);
      return (
        <div style={{ padding: "4rem" }}>
          <button ref={anchorRef} type="button">Settings</button>
          {open && (
            <Popover anchorRef={anchorRef} title="Settings" onClose={() => { setOpen(false); onClose(); }}>
              <button type="button" disabled={busy} onClick={() => setBusy(true)}>Change</button>
            </Popover>
          )}
        </div>
      );
    }
    return <Harness />;
  },
  play: async ({ args }) => {
    const change = await within(document.body).findByRole("button", { name: "Change" });
    await userEvent.click(change);
    await expect(change).toBeDisabled();
    await userEvent.keyboard("{Escape}");
    await expect(args.onClose).toHaveBeenCalledOnce();
  },
};

/**
 * One Escape closes only the innermost dialog. The outer dialog re-registers its key listener when its parent
 * re-renders, so it can run after the inner one's close has restored focus into it; it must still leave the press alone.
 */
export const EscapeClosesOnlyTheInnermostDialog: Story = {
  render: ({ onClose }) => {
    function Harness() {
      const innerAnchor = useRef<HTMLButtonElement>(null);
      const [outerOpen, setOuterOpen] = useState(true);
      const [innerOpen, setInnerOpen] = useState(false);
      const [, setRenders] = useState(0);
      // A further render once the inner dialog has registered its own listener.
      useEffect(() => { queueMicrotask(() => setRenders((n) => n + 1)); }, [innerOpen]);
      return (
        <div style={{ padding: "4rem" }}>
          {outerOpen && (
            <Modal title="Outer" onClose={() => { setOuterOpen(false); onClose(); }}>
              <button ref={innerAnchor} type="button" onClick={() => setInnerOpen(true)}>Inner</button>
              {innerOpen && (
                <Popover anchorRef={innerAnchor} title="Inner" onClose={() => setInnerOpen(false)}>
                  <button type="button">Inside</button>
                </Popover>
              )}
            </Modal>
          )}
        </div>
      );
    }
    return <Harness />;
  },
  play: async ({ args }) => {
    await userEvent.click(await within(document.body).findByRole("button", { name: "Inner" }));
    await within(document.body).findByRole("button", { name: "Inside" });
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(within(document.body).queryByRole("button", { name: "Inside" })).not.toBeInTheDocument());
    await expect(args.onClose).not.toHaveBeenCalled();
    await expect(within(document.body).getByRole("dialog", { name: "Outer" })).toBeInTheDocument();
  },
};

/** No backdrop (page content behind a popover stays interactive), but a
 * click anywhere outside the bubble and its anchor still closes it — the
 * click-outside-to-dismiss half of a lightweight popover. */
export const ClosesOnOutsideClick: Story = {
  play: async ({ args }) => {
    await userEvent.click(document.body);
    await expect(args.onClose).toHaveBeenCalledOnce();
  },
};

export const ClickInsideDoesNotClose: Story = {
  play: async ({ args }) => {
    const body = within(document.body);
    await userEvent.click(body.getByPlaceholderText("e.g. Firmware"));
    await expect(args.onClose).not.toHaveBeenCalled();
  },
};

/** Style guide Principle 8, same as `Modal`: opening
 * moves focus into the popover (here, its first field) rather than
 * leaving it on the trigger button behind it. */
export const FocusMovesIntoPopoverOnOpen: Story = {
  play: async () => {
    const body = within(document.body);
    await expect(body.getByPlaceholderText("e.g. Firmware")).toHaveFocus();
  },
};

/** A popover whose first field has help starts at the field, so one Escape closes the popover and not the help's tooltip. */
export const FocusStartsAtTheFieldNotItsHelp: Story = {
  render: function WithHelp({ onClose }) {
    const [open, setOpen] = useState(true);
    const anchorRef = useRef<HTMLButtonElement>(null);
    return (
      <>
        <button ref={anchorRef}>Filters</button>
        {open && (
          <Popover anchorRef={anchorRef} title="Filters" onClose={() => { setOpen(false); onClose(); }}>
            <FilterSelect label="Status" help="The state of the record." allLabel="All statuses" value="" onChange={fn()} options={[{ value: "open", label: "Open" }]} />
          </Popover>
        )}
      </>
    );
  },
  play: async ({ args }) => {
    const body = within(document.body);
    await expect(body.getByRole("combobox", { name: "Status" })).toHaveFocus();
    await userEvent.keyboard("{Escape}");
    await expect(args.onClose).toHaveBeenCalledOnce();
  },
};

/** Tab from the last focusable element (Create) wraps back to the first
 * (the name field); focus never escapes into the page behind it while
 * open, same trap `Modal`/`SidePanel` share via `dialogA11y.ts`. */
export const TabTrapCycles: Story = {
  play: async () => {
    const body = within(document.body);
    const nameField = body.getByPlaceholderText("e.g. Firmware");
    const createButton = body.getByRole("button", { name: "Create" });

    createButton.focus();
    await userEvent.tab();
    await expect(nameField).toHaveFocus();

    await userEvent.tab({ shift: true });
    await expect(createButton).toHaveFocus();
  },
};

/** Closing the popover (Escape, here) returns focus to the trigger button that opened it. It starts closed and
 * opens through a real click, because restoration is only meaningful when the element focused on open is the
 * trigger. */
export const RestoresFocusOnClose: Story = {
  args: { initialOpen: false },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const trigger = canvas.getByRole("button", { name: "+ New group" });

    await userEvent.click(trigger);
    await expect(within(document.body).getByRole("dialog")).toBeInTheDocument();

    await userEvent.keyboard("{Escape}");
    await expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument();
    await expect(trigger).toHaveFocus();
  },
};

function TallPopoverNearTheBottom({ anchorTop }: { anchorTop: string }) {
  const anchorRef = useRef<HTMLButtonElement>(null);
  return (
    <div id="popover-scroller" style={{ height: "100vh", overflowY: "auto" }}>
      <div style={{ height: "300vh", paddingTop: anchorTop }}>
        <button ref={anchorRef}>Open the tall list</button>
        <Popover anchorRef={anchorRef} title="Tall list" onClose={fn()}>
          {Array.from({ length: 40 }, (_, i) => (
            <label key={i} className="row">
              <input type="checkbox" aria-label={`Option ${i + 1}`} />
              Option {i + 1}
            </label>
          ))}
        </Popover>
      </div>
    </div>
  );
}

/** Content taller than the room on either side is capped to the roomier side and scrolls inside, so the
 * last option is reachable by scrolling the popover rather than lying below the fold. */
export const TallContentIsCappedToTheViewportAndScrolls: Story = {
  render: () => <TallPopoverNearTheBottom anchorTop="calc(100vh - 6rem)" />,
  play: async () => {
    const bubble = within(document.body).getByRole("dialog", { name: "Tall list" });
    const rect = bubble.getBoundingClientRect();
    await expect(rect.top).toBeGreaterThanOrEqual(0);
    await expect(rect.bottom).toBeLessThanOrEqual(window.innerHeight);
    await expect(bubble.scrollHeight).toBeGreaterThan(bubble.clientHeight);
    const last = within(bubble).getByLabelText("Option 40");
    last.scrollIntoView();
    const lastRect = last.getBoundingClientRect();
    await expect(lastRect.bottom).toBeLessThanOrEqual(window.innerHeight);
  },
};

/** The popover is `position: fixed`; when the page scrolls inside a container it follows its anchor. */
export const FollowsItsAnchorWhenAnAncestorScrolls: Story = {
  render: () => <TallPopoverNearTheBottom anchorTop="10rem" />,
  play: async () => {
    const bubble = within(document.body).getByRole("dialog", { name: "Tall list" });
    const anchor = within(document.body).getByRole("button", { name: "Open the tall list" });
    const gapBefore = bubble.getBoundingClientRect().top - anchor.getBoundingClientRect().bottom;
    document.getElementById("popover-scroller")!.scrollTop = 40;
    await new Promise((resolve) => setTimeout(resolve, 100));
    const gapAfter = bubble.getBoundingClientRect().top - anchor.getBoundingClientRect().bottom;
    await expect(Math.abs(gapAfter - gapBefore)).toBeLessThan(2);
  },
};

export const LightTheme: Story = { globals: { theme: "light" } };
export const DarkTheme: Story = { globals: { theme: "dark" } };
