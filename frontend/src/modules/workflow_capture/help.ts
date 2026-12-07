/**
 * Module: modules/workflow_capture/help
 *
 * The explanations behind the `(?)` buttons of the module's screens. A text about a closed list of values describes
 * every value, one per line.
 */
export const WORKFLOW_HELP = {
  perspective:
    "Current: how the work is done today.\nProposed: how it is suggested the work should be done.",
  status:
    "Draft: still being written.\nIn review: waiting for a decision.\nActive: agreed and in use.\nArchived: kept for the record and no longer used.",
  derivedFrom: "The workflow this one was drawn up from.",
  owner: "The person or group accountable for keeping this workflow accurate.",
  outline:
    "The steps of one diagram in order, with the lane each sits in and the connections between them. A written diagram is only this outline.",
} as const;
