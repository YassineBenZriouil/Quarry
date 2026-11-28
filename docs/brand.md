# Quarry and the ybz design system

Quarry is a local-first desktop app that takes text and data out of images and
documents: OCR, PDF extraction, tables, structured exports and a searchable
library. Visually it belongs to the same family as **Life Toolbox (LTB)** and
**FlipClock**. All three use the **ybz design system**: Apple-HIG derived,
black and white, flat, with depth from surface luminance and a single colour,
`#ff3b30`, that means "error".

This document covers how Quarry uses the system: the tokens, how they map to Qt,
and the few Quarry-specific extensions. The values in code live in
`src/quarry/ui/theme/tokens.py`, which must match this document exactly.

> **Source of truth.** The system is defined today by LTB
> (`context/design.md`, `src/index.css`) and applied outside LTB by FlipClock. A
> separate `ybz-design-system` repo will become the canonical source. When
> it does, Quarry's tokens should be generated from it, and the Known contrast
> exceptions table (§4.4) is the list of issues for that repo to resolve.

![Theme preview: dark (default) and light](brand/preview.png)

---

## 1. Name and idea

**Quarry** (noun): a place where stone is cut out of the ground. (Verb): to
extract something with effort. The app does that to images and documents: it
cuts the text and data out of a scan and hands it over as material you can
work with.

The idea now shows only in the mark: three stacked slabs with a chisel cut on
the top one. Everything else follows the shared system. There are no brand
colours, no texture and no decoration. The user's document is the hero, and the
interface is the stage.

### Tagline

> **Get the text out.**

Secondary lines: "Text and tables from any image or PDF, on your own
machine." / "Scan in, data out. Nothing leaves your computer."

## 2. Voice and tone

Quarry talks like a skilled tradesperson: direct, plain and confident, never cute.

| Do | Don't |
|---|---|
| "Extract text" | "Let the magic happen ✨" |
| "3 pages couldn't be read. Try a higher DPI." | "Oops! Something went wrong 😢" |
| "Saved to invoices.xlsx" | "Your file has been successfully exported!" |
| "Runs on this computer. Nothing is uploaded." | "Powered by cutting-edge AI" |

- Use verbs on buttons: *Extract*, *Export*, *Add files*, *Retry*.
- Write in sentence case. Uppercase appears only on micro-labels (section
  labels, form-row labels, table headers), and the theme applies it, so you
  write the source string in sentence case ("Engine", not "ENGINE").
- Use numbers, not adjectives: "98% confidence", "1.2 s per page".
- Errors say what happened, then what to do. Don't blame the user.

## 3. Logo

| Asset | File |
|---|---|
| Mark (light backgrounds) | `assets/brand/quarry-mark.svg` |
| Mark (dark backgrounds) | `assets/brand/quarry-mark-dark.svg` |
| Mark (single colour, `currentColor`) | `assets/brand/quarry-mark-mono.svg` |
| Wordmark (`currentColor`) | `assets/brand/quarry-wordmark.svg` |
| Lockup (light / dark) | `assets/brand/quarry-lockup.svg`, `quarry-lockup-dark.svg` |
| App icon (source) | `assets/brand/quarry-app-icon.svg` |
| App icon PNGs | `assets/brand/png/quarry-{16,32,64,128,256,512,1024}.png` |
| Windows / macOS | `assets/brand/quarry.ico`, `assets/brand/quarry.icns` |

