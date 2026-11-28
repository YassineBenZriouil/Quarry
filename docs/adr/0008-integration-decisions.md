# ADR 0008: Integration decisions (corrections, rule removal, field templates, Classic)

Status: accepted (2026-11-28)

## Context

Closing the integration gaps between core, CLI and UI meant a few behaviours had to be
pinned down. They're recorded here so later agents don't undo them.

## Decisions

1. **User corrections are an overlay.** The viewer stores
   `Document.metadata["corrections"] = {"<page index>": "<full page text>"}`. The
   recognized geometry is never rewritten. `quarry.core.corrections` gives you the
   effective text (`page_text`, `document_text`, `classic_text`). These outputs use
   corrections: TXT (all presets; a corrected page has no layout, so `layout` prints the
   corrected text), Markdown (the corrected page body), JSON (it keeps the structure and
   adds `corrected_text` per page plus `text` and `corrected` per result), DOCX
   (paragraphs taken from the corrected text), CSV text rows and the XLSX Text sheet (one
   row per corrected line, block = paragraph, no confidence), `library show`, and the
   library FTS index (`pages.text` holds the effective text). Corrections are *not* used
   by: hOCR, the searchable PDF's invisible layer, table cells and entity/template
   extraction, all of which are tied to word boxes. A re-run replaces the corrections, and
   the viewer warns before it does.

2. **Rule removal only removes grids.** When `detect_tables` is on, OCR runs on
   `layout.remove_rules(image)` and table detection runs on the unmodified image. A
   horizontal rule is erased only if it crosses at least two vertical rules, and a
   vertical rule only if it crosses at least two horizontal ones. Pages without a ruled
   table come back unchanged, so glyph strokes (I/l/1, dashes, underlines) are left alone.
   Turning tables on must never change the text of a page that has no table (there is a
   regression test for this).

3. **Empty-OCR fallback.** If OCR on the enhanced image finds no text at all, the
   pipeline runs OCR once more on the page as ingested and adds a warning. This was added
   after a photographed receipt came back empty with the `auto` preset.

4. **Field templates from the CLI** go through `quarry extract`. A separate
   subcommand was not added. Usage:
   `quarry extract INPUTS --template fields.json [--fields-out PATH] [--fields-format csv|xlsx|json]`.
   The output is one row per document (`source, name, <fields…>, _missing`), written to
   `<-o dir>/fields.csv` by default. If you give `--template` without `-f`, only the
   fields file is written (the Classic default is skipped). With `--json-progress`, the
   summary includes `fields`. Core API: `export.write_template_rows(rows, path, fmt)`. In
   the UI, the Export dialog has an "Apply field template…" button.

5. **Classic `extracted_text.txt`.** Each entry is `--- {name} ---\n{text}\n\n`, where
   `{text}` ends in `\n`, the way `pytesseract.image_to_string` returned it. A multi-page
   input separates its pages with `\f`. The framing matches `legacy/extracted_text.sample.txt`
   byte for byte (there's a test for this). The recognized text itself can still differ
   from the old app because the preprocessing and engine settings are different. Files
   are listed in natural sort order, whereas `Main.py` used `os.listdir` order.

6. **Export options persist per format** in `Settings.extra["ui"]["export_options"]`.
   When a format choice comes with its own fixed options (for example Classic's
   `preset`), those override the user's values. Core-owned keys in `Settings.extra`,
   such as `allow_model_downloads`, live at the top level of `extra`, not under `"ui"`.
