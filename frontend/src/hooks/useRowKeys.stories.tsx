/**
 * Module: hooks/useRowKeys.stories
 *
 * Stories for the keys of a list whose items have no id: a row keeps its key when it moves, a removed row takes its key
 * with it, and an added row never reuses one.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, within } from "storybook/test";

import { moveItem } from "../components/reorderSlots";
import { useRowKeys } from "./useRowKeys";

/** A list of plain words with its keys written beside them. */
function Demo() {
  const [items, setItems] = useState(["a", "b", "c"]);
  const { keys, moved, removed } = useRowKeys(items.length);
  return (
    <>
      <p data-testid="keys">{items.map((item, i) => `${item}=${keys[i]}`).join(" ")}</p>
      <button type="button" className="btn" onClick={() => { moved(0, 2); setItems(moveItem(items, 0, 2)); }}>Move first to last</button>
      <button type="button" className="btn" onClick={() => { removed(0); setItems(items.slice(1)); }}>Remove first</button>
      <button type="button" className="btn" onClick={() => setItems([...items, `n${items.length}`])}>Add</button>
    </>
  );
}

const meta: Meta<typeof Demo> = { title: "Hooks/useRowKeys", component: Demo };
export default meta;

type Story = StoryObj<typeof Demo>;

export const KeysFollowTheirItems: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const press = (name: string) => userEvent.click(canvas.getByRole("button", { name }));
    const keys = () => canvas.getByTestId("keys").textContent;
    await expect(keys()).toBe("a=row-0 b=row-1 c=row-2");
    await press("Move first to last");
    await expect(keys()).toBe("b=row-1 c=row-2 a=row-0");
    await press("Remove first");
    await expect(keys()).toBe("c=row-2 a=row-0");
    await press("Add");
    await expect(keys()).toBe("c=row-2 a=row-0 n2=row-3");
  },
};
