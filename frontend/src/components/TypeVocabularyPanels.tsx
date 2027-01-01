/**
 * Module: components/TypeVocabularyPanels
 *
 * The two-tier "type vocabulary" admin pair shared by every module artefact with a configurable type list (Pain Point
 * types, Persona types, Stakeholder types): an organisation tier (`OrgTypeVocabularyPanel`, a base list every project
 * sees) and a project tier (`ProjectTypeVocabularyPanel`, rename/reorder/disable of org types plus project-only
 * additions). A module's panel is a thin wrapper supplying its noun, description and API adapter.
 *
 * Both reuse `DefinitionList` for rename/add/delete and `ToggleSwitch` (via `renderExtra`) for the active flag. Delete
 * never offers `DefinitionList`'s reassign-on-409 flow: these backends block deletion of a type in use outright (one org
 * type can be referenced by many projects, so there is no single reassignment target), so a 409 is re-thrown as a plain
 * `Error` telling the admin to disable the type.
 *
 * Each tier puts a type at a position in one request. The project tier's order is the project's own and leaves the source of
 * a type as it is: only a name or a setting of the project's own marks it as overridden. Delete on a row backed by an organisation default hides it in this
 * project (Tier-1 confirm; the project's own override row is kept so existing records are unaffected) and "Add
 * organisation defaults" (`RestoreOrgDefaultsButton`) shows them again; delete on a project-only type deletes it, blocked
 * while in use.
 *
 * A module whose types carry an explanation (`withDefinition`, Pain Points) gets a second growing text field per row,
 * sent only when it changed, so renaming an organisation type in a project does not copy the organisation's definition
 * into that project as an override. A blank value clears.
 *
 * A module whose types carry a structured value of their own (a comparison type's template) adds a column with `columns`
 * and edits the value in its own dialog.
 *
 * The list's Add control is drawn in the heading row of the card the panel is in (`CollapsibleSection headingActions`), or in
 * the heading of the panel's own card where it stands on the page; the explanation of the list is the `help` of
 * that heading (the card passes the same text to its own), never a paragraph above the table. The project tier's Source
 * and Enabled, and the organisation tier's Active, are headed columns of their own (`DefinitionList extraColumns`).
 *
 * Gating is server-side (403 surfaces through `DefinitionList`'s error handling), so both panels render their controls
 * unconditionally. The `api` adapter must be a stable reference (a module-level constant), since a change of identity refetches.
 */
import { type ReactNode, useEffect, useState } from "react";

import { blockedError } from "../utils/blockedError";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { Badge } from "./Badge";
import { CollapsibleSection } from "./CollapsibleSection";
import { DefinitionList, type DefinitionListExtraColumn, type DefinitionListField } from "./DefinitionList";
import { useHasHeadingActions } from "./headingActionsContext";
import { RestoreOrgDefaultsButton, type HiddenDefinition } from "./RestoreOrgDefaultsButton";
import { Spinner } from "./Spinner";
import { ToggleSwitch } from "./ToggleSwitch";

/** One organisation-level type row. */
export interface OrgTypeRow {
  id: string;
  name: string;
  is_active: boolean;
  definition?: string | null;
  /** A link pattern with one `{key}` (an external system). */
  url_template?: string | null;
  /** The type's priority (a requirement type): lower is higher, null is unranked. */
  rank?: number | null;
  /** The kind a withdrawal reason carries (`superseded`, `retired`, `archived` or `revoked`). */
  kind?: string | null;
  /** The prefix the type's records are numbered with (a Strategy type); null for the record type's own prefix. */
  code_prefix?: string | null;
}

/** One row of a project's effective type list. */
export interface EffectiveTypeRow {
  id: string;
  name: string;
  display_order: number;
  is_enabled: boolean;
  source: "org" | "project_override" | "project_local";
  /** The text shown for the type: the project's own, else the organisation's. */
  definition?: string | null;
  /** The link pattern in effect here (an external system): the project's own, else the organisation's. */
  url_template?: string | null;
  rank?: number | null;
  kind?: string | null;
  /** The code prefix in effect here: the project's own, else the organisation's. */
  code_prefix?: string | null;
}

