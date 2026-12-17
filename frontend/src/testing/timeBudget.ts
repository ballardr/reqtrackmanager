/**
 * Module: testing/timeBudget
 *
 * Cost guards for stories that must notice a computation growing faster than its input, without failing on a busy machine.
 * - A fixed wall-clock limit fails whenever the machine is loaded (parallel browser pages, a build in the background), so the
 *   guard compares the same computation on a small and a large input taken moments apart: load slows both alike and the ratio
 *   stays put, while a slower algorithm raises it.
 * - Each size is run several times and the fastest run is used, because a load spike rarely covers every run.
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
 * @param attempts How many times to run each (default 3).
 * @returns The fastest large duration divided by the fastest small duration, and both durations in milliseconds.
 */
export function growthRatio(small: () => unknown, large: () => unknown, attempts = 3): { ratio: number; smallMs: number; largeMs: number } {
  const smallMs = fastestMs(small, attempts);
  const largeMs = fastestMs(large, attempts);
  return { ratio: largeMs / Math.max(smallMs, 0.01), smallMs, largeMs };
}
