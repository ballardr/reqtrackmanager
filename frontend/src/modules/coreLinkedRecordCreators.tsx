/**
 * Module: modules/coreLinkedRecordCreators
 *
 * The "Create new" dialogs of the core record types (requirement, action, change request) for the Links panel.
 * `modules/linkedRecordCreators` merges them with the modules' own (`TierAModuleDefinition.linkedRecordCreators`).
 * A renamable type's label is a terminology token, resolved where it is shown (`useCreatableRecordTypes`).
 * Each dialog loads on first use, so the shared Links panel does not pull three large forms into every page.
 */
import { createElement } from "react";

import { lazyComponent } from "../utils/lazyComponent";
import type { LinkedRecordCreator } from "./types";

const silently = { loading: () => null };
const CreateRequirementDialog = lazyComponent(() => import("../components/CreateRequirementDialog"), "CreateRequirementDialog", silently);
const CreateActionDialog = lazyComponent(() => import("../components/CreateActionDialog"), "CreateActionDialog", silently);
const CreateChangeRequestDialog = lazyComponent(() => import("../components/CreateChangeRequestDialog"), "CreateChangeRequestDialog", silently);

/** The core record types' creators, keyed by registered artefact type. */
export const CORE_LINKED_RECORD_CREATORS: Record<string, LinkedRecordCreator> = {
  requirement: { label: "{Requirement}", render: (props) => createElement(CreateRequirementDialog, props) },
  requirement_action: { label: "Action", render: (props) => createElement(CreateActionDialog, props) },
  change_request: { label: "{ChangeRequest}", render: (props) => createElement(CreateChangeRequestDialog, props) },
};