**The mark** is three strata on a 64-unit grid: slabs 13–16 units tall with
5-unit gaps, so it still reads at 16 px. The top slab has the chisel cut (it
also reads as a document's folded corner) and gets the strongest ink: it is the
layer being lifted out. The two lower slabs step down through the system greys:

| | Top slab | Middle | Bottom |
|---|---|---|---|
| On light | `#1d1d1f` (text-1) | `#6e6e73` (text-4) | `#aeaeb2` (text-6) |
| On dark | `#ffffff` (text-1) | `#8a8a8a` (text-4) | `#4a4a4a` (text-6) |

**The wordmark** is a custom lowercase monoline (stroke = ⅕ of x-height),
outlined as strokes so it doesn't depend on an installed font. It is always
`text-1`. Never retype "quarry" in a font in its place.

**The app icon** matches the FlipClock and LTB icons: a full-bleed black
rounded square (1024 canvas, 200 px corner radius) with no gradient, inner edge
or shadow. The mark sits in the middle at 11× (≈ 52 % of the width) in
`#ffffff` / `#8a8a8a` / `#4a4a4a`. The `.ico` and `.icns` are rendered from the
same SVG.

**Rules**

- Clear space around the mark is at least ¼ of its height on every side.
- The smallest sizes are 16 px for the mark and 72 px wide for the lockup.
- The mark is monochrome only: the grey steps above, or one colour
  (`quarry-mark-mono.svg`). Never colour it, outline it, add a shadow or
  gradient, or move the slabs further apart.

![Icons and brand assets](brand/icons.png)

## 4. Colour

### 4.1 Tokens (ybz design system)

These are LTB's `--c-*` tokens, one to one. Dark is the default theme.

| Token (`tokens.py`) | LTB | Dark | Light | Use |
|---|---|---|---|---|
| `bg` | `--c-bg` | `#000000` | `#f5f5f7` | Page ground; also the recessed ground of inputs and wells |
| `surface_1` | `--c-surface-1` | `#0a0a0a` | `#ffffff` | Sidebar, inspector, status bar, menus, segmented track |
| `surface_2` | `--c-surface-2` | `#111111` | `#fafafa` | Cards, panels, dialogs, tables |
| `border_main` | `--c-border` | `#1a1a1a` | `#d5d5d5` | Structural edges (sidebar, bars, menus) |
| `border_sub` | `--c-border-sub` | `#1e1e1e` | `#e5e5e5` | Card edges, hairline dividers |
| `border_in` | `--c-border-in` | `#2a2a2a` | `#c7c7c7` | Input and ghost-button borders, chips |
| `hover` | `--c-hover` | `#141414` | `#f0f0f2` | Hover wash |
| `active` | `--c-active` | `#1a1a1a` | `#e8e8ed` | Selected / pressed fill (nav item, tab pill, checked button) |
| `text_1` | `--c-text-1` | `#ffffff` | `#1d1d1f` | Headlines, active labels, key values, focus ring |
| `text_2` | `--c-text-2` | `#c7c7c7` | `#555555` | Secondary values, extracted text, menu items |
| `text_3` | `--c-text-3` | `#999999` | `#888888` | Decorative only (fails in light, see §4.4) |
| `text_4` | `--c-text-4` | `#8a8a8a` | `#6e6e73` | Labels, metadata, inactive nav and tabs, secondary buttons |
| `text_5` | `--c-text-5` | `#6e6e6e` | `#8e8e93` | Ghost icons, large-progress fill. Never text in light |
| `text_6` | `--c-text-6` | `#4a4a4a` | `#aeaeb2` | Placeholder, disabled (exempt) |
| `btn_bg` | `--c-btn-bg` | `#ffffff` | `#1d1d1f` | Primary button fill, checked checkbox |
| `btn_text` | `--c-btn-text` | `#000000` | `#ffffff` | Primary button label |
| `error` | `--c-error` | `#ff3b30` | `#ff3b30` | Errors only: invalid borders, failed state, danger outline |
| `scrim` | `--c-scrim` | `#000000` @ 60 % | `#000000` @ 25 % | Modal backdrop |

**Derived tokens.** Qt widgets have no `opacity`, so the system's "hover =
opacity .85, press = opacity .65" is precomputed (`tokens.blend`, over
`surface_2`):

| Token | Dark | Light | Rule |
|---|---|---|---|
| `btn_hover` | `#dbdbdb` | `#3e3e40` | `btn_bg` at 85 % |
| `btn_pressed` | `#acacac` | `#6a6a6c` | `btn_bg` at 65 % |
| `error_text` | `#ff3b30` | `#1d1d1f` | Error *copy*. Red passes 4.5:1 only on dark; in light the copy is `text_1`, and the red stays on the border or icon next to it |
| `selection` | `#4a4a4a` | `#c7c7c7` | Text selection in editors (with `selection_text` = `text_1`) |
| `shadow` | transparent | transparent | The system has no shadows |

