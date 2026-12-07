/**
 * Module: hooks/useUnhandledRequestFailures
 *
 * Says so when a request failed and nothing on the page handled it. A page that loads with `.then(setRows)` and no
 * catch would leave its spinner up when the request is refused, times out or never reaches the server; this shows the
 * reason once, with a Reload action. A failure a page handles never reaches this, and a refusal that ended the
 * session is not shown, because the person is already being taken to the sign-in page.
 *
 * Responsibilities:
 * - One notice per text while it is on screen, however many requests fail with it.
 * - A failure to reach the server (a network failure or a read that timed out) is one notice for all of them; while it
 *   is shown the server is probed at growing intervals, and the notice is replaced by a short "reachable again" one
 *   when it answers. Dismissing the notice ends the watch.
 * - Ending the session removes the notices raised for it.
 *
 * Mounted once, by `App`, inside the toast provider.
 */
import { useEffect, useRef } from "react";

import { ApiError, checkServerReachable } from "../api/client";
import { useToast } from "../context/ToastContext";
import { useStrings } from "../context/TerminologyContext";
import { watchForServer, type ServerWatch } from "../utils/serverRecovery";

/** Names the one notice for a server that cannot be reached, whatever request or text raised it. */
const UNREACHABLE_KEY = "server-unreachable";

/**
 * The text to show for a failure: the server's message when it is plain text, else a generic line (a validation
 * refusal carries a list that is not meant to be read as a sentence).
 *
 * @param error The failed request.
 * @param generic The line used when the message is not plain text.
 * @returns A one-line message.
 */
export function failureText(error: ApiError, generic: string): string {
  const message = error.message.trim();
  return message === "" || /^[[{]/.test(message) ? generic : message;
}

/** What a caller may replace (stories use fast timing and a fake probe). */
export interface UnhandledFailureOptions {
  /** Identifies the signed-in session; when it changes the notices raised for the previous one are removed. */
  sessionKey?: string | null;
  /** Asks whether the server answers; defaults to the health endpoint. */
  probe?: ServerWatch["probe"];
  /** Waits between probes; defaults to growing intervals. */
  probeDelaysMs?: readonly number[];
}

/**
 * Listens for requests that failed with no one handling them.
 *
 * Side effects: adds a `unhandledrejection` listener to the window for as long as the caller is mounted; shows an error
 * toast (staying until dismissed, with Reload) for each distinct failure, a single one for every failure to reach the
 * server, and probes the server while that one is shown.
 *
 * @param options Session identity and, for tests, the probe and its timing.
 */
export function useUnhandledRequestFailures(options: UnhandledFailureOptions = {}): void {
  const { sessionKey, probe = checkServerReachable, probeDelaysMs } = options;
  const { showToast, dismissToast } = useToast();
  const strings = useStrings();
  const raised = useRef(new Set<number>());
  const stopWatching = useRef<(() => void) | null>(null);

  useEffect(() => {
    const onRejection = (event: PromiseRejectionEvent) => {
      const reason: unknown = event.reason;
      if (!(reason instanceof ApiError) || reason.sessionEnded) return;
      const unreachable = reason.status === 0;
      const text = failureText(reason, strings.requestFailure.generic);
      const id = showToast(text, "error", {
        key: unreachable ? UNREACHABLE_KEY : text,
        details: [strings.requestFailure.incomplete],
        action: { label: strings.requestFailure.reload, onClick: () => window.location.reload() },
        onDismiss: () => {
          raised.current.delete(id);
          if (unreachable) {
            stopWatching.current?.();
            stopWatching.current = null;
          }
        },
      });
      raised.current.add(id);
      if (!unreachable || stopWatching.current) return;
      stopWatching.current = watchForServer({
        probe,
        delaysMs: probeDelaysMs,
        onReachable: () => {
          stopWatching.current = null;
          dismissToast(id);
          showToast(strings.requestFailure.reachableAgain, "success", {
            action: { label: strings.requestFailure.reload, onClick: () => window.location.reload() },
          });
        },
      });
    };
    window.addEventListener("unhandledrejection", onRejection);
    return () => window.removeEventListener("unhandledrejection", onRejection);
  }, [showToast, dismissToast, strings, probe, probeDelaysMs]);

  // A session's notices belong to it: when it ends (or another begins) they and the watch for the server go.
  useEffect(() => {
    const notices = raised.current;
    return () => {
      for (const id of [...notices]) dismissToast(id);
      stopWatching.current?.();
      stopWatching.current = null;
    };
  }, [sessionKey, dismissToast]);
}
