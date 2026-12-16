/**
 * Module: modules/workflow_capture/commonStepTypes
 *
 * The step types the type chooser lists first for the workflow on the page, from the project's setting.
 *
 * Design decisions:
 * - A context, so the chooser in the outline, the New step dialog, the BPMN element editor and the Add step menu read one list
 *   without each caller handing it down; the workflow page provides it from the workflow it loaded.
 * - Without a provider (a story, a dialog drawn alone) the default list applies.
 */
import { createContext, useContext } from "react";

import { DEFAULT_COMMON_STEP_TYPES } from "./stepTypes";
import type { StepType } from "./types";

export const CommonStepTypesContext = createContext<readonly StepType[]>(DEFAULT_COMMON_STEP_TYPES);

/** @returns The step types listed first for the workflow on the page. */
export const useCommonStepTypes = (): readonly StepType[] => useContext(CommonStepTypesContext);