### 4.2 Legacy role names

UI code written before the redesign uses semantic roles. They stay as aliases
onto the system, so nothing breaks, and new code should use the token names
above.

| Role | Now | Notes |
|---|---|---|
| `surface` / `surface_alt` / `surface_raised` / `surface_sunken` | `surface_2` / `surface_1` / `surface_2` / `bg` | |
| `border` / `border_strong` | `border_main` / `border_in` | |
| `text` / `text_muted` / `text_disabled` | `text_1` / `text_4` / `text_6` | |
| `accent` | `text_1` | The "accent" is monochrome: white in dark, near-black in light |
| `accent_hover` / `accent_pressed` / `accent_text` | `btn_hover` / `btn_pressed` / `btn_text` | |
| `accent_subtle` | `active` | Selected fill |
| `success` / `_subtle` | `text_2` / `hover` | Neutral grey. Never green |
| `warning` / `_subtle` | `text_1` / `active` | The strongest neutral; labels add weight 600 |
| `info` / `_subtle` | `text_4` / `hover` | |
| `danger` | `error` | |
| `danger_text` | `error_text` | |
| `danger_hover` / `danger_subtle` | `hover` | Danger is never a fill |
| `focus_ring` | `text_1` | |
| `pressed` | `active` | |

### 4.3 Contrast verification (WCAG 2.2 AA)

Computed with the WCAG relative-luminance formula, straight from `tokens.py`.
Text needs at least 4.5:1. Focus rings and the boundaries of controls that carry meaning
need at least 3:1 (1.4.11). **Every pair that Quarry uses for text, focus or control
state passes in both themes:**

| Foreground | Background | Min | Dark | Light |
|---|---|---|---|---|
| `text_1` | `bg` | 4.5 | 21.00 | 15.46 |
| `text_1` | `surface_1` | 4.5 | 19.80 | 16.83 |
| `text_1` | `surface_2` | 4.5 | 18.88 | 16.12 |
| `text_1` | `hover` | 4.5 | 18.42 | 14.79 |
| `text_1` | `active` | 4.5 | 17.40 | 13.78 |
| `text_2` | `bg` | 4.5 | 12.42 | 6.85 |
| `text_2` | `surface_1` | 4.5 | 11.71 | 7.46 |
| `text_2` | `surface_2` | 4.5 | 11.17 | 7.14 |
| `text_2` | `active` | 4.5 | 10.30 | 6.10 |
| `text_4` | `bg` | 4.5 | 6.08 | 4.66 |
| `text_4` | `surface_1` | 4.5 | 5.73 | 5.07 |
| `text_4` | `surface_2` | 4.5 | 5.47 | 4.86 |
| `btn_text` | `btn_bg` | 4.5 | 21.00 | 16.83 |
| `btn_text` | `btn_hover` | 4.5 | 15.17 | 10.67 |
| `btn_text` | `btn_pressed` | 4.5 | 9.25 | 5.40 |
| `error_text` | `bg` | 4.5 | 5.92 | 15.46 |
| `error_text` | `surface_2` | 4.5 | 5.32 | 16.12 |
| `selection_text` | `selection` | 4.5 | 8.86 | 9.96 |
| `text_1` (large progress label) | `text_5` (its fill) | 4.5 | 5.10 | 5.16 |
| `focus_ring` | `bg` | 3 | 21.00 | 15.46 |
| `focus_ring` | `surface_1` | 3 | 19.80 | 16.83 |
| `focus_ring` | `surface_2` | 3 | 18.88 | 16.12 |
| focused input border (`text_1`) | `border_in` (resting) | 3 | 14.35 | 9.96 |
| checkbox / radio border (`text_4`) | `surface_2` | 3 | 5.47 | 4.86 |
| `error` (border, icon) | `bg` | 3 | 5.92 | 3.26 |
| `error` (border, icon) | `surface_2` | 3 | 5.32 | 3.40 |

Rules the stylesheet follows because of these numbers:

