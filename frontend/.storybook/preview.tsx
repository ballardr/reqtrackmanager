import type { Decorator, Preview } from "@storybook/react-vite";
import { useEffect } from "react";

import { ToastProvider } from "../src/context/ToastContext";
import { buttonChromeViolations } from "../src/testing/buttonChrome";
import { buttonHeightViolations } from "../src/testing/buttonHeights";
import { tableGroundViolations } from "../src/testing/tableGround";
import { formatFormViolations, formViolations } from "../src/testing/formConformance";
import { loadMarkdownEditors } from "../src/testing/lazyEditors";
import "../src/styles/theme.css";

/**
 * Applies the toolbar's selected theme (U-U-01) as the app does, through a `data-theme`
 * attribute on <html> read by src/styles/theme.css, so stories use the product palette.
 */
const withTheme: Decorator = (Story, context) => {
  const theme = context.globals.theme ?? "light";
  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);
  return (
    <div style={{ background: "var(--color-bg)", color: "var(--color-text)", padding: "1rem", minHeight: "100vh" }}>
      <Story />
    </div>
  );
};

/**
 * Every component that reports a mutation reads the shared Toast context, as it does under the real app
 * root, so no story has to wrap itself just to render. A story that needs its own provider still can.
 */
const withToasts: Decorator = (Story) => (
  <ToastProvider>
    <Story />
  </ToastProvider>
);

/**
 * A Markdown field opens in Visual by default (a per-person choice kept in `localStorage`); every story starts from
 * Write, and a story testing the Visual default or a remembered choice sets its own in its `beforeEach`, which runs
 * after this one.
 */
const MARKDOWN_VIEW_KEY = "reqtrack.markdownEditorView";

/** Browser storage keys that belong to Storybook and the test runner, not to the product. */
const RUNNER_KEY = /^(@storybook|storybook|sb-|__)/;

/**
 * Empties what the product keeps in the browser (a list's last address and scroll position, a remembered choice).
 * Stories share one origin, so without this a story reads what an earlier one left and passes or fails by order.
 */
function clearProductStorage(): void {
  for (const name of ["localStorage", "sessionStorage"] as const) {
    try {
      const storage = window[name];
      for (const key of Object.keys(storage)) {
        if (!RUNNER_KEY.test(key)) storage.removeItem(key);
      }
    } catch {
      // Blocked storage holds nothing to clear.
    }
  }
}

const preview: Preview = {
  // Every story starts with the Markdown editor code the product fetches on first use already loaded, so none waits on
  // that download inside its play function.
  loaders: [loadMarkdownEditors],
  beforeEach: () => {
    clearProductStorage();
    try {
      localStorage.setItem(MARKDOWN_VIEW_KEY, "write");
    } catch {
      // Blocked storage: the editor's own default applies.
    }
    return () => {
      try {
        localStorage.removeItem(MARKDOWN_VIEW_KEY);
      } catch {
        // Nothing to clean up.
      }
    };
  },
  // Every story is measured for the style guide's "Neighbours match" rule once its play function has finished, so a new
  // toolbar or row cannot mix button sizes unnoticed. A story that shows the defect on purpose sets
  // `parameters.buttonSizesMayDiffer` to the reason. Every open dialog form is read the same way (`formConformance.ts`);
  // a story that shows a form defect on purpose sets `parameters.formConformanceMayDiffer` to the reason.
  afterEach: ({ canvasElement, parameters }) => {
    const formProblems = parameters.formConformanceMayDiffer ? [] : formViolations();
    if (formProblems.length > 0) throw new Error(`A form breaks the style guide:\n${formatFormViolations(formProblems)}`);
    // Application chrome has no outline and an icon-only button no chevron ("Pattern: button chrome"); a story that shows
    // the defect on purpose sets `parameters.buttonChromeMayDiffer` to the reason.
    const chromeProblems = parameters.buttonChromeMayDiffer ? [] : buttonChromeViolations(canvasElement);
    if (chromeProblems.length > 0) throw new Error(`A control breaks the button chrome rule:\n${chromeProblems.join("\n")}`);
    // A table paints the card surface only on a card ("Pattern: table ground"); a story that shows the defect on purpose
    // sets `parameters.tableGroundMayDiffer` to the reason.
    const groundProblems = parameters.tableGroundMayDiffer ? [] : tableGroundViolations(canvasElement);
    if (groundProblems.length > 0) throw new Error(`A table paints the card surface off a card:\n${groundProblems.join("\n")}`);
    if (parameters.buttonSizesMayDiffer) return;
    const violations = buttonHeightViolations(canvasElement);
    if (violations.length > 0) throw new Error(`Neighbouring buttons differ in height:\n${violations.join("\n")}`);
  },
  parameters: {
    controls: {
      matchers: {
        color: /(background|color)$/i,
        date: /Date$/i,
      },
    },
    a11y: {
      // 'todo' - show a11y violations in the test UI only
      // 'error' - fail CI on a11y violations
      // 'off' - skip a11y checks entirely
      test: "todo",
    },
  },
  // A toolbar toggle (not just parameters) so switching light/dark while
  // browsing stories is one click, and so every story can be exercised in
  // both without writing two copies of it.
  globalTypes: {
    theme: {
      description: "Light/dark theme (U-U-01)",
      toolbar: {
        title: "Theme",
        icon: "circlehollow",
        items: [
          { value: "light", icon: "sun", title: "Light" },
          { value: "dark", icon: "moon", title: "Dark" },
        ],
        dynamicTitle: true,
      },
    },
  },
  initialGlobals: {
    theme: "light",
  },
  decorators: [withTheme, withToasts],
};

export default preview;
