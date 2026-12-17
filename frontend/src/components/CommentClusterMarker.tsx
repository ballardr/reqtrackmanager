/**
 * Module: components/CommentClusterMarker
 *
 * The one round marker that stands for several comment threads whose pins would overlap on a canvas, and the list it
 * opens; nothing here knows what record the comments belong to.
 *
 * - Shows how many threads it holds; it is filled while any thread is open and outlined and muted when all are resolved,
 *   like a single pin.
 * - Activating it lists each thread (author, first words, resolved state) in the shared menu list; choosing a row closes
 *   the list and opens that thread. Zooming in separates the pins again.
 * - The marker is a real button named with its count, so the threads are reachable without a pointer.
 */
import { useRef, useState } from "react";

import { useStrings } from "../context/TerminologyContext";
import { markdownPlainText } from "../utils/markdownPlain";
import { ActionMenuList } from "./ActionMenu";
import { Popover } from "./Popover";

/** The most digits the marker shows; a larger count reads as `99+`. */
const COUNT_CAP = 99;

/** The first words of a thread shown on its row. */
const SNIPPET_LIMIT = 80;

/** One thread of a cluster, as the list shows it. */
export interface ClusterThread {
  id: string;
  author: string;
  /** The first comment's text (Markdown); the row shows its plain words. */
  body: string;
  resolved: boolean;
}

/**
 * @param threads The threads the marker stands for, in the order the list shows them.
 * @param onOpen Called with a thread's id when its row is chosen.
 */
export function CommentClusterMarker({ threads, onOpen }: { threads: ClusterThread[]; onOpen: (id: string) => void }) {
  const text = useStrings().canvasComments;
  const anchor = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const unresolved = threads.filter((t) => !t.resolved).length;
  const classes = ["comment-marker", "comment-marker-cluster", unresolved === 0 ? "comment-marker-resolved" : ""].filter(Boolean).join(" ");
  return (
    <>
      <button
        ref={anchor} type="button" className={classes} aria-haspopup="menu" aria-expanded={open}
        aria-label={text.clusterAria(threads.length, unresolved)}
        onClick={() => setOpen((o) => !o)}
      >
        <span aria-hidden="true">{threads.length > COUNT_CAP ? `${COUNT_CAP}+` : threads.length}</span>
      </button>
      {open && (
        <Popover anchorRef={anchor} onClose={() => setOpen(false)} title={text.clusterTitle} placement="side" menu fit>
          <ActionMenuList
            label={text.clusterTitle}
            onSelect={() => setOpen(false)}
            items={threads.map((t) => ({
              key: t.id,
              label: `${t.author}: ${markdownPlainText(t.body, { limit: SNIPPET_LIMIT })}`,
              hint: t.resolved ? text.resolved : undefined,
              onSelect: () => onOpen(t.id),
            }))}
          />
        </Popover>
      )}
    </>
  );
}
