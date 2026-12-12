import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { HoverCard } from "./HoverCard";

const meta: Meta<typeof HoverCard> = { title: "Components/HoverCard", component: HoverCard };
export default meta;

type Story = StoryObj<typeof HoverCard>;

function Pair() {
  return (
    <div style={{ display: "flex", gap: 48, padding: 24 }}>
      <HoverCard card={() => <p style={{ margin: 0 }}>Card for Alex</p>} className="person-trigger">Alex</HoverCard>
      <HoverCard card={() => <p style={{ margin: 0 }}>Card for Priya</p>} className="person-trigger">Priya</HoverCard>
      <HoverCard card={() => <p style={{ margin: 0 }}>Card for an option</p>} focusable={false}>Option</HoverCard>
    </div>
  );
}

const card = () => within(document.body).queryByRole("tooltip");

/** Hover opens the card after a short delay, and it stays open while the pointer is on the card itself. */
export const OpensOnHoverAndStaysUnderThePointer: Story = {
  render: () => <Pair />,
  play: async ({ canvasElement }) => {
    const alex = within(canvasElement).getByText("Alex");
    await userEvent.hover(alex);
    await expect(await within(document.body).findByRole("tooltip")).toHaveTextContent("Card for Alex");
    await userEvent.hover(await within(document.body).findByRole("tooltip"));
    await new Promise((resolve) => setTimeout(resolve, 400));
    await expect(card()).toBeInTheDocument();
    await userEvent.unhover(card()!);
    await waitFor(() => expect(card()).not.toBeInTheDocument());
  },
};

/** A card opened by hover closes on Escape although focus never entered it. */
export const EscapeClosesAHoverCard: Story = {
  render: () => <Pair />,
  play: async ({ canvasElement }) => {
    await userEvent.hover(within(canvasElement).getByText("Alex"));
    await expect(await within(document.body).findByRole("tooltip")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(card()).not.toBeInTheDocument());
  },
};

/** Keyboard focus opens it at once and Escape closes it while focus stays on the trigger. */
export const OpensOnFocusAndClosesOnEscape: Story = {
  render: () => <Pair />,
  play: async ({ canvasElement }) => {
    await userEvent.tab();
    const alex = within(canvasElement).getByText("Alex");
    await expect(alex).toHaveFocus();
    await expect(card()).toHaveTextContent("Card for Alex");
    await expect(alex).toHaveAttribute("aria-describedby", card()!.id);
    await userEvent.keyboard("{Escape}");
    await expect(card()).not.toBeInTheDocument();
    await expect(alex).toHaveFocus();
  },
};

/** A click or tap pins the card; the next click, Escape or a press elsewhere closes it. */
export const ClickPinsAndAPressOutsideCloses: Story = {
  render: () => <Pair />,
  play: async ({ canvasElement }) => {
    const alex = within(canvasElement).getByText("Alex");
    await userEvent.click(alex);
    await expect(card()).toHaveTextContent("Card for Alex");
    await userEvent.unhover(alex);
    await new Promise((resolve) => setTimeout(resolve, 400));
    await expect(card()).toBeInTheDocument();
    await userEvent.click(canvasElement.ownerDocument.body);
    await waitFor(() => expect(card()).not.toBeInTheDocument());
  },
};

/** Opening a second card closes the first, so only one is ever open. */
export const OnlyOneCardIsOpen: Story = {
  render: () => <Pair />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByText("Alex"));
    await userEvent.click(canvas.getByText("Priya"));
    await expect(within(document.body).getAllByRole("tooltip")).toHaveLength(1);
    await expect(card()).toHaveTextContent("Card for Priya");
  },
};

/** A list option opens on hover only: it takes no tab stop and a click is left to choose it. */
export const AnOptionIsHoverOnly: Story = {
  render: () => <Pair />,
  play: async ({ canvasElement }) => {
    const option = within(canvasElement).getByText("Option");
    await expect(option).not.toHaveAttribute("tabindex");
    await userEvent.click(option);
    await expect(card()).not.toBeInTheDocument();
    await userEvent.hover(option);
    await expect(await within(document.body).findByRole("tooltip")).toHaveTextContent("Card for an option");
  },
};

/** Near the bottom edge the card opens above the trigger and stays inside the window. */
export const StaysInsideTheWindow: Story = {
  render: () => (
    <div style={{ position: "fixed", right: 4, bottom: 4 }}>
      <HoverCard card={() => <p style={{ margin: 0, width: 280 }}>A card wider than the room to the right of its trigger.</p>}>Corner</HoverCard>
    </div>
  ),
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByText("Corner"));
    const box = (await within(document.body).findByRole("tooltip")).getBoundingClientRect();
    await expect(box.right).toBeLessThanOrEqual(window.innerWidth);
    await expect(box.bottom).toBeLessThanOrEqual(window.innerHeight);
  },
};

/** A trigger that is not focusable holds a control; focus on that control opens the card, and a click on it pins nothing. */
export const OpensWhenAControlInsideTakesFocus: Story = {
  render: () => (
    <div style={{ padding: 24 }}>
      <HoverCard card={() => <p style={{ margin: 0 }}>Card for the step</p>} focusable={false} focusWithin>
        <button type="button" className="btn">Open the step</button>
      </HoverCard>
      <button type="button" className="btn">Elsewhere</button>
    </div>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.tab();
    await expect(canvas.getByRole("button", { name: "Open the step" })).toHaveFocus();
    await expect(card()).toHaveTextContent("Card for the step");
    await userEvent.tab();
    await waitFor(() => expect(card()).not.toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "Open the step" }));
    await userEvent.click(canvas.getByRole("button", { name: "Elsewhere" }));
    await waitFor(() => expect(card()).not.toBeInTheDocument());
  },
};

/** A suspended card is not drawn although the trigger is focused, and does not take the Escape key from a surface that is. */
export const SuspendedDrawsNoCard: Story = {
  render: () => (
    <div style={{ padding: 24 }}>
      <HoverCard card={() => <p style={{ margin: 0 }}>Card for Alex</p>} className="person-trigger" suspended>Alex</HoverCard>
    </div>
  ),
  play: async ({ canvasElement }) => {
    await userEvent.tab();
    await expect(within(canvasElement).getByText("Alex")).toHaveFocus();
    await expect(card()).not.toBeInTheDocument();
    await expect(within(canvasElement).getByText("Alex")).not.toHaveAttribute("aria-describedby");
  },
};