- Meaningful text only uses `text_1`, `text_2` or `text_4`. `text_3` and
  `text_5` are never text (they fail in light), and `text_6` is only for
  placeholders and disabled states.
- `text_4` on `hover` (4.46:1) and on `active` (4.15:1) fails in light, so
  hovered nav rows lift their label to `text_2`, and selected rows use `text_1`.
- In light mode error copy is `text_1`, next to a red border, chip outline or
  icon. Red copy is only used on dark grounds, where it passes.
- Danger buttons are outlined, never filled: white on `#ff3b30` is 3.55:1.

### 4.4 Known contrast exceptions (inherited from LTB)

Quarry keeps the LTB values exactly, so these pairs fail and are recorded here
for the `ybz-design-system` repo to resolve. Quarry works around each one as
described.

| Pair | Dark | Light | Required | Where it shows up / workaround |
|---|---|---|---|---|
| `text_3` on `bg` | 7.37 | **3.26** | 4.5 | Not used for text in Quarry |
| `text_3` on `surface_2` | 6.63 | **3.40** | 4.5 | Not used for text in Quarry |
| `text_5` on `bg` | 4.12 | **2.99** | 4.5 (3 for icons) | Inactive icons only; labels beside them carry the meaning |
| `text_5` on `surface_1` | 3.88 | **3.26** | 4.5 | Same: icons only, never text |
| `text_5` on `surface_2` | 3.70 | **3.12** | 4.5 | Same |
| `text_4` on `hover` | 5.34 | **4.46** | 4.5 | Hovered nav label switches to `text_2` |
| `text_4` on `active` | 5.04 | **4.15** | 4.5 | Selected rows and tabs use `text_1` |
| `#ff3b30` text on `bg` | 5.92 | **3.26** | 4.5 | Light mode uses `error_text` = `text_1` for copy |
| `#ff3b30` text on `surface_2` | 5.32 | **3.40** | 4.5 | Same |
| `btn_text` `#ffffff` on `#ff3b30` | **3.55** | **3.55** | 4.5 | Danger is never a filled button |
| `border_in` on `bg` (input edge) | **1.46** | **1.55** | 3 | Kept for fidelity. The input is still identifiable by its recessed ground, its label and its placeholder, and focus is unmistakable (`text_1` border, ≥ 9.96:1) |
| `border_in` on `surface_2` | **1.32** | **1.62** | 3 | Same: secondary buttons also carry their label at ≥ 4.5:1 |
| `border_sub` / `border_main` (dividers, card edges) | 1.13 / 1.21 | 1.21 / 1.35 | (decorative) | Decorative separation only, never the sole indicator of a control |
| `text_6` (placeholder, disabled) | 2.13–2.37 | 2.03–2.21 | exempt | Placeholders and disabled text are exempt under 1.4.3 |

Also of note for the shared repo: Apple's own dark-mode system red is
`#ff453a`, and `#ff3b30` is its light-mode value. The system uses `#ff3b30` in
both themes.

Re-verify after any palette change:

```python
def lum(h):
    c = [int(h[i:i+2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

def ratio(a, b):
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)
```

## 5. Typography

The SF Pro stack, as in LTB, with native equivalents elsewhere. Weights are 400,
500, 600 and 700 only. Text is rendered with greyscale antialiasing
(`PreferAntialias | NoSubpixelAntialias`), which is Qt's equivalent of
`-webkit-font-smoothing: antialiased`.

| | macOS | Windows | Linux |
|---|---|---|---|
| UI | `.AppleSystemUIFont` (SF Pro, automatic Text/Display optical sizes) → SF Pro Text → Helvetica Neue | Segoe UI Variable → Segoe UI | Helvetica Neue → Noto Sans → Cantarell → Ubuntu → DejaVu Sans |
| Mono | SF Mono → Menlo | Cascadia Mono → Consolas | Noto Sans Mono → DejaVu Sans Mono → Liberation Mono |

No Google Fonts (Inter, Roboto…). `apply_theme()` picks the first installed
family and passes it into the stylesheet.

