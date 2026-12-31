"""
Module: seeding

Shared support for the seed scripts (`scripts/seed_demo_data.py`, `scripts/seed_e2e_dataset.py`): the HTTP client, the
context that carries records from one step to the next, the phase runner, and the helpers more than one module's sample
data needs.

The scripts own the organisation, people, projects and requirements; each module contributes its sample data through
`ModuleDefinition.seed_hooks`, so adding or removing a module needs no edit to a script. Nothing here is imported by the
running application.
"""
