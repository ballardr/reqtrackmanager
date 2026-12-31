/**
 * Thin REST client wrapping fetch(): attaches the bearer token, resolves
 * the API base URL from the environment (I-A-01: loosely coupled to the
 * backend), and normalises error handling.
 */

import { localToday } from "../utils/localDate";
import { clearPrimedReads, registerCombinedRead, takePrimedRead, type CombinedRead } from "./primedReads";
import { publishRefusal, refusalOf, type Refusal } from "./refusal";
import { clearSessionCaches } from "./sessionCaches";

const BASE_URL =
  window.__ENV__?.VITE_API_BASE_URL ??
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ??
  "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  /** The response's `detail` when it was structured (an object), else `undefined`; a plain message is in `message`. */
  detail?: unknown;
  /** Set when this refusal ended the session: the person is being returned to sign-in, so nothing more is shown for it. */
  sessionEnded = false;
  /** The refused governance action this response carries (an approval, a status move, a baseline or a link), else `undefined`. */
  refusal?: Refusal;
  /** Whether the page's refusal notice took `refusal`, so a toast points to it instead of repeating it. */
  refusalShown = false;
  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

let authToken: string | null = null;
/** The token whose refusal has already been reported, so requests refused together end the session once even before the listener clears it. */
let endedSessionToken: string | null = null;

export function setAuthToken(token: string | null): void {
  authToken = token;
  endedSessionToken = null;
  dropKeptReads();
  if (token) {
    localStorage.setItem("reqtrack_token", token);
  } else {
    localStorage.removeItem("reqtrack_token");
    clearMediaToken();
    clearSessionCaches();
  }
}

/** The short-lived credential file URLs carry (see `fileUrl`); never the session token. */
let mediaToken: string | null = null;
let mediaRefreshTimer: ReturnType<typeof setTimeout> | undefined;
/** Renewed well inside the server's 15-minute lifetime so a URL built at any moment still has minutes left. */
const MEDIA_TOKEN_REFRESH_MS = 10 * 60 * 1000;

function clearMediaToken(): void {
  mediaToken = null;
  if (mediaRefreshTimer !== undefined) clearTimeout(mediaRefreshTimer);
  mediaRefreshTimer = undefined;
}

/**
 * Fetches the media token for the current session and schedules its renewal. Awaited before the signed-in
 * UI first renders (`AuthContext`), so no `<img>` is built with an empty credential. A failure leaves file
 * URLs without a token (they 401 until the next renewal) and never breaks the session itself.
 */
export async function ensureMediaToken(): Promise<void> {
  if (mediaRefreshTimer !== undefined) clearTimeout(mediaRefreshTimer);
  mediaRefreshTimer = undefined;
  if (!authToken) {
    mediaToken = null;
    return;
  }
  const sessionToken = authToken;
  try {
    const result = await request<{ token: string }>("/api/v1/auth/media-token", { method: "POST" });
    // A session that ended (or was replaced) while this was in flight is not given the old session's credential.
    if (authToken !== sessionToken) return;
    mediaToken = result.token;
  } catch {
    if (authToken !== sessionToken) return;
    mediaToken = null;
  }
  if (authToken) mediaRefreshTimer = setTimeout(() => void ensureMediaToken(), MEDIA_TOKEN_REFRESH_MS);
}

export function loadStoredToken(): string | null {
  authToken = localStorage.getItem("reqtrack_token");
  return authToken;
}

/**
 * Fired once when a request is refused because the session token is dead (expired, revoked or superseded by a
 * password change). `AuthContext` listens for this and clears the session at once, so the router returns the person
 * to the sign-in page instead of leaving stale UI up until a reload re-runs the mount-time `/auth/me` check.
 */
export const AUTH_UNAUTHORIZED_EVENT = "reqtrack:unauthorized";

/** The `code` of the body of a dead-token 401 (`app.deps.INVALID_TOKEN_CODE`). */
export const INVALID_TOKEN_CODE = "invalid_token";

/**
 * The ceiling an ordinary read (a GET, or a POST that only reads and is passed `READ_TIMEOUT_MS`) is given when the
 * caller names none: a response that never arrives would otherwise be a spinner that never ends. Generous on purpose
 * (a large list on a slow deployment); uploads, downloads, exports and report runs name their own limit or none.
 */
export const READ_TIMEOUT_MS = 120_000;

/** Header that asks a record's move endpoint to skip steps of its lifecycle; its value is the percent-encoded reason. */
export const LIFECYCLE_SKIP_HEADER = "X-Lifecycle-Skip-Reason";

/** The reason the next request carries (set and cleared synchronously by `withLifecycleSkip`). */
let pendingSkipReason: string | null = null;

