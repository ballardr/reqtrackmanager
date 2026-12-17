import type { Meta, StoryObj } from "@storybook/react-vite";
import { useRef, useState } from "react";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { ApiError, NETWORK_FAILURE_MESSAGE, REQUEST_TIMEOUT_MESSAGE } from "../api/client";
import { withToast } from "../testing/storybook-helpers";
import { failureText, useUnhandledRequestFailures } from "./useUnhandledRequestFailures";

/** Raises a failed request nobody handles, as a page does that loads with `.then(setRows)` and no catch. */
function Harness() {
  // The server "answers" once the person presses the button; probes are fast so the story does not wait.
  const serverUp = useRef(false);
  const [probes, setProbes] = useState(0);
  const [session, setSession] = useState<string | null>("person-1");
  useUnhandledRequestFailures({
    sessionKey: session,
    probe: async () => {
      setProbes((n) => n + 1);
      return serverUp.current;
    },
    probeDelaysMs: [30],
  });
  const fail = (error: ApiError) => {
    // A rejected promise nobody awaits or catches; the event is dispatched directly so the test does not depend on the
    // runner's own handling of an unhandled rejection.
    window.dispatchEvent(new PromiseRejectionEvent("unhandledrejection", { promise: Promise.resolve(), reason: error }));
  };
  const ended = new ApiError(401, "Could not validate credentials.");
  ended.sessionEnded = true;
  return (
    <div className="stack">
      <button className="btn" onClick={() => fail(new ApiError(500, "Internal Server Error"))}>Fail a read</button>
      <button className="btn" onClick={() => fail(new ApiError(422, '[{"loc":["body","name"]}]'))}>Fail validation</button>
      <button className="btn" onClick={() => fail(ended)}>End the session</button>
      <button className="btn" onClick={() => fail(new ApiError(0, NETWORK_FAILURE_MESSAGE))}>Fail to reach the server</button>
      <button className="btn" onClick={() => fail(new ApiError(0, REQUEST_TIMEOUT_MESSAGE))}>Fail by timeout</button>
      <button className="btn" onClick={() => { serverUp.current = true; }}>Bring the server back</button>
      <button className="btn" onClick={() => setSession(null)}>Sign out</button>
      <span data-testid="probes">{probes}</span>
      <button className="btn" onClick={() => window.dispatchEvent(new PromiseRejectionEvent("unhandledrejection", { promise: Promise.resolve(), reason: new Error("not a request") }))}>Fail elsewhere</button>
    </div>
  );
}

/**
 * The notice for a request failure no page handled: the reason once, with Reload, instead of a spinner that never ends.
 */
const meta: Meta<typeof Harness> = {
  title: "Hooks/useUnhandledRequestFailures",
  component: Harness,
  decorators: [withToast()],
  beforeEach: () => {
    // The test runner prints a window event the page listens for itself; these are the harness's own synthetic ones.
    const original = console.error;
    spyOn(console, "error").mockImplementation((...args: unknown[]) => {
      if (!(args[0] instanceof PromiseRejectionEvent && !args[0].isTrusted)) original(...args);
    });
  },
};
export default meta;

type Story = StoryObj<typeof Harness>;

export const ShowsTheReasonOnceWithReload: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(canvas.getByRole("button", { name: "Fail a read" }));
    await expect(await body.findByText("Internal Server Error")).toBeInTheDocument();
    await expect(body.getByText("Part of this page may not have loaded.")).toBeInTheDocument();
    await expect(body.getByRole("button", { name: "Reload" })).toBeInTheDocument();
    // The same failure again while the notice is shown is not stacked, however much later it comes.
    await new Promise((resolve) => setTimeout(resolve, 100));
    await userEvent.click(canvas.getByRole("button", { name: "Fail a read" }));
    await expect(body.getAllByText("Internal Server Error")).toHaveLength(1);
    // Once it is dismissed the same failure is shown again.
    await userEvent.click(body.getByRole("button", { name: "Dismiss notification" }));
    await waitFor(() => expect(body.queryByText("Internal Server Error")).not.toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "Fail a read" }));
    await expect(await body.findByText("Internal Server Error")).toBeInTheDocument();
  },
};

