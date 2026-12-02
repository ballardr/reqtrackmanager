"""
Module: modules.workflow_capture

The Workflow Capture module: documents how stakeholders use a system as written step outlines, BPMN 2.0 diagrams
and service blueprints, so each step can be linked to pain points, requirements and personas.

Responsibilities:
- `constants`: the module key, sub-component keys, role keys and permission atoms every other file shares.
- `module`: this module's `MODULE_DEFINITION` (registration, entitlement, roles and sub-components).

Design decisions: the module documents workflows and never executes them. Records, diagrams and their APIs are
registered with the shared mechanisms (links, codes, search, tags, bundles) in the files that add them, never
through an edit to a core file.

External dependencies: `app.modules.registry` (registration) and `app.services.permissions` (permission atoms);
no other module.
"""