| `textStyle` / token | px (web) | Weight | Tracking | Colour | Use |
|---|---|---|---|---|---|
| `headline` | 32 | 700 | −0.04em | `text_1` | Page headline |
| `display` | 26 (25.6) | 700 | −0.03em | `text_1` | Key output value ("97.4%") |
| `heading` | 24 | 700 | −0.04em | `text_1` | Dialog / card title (FlipClock "Options") |
| `title` | 16 | 600 | −0.01em | `text_1` | Small titles, drop-zone line |
| `value` | 14 (14.4) | 400 | 0 | `text_2` | Result value |
| `body` | 13 (12.8) | 400 | 0 | `text_4` | Result label, body copy |
| `caption` | 12 | 400 | 0 | `text_4` | Meta, chips, status bar |
| `label` (also `overline`) | 11 (11.2) | 500 | +0.12em, UPPERCASE | `text_4` | Section labels, form-row labels, table headers |
| `mono` | 12 | 400 | 0 | `text_2` | Inline code |
| button | 14 | 600 primary, 500 others | (−0.01em, see §9) | | |
| input | 16 | 400 | 0 | `text_1` | Line edits (combos and spin boxes 14, like LTB's select) |
| extracted text | 14 mono | 400 | 0 | `text_2` | Reading view, line height 1.6 |

Qt pixel sizes are integers, so the rem sizes round (11.2 → 11, 12.8 → 13,
14.4 → 14, 25.6 → 26). Measured with SF Pro at 32 px / 700, "Word Counter" is
192.8 px wide at −0.04em in Qt and 191 px in LTB's screenshot, so the tracking matches.

## 6. Spacing, radius, elevation

**Spacing** is on a 4 / 8 px grid: `xxs 2` (gap between nav rows) · `xs 4` ·
`sm 8` · `md 12` · `lg 16` · `xl 24` · `xxl 32` · `xxxl 40` · `section 48`.
Cards have 24 px padding. Panels use 48 px top and 40 px horizontal padding, with a
400 px content column (560 px when wide). The sidebar is 200 px wide.

| Control | Height |
|---|---|
| Inputs, combos, spin boxes, buttons (default) | 40 |
| `btnSize=sm` buttons, sidebar search | 32 |
| `btnSize=lg` buttons (touch size) | 44 |
| Sidebar rows (`role=nav`) | 36 |
| Tool buttons (icon-only, ghost) | 32 square (28 sm, 40 lg) |
| Tabs (pill) | 28 inside a 3 px track |

**Radius:** `sm 6` (chips, kbd, checkboxes) · `tab 8` (tabs, nav rows, menu
items, small buttons) · `md 10` (inputs, buttons, segmented track, menus,
wells) · `lg 16` (cards, panels, drop zone) · `xl 16` (command palette).
Nothing is rounder than 16.

**Elevation:** there are no shadows anywhere. Depth comes from luminance steps:
page (`bg`) → sidebar (`surface_1`) → cards (`surface_2`) → inputs recessed back
to `bg`. All `ELEVATION` levels have alpha 0, so `apply_shadow()` draws nothing.
Floating things (menus, popovers, the command palette) are separated by a 1 px
`border_main` edge and, when modal, the scrim.

## 7. Motion

| Token | ms | Easing | Use |
|---|---|---|---|
| `instant` / `fast` | 150 | OutCubic | Button hover, colour changes |
| `base` | 200 | OutCubic / InOutCubic | Focus border, tab pill, sidebar collapse |
| `slow` | 250 | OutCubic in, InCubic out | Dialog and scrim fade (FlipClock) |
| `shake` | 250, ±5 px (`shake_distance`) | Linear | Error shake, two oscillations |
| `progress_pulse` | 1200 | Linear | Indeterminate progress slide |

Nothing is longer than 300 ms. Nothing bounces, springs or overshoots. There
are no entrance animations: content appears. Respect the OS reduce-motion
setting by setting durations to 0.

## 8. Iconography

The set in `assets/icons/` is outline only, on a 24 px grid with a 2 px
margin. Each icon uses a 1.75 px stroke with round caps and joins and
`stroke="currentColor"`. That sits between LTB's inline icons (2 px at 14 px
display) and FlipClock's toolbar (1.5 px at 16 px), so the stroke stays
unchanged. `icon(name, color, size)` tints them.