/**
 * Runs `call`, which must issue its request before its first `await`, so that request asks the server to skip the
 * steps between the record's state and its target (`LIFECYCLE_SKIP_HEADER`). Every other request is untouched.
 *
 * @param reason Why the steps are skipped (the server requires it, at most 500 characters).
 * @param call Makes the record's own move request (for example `decisionsApi.approveDecision(...)`).
 * @returns The move's result.
 */
export function withLifecycleSkip<T>(reason: string, call: () => Promise<T>): Promise<T> {
  pendingSkipReason = reason;
  try {
    return call();
  } finally {
    pendingSkipReason = null;
  }
}

/** Message of the error raised when a request outlives its ceiling. */
export const REQUEST_TIMEOUT_MESSAGE = "The server is taking longer than expected to respond. Please try again.";

/** Message of the error raised when no response arrives at all (offline, refused, a proxy that is down). */
export const NETWORK_FAILURE_MESSAGE = "The server could not be reached. Check the connection and try again.";

/**
 * Whether a refused request means the session itself is over. The backend answers a missing, invalid, expired,
 * revoked or superseded token with `401` and `WWW-Authenticate: Bearer`, and puts `code: invalid_token` in the body;
 * either alone is enough, because a browser on another origin cannot read a header the server did not expose and a
 * proxy may remove one. An ordinary 401 (a wrong current password, a bad two-factor code) carries neither and never
 * ends a session.
 */
export function isDeadSessionResponse(status: number, wwwAuthenticate: string | null, body: unknown): boolean {
  if (status !== 401) return false;
  if (wwwAuthenticate) return true;
  return typeof body === "object" && body !== null && (body as { code?: unknown }).code === INVALID_TOKEN_CODE;
}

/** How long a reachability check waits for the server before it counts as unreachable. */
const REACHABILITY_TIMEOUT_MS = 5_000;

/**
 * Asks the server's health endpoint whether it is answering again. It carries no credentials and never raises, so it
 * is safe to repeat while the server is down.
 *
 * @returns True when the server answered with success; false when it did not answer in time, refused the connection
 * or reported itself unhealthy.
 */
export async function checkServerReachable(): Promise<boolean> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), REACHABILITY_TIMEOUT_MS);
  try {
    const response = await fetch(`${BASE_URL}/health`, { signal: controller.signal, cache: "no-store" });
    return response.ok;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}

/** Whether a request with these options is an ordinary read that gets the default ceiling. */
function isPlainRead(options: RequestInit): boolean {
  return (options.method ?? "GET").toUpperCase() === "GET";
}

/**
 * `timeoutMs` opts a call into an explicit ceiling (login uses this, see AuthContext.tsx, since a bcrypt verify under
 * concurrent login load can legitimately take longer than this app's other, cheap requests; see docs/decisions.md,
 * "bcrypt login cost under concurrent load"). Left out, a plain GET gets `READ_TIMEOUT_MS` and everything else waits
 * (an upload or an export may legitimately take minutes); `null` means no ceiling for a GET too (a file download).
 */
