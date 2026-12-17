/**
 * Module: modules/workflow_capture/bpmnNotation.stories
 *
 * The browser applies the BPMN connection rules and sizes as the server does, checked against the cases the server's
 * tests also run (`bpmnCases.json`).
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import cases from "./bpmnCases.json";
import { BPMN_SIZES, linkProblem, type BpmnEndType } from "./bpmnNotation";
import type { FlowKind } from "./types";

const meta: Meta = { title: "Modules/WorkflowCapture/BpmnNotation" };
export default meta;

export const AppliesTheConnectionRulesAsTheServerDoes: StoryObj = {
  render: () => <p>{cases.rules.length} shared connection cases.</p>,
  play: async () => {
    for (const [kind, source, target, label, allowed, samePool] of cases.rules as [string, string, string, string, boolean, boolean?][]) {
      const problem = linkProblem(kind as FlowKind, source as BpmnEndType, target as BpmnEndType, label, samePool ?? true);
      await expect([kind, source, target, label, problem === null]).toEqual([kind, source, target, label, allowed]);
    }
  },
};

export const DrawsElementsAtTheServersSizes: StoryObj = {
  render: () => <p>{Object.keys(cases.sizes).length} element sizes.</p>,
  play: async () => {
    const found = Object.fromEntries(Object.entries(BPMN_SIZES).map(([type, size]) => [type, [size.width, size.height]]));
    await expect(found).toEqual(cases.sizes);
  },
};
