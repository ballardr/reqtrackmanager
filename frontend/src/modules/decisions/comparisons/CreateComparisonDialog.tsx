/**
 * Module: modules/decisions/comparisons/CreateComparisonDialog
 *
 * "New comparison" opened from another record's Links panel (`TierAModuleDefinition.linkedRecordCreators`): it loads the
 * project's comparison types and people, shows the form the list uses and reports the new record, which the panel then links.
 *
 * External dependencies: `ComparisonFormModal`, `useLinkedRecordSave`, `useProjectPeople`.
 */
import { useEffect, useState } from "react";

import { useAuth } from "../../../context/AuthContext";
import { useLinkedRecordSave } from "../../../hooks/useLinkedRecordSave";
import { useProjectPeople } from "../../../hooks/useProjectPeople";
import type { LinkedRecordCreatorProps } from "../../types";
import { createComparison, listComparisonTypes } from "./api";
import { ComparisonFormModal } from "./ComparisonFormModal";
import type { ComparisonTypeEntry } from "./types";

/**
 * @param projectId The project the comparison is created in.
 * @param onCreated Called with the new comparison's id.
 * @param onCancel Called when the dialog is dismissed without creating.
 */
export function CreateComparisonDialog({ projectId, onCreated, onCancel }: LinkedRecordCreatorProps) {
  const { user } = useAuth();
  const { error, save } = useLinkedRecordSave(projectId, "options_comparison", "Options comparison", onCreated);
  const { project, orgUsers } = useProjectPeople(projectId);
  const [types, setTypes] = useState<ComparisonTypeEntry[] | null>(null);

  useEffect(() => {
    let live = true;
    listComparisonTypes(projectId).then((rows) => { if (live) setTypes(rows); }).catch(() => { if (live) setTypes([]); });
    return () => { live = false; };
  }, [projectId]);

  if (types === null || project === null || orgUsers === null) return null;
  return (
    <ComparisonFormModal
      types={types} orgUsers={orgUsers} organizationId={project.organization_id} projectId={projectId} currentUserId={user?.id}
      error={error} onCancel={onCancel}
      onCreate={(values, quickLinks, tags) => void save(() => createComparison(projectId, values), quickLinks, tags)}
    />
  );
}