/** A value of the optional code prefix column: the prefix, or `null` to clear it. */
export interface CodePrefixValues {
  code_prefix?: string | null;
}

/** The org-tier calls a module supplies. `scopeId` is the organisation id. */
export interface OrgTypeVocabularyApi<T extends OrgTypeRow> {
  list(orgId: string): Promise<T[]>;
  create(orgId: string, name: string, text?: string, extras?: CodePrefixValues): Promise<unknown>;
  /** Puts a type at a position of the list; 1 is first. */
  move(orgId: string, typeId: string, position: number): Promise<unknown>;
  update(orgId: string, typeId: string, values: { name?: string; is_active?: boolean; definition?: string; url_template?: string | null; rank?: string | null; kind?: string | null } & CodePrefixValues): Promise<unknown>;
  delete(orgId: string, typeId: string): Promise<unknown>;
}

/** The project-tier calls a module supplies. */
export interface ProjectTypeVocabularyApi<T extends EffectiveTypeRow = EffectiveTypeRow> {
  list(projectId: string): Promise<T[]>;
  createLocal(projectId: string, name: string, displayOrder?: number, text?: string, extras?: CodePrefixValues): Promise<unknown>;
  override(
    projectId: string,
    typeRefId: string,
    values: {
      name?: string | null; display_order?: number | null; is_enabled?: boolean | null; definition?: string | null;
      url_template?: string | null; rank?: string | null; kind?: string | null;
    } & CodePrefixValues,
  ): Promise<unknown>;
  /** Puts a type at a position of this project's list (1 is first), without marking it as overridden. */
  move(projectId: string, typeRefId: string, position: number): Promise<unknown>;
  /** Deletes a project-only type, or hides an organisation default (any org-backed row's id). */
  delete(projectId: string, typeRefId: string): Promise<unknown>;
  listHidden(projectId: string): Promise<HiddenDefinition[]>;
  /** Shows hidden organisation defaults again: the given ids, or all when omitted. */
  restore(projectId: string, orgTypeIds?: string[]): Promise<unknown>;
}

/** A second text field a vocabulary's rows carry beside the name: a type's definition, or an external system's link pattern. */
export interface VocabularyTextField {
  key: "definition" | "url_template" | "rank" | "kind";
  label: string;
  placeholder: string;
  ariaLabel: string;
  multiline?: boolean;
  /** The column's grid track, for a short value such as a rank. */
  track?: string;
  /** Shown beside the caption as its `(?)` help. */
  help?: string;
  /** `"number"` for a whole-number value such as a rank. */
  inputType?: "text" | "number";
  /** The closed list a value is chosen from (a reason's kind): the field is a select, never typed. */
  options?: { value: string; label: string }[];
}

/** The growing "Definition" field a vocabulary opts into with `withDefinition`. */
function definitionTextField(noun: string, scope: string): VocabularyTextField {
  return {
    key: "definition",
    label: "Definition",
    help: "What belongs under this type. It is shown under the Type field of a record, so the right type is a quick choice.",
    placeholder: `${scope}${noun} type definition (what belongs under it)`,
    ariaLabel: `${scope}${noun} type definition`,
    multiline: true,
  };
}

/** The short "Code prefix" column a vocabulary opts into with `withCodePrefix`. */
function codePrefixColumn<T extends CodePrefixValues>(noun: string, scope: string): DefinitionListField<T> {
  return {
    key: "code_prefix",
    getValue: (item) => item.code_prefix ?? "",
    label: "Code prefix",
    placeholder: "e.g. FUT",
    ariaLabel: `${scope}${noun} type code prefix`,
    track: "minmax(7rem, 9rem)",
    optional: true,
    help: `The prefix that numbers the records of this type (FUT gives FUT-001). Leave it empty to use the ${noun}'s own prefix. A record keeps its code when its type changes.`,
  };
}

/** The values a row's code prefix input changed, as the API takes them: the prefix, or `null` when cleared. */
function changedPrefix(values: Record<string, string>, current: CodePrefixValues | undefined): CodePrefixValues {
  const next = (values.code_prefix ?? "").trim().toUpperCase();
  return next === (current?.code_prefix ?? "") ? {} : { code_prefix: next === "" ? null : next };
}

