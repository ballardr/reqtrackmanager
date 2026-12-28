/**
 * Module: hooks/useBundleExport
 *
 * Exports a project or an organisation: `start` downloads a small export at once and queues a large one, and `runs` are
 * the caller's recent large exports, refreshed while one is waiting or being prepared and whenever one is queued,
 * cancelled or generated again. `opened` is the run whose dialog is shown (`RecentExports` draws both).
 */
import { useCallback, useEffect, useState } from "react";

import { api } from "../api/client";
import { type BundleScope, exportsApi } from "../api/exports";
import type { ReportRun } from "../api/reports";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { downloadBlob } from "../utils/download";
import { REPORT_RUN_QUEUED_EVENT } from "./useActiveReportRuns";
import { useLatest } from "./useLatest";

const POLL_MS = 4000;

/** The state `useBundleExport` returns. */
export interface BundleExportState {
  /** True while a request or a direct download is in progress. */
  busy: boolean;
  start: () => Promise<void>;
  runs: ReportRun[];
  opened: ReportRun | null;
  open: (run: ReportRun | null) => void;
}

/**
 * @param scope The project or organisation; null while the page is still loading it.
 * @returns The export state.
 */
export function useBundleExport(scope: BundleScope | null): BundleExportState {
  const strings = useStrings();
  const { showToast } = useToast();
  const [busy, setBusy] = useState(false);
  const [runs, setRuns] = useState<ReportRun[]>([]);
  const [opened, setOpened] = useState<ReportRun | null>(null);
  const [tick, setTick] = useState(0);
  const latestScope = useLatest(scope);
  const key = scope ? `${scope.kind}:${scope.id}` : null;
  const inProgress = runs.some((run) => run.status === "queued" || run.status === "running");
  const reload = useCallback(() => setTick((n) => n + 1), []);

  useEffect(() => {
    if (!key || !latestScope.current) return undefined;
    let cancelled = false;
    exportsApi
      .recent(latestScope.current)
      .then((next) => !cancelled && setRuns(next))
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [key, latestScope, tick]);

  useEffect(() => {
    if (!inProgress) return undefined;
    const timer = setInterval(reload, POLL_MS);
    return () => clearInterval(timer);
  }, [inProgress, reload]);

  useEffect(() => {
    window.addEventListener(REPORT_RUN_QUEUED_EVENT, reload);
    return () => window.removeEventListener(REPORT_RUN_QUEUED_EVENT, reload);
  }, [reload]);

  async function start() {
    if (!scope) return;
    setBusy(true);
    try {
      const { run, download_path } = await exportsApi.request(scope);
      if (run) {
        setOpened(run);
        window.dispatchEvent(new Event(REPORT_RUN_QUEUED_EVENT));
        return;
      }
      const blob = await api.getForBlob(download_path);
      downloadBlob(blob, `${scope.name.replace(/[\\/"\r\n\t]/g, "") || scope.kind}-export.zip`);
    } catch (err) {
      showToast(toErrorMessage(err, strings.bundleExport.failed), "error");
    } finally {
      setBusy(false);
    }
  }

  return { busy, start, runs, opened, open: setOpened };
}