- **Sizes:** 16 px in buttons and nav rows, 20–24 px in empty states and the
  drop zone.
- **Colour:** inactive `text_5`, active `text_1` (LTB `iconCls`). On a primary
  button, use `btn_text`. On a secondary or ghost button, use the label colour
  (`text_4`, `text_1` on hover). `error` only beside an error or a destructive
  action.
- **No wands or sparkles.** Image enhancement is the contrast glyph (`enhance`).
- Icon-only buttons always get a tooltip and an accessible name.

**Names:** `add`, `check`, `chevron-down`, `chevron-left`, `chevron-right`,
`chevron-up`, `clock`, `close`, `copy`, `csv`, `drag-handle`, `enhance`,
`error`, `export`, `eye`, `file`, `fit`, `folder`, `globe`, `handwriting`,
`history`, `image`, `import`, `info`, `json`, `layers`, `library`, `minus`,
`moon`, `more`, `pause`, `pdf`, `play`, `queue`, `retry`, `rotate`, `scan`,
`search`, `settings`, `sidebar-toggle`, `stop`, `sun`, `table`, `text`,
`text-file`, `trash`, `warning`, `xlsx`, `zoom-in`, `zoom-out`. Aliases are listed
in `icons.ALIASES`.

## 9. Qt mapping: which hook implements which component

```python
from quarry.ui.theme import apply_theme, icon, restyle

apply_theme(app, "system")                 # "dark" (default) | "light" | "system"
btn.setProperty("variant", "primary")      # before first show, or:
restyle(dropzone, active=True)             # set dynamic properties + re-polish
```