export const AValidationListIsNotReadAsASentence: Story = {
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Fail validation" }));
    await expect(await within(document.body).findByText("A request could not be completed.")).toBeInTheDocument();
    await expect(failureText(new ApiError(422, '[{"loc":[]}]'), "g")).toBe("g");
    await expect(failureText(new ApiError(404, "Not found."), "g")).toBe("Not found.");
    await expect(failureText(new ApiError(500, "  "), "g")).toBe("g");
  },
};

/** A refusal that ended the session, and a failure that is not a request, show nothing. */
export const ASessionEndAndOtherErrorsShowNothing: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "End the session" }));
    await userEvent.click(canvas.getByRole("button", { name: "Fail elsewhere" }));
    await expect(within(document.body).queryByRole("button", { name: "Reload" })).not.toBeInTheDocument();
  },
};

/** Many requests failing to reach the server, with different texts, are one notice. */
export const UnreachableIsOneNoticeWhateverFailed: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    for (const name of ["Fail to reach the server", "Fail by timeout", "Fail to reach the server", "Fail by timeout"]) {
      await userEvent.click(canvas.getByRole("button", { name }));
    }
    await expect(await body.findByText(NETWORK_FAILURE_MESSAGE)).toBeInTheDocument();
    await expect(body.getAllByRole("button", { name: "Dismiss notification" })).toHaveLength(1);
    await expect(body.queryByText(REQUEST_TIMEOUT_MESSAGE)).not.toBeInTheDocument();
  },
};

/** The notice goes when the server answers again, and a short notice says so. */
export const TheNoticeGoesWhenTheServerAnswers: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(canvas.getByRole("button", { name: "Fail to reach the server" }));
    await expect(await body.findByText(NETWORK_FAILURE_MESSAGE)).toBeInTheDocument();
    await waitFor(() => expect(Number(canvas.getByTestId("probes").textContent)).toBeGreaterThanOrEqual(2));
    // Still down: the notice stays.
    await expect(body.getByText(NETWORK_FAILURE_MESSAGE)).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Bring the server back" }));
    await expect(await body.findByText("The server is reachable again.")).toBeInTheDocument();
    await waitFor(() => expect(body.queryByText(NETWORK_FAILURE_MESSAGE)).not.toBeInTheDocument());
    await expect(body.getByRole("button", { name: "Reload" })).toBeInTheDocument();
    // The short notice times out by itself.
    await waitFor(() => expect(body.queryByText("The server is reachable again.")).not.toBeInTheDocument(), { timeout: 6000 });
  },
};

/** Dismissing the notice ends the watch: no more requests, and nothing announced when the server returns. */
export const DismissingTheNoticeStopsTheWatch: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(canvas.getByRole("button", { name: "Fail to reach the server" }));
    await userEvent.click(await body.findByRole("button", { name: "Dismiss notification" }));
    await waitFor(() => expect(body.queryByText(NETWORK_FAILURE_MESSAGE)).not.toBeInTheDocument());
    const probesAtDismissal = canvas.getByTestId("probes").textContent;
    await userEvent.click(canvas.getByRole("button", { name: "Bring the server back" }));
    await new Promise((resolve) => setTimeout(resolve, 200));
    await expect(canvas.getByTestId("probes")).toHaveTextContent(String(Number(probesAtDismissal)));
    await expect(body.queryByText("The server is reachable again.")).not.toBeInTheDocument();
  },
};

/** Signing out removes the notices raised for the session that ended, and the watch for the server. */
export const EndingTheSessionRemovesItsNotices: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(canvas.getByRole("button", { name: "Fail to reach the server" }));
    await userEvent.click(canvas.getByRole("button", { name: "Fail a read" }));
    await expect(await body.findByText("Internal Server Error")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(body.queryByText(NETWORK_FAILURE_MESSAGE)).not.toBeInTheDocument());
    await expect(body.queryByText("Internal Server Error")).not.toBeInTheDocument();
    const probes = canvas.getByTestId("probes").textContent;
    await new Promise((resolve) => setTimeout(resolve, 150));
    await expect(canvas.getByTestId("probes")).toHaveTextContent(String(Number(probes)));
  },
};
