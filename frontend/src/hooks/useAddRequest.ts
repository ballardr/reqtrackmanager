/**
 * Module: hooks/useAddRequest
 *
 * Reads the `add` address parameter a shortcut sets to ask a section to open its create dialog.
 *
 * Responsibilities: return the request a screen was opened with and remove it from the address, so going back or reloading
 * does not open the dialog again.
 *
 * Dependencies: `react-router-dom`.
 */
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

/** The address parameter a shortcut sets. */
export const ADD_PARAM = "add";

/** @returns What the address asked to add when the screen first drew, or an empty string. */
export function useAddRequest(): string {
  const [params, setParams] = useSearchParams();
  const [request] = useState(() => params.get(ADD_PARAM) ?? "");
  useEffect(() => {
    if (!params.has(ADD_PARAM)) return;
    setParams((current) => {
      const next = new URLSearchParams(current);
      next.delete(ADD_PARAM);
      return next;
    }, { replace: true });
  }, [params, setParams]);
  return request;
}
