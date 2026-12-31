import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, screen, userEvent, within } from "storybook/test";
import { MemoryRouter, Link, Route, Routes } from "react-router-dom";

import { publishRefusal, refusalOf } from "../api/refusal";
import { ApiError } from "../api/client";
import { toErrorMessage } from "../context/ToastContext";
import { buildRefusal } from "../testing/refusalFixtures";
import { Modal } from "./Modal";
import { RefusalNoticeHost } from "./RefusalNoticeHost";

const Page = ({ name }: { name: string }) => (
  <div>
    <RefusalNoticeHost />
    <h1>{name}</h1>
    <Link to="/other">Other page</Link>
  </div>
);

const meta: Meta<typeof RefusalNoticeHost> = {
  title: "Components/RefusalNoticeHost",
  component: RefusalNoticeHost,
  decorators: [
    (Story) => (
      <MemoryRouter initialEntries={["/here"]}>
        <Routes>
          <Route path="/here" element={<><Story /><Link to="/other">Other page</Link></>} />
          <Route path="/other" element={<Page name="Other" />} />
        </Routes>
      </MemoryRouter>
    ),
  ],
};
export default meta;

type Story = StoryObj<typeof RefusalNoticeHost>;

/** Nothing is drawn until a refusal arrives; a refusal the client publishes appears at once. */
export const ShowsAPublishedRefusal: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("alert")).toBeNull();
    publishRefusal(buildRefusal());
    await expect(await canvas.findByRole("alert")).toHaveTextContent("The approval was refused.");
  },
};

/** A newer refusal replaces the shown one, and Dismiss removes it. */
export const AReplacementTakesThePlaceAndDismissRemoves: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    publishRefusal(buildRefusal());
    publishRefusal(buildRefusal({ kind: "move", headline: "The status change was refused." }));
    await expect(await canvas.findByRole("alert")).toHaveTextContent("The status change was refused.");
    await expect(canvas.getAllByRole("alert")).toHaveLength(1);
    await userEvent.click(canvas.getByRole("button", { name: "Dismiss the refusal notice" }));
    await expect(canvas.queryByRole("alert")).toBeNull();
  },
};

/** The notice belongs to the page it was made on: opening another page removes it. */
export const OpeningAnotherPageRemovesIt: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    publishRefusal(buildRefusal());
    await canvas.findByRole("alert");
    await userEvent.click(canvas.getAllByRole("link", { name: "Other page" })[0]);
    await expect(await canvas.findByRole("heading", { name: "Other" })).toBeInTheDocument();
    await expect(canvas.queryByRole("alert")).toBeNull();
  },
};

/** While the notice is on the page a refused request's toast points to it; the toast text is the notice's job otherwise. */
export const AToastPointsToTheNoticeOnlyWhileItIsShown: Story = {
  play: async () => {
    const refusal = refusalOf(buildRefusal());
    if (!refusal) throw new Error("fixture is not a refusal");
    const shown = new ApiError(409, refusal.message, refusal);
    shown.refusal = refusal;
    shown.refusalShown = true;
    await expect(toErrorMessage(shown, "Could not approve.")).toBe("The approval was refused. The notice on the page lists the reasons.");
    const unshown = new ApiError(409, refusal.message, refusal);
    unshown.refusal = refusal;
    await expect(toErrorMessage(unshown, "Could not approve.")).toBe(refusal.message);
  },
};

/** A refusal made while a dialog is open is drawn in the dialog, not behind its backdrop, and the page shows none. */
export const ADialogShowsTheRefusalItselfAndStillCloses: Story = {
  render: () => (
    <>
      <RefusalNoticeHost />
      <Modal title="Add a link" onClose={() => undefined}>
        <p>Form</p>
      </Modal>
    </>
  ),
  play: async ({ canvasElement }) => {
    const dialog = within(await screen.findByRole("dialog", { name: "Add a link" }));
    publishRefusal(buildRefusal({ kind: "link", headline: "The link was refused." }));
    await expect(await dialog.findByRole("alert")).toHaveTextContent("The link was refused.");
    await expect(within(canvasElement).queryByRole("alert")).toBeNull();
    await userEvent.click(dialog.getByRole("button", { name: "Dismiss the refusal notice" }));
    await expect(dialog.queryByRole("alert")).toBeNull();
  },
};
