import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import cases from "./artefactCodeCases.json";
import { splitArtefactCode } from "./artefactCode";

/** The label reader behind the shared link lists, run on the vectors the backend test also runs. */
const meta: Meta = { title: "Components/artefactCode", render: () => <p>Pure helper; see the interactions.</p> };
export default meta;

type Story = StoryObj;

export const SharedVectorsAgreeWithTheBackendRule: Story = {
  play: async () => {
    for (const { label, code, title } of cases) {
      await expect({ label, ...splitArtefactCode(label) }).toEqual({ label, code, title });
    }
  },
};

/** A requirement's code has its component's and category's prefixes. A standard named in the same way is never split. */
export const ARequirementsCodeHasSeveralPrefixes: Story = {
  play: async () => {
    await expect(splitArtefactCode("AV-PERF-001 Acquire a position")).toEqual({ code: "AV-PERF-001", title: "Acquire a position" });
    await expect(splitArtefactCode("SUB1-IF-1000 Report status")).toEqual({ code: "SUB1-IF-1000", title: "Report status" });
    const clause = "ISO-IEC-27001 v2022 · A.5.15 Access control";
    await expect(splitArtefactCode(clause)).toEqual({ code: null, title: clause });
  },
};