async function rawRequest(path: string, options: RequestInit = {}, timeoutMs?: number | null): Promise<Response> {
  const headers: Record<string, string> = { ...(options.headers as Record<string, string>), "X-Client-Date": localToday() };
  if (pendingSkipReason !== null) {
    headers[LIFECYCLE_SKIP_HEADER] = encodeURIComponent(pendingSkipReason);
    pendingSkipReason = null;
  }
  if (options.body && !(options.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
  }
  // The token this request is sent with: a refusal of it ends the session only while it is still the session's token,
  // so a late answer to a request of a session that already ended never signs out the one that replaced it.
  const sentToken = authToken;
  if (sentToken) {
    headers["Authorization"] = `Bearer ${sentToken}`;
  }

  const ceiling = timeoutMs === undefined ? (isPlainRead(options) ? READ_TIMEOUT_MS : undefined) : (timeoutMs ?? undefined);
  const controller = ceiling !== undefined ? new AbortController() : undefined;
  const timer = controller ? setTimeout(() => controller.abort(), ceiling) : undefined;
  let response: Response;
  try {
    response = await fetch(`${BASE_URL}${path}`, { ...options, headers, signal: controller?.signal ?? options.signal });
  } catch (err) {
    if (controller?.signal.aborted) throw new ApiError(0, REQUEST_TIMEOUT_MESSAGE);
    // A caller's own cancellation (a superseded search) is its own business and keeps its AbortError.
    if (err instanceof TypeError) throw new ApiError(0, NETWORK_FAILURE_MESSAGE);
    throw err;
  } finally {
    if (timer !== undefined) clearTimeout(timer);
  }
  if (!response.ok) {
    let message = response.statusText;
    let detail: unknown;
    let body: unknown;
    try {
      body = await response.json();
      const parsed = body as { detail?: unknown; message?: unknown };
      if (typeof parsed.detail === "string") message = parsed.detail;
      // A refused request body has a list of errors in `detail` and the same errors as sentences in `message`.
      else if (Array.isArray(parsed.detail) && typeof parsed.message === "string" && parsed.message) message = parsed.message;
      else message = JSON.stringify(parsed.detail ?? body);
      if (parsed.detail && typeof parsed.detail === "object" && !Array.isArray(parsed.detail)) {
        detail = parsed.detail;
        if (typeof (parsed.detail as { message?: unknown }).message === "string") message = (parsed.detail as { message: string }).message;
      }
    } catch {
      // response had no JSON body; fall back to statusText
    }
    // Checked after the body is read and against the live token: when several requests are refused together the first
    // ends the session (and clears the token), so the rest see a token that is no longer current and do nothing.
    const error = new ApiError(response.status, message, detail);
    const refusal = response.status === 409 ? refusalOf(detail) : null;
    if (refusal) {
      error.refusal = refusal;
      error.refusalShown = publishRefusal(refusal);
    }
    if (isDeadSessionResponse(response.status, response.headers.get("www-authenticate"), body) && sentToken !== null) {
      // A refusal of an earlier session's token (sent before the current sign-in) is not this session's to end.
      error.sessionEnded = true;
      if (sentToken === authToken && sentToken !== endedSessionToken) {
        endedSessionToken = sentToken;
        window.dispatchEvent(new Event(AUTH_UNAUTHORIZED_EVENT));
      }
    }
    throw error;
  }
  return response;
}

/** How long after a read starts an identical one shares its answer: long enough for the components of one screen to mount. */
const SHARED_READ_MS = 100;

/** Reads that have just started, by path. A write empties it when it starts and when it ends. */
const sharedReads = new Map<string, Promise<Response>>();

/**
 * Forgets every answer kept for a later read: the shared reads and the parts of combined reads, arrived or on their way.
 * Writes and session changes do this themselves; a listener told of a change by other means calls it before it reads again.
 */
export function dropKeptReads(): void {
  sharedReads.clear();
  clearPrimedReads();
}

/**
 * Sends a request, answering identical reads that start together with one round trip: several parts of a screen ask for
 * the same project, organisation or module list as they mount.
 *
 * A read never shares an answer requested before a write began or ended, before the session changed, or more than
 * `SHARED_READ_MS` earlier, so a refresh always sees what caused it. Each caller parses its own copy of the body.
 * A read that a page's combined read carries (`startCombinedRead`) is answered from it, under the same rule for writes.
 */
async function sharedRequest(path: string, options: RequestInit, timeoutMs?: number | null): Promise<Response> {
  if (!isPlainRead(options)) {
    dropKeptReads();
    try {
      return await rawRequest(path, options, timeoutMs);
    } finally {
      dropKeptReads();
    }
  }
  if (pendingSkipReason !== null || options.signal || timeoutMs !== undefined) return rawRequest(path, options, timeoutMs);
  let read = sharedReads.get(path);
  if (!read) {
    const kept = takePrimedRead(path);
    read = kept ? kept.then((answer) => answer ?? rawRequest(path, options, timeoutMs)) : rawRequest(path, options, timeoutMs);
    const started = read;
    sharedReads.set(path, started);
    setTimeout(() => {
      if (sharedReads.get(path) === started) sharedReads.delete(path);
    }, SHARED_READ_MS);
  }
  return (await read).clone();
}

async function request<T>(path: string, options: RequestInit = {}, timeoutMs?: number | null): Promise<T> {
  const response = await sharedRequest(path, options, timeoutMs);
  if (response.status === 204) {
    return undefined as T;
  }
  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    return (await response.json()) as T;
  }
  return (await response.blob()) as unknown as T;
}

/** A page of results from a `limit`/`offset`-paginated list endpoint (U-P-06).
 * `totalUnfiltered` is optional: only the requirements, change-requests and projects list endpoints send the
 * `X-Total-Unfiltered-Count` header it comes from; callers fall back to `total` (see `ResultCount`'s callers). */
export interface Page<T> {
  items: T[];
  total: number;
  totalUnfiltered?: number;
  /** Set when the server says the list was cut short (`X-Projects-Truncated`, the organisation Files list). */
  truncated?: boolean;
  /** Set by the project list: whether the caller administers an organisation, so the filter that adds projects they
   * are not a member of applies to them (`X-Can-Include-Unjoined`). */
  canIncludeUnjoined?: boolean;
}

