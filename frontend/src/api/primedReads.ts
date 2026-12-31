/**
 * Module: api/primedReads
 *
 * Answers a page's reads from one combined read. The server returns, in one response, the answers of the GET routes the
 * application shell or a record page always asks for (`backend/app/services/combined_reads.py`); the components keep
 * asking for what they need by its own address, and the client answers them from here.
 *
 * Responsibilities:
 * - Hold the parts of the combined reads a page started, by address, and hand each out as the `Response` its own request
 *   would have received.
 * - Make a request for an expected part wait for the combined read that carries it.
 *
 * Design decisions:
 * - Nothing depends on a part being here. A part the server left out (the person may not read it, or it failed), a failed
 *   combined read and an address nobody expected all answer `null`, and the client makes the ordinary request.
 * - A part is never older than `PRIMED_READ_MS`, and every part is dropped when a write starts or ends or the session
 *   changes, so a refresh always reads what caused it. A part marked `live` can change without the person doing anything,
 *   so it answers the requests that waited for it, or else the first one after it arrived, and no later one.
 * - It makes no request itself and imports no client, so the client can use it without an import cycle.
 */

/** One part of a combined read, as the server sends it. */
export interface CombinedReadPart {
  path: string;
  live: boolean;
  headers: Record<string, string>;
  body: unknown;
}

/** The body of a combined read. */
export interface CombinedRead {
  parts: CombinedReadPart[];
}

/** How long a part answers requests: long enough for a page's code and data to finish loading on a slow connection. */
export const PRIMED_READ_MS = 15_000;

interface Primed {
  /** Settles when the combined read has: the part, or null when it has none for this address. Never rejects. */
  part: Promise<CombinedReadPart | null>;
  /** When the part stops answering; unset while the combined read is under way. */
  until?: number;
}

const primed = new Map<string, Primed>();
/** Counts the times the parts were dropped, so a combined read requested before one of them adds nothing after it. */
let drops = 0;

/** Drops every part, and leaves those still on their way unused. */
export function clearPrimedReads(): void {
  drops += 1;
  primed.clear();
}

/**
 * Registers a combined read that has just been requested.
 *
 * @param read The request; a failure is treated as a read with no parts.
 * @param expected The addresses its parts are expected to answer; a request for one waits for `read`. A part under an
 *   address nobody could name in advance (the organisation of a project not read yet) answers once it has arrived.
 */
export function registerCombinedRead(read: Promise<CombinedRead>, expected: readonly string[]): void {
  const dropsAtStart = drops;
  const entries = new Map<string, Primed>();
  const arrived = read.then(
    (answer) => answer?.parts ?? [],
    () => [],
  ).then((list) => {
    const parts = new Map(list.map((part) => [part.path, part]));
    if (drops !== dropsAtStart) return parts;
    const until = Date.now() + PRIMED_READ_MS;
    for (const [path, entry] of entries) {
      if (primed.get(path) !== entry) continue;
      if (parts.has(path)) entry.until = until;
      else primed.delete(path);
    }
    for (const [path, part] of parts) {
      if (!entries.has(path)) primed.set(path, { part: Promise.resolve(part), until });
    }
    return parts;
  });
  for (const path of expected) {
    const entry: Primed = { part: arrived.then((parts) => parts.get(path) ?? null) };
    entries.set(path, entry);
    primed.set(path, entry);
  }
}

/**
 * The answer to a request for `path` from a combined read, or `null` at once when no combined read carries it: such a
 * request has to be sent in the same turn, with the session it was made in.
 *
 * @param path The request's address with its query, as the client was given it.
 * @returns The answer, which itself settles to `null` when the combined read turns out not to hold it.
 */
export function takePrimedRead(path: string): Promise<Response | null> | null {
  const entry = primed.get(path);
  if (!entry) return null;
  if (entry.until !== undefined && Date.now() > entry.until) {
    primed.delete(path);
    return null;
  }
  return answerFrom(path, entry);
}

/** Waits for a held part and answers with it, or with `null` when it is missing or was dropped meanwhile. */
async function answerFrom(path: string, entry: Primed): Promise<Response | null> {
  const dropsAtStart = drops;
  // An answer that is still on its way is as new to every request waiting for it as one of their own would be.
  const waited = entry.until === undefined;
  const part = await entry.part;
  // Dropped while it was on its way: the answer may predate the write that dropped it.
  if (!part || drops !== dropsAtStart || (!waited && primed.get(path) !== entry)) return null;
  if (part.live) primed.delete(path);
  return new Response(JSON.stringify(part.body), { status: 200, headers: { ...part.headers, "Content-Type": "application/json" } });
}