| System component (LTB / FlipClock) | Qt hook | Looks like |
|---|---|---|
| Primary button (`s.button`, FlipClock "Save") | `QPushButton[variant=primary]` | `btn_bg` fill, `btn_text` 14/600, radius 10, 40 px; hover `btn_hover`, press `btn_pressed`; focus = 2 px `text_1` ring, 2 px gap (6 px double border) |
| Ghost-bordered button (`s.ghostBtn`, FlipClock "Cancel") | `QPushButton` (default) = `[variant=secondary]` | transparent, 1 px `border_in`, `text_4` 14/500; hover: border and label `text_1`; `:checked` = `ghostBtnActive` (`active` fill, `text_1` border) |
| Toolbar toggle (FlipClock bar / sidebar toggle) | `QPushButton[variant=ghost]`, `QToolButton` | no border, `text_4`; hover `hover` + `text_1`; checked `active` |
| Destructive action | `[variant=danger]` | transparent, 1 px `error` border, `text_1` label; hover `hover` |
| Button sizes | `btnSize=sm` / `lg`, `iconOnly=true` | 32 / 44 px; sm uses 13 px text, radius 8; icon-only is square |
| Input (`s.input`) | `QLineEdit`, `QTextEdit`, `QPlainTextEdit` | `bg` (recessed), 1 px `border_in`, radius 10, 16 px text, 40 px; focus border `text_1`, no glow; `invalid=true` border `error` |
| Select (`s.select`) | `QComboBox`, `QAbstractSpinBox` | same as input at 14 px; popup `surface_1`, rows radius 8, selected `active` |
| Output area (`s.outputArea`) | `QTextEdit[role=extracted]` / `[role=code]` | `bg`, 1 px `border_sub`, radius 10, mono 14 / 12, `text_2` |
| Sidebar search with ⌘K pill | `QLineEdit[role=search]` + `QLabel[role=kbd]` | 32 px, 13 px text, radius 8; kbd: 11 px, 1 px `border_in`, radius 5, `text_4` |
| Card (`s.card`, `s.result`) | `role=card`, `role=panel`, `QGroupBox` | `surface_2`, 1 px `border_sub`, radius 16; `interactive` hover `border_in`; `selected` = `active` + `text_1` border |
| Divider (`s.divider`) | `QFrame[role=divider]` | 1 px `border_sub` |
| Sidebar | `role=sidebar` | `surface_1`, 1 px `border_main` right edge |
| Sidebar row | `QPushButton[role=nav]`, `QListView[role=nav]` | 36 px, radius 8, 13 px `text_4`; hover `hover` + `text_2`; checked `active` + `text_1` 500, no accent bar |
| Inspector / status bar / toolbar | `role=inspector` / `statusbar` / `toolbar` | `surface_1` + left / top edge; toolbar `bg` + bottom edge |
| Well / canvas | `role=well`, `role=canvas` | `bg`, 1 px `border_sub`, radius 10 |
| Tab switcher (`TabSwitcher`, FlipClock option toggles) | `QTabBar[variant=segmented]` | track `surface_1` + `border_sub`, radius 10; tabs radius 8, `text_4` → selected `active` + `text_1` |
| Plain tabs | `QTabBar` | the same pill tabs without the track. There is no underline |
| Section / row label (`s.label`) | `QLabel[textStyle=label]` (or `overline`) | 11 px 500, `text_4`, uppercase, +0.12em |
| Page headline (`s.heading`) | `textStyle=headline` | 32 / 700 / −0.04em |
| Result row (`s.rowLabel` / `s.rowValue` / `s.hlValue`) | `textStyle=body` / `value` / `display` | 13 `text_4` / 14 `text_2` / 26 700 −0.03em |
| Status words | `QLabel[tone=…]` | `accent` `text_1` 500 · `success` `text_2` · `warning` `text_1` 600 · `info` / `muted` `text_4` · `danger` `error_text` |
| Chip | `QLabel[role=badge]` (+ `tone`) | 12 px 500, 1 px `border_in`, radius 6, `text_4`; see §10 |
| Progress (`ProgressBar`) | `QProgressBar` | 6 px, `surface_1` track + `border_sub`, `text_1` fill |
| Checkbox / radio | `QCheckBox`, `QRadioButton` | 16 px on `bg`, 1 px `text_4` border; checked `btn_bg` with `btn_text` tick |
| Slider (FlipClock "Size") | `QSlider` | 4 px `border_in` groove, `text_1` fill and 16 px handle |
| Table | `QTableView`, `QHeaderView` | `surface_2`, hairline rows; headers are uppercase labels |
| Menu / popover (command palette surface) | `QMenu`, combo popup | `surface_1`, 1 px `border_main`, radius 10, items radius 8, `active` highlight |
| Tooltip | `QToolTip` | `surface_1`, 1 px `border_in`, `text_2` 12 px |
| Dialog (FlipClock Options) | `QDialog` | `surface_2` ground; title `textStyle=heading`, rows of `label` + control separated by `divider`; actions right-aligned: Cancel (default) then Save (`primary`) |
| Focus-visible | `:focus` on every control | 2 px `text_1` ring (inputs: 1 px border turns `text_1`). Give buttons `Qt.TabFocus` so mouse clicks don't leave a ring |

The size hooks are `btnSize` / `barSize`, not `size`: every QWidget already has a
built-in `size` property, so a `[size="sm"]` selector never matches. Heights are
outer heights and don't change when the focus ring or `invalid` border appears.

### Hooks added in this version

- `textStyle=headline` (32 / 700), `textStyle=label` (uppercase micro-label),
  `textStyle=value` (result value). `overline` is now the same as `label`.
- `role=well` (recessed output area) for QFrame / QWidget.
- Palette tokens `bg, surface_1, surface_2, border_main, border_sub, border_in,
  hover, active, text_1…text_6, btn_bg, btn_text, error, btn_hover, btn_pressed,
  error_text`; `TYPOGRAPHY.label/value/button/input/headline/weight_bold`;
  `SPACING.card_padding/panel_*/tool_button`; `RADIUS.tab`;
  `MOTION.shake/shake_distance`; `OverlayPalette.selection_fill_alpha`;
  `tokens.TEXT_STYLES`, `tokens.blend`, `tokens.ERROR_RED`.

### Where Qt can't match the web original

