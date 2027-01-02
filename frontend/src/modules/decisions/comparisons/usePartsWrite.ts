/**
 * Module: modules/decisions/comparisons/usePartsWrite
 *
 * One way to make a change to a part of a comparison: run it, say what happened, and have the page read the comparison again.
 *
 * Responsibilities: show the server's notices with the success message; show a refusal as a toast, or hand it to an open dialog;
 * tell a refusal that only asks a question from any other.
 *
 * External dependencies: `ToastContext`, `api/client`.
 */
import { useState } from "react";

import { ApiError } from "../../../api/client";
import { toErrorMessage, useToast } from "../../../context/ToastContext";
import type { PartsChanged } from "./partTypes";

/** What is said once a change was made, from its answer where that matters. */
type Message<T> = string | ((answer: T) => string);

/** What the server asks before it makes a change: its reason, and the field of the request that answers it. */
export interface PartsQuestion {
  field: string;
  text: string;
}

export interface PartsWrite {
  busy: boolean;
  /** The refusal of the last change made from a dialog. */
  error: string | null;
  /** What the server asks first, when the last change needs an answer. */
  question: PartsQuestion | null;
  /** Forgets the refusal and the question, when a dialog opens or closes. */
  clear: () => void;
  /** Makes a change from a control on the page; a refusal is a toast. Answers whether it was made. */
  run: <T extends PartsChanged>(action: () => Promise<T>, message: Message<T>) => Promise<boolean>;
  /** Makes a change from a dialog, which stays open with `error` or `question` when it is refused. */
  submit: <T extends PartsChanged>(action: () => Promise<T>, message: Message<T>) => Promise<boolean>;
}

/** @returns The field that answers a refusal which only asks first (`confirm_with`), or null for any other. */
function askedFor(err: unknown): string | null {
  const field = err instanceof ApiError ? (err.detail as { confirm_with?: unknown } | undefined)?.confirm_with : undefined;
  return typeof field === "string" ? field : null;
}

/** @param onChanged Called after every change, to read the comparison again. */
export function usePartsWrite(onChanged: () => void): PartsWrite {
  const { showToast } = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [question, setQuestion] = useState<PartsQuestion | null>(null);
  const clear = () => { setError(null); setQuestion(null); };

  async function make<T extends PartsChanged>(action: () => Promise<T>, message: Message<T>, refused: (err: unknown) => void): Promise<boolean> {
    setBusy(true);
    clear();
    try {
      const answer = await action();
      showToast(typeof message === "string" ? message : message(answer), "success", { details: answer.notices });
      onChanged();
      return true;
    } catch (err) {
      refused(err);
      return false;
    } finally {
      setBusy(false);
    }
  }

  const words = (err: unknown) => toErrorMessage(err, "Could not update this comparison.");
  return {
    busy, error, question, clear,
    run: (action, message) => make(action, message, (err) => showToast(words(err), "error")),
    submit: (action, message) => make(action, message, (err) => {
      const field = askedFor(err);
      if (field) setQuestion({ field, text: words(err) });
      else setError(words(err));
    }),
  };
}
