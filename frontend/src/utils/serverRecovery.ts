/**
 * Module: utils/serverRecovery
 *
 * Watches for an unreachable server to answer again: asks a probe at growing intervals and reports once when it
 * succeeds. Pure timing logic, so the notice that uses it is the only place that knows about toasts.
 *
 * Design decisions: the interval grows to a ceiling, so a long outage costs a request every half minute rather than
 * every two seconds; the browser's `online` event asks at once, because a returning connection is the common case.
 */

/** Waits between probes; the last value repeats. */
export const RECOVERY_DELAYS_MS: readonly number[] = [2_000, 4_000, 8_000, 16_000, 30_000];

/** Options of {@link watchForServer}. */
export interface ServerWatch {
  /** Resolves true when the server answers; must not reject (a rejection counts as no answer). */
  probe: () => Promise<boolean>;
  /** Called once, when a probe succeeds; the watch has then ended. */
  onReachable: () => void;
  /** Waits between probes; defaults to {@link RECOVERY_DELAYS_MS}. */
  delaysMs?: readonly number[];
}

/**
 * Starts probing.
 *
 * Side effects: schedules timers and listens for the window's `online` event until it succeeds or is stopped.
 *
 * @param watch What to ask and who to tell.
 * @returns A function that ends the watch (safe to call more than once, and after it ended by itself).
 */
export function watchForServer({ probe, onReachable, delaysMs = RECOVERY_DELAYS_MS }: ServerWatch): () => void {
  let stopped = false;
  let attempt = 0;
  let inFlight = false;
  let timer: ReturnType<typeof setTimeout> | undefined;

  const stop = () => {
    stopped = true;
    if (timer !== undefined) clearTimeout(timer);
    window.removeEventListener("online", askNow);
  };

  const schedule = () => {
    if (stopped) return;
    const delay = delaysMs[Math.min(attempt, delaysMs.length - 1)] ?? 30_000;
    attempt += 1;
    timer = setTimeout(ask, delay);
  };

  async function ask(): Promise<void> {
    if (stopped || inFlight) return;
    inFlight = true;
    const answered = await probe().catch(() => false).finally(() => {
      inFlight = false;
    });
    if (stopped) return;
    if (answered) {
      stop();
      onReachable();
    } else {
      schedule();
    }
  }

  function askNow(): void {
    if (timer !== undefined) clearTimeout(timer);
    void ask();
  }

  window.addEventListener("online", askNow);
  schedule();
  return stop;
}
