/**
 * Module: hooks/useLoadOnChange
 *
 * Runs a page's `load` function when it mounts and whenever the listed values change: the "fetch this page's
 * data" effect, written once. `load` is read through `useLatest`, so it may close over any state without being a
 * dependency, and only `deps` decide when a reload happens. The caller's own `reload()` is unaffected. With
 * `intervalMs` it also reloads on a timer (polling); a timed reload that fails is dropped, so a background poll never
 * raises an unhandled failure notice (the next tick tries again), while the first load still reports its own failure.
 */
import { useEffect } from "react";

import { useLatest } from "./useLatest";

/**
 * @param load Starts the load; may return a promise (ignored on the first load, so it must handle its own errors).
 * @param deps Plain values (ids, filters, a sort state) whose change should trigger another load; compared by their JSON form.
 * @param options `intervalMs`: also reload every this many milliseconds while mounted.
 */
export function useLoadOnChange(load: () => unknown, deps: readonly unknown[], options: { intervalMs?: number } = {}): void {
  const latestLoad = useLatest(load);
  const key = JSON.stringify(deps);
  const { intervalMs } = options;
  useEffect(() => {
    void latestLoad.current();
    if (intervalMs === undefined) return;
    const timer = setInterval(() => {
      try {
        void Promise.resolve(latestLoad.current()).catch(() => undefined);
      } catch {
        // A load that throws before returning a promise is dropped the same way.
      }
    }, intervalMs);
    return () => clearInterval(timer);
  }, [key, latestLoad, intervalMs]);
}
