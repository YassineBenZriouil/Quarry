# ADR 0006 — Local-first and private by default

Status: accepted · 2026-11

## Context
Scanned documents are often sensitive (IDs, invoices, medical records). Cloud OCR APIs are
accurate but send data off the machine.

## Decision
Quarry performs **no network access by default**: no telemetry, no update pings, no cloud
OCR, no implicit model downloads. Models ship in wheels (RapidOCR) or are installed by an
explicit user action into `settings.models_dir()`. Any future networked feature (model
download, update check, remote/VLM engine) must be opt-in, clearly labelled, and off by
default. Data stays in the user's platformdirs folders; deleting from the library deletes it.

## Consequences
+ Safe for sensitive documents and air-gapped machines; predictable behaviour.
− We forgo cloud OCR accuracy and must manage model files ourselves.
− Tests must never require network access.
