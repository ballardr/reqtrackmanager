import type { Meta, StoryObj } from "@storybook/react-vite";
import { useRef, useState } from "react";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { ToastProvider } from "../context/ToastContext";
import { buildUser, withAuth } from "../testing/storybook-helpers";
import { CollapsibleSection } from "./CollapsibleSection";
import { DetailCard } from "./DetailCard";
import { DisclosureRow } from "./DisclosureRow";
import { TextField } from "./FormFields";
import { HeadedSection } from "./HeadedSection";
import { Modal } from "./Modal";
import { Popover } from "./Popover";
import { SettingsForm } from "./SettingsForm";

const meta: Meta<typeof SettingsForm> = {
  title: "Components/SettingsForm",
  component: SettingsForm,
  decorators: [withAuth(buildUser()), (Story) => <ToastProvider><Story /></ToastProvider>],
};
export default meta;

type Story = StoryObj<typeof SettingsForm>;

function Harness({ fail, confirm, height }: { fail?: boolean; confirm?: boolean; height?: string }) {
  const [saved, setSaved] = useState("Original");
  const [value, setValue] = useState("Original");
  return (
    <SettingsForm
      dirty={value !== saved}
      successMessage="Settings saved."
      confirm={confirm ? { when: true, title: "Apply setting", message: "This affects every project.", confirmLabel: "Apply setting" } : undefined}
      onSave={async () => {
        if (fail) throw new Error("The server refused the change.");
        setSaved(value);
      }}
    >
      <TextField helpNotNeeded label="Title" value={value} onChange={setValue} />
      {height && <div style={{ height }}>The rest of a long list</div>}
    </SettingsForm>
  );
}

/** Save is unavailable until a field changes, then saves and confirms with a toast. */
export const SaveAfterChange: Story = {
  render: () => <Harness />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const save = canvas.getByRole("button", { name: "Save" });
    await expect(save).toBeDisabled();
    await userEvent.type(canvas.getByLabelText("Title"), " edited");
    await expect(save).toBeEnabled();
    await userEvent.click(save);
    await expect(await within(document.body).findByText("Settings saved.")).toBeInTheDocument();
    await expect(save).toBeDisabled();
  },
};

/** A failure is drawn beside Save and the fields keep their edits. */
export const FailureStaysBesideSave: Story = {
  render: () => <Harness fail />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.type(canvas.getByLabelText("Title"), " edited");
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await expect(await canvas.findByRole("alert")).toHaveTextContent("The server refused the change.");
    await expect(canvas.getByLabelText("Title")).toHaveValue("Original edited");
  },
};

/** A save with a wide effect asks first: cancelling saves nothing, confirming saves. */
export const AsksBeforeSaving: Story = {
  render: () => <Harness confirm />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const save = canvas.getByRole("button", { name: "Save" });
    await userEvent.type(canvas.getByLabelText("Title"), " edited");
    await userEvent.click(save);
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Apply setting" }));
    await userEvent.click(dialog.getByRole("button", { name: "Cancel" }));
    await expect(save).toBeEnabled();
    await userEvent.click(save);
    await userEvent.click(within(await within(document.body).findByRole("dialog", { name: "Apply setting" })).getByRole("button", { name: "Apply setting" }));
    await expect(await within(document.body).findByText("Settings saved.")).toBeInTheDocument();
    await expect(save).toBeDisabled();
  },
};

/** Save is in the heading row of the nearest heading, whichever component draws it, and there is only one while the group is short. */
export const SaveIsInTheHeadingRow: Story = {
  render: () => (
    <div className="stack">
      <HeadedSection title="Headed group"><Harness /></HeadedSection>
      <CollapsibleSection sectionKey="stories.settingsForm" collapsible={false} title="Card"><Harness /></CollapsibleSection>
      <DetailCard heading="Record details"><Harness /></DetailCard>
      <DisclosureRow title="Open row" collapsed={false} onToggle={() => {}}><Harness /></DisclosureRow>
    </div>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getAllByRole("button", { name: "Save" })).toHaveLength(4));
    const middle = (element: Element) => { const box = element.getBoundingClientRect(); return (box.top + box.bottom) / 2; };
    const saves = canvas.getAllByRole("button", { name: "Save" });
    const titles = ["Headed group", "Card", "Record details", "Open row"].map((text) => canvas.getByText(text));
    for (const [index, save] of saves.entries()) await expect(Math.abs(middle(save) - middle(titles[index]))).toBeLessThan(12);
    await userEvent.type(canvas.getAllByLabelText("Title")[0], " edited");
    await expect(saves[0]).toBeEnabled();
    await expect(saves[1]).toBeDisabled();
    await userEvent.keyboard("{Enter}");
    await expect(await within(document.body).findByText("Settings saved.")).toBeInTheDocument();
  },
};

/** A group taller than one and a half windows repeats Save beneath it, and a failure is drawn beside the Save that was pressed. */
export const ALongGroupHasASecondSaveBeneath: Story = {
  render: () => <HeadedSection title="Long group"><Harness fail height="160vh" /></HeadedSection>,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getAllByRole("button", { name: "Save" })).toHaveLength(2));
    const [top, foot] = canvas.getAllByRole("button", { name: "Save" });
    await userEvent.type(canvas.getByLabelText("Title"), " edited");
    await userEvent.click(foot);
    const list = canvas.getByText("The rest of a long list");
    const isBelow = async () => list.compareDocumentPosition(await canvas.findByRole("alert")) & Node.DOCUMENT_POSITION_FOLLOWING;
    await expect(await isBelow()).toBeTruthy();
    await userEvent.click(top);
    await waitFor(async () => expect(await isBelow()).toBeFalsy());
  },
};

/** A group a little taller than the window has no second Save. */
export const AGroupUnderTheThresholdHasOneSave: Story = {
  render: () => <HeadedSection title="Medium group"><Harness height="110vh" /></HeadedSection>,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("button", { name: "Save" })).toHaveLength(1));
  },
};

/** A card whose popover and dialog each hold a settings form. */
function Layers() {
  const anchor = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState<"popover" | "dialog" | null>(null);
  return (
    <HeadedSection title="Card behind">
      <div className="row">
        <button ref={anchor} className="btn" onClick={() => setOpen("popover")}>Open popover</button>
        <button className="btn" onClick={() => setOpen("dialog")}>Open dialog</button>
      </div>
      {open === "popover" && <Popover title="Popover form" anchorRef={anchor} onClose={() => setOpen(null)}><Harness /></Popover>}
      {open === "dialog" && <Modal title="Dialog form" onClose={() => setOpen(null)}><Harness /></Modal>}
    </HeadedSection>
  );
}

/** Save of a form in a popover or a dialog stays in it, never in the heading of the card behind. */
export const SaveStaysInItsLayer: Story = {
  render: () => <Layers />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    for (const [button, name] of [["Open popover", "Popover form"], ["Open dialog", "Dialog form"]]) {
      await userEvent.click(canvas.getByRole("button", { name: button }));
      const layer = within(await within(document.body).findByRole("dialog", { name }));
      await userEvent.type(layer.getByLabelText("Title"), " edited");
      await userEvent.click(layer.getByRole("button", { name: "Save" }));
      await waitFor(() => expect(layer.getByRole("button", { name: "Save" })).toBeDisabled());
      await userEvent.keyboard("{Escape}");
      await waitFor(() => expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument());
    }
  },
};
