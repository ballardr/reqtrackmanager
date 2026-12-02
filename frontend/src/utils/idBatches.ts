/**
 * Module: utils/idBatches
 *
 * Splits a read that names many records into several requests.
 *
 * Design decisions:
 * - 100 ids per request: each id adds about 47 characters to the request line, and a reverse proxy with default
 *   settings refuses a line over 8 KB (nginx answers 414), so a list of a few hundred rows named in one request fails
 *   behind a proxy while working without one.
 * - At most four requests at a time, so a list of thousands of rows does not crowd out the page's other requests.
 */

/** The most record ids one request names. */
export const IDS_PER_REQUEST = 100;
const REQUESTS_AT_ONCE = 4;

/**
 * Asks about `ids` in batches.
 *
 * @param ids The records.
 * @param ask Reads one batch of at most `IDS_PER_REQUEST` ids.
 * @returns The answers in batch order; empty (and nothing asked) for no ids.
 * @throws Whatever `ask` throws, for the first batch that fails.
 */
export async function inIdBatches<T>(ids: readonly string[], ask: (batch: string[]) => Promise<T>): Promise<T[]> {
  const batches: string[][] = [];
  for (let start = 0; start < ids.length; start += IDS_PER_REQUEST) batches.push(ids.slice(start, start + IDS_PER_REQUEST));
  const answers = new Array<T>(batches.length);
  let next = 0;
  const worker = async () => {
    while (next < batches.length) {
      const index = next++;
      answers[index] = await ask(batches[index]);
    }
  };
  await Promise.all(Array.from({ length: Math.min(REQUESTS_AT_ONCE, batches.length) }, worker));
  return answers;
}