/** The `DefinitionList` column for a `VocabularyTextField`. */
function textFieldColumn<T extends { definition?: string | null; url_template?: string | null; rank?: number | null; kind?: string | null }>(field: VocabularyTextField): DefinitionListField<T> {
  return {
    key: field.key,
    getValue: (item) => String(item[field.key] ?? ""),
    label: field.label,
    placeholder: field.placeholder,
    ariaLabel: field.ariaLabel,
    track: field.track ?? (field.multiline ? "minmax(12rem, 2.5fr)" : "minmax(14rem, 2fr)"),
    multiline: field.multiline,
    optional: true,
    help: field.help,
    inputType: field.inputType,
    options: field.options,
  };
}

/**
 * The card a vocabulary list stands in: the one around it when that card's heading offers a place for the Add control, else
 * a headed card of its own with the help beside the title and the Add control on the right.
 *
 * @param noun The artefact's singular name ("Pain Point").
 * @param help What the list is made of and what a change affects, shown as the heading's `(?)`.
 * @param children The list (or its loading and failure states).
 */
function VocabularyFrame({ noun, help, children }: { noun: string; help?: string; children: ReactNode }) {
  const inCard = useHasHeadingActions();
  if (inCard) return <>{children}</>;
  return (
    <CollapsibleSection sectionKey={`types.${noun}`} title={`${noun} types`} help={help} collapsible={false} headingActions>
      {children}
    </CollapsibleSection>
  );
}

const SOURCE_LABEL: Record<EffectiveTypeRow["source"], string> = {
  org: "Org default",
  project_override: "Org default (overridden)",
  project_local: "Project only",
};

/** True for a row backed by an organisation default (shown as-is or overridden here), whose delete only hides it. */
function isOrgBacked(item: EffectiveTypeRow | undefined): boolean {
  return item !== undefined && item.source !== "project_local";
}

