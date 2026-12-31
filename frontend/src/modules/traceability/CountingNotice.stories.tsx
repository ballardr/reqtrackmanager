import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { CountingNotice } from "./CountingNotice";

const meta: Meta<typeof CountingNotice> = {
  title: "Modules/Traceability/CountingNotice",
  component: CountingNotice,
};
export default meta;

type Story = StoryObj<typeof CountingNotice>;

/** Links were left out for the viewer's access: the notice says so, with no number and no project. */
export const LinksLeftOut: Story = {
  args: { leftOut: true },
  play: async ({ canvasElement }) => {
    const notice = within(canvasElement).getByRole("status");
    await expect(notice).toHaveTextContent(/are not counted, because you cannot open those records/);
    await expect(notice.textContent).not.toMatch(/\d/);
  },
};

/** Nothing is left out, so there is nothing to say. */
export const NothingLeftOut: Story = {
  args: { leftOut: false },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("status")).not.toBeInTheDocument();
  },
};
