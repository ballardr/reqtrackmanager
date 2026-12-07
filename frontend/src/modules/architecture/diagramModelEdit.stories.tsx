import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { buildConnection, buildDiagramModel } from "./architectureFixtures";
import { modelWithConnection } from "./diagramModelEdit";
import type { ConnectionType } from "./types";

/** A project connection type the model may not list yet. */
const NEW_TYPE = {
  id: "ct-new", name: "Event", directional: true, line_style: "dashed", color_light: "#112233", color_dark: "#aabbcc",
} as unknown as ConnectionType;

function Host() {
  return null;
}

const meta: Meta<typeof Host> = { title: "Architecture/diagramModelEdit", component: Host };
export default meta;
type Story = StoryObj<typeof meta>;

/** The created connection is added to the model, which lists its type when it did not before. */
export const AddsTheConnectionAndItsType: Story = {
  play: async () => {
    const model = buildDiagramModel();
    const created = buildConnection({ id: "con-new", connection_type_id: NEW_TYPE.id });
    const next = modelWithConnection(model, created, NEW_TYPE);
    await expect(next.connections.map((c) => c.id)).toEqual([...model.connections.map((c) => c.id), "con-new"]);
    await expect(next.connection_types.find((t) => t.id === NEW_TYPE.id)).toEqual({
      id: "ct-new", name: "Event", directional: true, line_style: "dashed", color_light: "#112233", color_dark: "#aabbcc",
    });
    await expect(model.connections.some((c) => c.id === "con-new")).toBe(false);
  },
};

/** A connection the model already holds changes nothing, and a type already listed is not listed twice. */
export const LeavesAHeldConnectionAndListedTypeAlone: Story = {
  play: async () => {
    const model = buildDiagramModel();
    const held = model.connections[0];
    await expect(modelWithConnection(model, held, undefined)).toBe(model);
    const created = buildConnection({ id: "con-new", connection_type_id: model.connection_types[0].id });
    const next = modelWithConnection(model, created, undefined);
    await expect(next.connection_types).toHaveLength(model.connection_types.length);
  },
};
