<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/brand/quarry-lockup-dark.svg">
  <img src="assets/brand/quarry-lockup.svg" alt="Quarry" width="260">
</picture>

### Get the text out.

Text, tables and data from any image or PDF, on your own machine.

![Windows 10/11](https://img.shields.io/badge/Windows-10%20%7C%2011-1d1d1f?style=flat-square)
![macOS 14+](https://img.shields.io/badge/macOS-14%2B%20(Apple%20silicon%20%26%20Intel)-1d1d1f?style=flat-square)
![Python 3.12](https://img.shields.io/badge/Python-3.12-1d1d1f?style=flat-square)
![Qt 6 / PySide6](https://img.shields.io/badge/UI-PySide6%20(Qt%206)-1d1d1f?style=flat-square)
![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-8a8a8a?style=flat-square)

[Download](#download) ·
[Features](#features) ·
[Install](#install) ·
[Quick start](#quick-start) ·
[CLI](#command-line-reference) ·
[Exports](#export-formats) ·
[Shortcuts](#keyboard-shortcuts) ·
[Languages](#languages) ·
[Architecture](#architecture) ·
[Development](#development) ·
[Roadmap](#roadmap) ·
[Privacy](#privacy)

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/dark-home.png">
  <img src="docs/media/light-home.png" alt="Quarry's Import page: the sidebar on the left, an 'Import' headline, a drop zone with three staged files, a preset switch, job settings cards and the primary Extract button" width="900">
</picture>

</div>

---

## Download

Quarry is free. Download the installer for your computer:

- **Mac with Apple silicon** (M1 and later): [Quarry-mac-AppleSilicon.dmg](https://github.com/YassineBenZriouil/Quarry/releases/latest/download/Quarry-mac-AppleSilicon.dmg)
- **Mac with an Intel processor**: [Quarry-mac-Intel.dmg](https://github.com/YassineBenZriouil/Quarry/releases/latest/download/Quarry-mac-Intel.dmg)
- **Windows 10 or 11** (64-bit): [Quarry-Windows-Setup.exe](https://github.com/YassineBenZriouil/Quarry/releases/latest/download/Quarry-Windows-Setup.exe)

Not sure which Mac you have? Apple menu → **About This Mac** → "Chip" or "Processor".
Quarry needs macOS 14 (Sonoma) or later. Everything it needs, including the Tesseract
OCR engine, is in the download: there is nothing else to install. All versions are on the
[Releases](https://github.com/YassineBenZriouil/Quarry/releases) page.

**Mac, first launch.** Open the `.dmg` and drag **Quarry** onto **Applications**, then
open it from Applications. Quarry isn't signed with a paid Apple certificate yet, so the
first time macOS may say it can't verify the developer:

- macOS 15 Sequoia or later: click **Done**, open **System Settings → Privacy & Security**,
  scroll down and click **Open Anyway** next to the Quarry message.
- macOS 14 Sonoma: right-click (or Control-click) Quarry in Applications, choose **Open**,
  then click **Open** again.

You only need to do this once.

**Windows, first launch.** Run `Quarry-Windows-Setup.exe`. If Windows shows "Windows
protected your PC" (SmartScreen), click **More info** → **Run anyway**: the installer
isn't code-signed yet. Quarry is then in the Start menu.

## About

Quarry is a desktop app and command-line tool that reads images and PDFs and gives you
back text, tables and structured data. It runs Tesseract and RapidOCR on your own
computer, uses a PDF's own text layer where there is one, keeps everything in a local
searchable library, and exports to plain text, Markdown, JSON, CSV, Excel, Word,
searchable PDF or hOCR. Nothing is uploaded.

Quarry 2.0 is a rewrite of **Img-To-Txt**, a small Tkinter script that turned a folder
of screenshots into one `extracted_text.txt`. That workflow still works:
`quarry extract <folder>` writes the same file. See [What's new](#whats-new-since-img-to-txt).

## Contents

- [Download](#download)
- [Screenshots](#screenshots)
- [Features](#features)
- [What's new since Img-To-Txt](#whats-new-since-img-to-txt)
- [Install](#install)
- [Quick start](#quick-start)
- [Command-line reference](#command-line-reference)
- [Export formats](#export-formats)
- [Field templates](#field-templates)
- [Keyboard shortcuts](#keyboard-shortcuts)
- [Languages](#languages)
- [Architecture](#architecture)
- [Development](#development)
- [Roadmap](#roadmap)
- [Privacy](#privacy)
- [License](#license)
- [Credits](#credits)

## Screenshots

<table>
  <tr>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/media/dark-viewer.png">
        <img src="docs/media/light-viewer.png" alt="Document viewer: an invoice with monochrome word boxes, low-confidence words dotted in red, and the recognized text in a card beside it">
      </picture>
      <p align="center"><sub>Viewer: word boxes styled by confidence, editable text</sub></p>
    </td>
    <td width="50%">
      <img src="docs/media/dark-viewer-real.png" alt="Viewer in the dark theme showing a generated invoice image recognised by Tesseract, with word boxes and the extracted text">
      <p align="center"><sub>A real Tesseract run on a generated invoice</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/media/light-viewer-tables.png" alt="Tables tab with a detected 4-column invoice table, uppercase column headers and hairline rows">
      <p align="center"><sub>Detected tables, ready to copy or export</sub></p>
    </td>
    <td width="50%">
      <img src="docs/media/light-library-search.png" alt="Library page searching for 'total': list view rows with highlighted snippets, a Grid/List switch, filters and tags">
      <p align="center"><sub>Library: full-text search across everything you've processed</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/media/light-queue.png" alt="Queue page with six files in a card: done, running and queued, with grey status chips and thin black progress bars">
      <p align="center"><sub>Queue: progress, ETA, pause, reorder and retry</sub></p>
    </td>
    <td width="50%">
      <img src="docs/media/dark-settings.png" alt="Settings in the dark theme: uppercase row labels on the left, controls on the right, hairline rows and the Display and OCR sections">
      <p align="center"><sub>Settings: labelled rows, grouped in sections</sub></p>
    </td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <img src="docs/media/light-export.png" alt="Export dialog with a title and close button, nine formats, destination and file name template, and Cancel and Export buttons" width="420">
      <p align="center"><sub>Export: pick several formats at once, with name templates</sub></p>
    </td>
  </tr>
</table>

All screenshots except `dark-viewer-real.png` use the built-in demo data
(`QUARRY_FAKE_SERVICES=1`, see [Development](#development)). `dark-viewer-real.png` is a
real Tesseract run on a generated invoice image.

## Features

### Capture

- Images (PNG, JPEG, TIFF including multi-page, WEBP, BMP, GIF, PNM) and PDFs.
- Drag and drop files or folders, add them from a dialog, or paste an image from the
  clipboard.
- Scan folders recursively. Files are processed in natural sort order.
- Quick presets: *Quick text*, *Searchable PDF*, *Tables to Excel*, *Receipts to data*
  and *Handwriting*.

### Recognize

- **Tesseract 5** (LSTM) as the default engine, and **RapidOCR** (PP-OCRv4 on ONNX
  Runtime) as a neural engine that installs as a Python wheel. `auto` picks the best
  available engine.
- Optional **TrOCR** handwriting recognition through the `handwriting` extra (not
  available on Intel Macs).
- **PDFs:** the embedded text layer is used where a page has one, and OCR runs only on
  pages that need it. You can force either mode.
- **Image clean-up:** deskew, auto-rotation, denoising, binarization, contrast and
  upscaling, with presets for documents, photos, receipts and handwriting. The app shows
  a before/after preview.
- Multi-language OCR (`eng+fra+deu`), DPI, page-segmentation mode and a minimum
  confidence filter.

### Understand

- Reading order for multi-column pages.
- Table detection with rows, columns and cells.
- Entity extraction: emails, phone numbers, dates, amounts, URLs, IBANs and
  `Label: value` pairs, normalized to ISO dates, E.164 phone numbers and plain amounts.
- [Field templates](#field-templates): define fields like "Invoice Total" once and pull
  them from a whole batch.

### Organize

- A **local library** (SQLite with FTS5): search as you type, filter by kind, tag, date
  and data type, and mark favorites.
- **History** of every job with its settings, duration and outputs. Re-run a job, or
  re-export a result without running OCR again.
- **Viewer** with zoom, rotation, page thumbnails, word boxes, find-in-text and
  editable corrections that carry into exports.
- A **command palette** (Ctrl/⌘+K) for every action and for library search.

### Export

- Nine formats: plain text, Classic (`extracted_text.txt`), Markdown, JSON, CSV, Excel,
  Word, searchable PDF and hOCR. See [Export formats](#export-formats).
- One file per document or merged into one, file-name templates (`{name}`, `{date}`,
  `{index}`), and an overwrite, rename or skip policy.
- A full **command line** for scripts and servers, with JSON progress output and
  documented exit codes.

### Interface

Quarry uses the ybz design system, the same one as Life Toolbox and FlipClock: black and
white, flat, no shadows and no brand colour. The only colour is red (`#ff3b30`), and it
always means an error. Dark is the default; light and Auto (follow the OS) are a click
away.

- A 200 px sidebar with the **QUARRY** wordmark, a search field whose ⌘K / Ctrl+K pill
  opens the command palette, and collapsible groups: **EXTRACT** (Import, Queue),
  **LIBRARY** (Library, History) and **RECENT**. Settings, the theme toggle and the
  version sit at the bottom.
- Every view is a page with a bold 32 px headline and its content in cards with uppercase
  field labels. Each screen has one primary action, a white button in dark mode and a
  black one in light mode.
- Segmented switches for presets, grid or list view, and the Dark / Light / Auto theme.
- Settings is a single list of rows, uppercase labels on the left and controls on the
  right, in sections: Display, OCR, Processing, Library, Privacy and About.
- Dialogs have a title, a close button (×), and Cancel next to the primary action.
- The OCR overlay is monochrome: solid, dashed and dotted strokes show confidence, and
  low-confidence words are dotted in red.
- No entrance animations. An invalid input shakes briefly. Motion is turned off when you
  ask for reduced motion, either in Settings or in the OS.

The tokens, type scale and Qt mapping are in the [brand guide](docs/brand.md).

### Private by design

- Everything runs locally. No telemetry, no update checks, no cloud OCR and no automatic
  downloads. See [Privacy](#privacy).

## What's new since Img-To-Txt

| | Img-To-Txt 1.x | Quarry 2.0 |
|---|---|---|
| Interface | One Tkinter window with three buttons | Desktop app with import, queue, viewer, library, history and settings, light and dark themes; plus a CLI |
| Platforms | Windows, with a Tesseract path hardcoded in the script | Windows 10/11 and macOS 14+; Tesseract found automatically |
| Inputs | PNG and JPEG | PNG, JPEG, TIFF, WEBP, BMP, GIF, PNM and PDF |
| Engines | Tesseract on a greyscale image | Tesseract, RapidOCR, optional TrOCR; image clean-up presets |
| PDFs | Not supported | Text layer first, OCR where needed |
| Output | One `extracted_text.txt` in the working directory | Nine export formats, including the original one |
| Structure | Plain text | Reading order, tables, entities, field templates |
| Memory | None | Searchable local library with history |
| Errors | A message box, then the window closes | Per-file status, retry, diagnostics (`quarry doctor`) |

The original script is kept in [`legacy/`](legacy/README.md).

## Install

### Installers (recommended)

Use the installers under [Download](#download): a `.dmg` for macOS (separate Apple
silicon and Intel builds) and a setup `.exe` for Windows. They include Python, every
library and Tesseract with English (`eng`, `osd`), so nothing else needs to be installed.

The Windows installer can also add Quarry to *Open with* for images and PDFs and, if you
tick it, put the `quarry` command on `PATH`. On macOS the command-line tool is inside the
app; to use it from a terminal:

```sh
sudo mkdir -p /usr/local/bin
sudo ln -s /Applications/Quarry.app/Contents/MacOS/quarry-cli /usr/local/bin/quarry
```

### From source (developers)

You need [uv](https://docs.astral.sh/uv/) and Tesseract. uv installs a matching Python
3.12 if you don't have one.

<details open>
<summary><b>macOS</b> (14 Sonoma or later)</summary>

```sh
brew install uv tesseract
brew install tesseract-lang          # optional: all other OCR languages

git clone https://github.com/YassineBenZriouil/Quarry.git quarry
cd quarry
uv sync
uv run quarry-gui                    # desktop app
uv run quarry doctor                 # check that Tesseract and the engines are found
```

</details>

<details open>
<summary><b>Windows</b> (10 or 11, x64)</summary>

```powershell
winget install --id astral-sh.uv
winget install --id UB-Mannheim.TesseractOCR
# or download the installer from https://github.com/UB-Mannheim/tesseract/wiki
# and tick extra languages under "Additional language data"

git clone https://github.com/YassineBenZriouil/Quarry.git quarry
cd quarry
uv sync
uv run quarry-gui
uv run quarry doctor
```

Quarry looks for `tesseract.exe` on `PATH`, in `Program Files\Tesseract-OCR` and in
`%LOCALAPPDATA%\Programs\Tesseract-OCR`, so you don't need to edit `PATH`. If it is
somewhere else, set it in **Settings → OCR → Tesseract**.

</details>

Linux (x86_64) is best-effort: install `tesseract-ocr` from your package manager and
follow the macOS steps from `git clone` onwards.

#### Install the `quarry` and `quarry-gui` commands globally

To run Quarry from any directory without `uv run`:

```sh
uv tool install --editable .
quarry --version
quarry-gui
```

`--editable` keeps the commands pointing at your checkout, so a `git pull` takes effect
without reinstalling. Run `uv tool update-shell` once if uv says its bin directory is not
on your `PATH`.

#### Optional: handwriting recognition

```sh
uv sync --extra handwriting          # adds torch + transformers (large; not on Intel Macs)
```

TrOCR loads `microsoft/trocr-base-handwritten` from
`<models folder>/trocr-base-handwritten` (a Transformers `save_pretrained` folder). The
models folder is shown in **Settings → Privacy** and by `quarry doctor`. Quarry doesn't
download the model unless model downloads are turned on.

## Quick start

### Desktop app

1. Open Quarry from Applications / the Start menu (from source: `uv run quarry-gui`).
2. Drop images, PDFs or folders on the **Import** view, or paste a screenshot with
   Ctrl/⌘+V.
3. Pick a preset in the preset switch, or adjust the job settings cards below it: engine,
   languages, PDF mode, image clean-up, tables, data extraction and output formats.
4. Click **Extract** (Ctrl/⌘+Enter). The **Queue** shows progress for each file.
5. Open a finished file in the viewer to check the text, tables and data, fix any
   mistakes, then **Export** (Ctrl/⌘+E).
6. Everything you extract goes into the **Library**. Search it later from the Library
   view (Ctrl/⌘+3, then Ctrl/⌘+F) or from the command palette (Ctrl/⌘+K).

### Command line

```sh
# The original Img-To-Txt behaviour: one extracted_text.txt for a folder of images
quarry extract screenshots/

# Same file, written somewhere else
quarry extract screenshots/ -o out/

# Markdown and Excel per document, with tables and entities
quarry extract invoices/ --tables --entities -f md -f xlsx -o out/

# Make scanned PDFs searchable
quarry extract scans/ -r -f searchable-pdf -o searchable/

# All inputs merged into one JSON file, French + English, receipt clean-up
quarry extract receipts/ --lang fra+eng --enhance receipt -f json --merge -o receipts.json

# Search the library
quarry search "invoice total" --kind pdf --from 2026-01-01

# Show one result's text (an id prefix is enough)
quarry library show 3f2a --text
```

Before running OCR, `quarry engines` lists the engines and languages available on this
machine, and `quarry doctor` prints a diagnostics report to attach to bug reports.

From a source checkout, use `uv run quarry …` if you haven't installed the global
command (`python -m quarry` works too). With the installers, the command is `quarry` once
it is on `PATH` (see [Install](#installers-recommended)).

## Command-line reference

```
quarry [--db PATH] COMMAND ...
```

| Command | What it does |
|---|---|
| `quarry extract <inputs…>` (alias `ocr`) | Extract text, tables and entities from files and folders |
| `quarry search <query…>` | Full-text search of the library |
| `quarry library list` | List documents (`--sort`, `--kind`, `--tag`, `--favorites`, `--limit`, `--json`) |
| `quarry library show <id>` | Show one document (`--text` for plain text, `--json` for the full result) |
| `quarry library delete <id…>` | Delete documents |
| `quarry library export <dest>` | Back up the library as a SQLite copy or a JSON dump (`--format sqlite\|json`) |
| `quarry library stats` | Document, page, entity and job counts |
| `quarry library vacuum` | Compact the database |
| `quarry library jobs` | Job history (`--clear` to delete it) |
| `quarry engines` | OCR engines, availability, versions and languages |
| `quarry doctor` | Environment diagnostics (`--json`) |
| `quarry gui` | Launch the desktop app |
| `quarry --version` | Print the version |

`--db PATH` points any command at a different library database.

### `quarry extract` options

| Option | Meaning |
|---|---|
| `-f, --format FMT` | `classic`, `txt`, `md`, `json`, `csv`, `xlsx`, `docx`, `searchable-pdf`, `hocr`. Repeat for several. Default: `classic` |
| `-o, --output PATH` | Output directory, or a file name with `--merge` or a single input |
| `--merge` | Merge all inputs into one file per format |
| `-r, --recursive` | Scan folders recursively |
| `--engine NAME` | `auto`, `tesseract`, `rapidocr`, `trocr` |
| `--lang CODES` | Languages, for example `eng` or `eng+fra` |
| `--enhance PRESET` | `none`, `auto`, `document`, `photo`, `receipt`, `handwriting` |
| `--pdf-mode MODE` | `auto` (text layer when present), `text-layer`, `ocr` |
| `--tables / --no-tables` | Detect tables (off by default on the command line) |
| `--entities / --no-entities` | Extract emails, dates, amounts… (off by default on the command line) |
| `--handwriting` | Prefer handwriting recognition |
| `--dpi N` | Render and OCR resolution |
| `--psm N` | Explicit Tesseract page segmentation mode |
| `--min-confidence X` | Drop words below this confidence (0–1) |
| `-j, --jobs N` | Files processed in parallel |
| `--cache` | Reuse library results for identical files and options |
| `--no-library` | Don't save results into the library |
| `--json-progress` | Machine-readable JSON lines on stdout |
| `-q, --quiet` | Only print errors |

Options you leave out fall back to the defaults saved in the app's Settings.

### `quarry search` options

`--kind image|pdf|tiff`, `--tag TAG` (repeatable), `--entity KIND` (only documents with,
for example, an `email` or `date`), `--from` / `--to YYYY-MM-DD`, `--limit`, `--offset`,
`--json`.

### Exit codes

| Code | Meaning |
|---|---|
| `0` | Success |
| `1` | Some files or exports failed, or a library item was not found |
| `2` | Usage error, or nothing to process |
| `130` | Cancelled (Ctrl+C) |

Progress goes to stderr; output paths and results go to stdout. The first Ctrl+C stops
after the current page, and a second one aborts.

## Export formats

| Format | `-f` | Extension | Contents | Options in the app |
|---|---|---|---|---|
| Plain text | `txt` | `.txt` | Text in reading order | Style (plain, classic, layout with aligned table columns), page separator |
| Classic | `classic` | `.txt` | The original `extracted_text.txt`: a `--- name ---` header per file, all files in one file | — |
| Markdown | `md` | `.md` | Headings per file and page, tables as GitHub-flavoured Markdown tables | Page headings, metadata line, entities table |
| JSON | `json` | `.json` | The full structured result: pages, blocks, lines, words with boxes and confidences, tables, entities | Indent, include word boxes |
| CSV | `csv` | `.csv` | Tables (one file per table, or combined), entities or text lines | Content, delimiter, UTF-8 BOM for Excel |
| Excel | `xlsx` | `.xlsx` | A summary sheet, one sheet per table, Entities and Text sheets; numbers stored as numbers | Choose sheets |
| Word | `docx` | `.docx` | Headings, paragraphs and real Word tables | Page breaks, reflow paragraphs, entities table |
| Searchable PDF | `searchable-pdf` | `.pdf` | The original page images with an invisible, selectable text layer. PDFs that already had text are copied as they are | — |
| hOCR | `hocr` | `.hocr` | Standard hOCR (XHTML) with page, block, line and word boxes and confidences | — |

All formats share these options: merge into one file, a file-name template
(`{name}`, `{date}`, `{index}`, `{index:03d}`, `{format}`), the merged file's name, and
what to do when a file exists (overwrite, rename or skip). Files are written as UTF-8
with `\n` line endings, and names are made safe for Windows.

## Field templates

A field template is a JSON file that describes the values you want from every document
in a batch, such as the total, date and order number of each invoice. Each field finds
its value either next to an **anchor** label (to the right or below) or with a
**regex**, then parses it as a typed value: `text`, `amount`, `number`, `date`, `email`,
`phone`, `iban`, `percentage` or `id`.

```json
{
  "name": "Supplier invoices",
  "fields": [
    { "name": "Invoice Total", "anchor": ["Total TTC", "Total"], "type": "amount" },
    { "name": "Invoice date",  "anchor": "Date", "direction": "right", "type": "date" },
    { "name": "Order",         "regex": "Order\\s*#\\s*(\\d+)", "flags": "i", "type": "text",
      "pages": "first", "required": true }
  ]
}
```

Anchors ignore case, accents and spacing. Earlier anchors in a list take priority. Other
keys: `direction` (`right`, `below`, `auto`), `pages` (`all`, `first`, `last` or a list
of 0-based indices), `occurrence` (`first`, `last`, `all`), `group`, `value_regex`,
`required` and `default`. The full schema is in
[`src/quarry/core/extract/templates.py`](src/quarry/core/extract/templates.py).

Templates are available from the Python API for now. They are not yet in the app or
the CLI:

```python
from pathlib import Path
from quarry.core import pipeline
from quarry.core.pipeline_types import JobSpec
from quarry.core.extract import load_template, apply_template_batch

results = pipeline.run_job(JobSpec(inputs=[Path("invoices")]))
rows = apply_template_batch(results, load_template(Path("invoices.json")))
# [{"source": "invoices/0412.pdf", "name": "0412.pdf", "Invoice Total": "423.00 EUR", ...}, ...]
```

## Keyboard shortcuts

Shortcuts follow each platform's conventions. On macOS, ⌘ takes the place of Ctrl. Press
Ctrl/⌘+/ in the app to see this list.

| Action | macOS | Windows |
|---|---|---|
| Command palette | ⌘K | Ctrl+K |
| Add files | ⌘O | Ctrl+O |
| Add folder | ⇧⌘O | Ctrl+Shift+O |
| Paste image from clipboard | ⌘V | Ctrl+V |
| Start extraction | ⌘↵ | Ctrl+Enter |
| Export | ⌘E | Ctrl+E |
| Go to Import / Queue / Library / History | ⌘1 … ⌘4 | Ctrl+1 … Ctrl+4 |
| Settings | ⌘, | — (File → Settings…) |
| Find (viewer text, library search) | ⌘F | Ctrl+F |
| Find next / previous (viewer) | F3 / ⇧F3 | F3 / Shift+F3 |
| Copy page text (viewer) | ⇧⌘C | Ctrl+Shift+C |
| Show text boxes | ⌘B | Ctrl+B |
| Zoom in / out | ⌘+ / ⌘- | Ctrl++ / Ctrl+- |
| Fit page | ⌘0 | Ctrl+0 |
| Rotate view 90° | ⌘R | Ctrl+R |
| Next / previous page | Page Down / Page Up | Page Down / Page Up |
| Back (viewer) | ⌥← | Alt+Left |
| Move queue item up / down | ⌥↑ / ⌥↓ | Alt+Up / Alt+Down |
| Remove queue item | ⌫ or ⌦ | Delete or Backspace |
| Pause queue | ⌘P | Ctrl+P |
| Delete selected library documents | ⌦ | Delete |
| Toggle sidebar labels | ⌘\ | Ctrl+\ |
| Toggle light / dark theme | ⇧⌘L | Ctrl+Shift+L |
| Keyboard shortcuts | ⌘/ | Ctrl+/ |
| Full screen | ⌃⌘F | F11 |
| Minimize | ⌘M | Ctrl+M |
| Quit | ⌘Q | Alt+F4 |

## Languages

`quarry engines` lists the languages each engine can use on your machine. Tesseract uses
its `*.traineddata` codes (`eng`, `fra`, `deu`, `spa`, `chi_sim`, `jpn`, `ara`…). Combine
them with `+`: `--lang eng+fra`, or pick several in the app's language picker. RapidOCR
ships with English and Simplified Chinese models.

The installers ship Tesseract with English only. Quarry uses a system-wide Tesseract
instead when one is installed, so installing one with more languages (below) adds them to
the app too.

To add Tesseract languages:

| OS | How |
|---|---|
| macOS | `brew install tesseract-lang` installs every language. |
| Windows | Re-run the [UB Mannheim installer](https://github.com/UB-Mannheim/tesseract/wiki) and tick languages under *Additional language data* / *Additional script data*. |
| Linux | `sudo apt install tesseract-ocr-fra` (one package per language), or `tesseract-ocr-all`. |
| Any | Download `<code>.traineddata` from [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) (or [tessdata_best](https://github.com/tesseract-ocr/tessdata_best) for higher accuracy) into Tesseract's `tessdata` folder. |

Quarry finds `tessdata` through `TESSDATA_PREFIX`, next to the Tesseract binary, or in
`<prefix>/share/tessdata`. To use a folder of your own, set `"tessdata_dir"` in
`settings.json`, which is in Quarry's config folder (`quarry doctor` shows the path).
Run `quarry engines` afterwards to confirm the new languages are listed.

## Architecture

```
 quarry.ui (PySide6 desktop app)      quarry.cli (argparse)        front-ends
                  \                      /
          quarry.core.pipeline.run_job(spec, on_progress, cancel)   orchestration
   ingest → enhance → engines → layout → extract → export           stages
   library (SQLite + FTS5) · settings (JSON) · platform (OS glue)   services
```

- **The core is Qt-free.** `quarry.core` never imports PySide6, so the same pipeline
  runs the app, the CLI and the tests. The UI runs jobs on a worker thread and receives
  progress through Qt signals.
- **Engines are plugins** behind one `OcrEngine` interface, and are registered lazily so
  optional dependencies cost nothing until they're used.
- **OS differences live in one module** (`quarry.core.platform`): finding Tesseract,
  data folders, safe file names, long paths, and subprocess flags.

Read [docs/architecture.md](docs/architecture.md) for the module map, data contracts and
threading model. The main decisions are recorded as ADRs:

| ADR | Decision |
|---|---|
| [0001](docs/adr/0001-desktop-stack-pyside6.md) | Desktop stack: Python 3.12 and PySide6 |
| [0002](docs/adr/0002-qt-free-core-and-cli.md) | A Qt-free core library with a headless CLI |
| [0003](docs/adr/0003-ocr-engine-strategy.md) | OCR engines: Tesseract by default, RapidOCR, optional TrOCR |
| [0004](docs/adr/0004-pdf-strategy.md) | PDFs: text layer first, OCR fallback per page |
| [0005](docs/adr/0005-sqlite-fts5-library.md) | Local library in SQLite with FTS5 |
| [0006](docs/adr/0006-local-first-privacy.md) | Local-first and private by default |
| [0007](docs/adr/0007-cross-platform-and-distribution.md) | Cross-platform support and distribution |
| [0008](docs/adr/0008-integration-decisions.md) | Integration decisions: corrections, rule removal, field templates, Classic |
| [0009](docs/adr/0009-packaging.md) | Packaging details |
| [0010](docs/adr/0010-ybz-design-system.md) | UI built on the ybz design system, shared with Life Toolbox and FlipClock |

The full documentation index is at [docs/README.md](docs/README.md). How Quarry applies the
ybz design system (tokens, type, Qt mapping) and the logo rules are in the
[brand guide](docs/brand.md).

## Development

```sh
uv sync                                  # runtime + dev dependencies (pytest, pytest-qt, ruff)
uv run pytest                            # the full test suite
uv run ruff check .                      # lint
```

- Qt tests run headless. Set `QT_QPA_PLATFORM=offscreen` on CI or on a machine without
  a display.
- Tests generate their inputs at runtime and never touch the network. Tests that need
  Tesseract are skipped when it isn't installed.
- `QUARRY_HOME=/some/dir` moves settings, the library, the cache and models into one
  folder, which is useful for trying things out without touching your real library.
- `QUARRY_FAKE_SERVICES=1 uv run quarry-gui` runs the app against simulated services
  with demo documents, without OCR. Use it for UI work and screenshots.
- Project rules (paths, encodings, subprocesses, OS checks, Qt conventions) are in
  [docs/architecture.md §6](docs/architecture.md#6-platform-support-binding-rules-for-every-agent).

### Building installers

PyInstaller specs and the build scripts for the macOS `.app` / `.dmg` and the Windows
installer are in [`packaging/`](packaging/). See [packaging/README.md](packaging/README.md)
for the steps, code signing and how Tesseract is bundled.

## Roadmap

These are candidates from [docs/research.md](docs/research.md), not commitments. Any
that need a network connection or a large model will be opt-in and off by default.

- More OCR engines as plug-ins: docTR, and Surya if its licence allows.
- An opt-in "ask the document" and schema-guided field extraction using a **local**
  vision-language model through Ollama.
- A paper-to-Markdown mode for academic PDFs (Nougat-style).
- VLM transcription for handwriting.
- PDF/A output and OCRmyPDF-style size optimisation for searchable PDFs.
- Better borderless tables (img2table, Table Transformer or PP-Structure on ONNX).
- An ONNX layout model for reading order (DocLayout-YOLO or Surya layout).
- Semantic search over the library with local embeddings.
- Page dewarping for curled phone photos.
- Field templates in the app and the CLI.

## Privacy

Quarry runs on your computer. Images, PDFs and extracted text are never uploaded. There
is no telemetry, no update check, no cloud OCR and no automatic model download.
Model downloads are off by default and only happen if you turn them on. The only links
that open a browser are help links you click yourself.

Your data stays in your user folders:

| | macOS | Windows |
|---|---|---|
| Settings, library and models | `~/Library/Application Support/Quarry` | `%LOCALAPPDATA%\Quarry` |
| Cache | `~/Library/Caches/Quarry` | `%LOCALAPPDATA%\Quarry\Cache` |

Run `quarry doctor` to see the exact paths. Deleting a document from the library deletes
its stored text, data and thumbnails. See [ADR 0006](docs/adr/0006-local-first-privacy.md).

## License

Quarry is free software, licensed under the **GNU Affero General Public License v3.0 or
later** (AGPL-3.0-or-later). See [`LICENSE`](LICENSE).

You can use, study, modify and share it. If you distribute Quarry or a modified version,
or let people use a modified version over a network, you must make the corresponding
source available under the same licence. The AGPL was chosen to match **PyMuPDF**
(AGPL-3.0), which Quarry uses for PDF support. The licences of the other components are
listed in **Settings → About**.

## Credits

Quarry is built on these open-source projects:

- [Tesseract OCR](https://github.com/tesseract-ocr/tesseract): the default OCR engine
  (Apache-2.0), with Windows builds by [UB Mannheim](https://github.com/UB-Mannheim/tesseract/wiki).
- [RapidOCR](https://github.com/RapidAI/RapidOCR): ONNX packaging of Baidu's
  [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) PP-OCR models (Apache-2.0).
- [PyMuPDF / MuPDF](https://github.com/pymupdf/PyMuPDF) by Artifex: PDF rendering, text
  layers and searchable PDFs (AGPL-3.0 or commercial).
- [Qt](https://www.qt.io/) and [PySide6](https://doc.qt.io/qtforpython-6/): the desktop UI
  (LGPL-3.0).
- [OpenCV](https://opencv.org/): image clean-up and table detection (Apache-2.0).
- [ONNX Runtime](https://onnxruntime.ai/), [NumPy](https://numpy.org/),
  [Pillow](https://python-pillow.org/), [openpyxl](https://openpyxl.readthedocs.io/),
  [python-docx](https://python-docx.readthedocs.io/),
  [platformdirs](https://github.com/tox-dev/platformdirs) and, for handwriting,
  [TrOCR](https://huggingface.co/microsoft/trocr-base-handwritten) via
  [Transformers](https://github.com/huggingface/transformers) and
  [PyTorch](https://pytorch.org/).

Img-To-Txt, the project Quarry grew out of, was created by
[Yassine Ben Zriouil](https://github.com/YassineBenZriouil).
