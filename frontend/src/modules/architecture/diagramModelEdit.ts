/**
 * Module: modules/architecture/diagramModelEdit
 *
 * Applies a stored change to the diagram's model data in the browser, so the lines the editor resolves from it (`diagramLines`)
 * show the change before the server's own read of the model comes back.
 * - Display only: the next read of the model replaces the result, so a difference between this and the server's answer
 *   corrects itself and nothing here is stored or sent.
 * Dependencies: `types`.
 */
import type { ArchitectureConnection, ConnectionType, DiagramModel, ModelConnectionType } from "./types";

/** @param type A connection type of the project. @returns The same type in the shape the model lists. */
function modelTypeOf(type: ConnectionType): ModelConnectionType {
  return { id: type.id, name: type.name, directional: type.directional, line_style: type.line_style, color_light: type.color_light, color_dark: type.color_dark };
}

/**
 * @param model The model as last read.
 * @param connection A connection the server has just created.
 * @param type The connection's type, when the model does not list it yet.
 * @returns The model with the connection (and its type) added; the same model when the connection is already in it.
 */
export function modelWithConnection(model: DiagramModel, connection: ArchitectureConnection, type: ConnectionType | undefined): DiagramModel {
  if (model.connections.some((c) => c.id === connection.id)) return model;
  const listed = model.connection_types.some((t) => t.id === connection.connection_type_id);
  return {
    ...model,
    connections: [...model.connections, connection],
    connection_types: listed || !type ? model.connection_types : [...model.connection_types, modelTypeOf(type)],
  };
}