- **Tracking and uppercase.** QSS has no `letter-spacing` or `text-transform`.
  `apply_theme` installs a `_Typesetter` event filter that applies
  `TEXT_STYLES` to `QLabel[textStyle]` and `QHeaderView`. Button tracking
  (−0.01em, 0.14 px) isn't applied. `QGroupBox` titles aren't uppercased,
  because the font would cascade to the box's children; use a `label` QLabel
  inside a card instead.
- **Opacity hover.** Precomputed colours (`btn_hover`, `btn_pressed`) instead
  of compositing.
- **Focus-visible / outline-offset.** Qt has no `:focus-visible` and no
  outlines. The ring is a border, and on the primary button a 6 px double
  border fakes the 2 px offset.
- **Transitions.** QSS changes are instant; the 150 / 200 ms colour fades and
  the tab-pill slide need `QPropertyAnimation` in widget code.
- **Fractional sizes.** Pixel sizes are integers (see §5).
- **Tooltip corners.** Tooltip windows aren't translucent, so their corners
  are square.
- **Dashed drop-zone border.** Qt draws its own dash pattern, slightly longer
  than the browser's.

## 10. Quarry-specific extensions

Each extension follows one rule of the system.

| Extension | Rule it follows | Implementation |
|---|---|---|
| **OCR overlay** | Monochrome ink; red means "wrong, fix it"; never colour alone | §10.1 |
| **Progress bars** | LTB `ProgressBar`: 6 px track, `text_1` fill | `QProgressBar`. `tone=success` fills `text_2` (done), `warning` `text_4`, `danger` `error` (failed). `barSize=lg` (18 px) carries its label inside, so its fill is `text_5`, which keeps `text_1` copy at 5.1:1 |
| **Drop zone** | A drop target is a recessed input: on drag-over it behaves like focus | `role=dropzone`: `bg`, 1 px dashed `border_in`, radius 16; hover border `text_4`; `active=true` gives a solid `text_1` border and `active` fill |
| **Queue status chips** | Status is a grey level or border weight, never a hue; red only for failure | `role=badge` + `tone`. Done = `success` (`text_2`). Running = `accent` (`active` fill, `text_1`). Queued = `muted` (`text_4`, `border_sub`). Needs review = `warning` (`text_1` border and label). Failed = `danger` (`error` border, `error_text` label) |
| **Error well / invalid field** | Red border plus legible copy | `invalid=true` gives an `error` border. Copy uses `tone=danger`, which is `text_1` in light |

### 10.1 OCR overlay palette

The overlay is drawn **on the document**, which is nearly always light paper,
not on the UI ground. So both themes use the same ink: the light-theme greys,
which read on paper. Confidence is told apart by **stroke style first**, then
grey level. The page canvas draws the dash patterns.

| Token | Value | Stroke | Meaning | On white |
|---|---|---|---|---|
| `conf_high` | `#1d1d1f` (text-1) | solid | ≥ 90 % | 16.8:1 |
| `conf_medium` | `#6e6e73` (text-4) | dashed 4/3 | 60–90 % | 5.1:1 |
| `conf_low` | `#ff3b30` (error) | dotted 1/3 | < 60 % | 3.6:1 |
| `block_title` | `#1d1d1f` | dashed 6/4 (regions) | Heading; also the find-highlight fill | |
| `block_text`, `block_list` | `#6e6e73` | | Paragraph, list | |
| `block_table`, `block_handwriting` | `#555555` (text-2) | | Table, handwriting | |
| `block_figure` | `#8e8e93` (text-5) | | Figure | 3.3:1 |
| `selected` | `#1d1d1f` | 2 px solid | Selected box | |

Fills reuse the stroke colour at `fill_alpha` = 20/255 (≈ 8 %, enough to see
the box without greying out the word) and `hover_fill_alpha` = 46/255
(≈ 18 %). The selection and find highlight is `text_1` at
`selection_fill_alpha` = 46/255.

**Why low confidence is red.** A word below 60 % is a probable misread that
the user should check and correct. That is the same "this value is wrong, fix
it" signal the system reserves `#ff3b30` for (an invalid input), so the red is
an error signal, not decoration. It is never the only cue: the stroke is
dotted and the tooltip gives the percentage.
