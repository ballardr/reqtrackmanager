/**
 * Module: api/refusal
 *
 * The shape of a refused governance action (an approval, a status move, a baseline or a link) as the server returns it
 * (`services/refusal_detail.py`), and the one channel that carries it to the page: the API client publishes each refusal it
 * receives, and `RefusalNoticeHost` draws it, so every call site that makes such a request shows the same notice with no
 * code of its own.
 *
 * Responsibilities:
 * - `refusalOf`: reads a refusal out of an error response's `detail`, or `null` when the detail is not one.
 * - `publishRefusal`, `subscribeRefusal` and `subscribeDialogRefusal`: the channel. An open dialog takes a refusal before
 *   the page's host; a refusal published with neither mounted reports it, so the caller keeps its own message.
 */

/** What was refused. */
export type RefusalKind = "approval" | "move" | "baseline" | "link";

/** A record the person may open, as the notice links it. */
export interface RefusalRecord {
  artefact_type: string;
  artefact_id: string;
  type_label: string;
  label: string;
  status: string | null;
  project_id: string | null;
  organization_id: string | null;
  project_code: string | null;
  organization_code: string | null;
}

/** A record that stands in the way, with why. */
export interface RefusalBlocker extends RefusalRecord {
  reason: string;
}

/** One reason for the refusal. */
export interface RefusalFailure {
  check_key: string;
  check_name: string;
  artefact_type: string;
  artefact_id: string;
  code: string;
  message: string;
  /** The failing record when the person may open it. */
  record: RefusalRecord | null;
  blockers: RefusalBlocker[];
  /** Blocking records not named because the person may not open them. */
  hidden_blockers: number;
}

export interface Refusal {
  kind: RefusalKind;
  headline: string;
  message: string;
  failures: RefusalFailure[];
}

const KINDS: readonly string[] = ["approval", "move", "baseline", "link"];

/**
 * @param detail The `detail` of an error response (`ApiError.detail`).
 * @returns The refusal it carries, or `null` when it is not a refusal body.
 */
export function refusalOf(detail: unknown): Refusal | null {
  if (typeof detail !== "object" || detail === null) return null;
  const { kind, headline, message, failures } = detail as Partial<Refusal>;
  if (typeof kind !== "string" || !KINDS.includes(kind) || typeof message !== "string" || !Array.isArray(failures)) return null;
  return { kind: kind as RefusalKind, headline: typeof headline === "string" ? headline : message, message, failures };
}

type Listener = (refusal: Refusal) => void;
const listeners = new Set<Listener>();
const dialogs: Listener[] = [];

/**
 * Gives a refusal to the topmost open dialog, else to the mounted host. A refusal made inside a dialog is drawn in it,
 * where the person is working and the page's notice would be covered.
 *
 * @returns Whether a dialog or the host took it (the notice is on screen), so the caller can leave the detail to the notice.
 */
export function publishRefusal(refusal: Refusal): boolean {
  const dialog = dialogs[dialogs.length - 1];
  if (dialog) {
    dialog(refusal);
    return true;
  }
  listeners.forEach((listener) => listener(refusal));
  return listeners.size > 0;
}

/** @returns A function that stops listening. */
export function subscribeRefusal(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/**
 * Makes a dialog the place refusals are drawn while it is open (the latest-opened dialog wins).
 *
 * @returns A function that stops listening.
 */
export function subscribeDialogRefusal(listener: Listener): () => void {
  dialogs.push(listener);
  return () => {
    const at = dialogs.lastIndexOf(listener);
    if (at >= 0) dialogs.splice(at, 1);
  };
}
