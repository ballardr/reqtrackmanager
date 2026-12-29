import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { STRESS_TEXT } from "../testing/stressFixtures";
import { Notice } from "./Notice";

/** A standing notice: what a person should know about the page while it is true. */
const meta: Meta<typeof Notice> = {
  title: "Components/Notice",
  component: Notice,
  args: { children: "Some links are not counted." },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof Notice>;

/** A state to know of: a named note, with a decorative icon. */
export const InfoTone: Story = {
  args: { label: "Approved workflow" },
  play: async ({ canvasElement }) => {
    const notice = within(canvasElement).getByRole("note", { name: "Approved workflow" });
    await expect(notice).toHaveTextContent("Some links are not counted.");
    await expect(within(notice).queryByRole("img")).not.toBeInTheDocument();
  },
};

/** A warning is announced politely, and its icon says the tone in words. */
export const WarningTone: Story = {
  args: { tone: "warning" },
  play: async ({ canvasElement }) => {
    const notice = within(canvasElement).getByRole("status");
    await expect(within(notice).getByRole("img", { name: "Warning" })).toBeInTheDocument();
    // The text keeps the ordinary text colour; only the icon and the edge carry the tone.
    await expect(getComputedStyle(notice).color).toBe(getComputedStyle(document.body).color);
  },
};

/** An error is announced at once. */
export const ErrorTone: Story = {
  args: { tone: "error", title: "2 problems", children: <ul><li>First</li><li>Second</li></ul> },
  play: async ({ canvasElement }) => {
    const notice = within(canvasElement).getByRole("alert");
    await expect(notice).toHaveTextContent("2 problems");
    await expect(within(notice).getAllByRole("listitem")).toHaveLength(2);
  },
};

export const WithAnAction: Story = {
  args: { tone: "warning", action: <button type="button" className="btn btn-sm" onClick={fn()}>Reload</button> },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Reload" }));
  },
};

/** An empty message draws nothing, so a caller can pass its state unconditionally. */
export const EmptyDrawsNothing: Story = {
  args: { tone: "warning", children: "" },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector(".notice")).toBeNull();
  },
};

/** Long and unbroken text wraps inside the notice and never pushes the action out of it. */
export const LongText: Story = {
  args: {
    tone: "warning", title: STRESS_TEXT.word, children: `${STRESS_TEXT.name} ${STRESS_TEXT.word}`,
    action: <button type="button" className="btn btn-sm">Reload</button>,
  },
  render: (args) => <div style={{ width: 360 }}><Notice {...args} /></div>,
  play: async ({ canvasElement }) => {
    const notice = canvasElement.querySelector<HTMLElement>(".notice")!;
    await expect(notice.scrollWidth).toBeLessThanOrEqual(notice.clientWidth);
    const [outer, button] = [notice.getBoundingClientRect(), within(notice).getByRole("button").getBoundingClientRect()];
    await expect(button.right).toBeLessThanOrEqual(outer.right);
  },
};

export const DarkTheme: Story = { ...WarningTone, globals: { theme: "dark" } };
