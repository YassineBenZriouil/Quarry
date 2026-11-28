# ADR 0002 — Qt-free core library with a headless CLI

Status: accepted · 2026-11

## Context
The old script mixed OCR, file handling and UI in globals. We want testability, batch use
on servers/CI, and the option of other front-ends later (web, MCP tool, plugins).

## Decision
`quarry.core` is a pure library that never imports Qt. All behaviour is reachable through
`pipeline.run_job(JobSpec, on_progress, cancel)` and the module contracts in
`docs/architecture.md`. `quarry.cli` (console script `quarry`) and `quarry.ui` (GUI script
`quarry-gui`) are thin front-ends over the same core. The core is synchronous and
cooperatively cancellable; concurrency is the front-end's concern.

## Consequences
+ Core is unit-testable without a display; the CLI doubles as an integration-test harness.
+ Data model (`models.py`) is JSON-serializable, so results flow to the library, exporters
  and any future API unchanged.
− UI code must marshal progress across threads (signals) instead of calling the core
  "live"; long single-page operations can only be cancelled between steps.
