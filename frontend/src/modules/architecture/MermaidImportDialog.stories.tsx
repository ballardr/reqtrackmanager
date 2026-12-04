import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { MermaidFindingList } from "./MermaidImportDialog";
import { findingHeading, importSummary, splitFindings } from "./mermaidImportModel";
import type { MermaidImportFinding } from "./types";

const meta: Meta<typeof MermaidFindingList> = {
  title: "Modules/Architecture/MermaidImportDialog",
  component: MermaidFindingList,
};
export default meta;

type Story = StoryObj<typeof MermaidFindingList>;

const finding = (overrides: Partial<MermaidImportFinding> = {}): MermaidImportFinding => ({
  line: 3, kind: "unsupported", statement: "style A fill:#f00", message: "A style is not imported.", ...overrides,
});

/** One row per finding, with its source line, the reason and the statement. */
export const ListsEachFindingWithItsLine: Story = {
  render: () => <MermaidFindingList kind="unsupported" findings={[finding(), finding({ line: 9, statement: "click A call f()", message: "A click action is not imported." })]} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("list", { name: "2 statements not imported" })).toBeInTheDocument();
    await expect(canvas.getByText("Line 9: A click action is not imported.")).toBeInTheDocument();
    await expect(canvas.getByText("style A fill:#f00")).toBeInTheDocument();
  },
};

/** Long statements and an unbroken word wrap inside the list and never widen it. */
export const LongText: Story = {
  render: () => (
    <TextStress
      render={(long) => (
        <MermaidFindingList
          kind="unsupported"
          findings={[
            finding({ statement: stressText(long, "style A fill:#f00"), message: stressText(long, "A style is not imported.") }),
            finding({ line: 12, statement: stressText(long, "x", "word"), message: stressText(long, "Not imported.", "word") }),
          ]}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};

/** The summaries and headings read as sentences. */
export const WordingReadsAsSentences: Story = {
  render: () => <span />,
  play: async () => {
    await expect(importSummary({ counts: { element: 3, connection: 1 }, first_line: 12 })).toBe(
      "Added 3 elements and 1 connection to the text from line 12. Preview the changes to check them.",
    );
    await expect(importSummary({ counts: { state: 1, transition: 2, note: 1 }, first_line: 2 })).toContain("1 state and 2 transitions and 1 note");
    await expect(findingHeading(1, "unsupported")).toBe("1 statement not imported");
    await expect(findingHeading(2, "adjusted")).toBe("2 changes to what was written");
    await expect(splitFindings([finding(), finding({ kind: "adjusted" })]).adjusted).toHaveLength(1);
  },
};
