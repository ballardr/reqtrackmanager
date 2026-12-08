/**
 * Module: modules/workflow_capture/bpmn-moddle.d
 *
 * The part of `bpmn-moddle` that `bpmnXml` uses; the package publishes types for its model but none for its reader and
 * writer.
 */
declare module "bpmn-moddle" {
  /** An element of the model tree. Properties are read and written through `get` and `set`, or directly. */
  export interface ModdleElement {
    $type: string;
    $parent?: ModdleElement;
    id?: string;
    name?: string;
    get<T = unknown>(name: string): T;
    set(name: string, value: unknown): void;
  }

  export class BpmnModdle {
    fromXML(xml: string): Promise<{ rootElement: ModdleElement; warnings: unknown[] }>;
    toXML(element: ModdleElement, options?: { format?: boolean }): Promise<{ xml: string }>;
    create(type: string, attributes?: Record<string, unknown>): ModdleElement;
  }
}
