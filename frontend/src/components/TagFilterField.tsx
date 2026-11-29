/**
 * Module: components/TagFilterField
 *
 * The tag filter of a list's `FilterPanel`: a dropdown of the project's tags (tick any number) and, once two or more are
 * ticked, whether a record needs any or all of them. The list page owns the state (`useTagFilter`) and sends it to the
 * server. It also gives every list its component filter (`ComponentFilterField`) and external reference filter
 * (`ReferenceFilterField`), since all three narrow the same rows through one server filter; a page with its own
 * component filter (the requirements list) passes `components={false}`. The named filters modules offer every list
 * (`RecordFilterFields`, "Orphans only") follow them, for the list's record type.
 *
 * It lists the vocabulary the project offers; a tag still used by records but absent from the list is found by typing it
 * on the record. The tag filter renders nothing while the project has no tags (the others are still offered).
 */
import { useEffect, useState } from "react";

import type { RecordExtensionsApi } from "../api/recordExtensions";
import { recordTagsApi, type RecordTagsApi, type TagChipData } from "../api/tags";
import type { TagFilterState } from "../hooks/useTagFilter";
import { useStrings } from "../context/TerminologyContext";
import { ComponentFilterField } from "./ComponentFilterField";
import { FilterField } from "./FilterPanel";
import { FilterSelect } from "./FilterSelect";
import { MultiSelectDropdown } from "./MultiSelectDropdown";
import { RecordFilterFields } from "./RecordFilterFields";
import { ReferenceFilterField } from "./ReferenceFilterField";

/**
 * @param projectId The project whose tags are offered.
 * @param artefactType The listed record type, or every type of a list that shows several: names the module filters offered.
 * @param filter The list's tag filter state (`useTagFilter`).
 * @param api Injectable calls (stories pass a fake).
 * @param components Whether to offer the component filter too (default true).
 * @param extensionsApi Injectable calls of the module filters.
 */
export function TagFilterField({
  projectId, artefactType, filter, api = recordTagsApi, components = true, extensionsApi,
}: {
  projectId: string;
  artefactType: string | string[];
  filter: TagFilterState;
  api?: RecordTagsApi;
  components?: boolean;
  extensionsApi?: RecordExtensionsApi;
}) {
  const strings = useStrings();
  const [tags, setTags] = useState<TagChipData[]>([]);

  useEffect(() => {
    let active = true;
    api.vocabulary(projectId)
      .then((vocabulary) => active && setTags(vocabulary.tags))
      .catch(() => active && setTags([]));
    return () => {
      active = false;
    };
  }, [api, projectId]);

  const componentFilter = (
    <>
      {components && <ComponentFilterField projectId={projectId} filter={filter} />}
      <ReferenceFilterField projectId={projectId} filter={filter} />
      <RecordFilterFields projectId={projectId} artefactType={artefactType} filter={filter} api={extensionsApi} />
    </>
  );
  if (tags.length === 0) return componentFilter;
  const chosen = new Set(filter.tags.map((t) => t.toLowerCase()));
  return (
    <>
      <FilterField label={strings.tags.filter.label}>
        <MultiSelectDropdown
          triggerLabel={strings.tags.filter.label}
          emptyLabel={strings.tags.filter.choose}
          options={tags.map((tag) => {
            const checked = chosen.has(tag.name.toLowerCase());
            return {
              value: tag.id,
              label: tag.name,
              checked,
              optionLabel: tag.name,
              onToggle: () => filter.setTags(
                checked ? filter.tags.filter((t) => t.toLowerCase() !== tag.name.toLowerCase()) : [...filter.tags, tag.name],
              ),
            };
          })}
        />
      </FilterField>
      {filter.tags.length > 1 && (
        <FilterSelect
          label={strings.tags.filter.matchLabel}
          value={filter.mode}
          onChange={filter.setMode}
          options={[{ value: "any", label: strings.tags.filter.any }, { value: "all", label: strings.tags.filter.all }]}
        />
      )}
      {componentFilter}
    </>
  );
}
