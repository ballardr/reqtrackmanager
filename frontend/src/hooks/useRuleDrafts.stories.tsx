import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, within } from "storybook/test";

import { CheckboxField } from "../components/FormFields";
import { SettingsForm } from "../components/SettingsForm";
import { ToastProvider } from "../context/ToastContext";
import { storeNamed, useRuleDrafts } from "./useRuleDrafts";

const NAMES: Record<string, string> = { a: "Decision", b: "Risk", c: "Need" };

/** A table of three rules with one Save, whose second row the server refuses. */
function Rules() {
  const [stored, setStored] = useState(new Map([["a", false], ["b", false], ["c", false]]));
  const drafts = useRuleDrafts(stored);
  return (
    <SettingsForm
      dirty={drafts.changed.length > 0} successMessage="Rules saved."
      onSave={() => drafts.saveAll((key, value) => storeNamed(NAMES[key], async () => {
        if (key === "b") throw new Error("An approval is waiting.");
        setStored((current) => new Map(current).set(key, value));
      }))}
    >
      {Object.entries(NAMES).map(([key, name]) => (
        <CheckboxField key={key} helpNotNeeded label={name} checked={drafts.valueOf(key) ?? false} onChange={(next) => drafts.set(key, next)} />
      ))}
      <p>Stored: {[...stored].filter(([, on]) => on).map(([key]) => NAMES[key]).join(", ") || "none"}</p>
      <p>Waiting: {drafts.changed.map((key) => NAMES[key]).join(", ") || "none"}</p>
    </SettingsForm>
  );
}

/** The changes of a table of rules held until its one Save. */
const meta: Meta<typeof Rules> = {
  title: "Hooks/useRuleDrafts",
  component: Rules,
  decorators: [(Story) => <ToastProvider><Story /></ToastProvider>],
};
export default meta;

type Story = StoryObj<typeof Rules>;

/** A refused row is named; the row before it is stored, and it and the row after it stay to be saved again. */
export const ARefusedRowKeepsTheRest: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    for (const name of Object.values(NAMES)) await userEvent.click(canvas.getByRole("checkbox", { name }));
    await expect(canvas.getByText("Stored: none")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await expect(await canvas.findByRole("alert")).toHaveTextContent(/Risk.*An approval is waiting\./);
    await expect(canvas.getByText("Stored: Decision")).toBeInTheDocument();
    await expect(canvas.getByText("Waiting: Risk, Need")).toBeInTheDocument();
    await expect(canvas.getByRole("checkbox", { name: "Risk" })).toBeChecked();
  },
};

/** An edit undone to the stored value leaves nothing to save. */
export const AnUndoneEditIsNotAChange: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const risk = canvas.getByRole("checkbox", { name: "Risk" });
    await userEvent.click(risk);
    await expect(canvas.getByRole("button", { name: "Save" })).toBeEnabled();
    await userEvent.click(risk);
    await expect(canvas.getByRole("button", { name: "Save" })).toBeDisabled();
  },
};
