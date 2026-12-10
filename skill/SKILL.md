---
name: building-with-viewflow
description: Use when building or changing a Django app with the Viewflow library — BPMN workflows (flow.Flow), CRUD viewsets, Site/Application navigation, django-fsm state transitions, jsonstore process data, Material forms, or dashboards. Loads Viewflow conventions and points to the full docs.
---

# Building with Viewflow

Viewflow is a Django package with ready-made components for BPMN workflows,
CRUD views, forms, and dashboards. It builds on normal Django models and views.

## How to use this skill

1. Read the docs before guessing an API. The docs are the source of truth.
   - `https://docs.viewflow.io/llms.txt` lists the sections.
   - `https://docs.viewflow.io/llms-full.txt` is the whole documentation in
     one file (about 200 KB). Search it for the class or method you need.
   - Fetch with your web-fetch tool. Plain `curl` or `wget` may be redirected
     away from the docs site.
2. Check the installed version: `pip show django-viewflow django-viewflow-pro`.
   If the project has only `django-viewflow`, do not use PRO-only features.
3. Follow the conventions below.

## Requirements

- Python 3.10+, Django 5.2+.
- Open source: `pip install django-viewflow`. PRO: `django-viewflow-pro`
  from the private package index that comes with the license.
- `INSTALLED_APPS`: add `"viewflow"`, and `"viewflow.workflow"` for workflows.

## Conventions

- A workflow is a `flow.Flow` subclass. Wire nodes with `this.<name>`
  (`from viewflow import this`). Nodes: `Start`, `View`, `Function`, `Handle`,
  `Job` (Celery), `If`, `Switch`, `Split`, `Join`, `End`.
- Store process data in `jsonstore` fields on a proxy `Process` model:
  `from viewflow import jsonstore`, `class Meta: proxy = True`. No migrations
  per field.
- Mount everything with `Site`/`Application` viewsets
  (`from viewflow.urls import Site, Application`). For workflows use
  `FlowAppViewset(MyFlow)`. Do not hand-write URL patterns for these views.
- Workflow permissions are `view_<model>` and `manage_<model>` on the process
  model. Executing tasks and canceling a process need `manage`. Restrict a
  task with `.Permission(...)` and assign it with `.Assign(...)`.
- State machines without the workflow engine use the `django-fsm` package
  (installed with Viewflow): `from django_fsm import State` for plain Python
  classes, `FSMField` and `@transition` for model fields. `viewflow.fsm` is
  only a compatibility alias.
- The `State` API sets the target state before the method body runs and
  restores the source state if the method raises. `FSMField` transitions change
  the instance in memory; call `save()` to persist.
- A transition permission is a query, not a gate: calling the method checks
  source and conditions, not the user. In the view, check
  `obj.publish.has_perm(user)` (`State`) or
  `has_transition_perm(obj.publish, user)` (`FSMField`) and raise
  `PermissionDenied`.
- Forms: arrange fields with `Layout`, `Row`, `Span` from `viewflow.forms`.

## PRO-only

`flow.Subprocess`, `flow.NSubprocess`, formsets and the other features the docs
mark **PRO-only**. Check the installed package before using them.

## Examples

`https://docs.viewflow.io/AGENTS.md` has a minimal flow, URL config, and FSM
example. https://github.com/viewflow/cookbook has complete sample projects.
