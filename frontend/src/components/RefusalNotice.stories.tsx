import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";
import { MemoryRouter } from "react-router-dom";

import { buildBlocker, buildFailure, buildRefusal } from "../testing/refusalFixtures";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { RefusalNotice } from "./RefusalNotice";

const meta: Meta<typeof RefusalNotice> = {
  title: "Components/RefusalNotice",
  component: RefusalNotice,
  args: { refusal: buildRefusal(), onDismiss: fn() },
  decorators: [(Story) => <MemoryRouter initialEntries={["/projects/p-1/requirements/r-1"]}><div style={{ width: 760 }}><Story /></div></MemoryRouter>],
};
export default meta;

type Story = StoryObj<typeof RefusalNotice>;

/** The headline is the alert; the reason follows, and each record in the way is a link with its state and why. */
export const ListsTheRecordsInTheWay: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("alert")).toHaveTextContent("The approval was refused.");
    await expect(canvas.getByText(/Resolve each reason, then approve the record again/)).toBeInTheDocument();
    await expect(canvas.getByText(/is not met: Links to records that are not approved/)).toBeInTheDocument();
    const link = canvas.getByRole("link", { name: "Open REQ-002 System timing" });
    await expect(link).toHaveAttribute("href", "/projects/p-1/requirements/r-2");
    await expect(canvas.getAllByText(/Requirement · Draft · is not approved/)).toHaveLength(2);
    await expect(canvas.getByText("Records in the way")).toBeInTheDocument();
  },
};

export const LightTheme: Story = { ...ListsTheRecordsInTheWay, globals: { theme: "light" } };
export const DarkTheme: Story = { ...ListsTheRecordsInTheWay, globals: { theme: "dark" } };

/** The record being approved is the page the person is on, so it is plain text, not a link to itself. */
export const TheRecordOnThePageIsNotALink: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("link", { name: "Open REQ-001 Bus timing" })).toBeNull();
    await expect(canvas.getByText("Bus timing")).toBeInTheDocument();
  },
};

/** Records the person may not open are counted and never named. */
export const CountsRecordsThePersonCannotOpen: Story = {
  args: { refusal: buildRefusal({ failures: [buildFailure({ blockers: [buildBlocker()], hidden_blockers: 2 })] }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("2 more records you cannot open.")).toBeInTheDocument();
    await expect(canvas.getAllByRole("link")).toHaveLength(1);
  },
};

/** A failure with no blocking record (a missing link) shows the reason alone. */
export const AReasonWithNoBlockingRecord: Story = {
  args: { refusal: buildRefusal({ failures: [buildFailure({ blockers: [] })] }) },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByText("Records in the way")).toBeNull();
  },
};

/** A baseline over a project lists the first ten reasons and offers the rest. */
export const ALongListShowsTenReasonsAndOffersTheRest: Story = {
  args: {
    refusal: buildRefusal({
      kind: "baseline",
      headline: "The baseline was refused: 12 records failed 1 baseline check. Nothing was approved or stored.",
      failures: Array.from({ length: 12 }, (_, i) => buildFailure({
        artefact_id: `x-${i}`, blockers: [], record: null, code: `REQ-${String(i + 10).padStart(3, "0")}`, message: `Reason number ${i + 1}.`,
      })),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Reason number 10.")).toBeInTheDocument();
    await expect(canvas.queryByText("Reason number 11.")).toBeNull();
    await userEvent.click(canvas.getByRole("button", { name: "Show all 12 reasons" }));
    await expect(canvas.getByText("Reason number 12.")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Show fewer reasons" }));
    await expect(canvas.queryByText("Reason number 12.")).toBeNull();
  },
};

/** A link refusal carries its own way forward in the reason, so no separate step is drawn. */
export const ALinkRefusalHasNoSeparateNextStep: Story = {
  args: { refusal: buildRefusal({ kind: "link", headline: "The link was refused." }) },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByText(/Resolve each reason/)).toBeNull();
  },
};

/** Dismiss reports the dismissal. */
export const Dismisses: Story = {
  play: async ({ args, canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Dismiss the refusal notice" }));
    await expect(args.onDismiss).toHaveBeenCalled();
  },
};

/** Long titles, codes and reasons stay inside the notice and move nothing. */
export const LongText: Story = {
  render: () => (
    <TextStress render={(long) => (
      <RefusalNotice
        onDismiss={() => undefined}
        refusal={buildRefusal({
          headline: stressText(long, "The approval was refused."),
          failures: [buildFailure({
            message: stressText(long, "The rule is not met."),
            blockers: [
              buildBlocker({ label: `REQ-002 ${stressText(long, "System timing")}`, reason: stressText(long, "is not approved", "summary") }),
              buildBlocker({ artefact_id: "r-3", label: `REQ-003 ${stressText(long, "System latency", "word")}` }),
            ],
          })],
        })}
      />
    )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
