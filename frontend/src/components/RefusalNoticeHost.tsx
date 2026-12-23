/**
 * Module: components/RefusalNoticeHost
 *
 * Holds the one refusal notice of the page: it listens for the refusals the API client receives (`api/refusal.ts`) and
 * draws the latest in `RefusalNotice`, where `Layout` places it above the page's content. A new refusal replaces the
 * shown one; the notice goes when the person dismisses it or opens another page.
 *
 * Dependencies: `api/refusal`, `RefusalNotice`.
 */
import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";

import { subscribeRefusal, type Refusal } from "../api/refusal";
import { RefusalNotice } from "./RefusalNotice";

export function RefusalNoticeHost() {
  const [held, setHeld] = useState<{ refusal: Refusal; path: string } | null>(null);
  const { pathname } = useLocation();

  useEffect(() => subscribeRefusal((refusal) => setHeld({ refusal, path: pathname })), [pathname]);

  // A refusal belongs to the page it was made on: it is not drawn once the address has changed.
  return held && held.path === pathname ? <RefusalNotice refusal={held.refusal} onDismiss={() => setHeld(null)} /> : null;
}
