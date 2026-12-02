/**
 * Module: utils/lazyComponent
 *
 * Loads a component's code the first time it is drawn, so the first page load carries only what it shows.
 *
 * Responsibilities:
 * - Wrap a named export in `React.lazy` together with its own `Suspense` boundary, so no render site needs one.
 * - Replace a component whose code cannot be fetched with a stated failure instead of unmounting the application.
 *
 * Design decisions:
 * - A component that can draw nothing (an overview widget, a section of a record) passes `loading: () => null`, so the
 *   page does not move when it turns out to have nothing to show.
 * - Pages, module panels and dialogs go through here; a static import of one adds it to the first page load, whose
 *   chunks the build limits (`vite-plugins/bundleBudget`).
 * - A failed fetch is resolved, not thrown: the usual cause is a release that replaced the hashed files an open tab
 *   names, and only reloading the page fetches the new names.
 *
 * Dependencies: React, `Spinner`, `LoadFailure`.
 */
import { createElement, lazy, Suspense, type ComponentType, type ReactNode } from "react";

import { LoadFailure } from "../components/LoadFailure";
import { Spinner } from "../components/Spinner";

/** What is drawn in place of the component while its code is fetched, and when it cannot be. */
export interface LazyComponentOptions<P> {
  /** Drawn while the code loads; a spinner when omitted. Return `null` for a dialog or a component that can draw nothing. */
  loading?: (props: P) => ReactNode;
  /** Drawn when the code cannot be fetched; a message with a Reload button when omitted. */
  failed?: (props: P) => ReactNode;
}

/** The props of a function component; an empty object for one that takes none. */
type PropsOf<C> = C extends (props: infer P) => ReactNode ? (unknown extends P ? object : P) : never;

/**
 * A component whose code is fetched when it is first drawn.
 *
 * Args:
 *     load: Imports the file that exports the component.
 *     name: The export's name.
 *     options: Replacements for the loading and failure states.
 *
 * Returns:
 *     A component with the same props as the export.
 */
export function lazyComponent<K extends string, M extends Record<K, (props: never) => ReactNode>>(
  load: () => Promise<M>,
  name: K,
  options: LazyComponentOptions<PropsOf<M[K]>> = {},
): (props: PropsOf<M[K]>) => ReactNode {
  type Props = PropsOf<M[K]> & object;
  const { loading = () => createElement(Spinner), failed = () => createElement(LoadFailure) } = options;
  const Loaded = lazy(() =>
    load().then(
      (module) => ({ default: module[name] as unknown as ComponentType<Props> }),
      () => ({ default: failed as ComponentType<Props> }),
    ),
  );
  return function LazyComponent(props: PropsOf<M[K]>) {
    return createElement(Suspense, { fallback: loading(props) }, createElement(Loaded as ComponentType<Props>, props as Props));
  };
}
