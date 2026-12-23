/**
 * Module: testing/timeBudget
 *
 * Cost guards for stories that must notice a computation growing faster than its input, without failing on a busy machine.
 * - A fixed wall-clock limit fails whenever the machine is loaded (parallel browser pages, a build in the background), so the
 *   guard compares the same computation on a small and a large input taken moments apart: load slows both alike and the ratio
 *   stays put, while a slower algorithm raises it.
 * - Each size is run several times and the fastest run is used, because a load spike rarely covers every run.
 * - A load spike that covers the longer runs of one round still leaves the next round untouched, so the measurement is
 *   repeated until a round is under the limit (up to `rounds`) and the lowest ratio is reported; a slower algorithm raises
 *   the ratio of every round.
 * Browser-only (`performance.now`); no dependencies.
 */

/**
 * Runs `run` `attempts` times and returns the fastest duration.
 *
 * @param run The computation to time.
 * @param attempts How many times to run it (default 3).
 * @returns The fastest duration in milliseconds.
 */
export function fastestMs(run: () => unknown, attempts = 3): number {
  let fastest = Infinity;
  for (let i = 0; i < attempts; i += 1) {
    const began = performance.now();
    run();
    fastest = Math.min(fastest, performance.now() - began);
  }
  return fastest;
}

/**
 * Compares the cost of a computation on a large input with its cost on a small one.
 *
 * @param small Runs the computation on the small input.
 * @param large Runs the computation on the large input.
 * @param options `attempts`: runs of each size per round (default 3). `rounds`: the most rounds measured (default 5).
 *   `limit`: the ratio under which the measurement stops early (default: every round is measured).
 * @returns The lowest round's fastest large duration divided by its fastest small duration, and both durations in milliseconds.
 */
export function growthRatio(
  small: () => unknown,
  large: () => unknown,
  options: { attempts?: number; rounds?: number; limit?: number } = {},
): { ratio: number; smallMs: number; largeMs: number } {
  const { attempts = 3, rounds = 5, limit = 0 } = options;
  let best = { ratio: Infinity, smallMs: 0, largeMs: 0 };
  for (let round = 0; round < rounds && best.ratio >= limit; round += 1) {
    const smallMs = fastestMs(small, attempts);
    const largeMs = fastestMs(large, attempts);
    const ratio = largeMs / Math.max(smallMs, 0.01);
    if (ratio < best.ratio) best = { ratio, smallMs, largeMs };
  }
  return best;
}
