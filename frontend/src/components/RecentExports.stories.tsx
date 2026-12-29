import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import { useBundleExport } from "../hooks/useBundleExport";
import { buildReportRun } from "../testing/reportRunFixtures";
import { withToast } from "../testing/storybook-helpers";
import { RecentExports } from "./RecentExports";

const exportRun = (over = {}) =>
  buildReportRun({
    kind: "project_export", noun: "export", layout_name: "Atlas", layout_version: null, format: "zip",
    output_filename: "Atlas-export.zip", output_size: 38_000_000, ...over,
  });

/** The Export button of a page beside the list, as the administration pages use them. */
function Harness() {
  const state = useBundleExport({ kind: "project", id: "project-1", name: "Atlas" });
  return (
    <div className="stack">
      <button className="btn" onClick={() => void state.start()} disabled={state.busy}>Export</button>
      <RecentExports state={state} />
    </div>
  );
}

const meta: Meta<typeof Harness> = { title: "Components/RecentExports", component: Harness, decorators: [withToast()] };
export default meta;

type Story = StoryObj<typeof Harness>;

/** Each export shows its state, and a ready one its size and when the file is deleted. */
export const ListsEachState: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([
      exportRun({ id: "a", status: "queued", output_size: null, expires_at: null }),
      exportRun({ id: "b", status: "running", output_size: null, expires_at: null }),
      exportRun({ id: "c" }),
      exportRun({ id: "d", status: "failed", output_size: null, expires_at: null, error: "The export took too long to produce." }),
      exportRun({ id: "e", status: "expired", output_size: null }),
    ]);
  },
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Recent exports" }));
    await expect(within(canvasElement).getByRole("region", { name: "Recent exports" })).toHaveClass("card");
    for (const state of ["Waiting", "Preparing", "Ready", "Failed", "Expired"]) await expect(table.getByText(state)).toBeInTheDocument();
    await expect(table.getByText("36.2 MB")).toBeInTheDocument();
    await expect(api.get).toHaveBeenCalledWith("/api/v1/report-runs?kind=project_export&project_id=project-1");
  },
};

/** With no large export there is no list, and a small export downloads at once. */
export const ASmallExportDownloadsAtOnce: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([]);
    spyOn(api, "post").mockResolvedValue({ run: null, download_path: "/api/v1/projects/project-1/export" });
    spyOn(api, "getForBlob").mockResolvedValue(new Blob(["zip"]));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Export" }));
    await waitFor(() => expect(api.getForBlob).toHaveBeenCalledWith("/api/v1/projects/project-1/export"));
    await expect(api.post).toHaveBeenCalledWith("/api/v1/projects/project-1/exports");
    await expect(canvas.queryByRole("table")).not.toBeInTheDocument();
    await expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  },
};

/** A large export opens its dialog, is listed, and can be cancelled while it waits. */
export const ALargeExportIsQueuedAndCancelled: Story = {
  beforeEach: () => {
    const waiting = exportRun({ status: "queued", output_size: null, expires_at: null });
    let cancelled = false;
    let queued = false;
    const cancelledRun = { ...waiting, status: "failed", error: "Cancelled." };
    spyOn(api, "get").mockImplementation(async () => (queued ? [cancelled ? cancelledRun : waiting] : []) as never);
    spyOn(api, "post").mockImplementation(async () => {
      queued = true;
      return { run: waiting, download_path: "x" } as never;
    });
    spyOn(api, "delete").mockImplementation(async () => {
      cancelled = true;
      return cancelledRun as never;
    });
    spyOn(api, "getForBlob").mockImplementation(fn());
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Export" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Atlas" }));
    await expect(dialog.getByText(/This export is still being prepared/)).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Cancel export" }));
    await expect(await dialog.findByRole("alert")).toHaveTextContent("Cancelled.");
    await waitFor(() => expect(within(canvasElement).getByText("Failed")).toBeInTheDocument());
    await expect(api.getForBlob).not.toHaveBeenCalled();
  },
};

/** A refusal is shown and leaves the button usable. */
export const ARefusalIsShown: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([]);
    spyOn(api, "post").mockRejectedValue(new Error("Three files are already being prepared."));
  },
  play: async ({ canvasElement }) => {
    const button = within(canvasElement).getByRole("button", { name: "Export" });
    await userEvent.click(button);
    await expect(await screen.findByText("Three files are already being prepared.")).toBeInTheDocument();
    await expect(button).toBeEnabled();
  },
};
