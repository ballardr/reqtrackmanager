---
name: frontend-ui
description: Use before adding or changing any frontend UI or UX in this repository (a page, form, table, dialog, tab, button, filter, story, or visible text under frontend/). Loads the binding UX style guide checklist and the patterns that apply.
---

# Frontend UI and UX

1. Read the "Checklist for new and changed UI" section of `docs/ux-style-guide.md`. Find it with `grep -n '^## ' docs/ux-style-guide.md` and read from its heading to "## Principles".
2. For each part of the change, read the "Pattern: ..." sections the checklist names. The file is large: read sections by line range, not the whole file.
3. Reuse the shared component a pattern names; extract one when an equivalent exists only as a page's own copy.
4. Before reporting, run the `scripts/check_*.py` scripts the applied rules name, and add Storybook and Playwright coverage.
5. Tell the user of any deliberate deviation, and consider whether the pattern needs updating.