async function requestPage<T>(path: string, options: RequestInit = {}, timeoutMs?: number): Promise<Page<T>> {
  const response = await sharedRequest(path, options, timeoutMs);
  const items = (await response.json()) as T[];
  const totalHeader = response.headers.get("x-total-count");
  const totalUnfilteredHeader = response.headers.get("x-total-unfiltered-count");
  return {
    items,
    total: totalHeader ? Number(totalHeader) : items.length,
    totalUnfiltered: totalUnfilteredHeader ? Number(totalUnfilteredHeader) : undefined,
    truncated: response.headers.get("x-projects-truncated") === "true" ? true : undefined,
    canIncludeUnjoined: response.headers.has("x-can-include-unjoined")
      ? response.headers.get("x-can-include-unjoined") === "true"
      : undefined,
  };
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  getPage: <T>(path: string) => requestPage<T>(path),
  /** A paginated read whose filters travel in a POST body, so text a person typed is in no URL a server logs. */
  postPage: <T>(path: string, body: unknown) => requestPage<T>(path, { method: "POST", body: JSON.stringify(body) }, READ_TIMEOUT_MS),
  /** `signal` lets the caller cancel the request (a superseded search); `timeoutMs` takes precedence when both are given. */
  post: <T>(path: string, body?: unknown, timeoutMs?: number, signal?: AbortSignal) =>
    request<T>(path, { method: "POST", body: body !== undefined ? JSON.stringify(body) : undefined, signal }, timeoutMs),
  put: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "PUT", body: body !== undefined ? JSON.stringify(body) : undefined }),
  patch: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "PATCH", body: body !== undefined ? JSON.stringify(body) : undefined }),
  delete: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "DELETE", body: body !== undefined ? JSON.stringify(body) : undefined }),
  postFile: <T>(path: string, file: File, fields?: Record<string, string>) => {
    const formData = new FormData();
    formData.append("file", file);
    for (const [key, value] of Object.entries(fields ?? {})) formData.append(key, value);
    return request<T>(path, { method: "POST", body: formData });
  },
  /** Posts JSON and returns the file in the response; a failed response throws the same `ApiError` (with its structured `detail`) as any other call. */
  postForBlob: async (path: string, body?: unknown): Promise<Blob> =>
    (await rawRequest(path, { method: "POST", body: body !== undefined ? JSON.stringify(body) : undefined })).blob(),
  /**
   * Posts JSON and returns the file as a `File` named as the server named it (its `Content-Disposition`), so a download
   * keeps the name the server's rules produced; a response with no name yields a plain `Blob`.
   */
  postForFile: async (path: string, body?: unknown): Promise<Blob> => {
    const response = await rawRequest(path, { method: "POST", body: body !== undefined ? JSON.stringify(body) : undefined });
    const blob = await response.blob();
    const name = dispositionFileName(response.headers.get("Content-Disposition"));
    return name ? new File([blob], name, { type: blob.type }) : blob;
  },
  /** Downloads a file (no ceiling: a large file may take minutes); a failed response throws the same `ApiError` (message and structured `detail`) as any other call. */
  getForBlob: async (path: string): Promise<Blob> => (await rawRequest(path, {}, null)).blob(),
};

/**
 * Starts a combined read: one request that answers the reads a page is about to make, which its components still make by
 * their own addresses. Call it before they do (a layout effect runs before the effects that load data).
 *
 * @param path The combined read's address.
 * @param expected The addresses it is expected to answer (`api/pageReads.ts`).
 */
export function startCombinedRead(path: string, expected: readonly string[]): void {
  registerCombinedRead(Promise.resolve().then(() => api.get<CombinedRead>(path)), expected);
}

/**
 * The file name the server chose in a `Content-Disposition` header (the RFC 5987 `filename*` form when present, else the
 * quoted `filename`), or `null` when there is none.
 */
export function dispositionFileName(header: string | null): string | null {
  if (!header) return null;
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (encoded) {
    try {
      return decodeURIComponent(encoded[1].trim());
    } catch {
      // A malformed escape: fall through to the plain form.
    }
  }
  return /filename="([^"]*)"/i.exec(header)?.[1] ?? null;
}

export function wsBaseUrl(): string {
  return BASE_URL.replace(/^http/, "ws");
}

/** Builds a viewable/downloadable URL for a stored file, e.g. for <img src>, which cannot send an Authorization
 * header, so a credential travels as a query parameter (backend/app/deps.py::get_current_user_header_or_query).
 * That credential is the short-lived media token (`ensureMediaToken`), never the session token: a URL is written
 * to server logs and browser history. */
export function fileUrl(fileId: string): string {
  return `${BASE_URL}/api/v1/files/${fileId}?token=${encodeURIComponent(mediaToken ?? "")}`;
}

export function getAuthToken(): string | null {
  return authToken;
}

/** Builds an absolute backend URL for endpoints the browser navigates to directly (full-page redirects) rather
 * than calls via fetch, e.g. the OIDC login entry point (E-U-01), which issues a 302 to the identity provider. */
export function apiUrl(path: string): string {
  return `${BASE_URL}${path}`;
}
