import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn } from "storybook/test";

import { FormActions } from "../components/FormActions";
import { RequiredMark } from "../components/FieldHelp";
import { TextField } from "../components/FormFields";
import { Modal } from "../components/Modal";
import { formViolations } from "./formConformance";

/**
 * The forms harness (`formConformance.ts`) runs after every story; these stories show it passing a long conforming form and
 * catching each defect it names, so a rule that stops firing fails here. A defect story sets `formConformanceMayDiffer`
 * because the defect is the point, and asserts the one rule it shows.
 */
const meta: Meta = { title: "Testing/FormConformance", parameters: { layout: "fullscreen" } };
export default meta;

type Story = StoryObj;

const rulesOf = () => formViolations().map((v) => v.message.match(/^\[([a-z-]+)\]/)?.[1]);

/** A form far taller than the window keeps Save in the pinned header and scrolls only its body. */
export const ALongFormKeepsSaveReachable: Story = {
  render: () => (
    <Modal title="Long form" onClose={fn()}>
      {Array.from({ length: 60 }, (_, i) => (
        <TextField key={i} helpNotNeeded label={`Field ${i + 1}`} value="" onChange={fn()} required={i === 0} />
      ))}
      <FormActions onCancel={fn()} onSave={fn()} />
    </Modal>
  ),
  play: async () => {
    await expect(formViolations()).toEqual([]);
    const body = document.querySelector<HTMLElement>(".dialog-body")!;
    await expect(body.scrollHeight).toBeGreaterThan(body.clientHeight);
  },
};

/** Save drawn at the foot, with nothing in the header, is the foot row the style guide replaced. */
export const AFootRowInsteadOfHeaderActions: Story = {
  parameters: { formConformanceMayDiffer: "shows the defect" },
  render: () => (
    <Modal title="Foot row" onClose={fn()}>
      <TextField helpNotNeeded label="Name" value="" onChange={fn()} />
      <button className="btn btn-primary">Save</button>
    </Modal>
  ),
  play: async () => {
    await expect(rulesOf()).toContain("header-actions");
  },
};

/** A second Save in the body, and a Cancel beside the close button, are two ways out. */
export const ASecondSaveAndACancel: Story = {
  parameters: { formConformanceMayDiffer: "shows the defect" },
  render: () => (
    <Modal title="Two saves" onClose={fn()}>
      <TextField helpNotNeeded label="Name" value="" onChange={fn()} />
      <FormActions onCancel={fn()} onSave={fn()} />
      <button className="btn btn-primary">Save</button>
      <button className="btn">Cancel</button>
    </Modal>
  ),
  play: async () => {
    const messages = formViolations().map((v) => v.message);
    await expect(messages.filter((m) => m.startsWith("[second-save]")).length).toBe(2);
  },
};

/** A star with no required control, a required control with no star and an unnamed field are each reported. */
export const AStarThatDisagreesWithItsControlAndAnUnnamedField: Story = {
  parameters: { formConformanceMayDiffer: "shows the defect" },
  render: () => (
    <Modal title="Marks" onClose={fn()}>
      <label className="stack"><span>Name<RequiredMark /></span><input className="input" /></label>
      <label className="stack"><span>Code</span><input className="input" required /></label>
      <input className="input" />
      <FormActions onCancel={fn()} onSave={fn()} />
    </Modal>
  ),
  play: async () => {
    const rules = rulesOf();
    await expect(rules.filter((r) => r === "required-mark").length).toBe(2);
    await expect(rules).toContain("control-name");
  },
};

/** A caption that says "(optional)" is reported: an unmarked field is already optional. */
export const AnOptionalCaption: Story = {
  parameters: { formConformanceMayDiffer: "shows the defect" },
  render: () => (
    <Modal title="Optional" onClose={fn()}>
      <TextField helpNotNeeded label="Nickname (optional)" value="" onChange={fn()} />
      <FormActions onCancel={fn()} onSave={fn()} />
    </Modal>
  ),
  play: async () => {
    await expect(rulesOf()).toContain("required-mark");
  },
};

/** Unbroken text that makes the body scroll sideways is reported. */
export const ASidewaysBody: Story = {
  parameters: { formConformanceMayDiffer: "shows the defect" },
  render: () => (
    <Modal title="Layout" onClose={fn()}>
      <div style={{ whiteSpace: "nowrap" }}>{"x".repeat(400)}</div>
      <FormActions onCancel={fn()} onSave={fn()} />
    </Modal>
  ),
  play: async () => {
    await expect(rulesOf()).toContain("body-overflow");
  },
};

/** A confirmation dialog states its short footer and is exempt from the header rules, but its field must still be named. */
export const AConfirmationFooterIsExemptButItsFieldIsStillNamed: Story = {
  parameters: { formConformanceMayDiffer: "shows the defect" },
  render: () => (
    <Modal title="Delete?" onClose={fn()}>
      <div data-form-conformance-ok="confirmation dialog: short footer">
        <input className="input" />
        <button className="btn btn-danger">Delete</button>
      </div>
    </Modal>
  ),
  play: async () => {
    await expect(rulesOf()).toEqual(["control-name"]);
  },
};
