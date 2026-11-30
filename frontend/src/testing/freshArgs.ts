/**
 * Module: testing/freshArgs
 *
 * Gives each story its own instance of a stateful fake held in a meta's `args`. `meta.args` is evaluated once per file,
 * so a fake that keeps what a story adds, renames or deletes would otherwise carry it into whichever story runs next,
 * and the file would pass only in one order.
 *
 * Use `args: { ...fakes.args }` with `beforeEach: fakes.beforeEach`. A story that passes its own value for a key keeps it.
 */

/**
 * @param factories One function per argument, each building a new fake.
 * @returns `args`, the initial instances for the meta, and `beforeEach`, which replaces each argument still holding
 *   an initial instance with a new one.
 */
export function freshArgs<F extends Record<string, () => unknown>>(factories: F) {
  const args = Object.fromEntries(Object.entries(factories).map(([key, build]) => [key, build()])) as {
    [K in keyof F]: ReturnType<F[K]>;
  };
  const initial: Record<string, unknown> = { ...args };
  return {
    args,
    beforeEach: (context: { args: object }) => {
      const current = context.args as Record<string, unknown>;
      for (const [key, build] of Object.entries(factories)) {
        if (current[key] === initial[key]) current[key] = build();
      }
    },
  };
}
