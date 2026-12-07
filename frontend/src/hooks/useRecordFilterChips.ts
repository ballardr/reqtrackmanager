/**
 * Module: hooks/useRecordFilterChips
 *
 * The active-filter chips (`FilteredList`) for the two filters most record lists share: the tag, component, category,
 * external reference and module filters (`useTagFilter`) and the project scope (`useProjectScope`). One chip per kind of
 * filter, each clearing that kind.
 */
import { useStrings } from "../context/TerminologyContext";
import type { ActiveFilter } from "../components/FilteredList";
import type { ProjectScopeState } from "./useProjectScope";
import type { TagFilterState } from "./useTagFilter";

/**
 * @param tagFilter The list's tag filter, if it has one.
 * @param scope The list's project scope, if it has one.
 * @returns The chips for the filters that differ from their defaults, in the order of the filter fields.
 */
export function useRecordFilterChips(tagFilter?: TagFilterState, scope?: ProjectScopeState): ActiveFilter[] {
  const strings = useStrings();
  const text = strings.common;
  const chips: ActiveFilter[] = [];
  if (scope?.widened) {
    chips.push({
      key: "scope", label: `${strings.projectScope.label}: ${strings.projectScope.options[scope.scope]}`, onRemove: () => scope.setScope("this"),
    });
  }
  if (tagFilter) {
    if (tagFilter.tags.length > 0) chips.push({ key: "tags", label: text.chipTags(tagFilter.tags), onRemove: () => tagFilter.setTags([]) });
    if (tagFilter.components.length > 0) chips.push({ key: "components", label: text.chipComponents(tagFilter.components.length), onRemove: () => tagFilter.setComponents([]) });
    if (tagFilter.categories.length > 0) chips.push({ key: "categories", label: text.chipCategories(tagFilter.categories.length), onRemove: () => tagFilter.setCategories([]) });
    if (tagFilter.referenceSystems.length > 0 || tagFilter.referenceKey.trim() !== "") {
      chips.push({
        key: "references", label: text.chipReferences(tagFilter.referenceSystems, tagFilter.referenceKey.trim()),
        onRemove: () => { tagFilter.setReferenceSystems([]); tagFilter.setReferenceKey(""); },
      });
    }
    if (tagFilter.recordFilters.length > 0) chips.push({ key: "recordFilters", label: text.chipRecordFilters(tagFilter.recordFilters.length), onRemove: () => tagFilter.setRecordFilters([]) });
  }
  return chips;
}