export function OrgTypeVocabularyPanel<T extends OrgTypeRow>({
  orgId,
  noun,
  help,
  api,
  withDefinition = false,
  textField,
  withCodePrefix = false,
  columns,
  inUseMessage = "This type is still used by at least one project. Disable it instead of deleting it.",
}: {
  orgId: string;
  /** Singular artefact name used in labels and toasts, e.g. "Pain Point". */
  noun: string;
  /** What the list is made of and what a change affects: the `(?)` of the list's heading. */
  help?: string;
  api: OrgTypeVocabularyApi<T>;
  /** Each type also has an optional definition. */
  withDefinition?: boolean;
  /** Each type also has this other optional text field (an external system's link pattern); wins over `withDefinition`. */
  textField?: VocabularyTextField;
  /** Each type also has an optional code prefix that numbers its records. */
  withCodePrefix?: boolean;
  /** Further columns of the module's own, before the switch, such as a button that opens a dialog for the type; `reload`
   * reads the list again after a change. */
  columns?: (reload: () => void) => DefinitionListExtraColumn<T>[];
  inUseMessage?: string;
}) {
  const extra = textField ?? (withDefinition ? definitionTextField(noun, "") : undefined);
  const { showToast } = useToast();
  const [items, setItems] = useState<T[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [refreshKey, setRefreshKey] = useState(0);
  const reload = () => setRefreshKey((k) => k + 1);

  useEffect(() => {
    let active = true;
    api
      .list(orgId)
      .then((list) => {
        if (!active) return;
        setItems(list);
        setLoadError(null);
      })
      .catch((err) => {
        if (active) setLoadError(toErrorMessage(err, `Could not load ${noun} types.`));
      });
    return () => {
      active = false;
    };
  }, [api, noun, orgId, refreshKey]);

  if (loadError) return <VocabularyFrame noun={noun} help={help}><div style={{ color: "var(--color-danger)" }}>{loadError}</div></VocabularyFrame>;
  if (items === null) return <VocabularyFrame noun={noun} help={help}><Spinner /></VocabularyFrame>;

  return (
    <VocabularyFrame noun={noun} help={help}>
      <DefinitionList<T>
        layout="grid"
        addInHeading
        items={items}
        fields={[
          { key: "name", getValue: (item) => item.name, label: "Name", placeholder: `${noun} type name`, ariaLabel: `${noun} type name`, track: "minmax(10rem, 1fr)" },
          ...(extra ? [textFieldColumn<T>(extra)] : []),
          ...(withCodePrefix ? [codePrefixColumn<T>(noun, "")] : []),
        ]}
        getReassignLabel={(item) => item.name}
        onMove={async (id, position) => {
          await api.move(orgId, id, position);
          reload();
        }}
        onRename={async (id, values) => {
          const current = items.find((i) => i.id === id);
          const changed = extra !== undefined && values[extra.key] !== String(current?.[extra.key] ?? "");
          await api.update(orgId, id, {
            name: values.name,
            ...(changed && extra ? { [extra.key]: extra.key === "url_template" ? values[extra.key] || null : values[extra.key] } : {}),
            ...(withCodePrefix ? changedPrefix(values, current) : {}),
          });
          reload();
        }}
        onAdd={async (values) => {
          await api.create(
            orgId, values.name, extra ? values[extra.key] || undefined : undefined,
            withCodePrefix ? { code_prefix: values.code_prefix?.trim().toUpperCase() || null } : undefined,
          );
          showToast(`${noun} type created.`);
          reload();
        }}
        onDelete={async (id) => {
          try {
            await api.delete(orgId, id);
          } catch (err) {
            throw blockedError(err, inUseMessage);
          }
          showToast(`${noun} type deleted.`);
          reload();
        }}
        deleteLabel={`Delete ${noun} type`}
        addLabel={`Add ${noun} type`}
        extraColumns={[...(columns?.(reload) ?? []), {
          key: "active", label: "Active",
          render: (item) => (
            <ToggleSwitch
              checked={item.is_active}
              label={`Active: ${item.name}`}
              onChange={async (next) => {
                try {
                  await api.update(orgId, item.id, { is_active: next });
                  reload();
                } catch (err) {
                  showToast(toErrorMessage(err, `Could not update this ${noun} type.`), "error");
                }
              }}
            />
          ),
        }]}
      />
    </VocabularyFrame>
  );
}

export function ProjectTypeVocabularyPanel<T extends EffectiveTypeRow = EffectiveTypeRow>({
  projectId,
  noun,
  help,
  api,
  withDefinition = false,
  textField,
  withCodePrefix = false,
  columns,
}: {
  projectId: string;
  /** Singular artefact name used in labels and toasts, e.g. "Pain Point". */
  noun: string;
  /** What the list is made of and what a change affects: the `(?)` of the list's heading. */
  help?: string;
  api: ProjectTypeVocabularyApi<T>;
  /** Each type also has an optional definition. */
  withDefinition?: boolean;
  /** Each type also has this other optional text field (an external system's link pattern); wins over `withDefinition`. */
  textField?: VocabularyTextField;
  /** Each type also has an optional code prefix that numbers its records. */
  withCodePrefix?: boolean;
  /** As `OrgTypeVocabularyPanel`'s `columns`. */
  columns?: (reload: () => void) => DefinitionListExtraColumn<T>[];
}) {
  const extra = textField ?? (withDefinition ? definitionTextField(noun, "Project ") : undefined);
  const { showToast } = useToast();
  const [items, setItems] = useState<T[] | null>(null);
  const [hidden, setHidden] = useState<HiddenDefinition[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [refreshKey, setRefreshKey] = useState(0);
  const reload = () => setRefreshKey((k) => k + 1);

  useEffect(() => {
    let active = true;
    Promise.all([api.list(projectId), api.listHidden(projectId)])
      .then(([list, hiddenRows]) => {
        if (!active) return;
        setItems([...list].sort((a, b) => a.display_order - b.display_order));
        setHidden(hiddenRows);
        setLoadError(null);
      })
      .catch((err) => {
        if (active) setLoadError(toErrorMessage(err, `Could not load this project's ${noun} types.`));
      });
    return () => {
      active = false;
    };
  }, [api, noun, projectId, refreshKey]);

  if (loadError) return <VocabularyFrame noun={noun} help={help}><div style={{ color: "var(--color-danger)" }}>{loadError}</div></VocabularyFrame>;
  if (items === null) return <VocabularyFrame noun={noun} help={help}><Spinner /></VocabularyFrame>;

  return (
    <VocabularyFrame noun={noun} help={help}>
      <DefinitionList<T>
        layout="grid"
        addInHeading
        items={items}
        fields={[
          { key: "name", getValue: (item) => item.name, label: "Name", placeholder: `Project ${noun} type name`, ariaLabel: `Project ${noun} type name`, track: "minmax(10rem, 1fr)" },
          ...(extra ? [textFieldColumn<T>(extra)] : []),
          ...(withCodePrefix ? [codePrefixColumn<T>(noun, "Project ")] : []),
        ]}
        getReassignLabel={(item) => item.name}
        onMove={async (id, position) => {
          await api.move(projectId, id, position);
          reload();
        }}
        onRename={async (id, values) => {
          const current = items.find((i) => i.id === id);
          const changed = extra !== undefined && values[extra.key] !== String(current?.[extra.key] ?? "");
          await api.override(projectId, id, {
            name: values.name,
            ...(changed && extra ? { [extra.key]: extra.key === "url_template" ? values[extra.key] || null : values[extra.key] } : {}),
            ...(withCodePrefix ? changedPrefix(values, current) : {}),
          });
          reload();
        }}
        onAdd={async (values) => {
          const nextOrder = items.length === 0 ? 0 : Math.max(...items.map((i) => i.display_order)) + 1;
          await api.createLocal(
            projectId, values.name, nextOrder, extra ? values[extra.key] || undefined : undefined,
            withCodePrefix ? { code_prefix: values.code_prefix?.trim().toUpperCase() || null } : undefined,
          );
          showToast(`Project ${noun} type created.`);
          reload();
        }}
        onDelete={async (id) => {
          const item = items.find((i) => i.id === id);
          try {
            await api.delete(projectId, id);
          } catch (err) {
            throw blockedError(err, `This type is still used by at least one ${noun} in this project. Disable it instead of deleting it.`);
          }
          showToast(isOrgBacked(item) ? `${noun} type hidden in this project.` : `Project ${noun} type deleted.`);
          reload();
        }}
        deleteLabel={`Delete ${noun} type`}
        getDeleteLabel={(item) => (isOrgBacked(item) ? `Hide ${noun} type in this project` : `Delete ${noun} type`)}
        confirmDelete={(item) =>
          isOrgBacked(item)
            ? {
                title: `Hide "${item.name}" in this project?`,
                message: `It is an organisation default. It will no longer be offered in this project, and ${noun}s that already use it keep it. Other projects are unaffected, and you can add it back with "Add organisation defaults".`,
                confirmLabel: "Hide",
              }
            : null
        }
        minItems={0}
        addLabel={`Add project-only ${noun} type`}
        extraColumns={[
          ...(columns?.(reload) ?? []),
          { key: "source", label: "Source", render: (item) => <Badge>{SOURCE_LABEL[item.source]}</Badge> },
          {
            key: "enabled", label: "Enabled",
            render: (item) => (
              <ToggleSwitch
                checked={item.is_enabled}
                label={`Enabled: ${item.name}`}
                onChange={async (next) => {
                  try {
                    await api.override(projectId, item.id, { is_enabled: next });
                    reload();
                  } catch (err) {
                    showToast(toErrorMessage(err, `Could not update this ${noun} type.`), "error");
                  }
                }}
              />
            ),
          },
        ]}
      />
      <div className="row">
        <RestoreOrgDefaultsButton
          hidden={hidden}
          noun={`${noun} types`}
          onRestore={async (ids) => {
            await api.restore(projectId, ids);
            showToast(ids.length === 1 ? "Organisation default added back." : `${ids.length} organisation defaults added back.`);
            reload();
          }}
        />
      </div>
    </VocabularyFrame>
  );
}
