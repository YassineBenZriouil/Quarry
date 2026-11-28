# Quarry brand guide

Quarry is a local-first desktop app that takes text and data out of images and
documents: OCR, PDF extraction, tables, structured exports and a searchable
library. This guide defines the identity and the design tokens. The code
version of every token lives in `src/quarry/ui/theme/tokens.py`, which must
match this document exactly.

![Theme preview, light and dark](brand/preview.png)

---

## 1. Name and idea

**Quarry** (noun) is a place where stone is cut out of the ground; (verb) to
extract something with effort. The app does that to images and documents: it
cuts the text and data out of a scan and hands it over as material you can
work with.

The visual language follows from that:

- **Strata.** Content sits in layers: ground, surface, raised. Depth comes from
  tone and a 1px edge, not from glow.
- **Cut stone.** Shapes are flat and geometric, with crisp edges and small
  radii. One chamfered corner (the chisel cut) is the signature detail.
- **Mineral colour.** Warm limestone neutrals, basalt darks, and one accent:
  **Oxide**, the iron-rust colour of freshly cut rock.

We stay away from the generic "AI app" look: no purple or blue gradients, no
glows, no sparkle emoji, no gradient text, no "magic" wands.

### Tagline

> **Get the text out.**

Secondary lines, for the website or store listing:
"Text and tables from any image or PDF, on your own machine." /
"Scan in, data out. Nothing leaves your computer."

## 2. Voice and tone

Quarry talks like a skilled tradesperson: direct, plain and confident, never cute.

| Do | Don't |
|---|---|
| "Extract text" | "Let the magic happen ✨" |
| "3 pages couldn't be read. Try a higher DPI." | "Oops! Something went wrong 😢" |
| "Saved to invoices.xlsx" | "Your file has been successfully exported!" |
| "Runs on this computer. Nothing is uploaded." | "Powered by cutting-edge AI" |

- Use verbs on buttons: *Extract*, *Export*, *Add files*, *Retry*.
- Use sentence case everywhere, including titles and buttons. No all caps
  except file-type labels (PDF, CSV).
- Use numbers, not adjectives: "98% confidence", "1.2 s per page".
- Errors say what happened, then what to do. Don't blame the user.
- Privacy is a fact, not a slogan: state it once and plainly.

## 3. Logo

| Asset | File |
|---|---|
| Mark (colour, light backgrounds) | `assets/brand/quarry-mark.svg` |
| Mark (colour, dark backgrounds) | `assets/brand/quarry-mark-dark.svg` |
| Mark (single colour, `currentColor`) | `assets/brand/quarry-mark-mono.svg` |
| Wordmark (`currentColor`) | `assets/brand/quarry-wordmark.svg` |
| Lockup (light / dark) | `assets/brand/quarry-lockup.svg`, `quarry-lockup-dark.svg` |
| App icon (source) | `assets/brand/quarry-app-icon.svg` |
| App icon PNGs | `assets/brand/png/quarry-{16,32,64,128,256,512,1024}.png` |
| Windows / macOS | `assets/brand/quarry.ico`, `assets/brand/quarry.icns` |

**The mark** is three strata. The top slab has its corner cut off (the chisel
cut, which also reads as a document's folded corner) and is coloured Oxide:
it is the layer being lifted out. The mark is built on a 64-unit grid with
slabs 13–16 units tall and 5-unit gaps, so it still reads at 16 px.

**The wordmark** is a custom lowercase monoline drawn with geometric strokes
(stroke = ⅕ of x-height). It is outlined as strokes in SVG, so it doesn't
depend on any installed font. Never retype "quarry" in a font in its place.

**Rules**

- Clear space around the mark is at least ¼ of its height on every side.
- The smallest sizes are 16 px for the mark and 72 px wide for the lockup.
- The only permitted colourways are: Oxide + Basalt on light; Oxide (dark) +
  Limestone on dark; single colour (any one token colour) for embossing,
  favicons and monochrome contexts.
- Don't rotate, outline, add shadows or gradients to the mark, recolour the
  lower strata in the accent, or separate the slabs further apart.
- **The app icon** sits on a basalt rounded square (824/1024 body, 185 px
  corner radius, macOS grid) with a hairline 8% white inner edge. The lowest
  slab is a step darker, which gives a sense of depth without a shadow. The
  Windows `.ico` uses the full-bleed body without the macOS margin.

## 4. Colour

Two themes share one set of semantic roles. Components use roles, never raw
hex values. Neutrals are slightly warm (limestone / basalt). There is exactly
one brand hue, **Oxide**. Status colours are muted earth tones so they sit
alongside it without clashing.

### 4.1 Semantic roles

| Role | Light | Dark | Use |
|---|---|---|---|
| `bg` | `#F4F2EE` | `#161513` | Window ground |
| `surface` | `#FBFAF8` | `#1C1B18` | Cards, panels, lists |
| `surface_alt` | `#ECE9E3` | `#121110` | Sidebar, table header, status bar |
| `surface_raised` | `#FFFFFF` | `#262420` | Inputs, menus, popovers, dialogs |
| `surface_sunken` | `#EFECE6` | `#11100E` | Image canvas, code wells |
| `border` | `#DDD8CF` | `#34312C` | Dividers, card edges (decorative) |
| `border_strong` | `#8F877B` | `#7A7368` | Control boundaries (≥ 3:1) |
| `text` | `#1F1C18` | `#ECE8E1` | Primary text and icons |
| `text_muted` | `#5E584F` | `#A49D92` | Secondary text (AA on every ground) |
| `text_disabled` | `#A8A196` | `#5F5A52` | Disabled only (exempt) |
| `accent` | `#A3471A` | `#E08A52` | Oxide: primary actions, selection, links |
| `accent_hover` | `#8C3C15` | `#EBA06F` | |
| `accent_pressed` | `#743110` | `#D07740` | |
| `accent_text` | `#FFFFFF` | `#1A0E06` | Text and icons on accent fills |
| `accent_subtle` | `#F5E6DC` | `#33231A` | Selected nav item, chips, active dropzone |
| `success` / `_subtle` | `#2E6B3A` / `#E4EFE5` | `#6DC287` / `#1D2B20` | Done, high confidence |
| `warning` / `_subtle` | `#875800` / `#F6EBD3` | `#E2B445` / `#2E2614` | Low quality, needs review |
| `danger` / `_subtle` | `#B02A20` / `#F8E1DE` | `#F07C70` / `#341C19` | Failed, destructive |
| `danger_hover` | `#952219` | `#F59489` | |
| `danger_text` | `#FFFFFF` | `#1A0806` | Text on danger fills |
| `info` / `_subtle` | `#2A5B88` / `#E0EAF4` | `#80B3E6` / `#18242F` | Neutral notices |
| `focus_ring` | `#A3471A` | `#E08A52` | 2 px keyboard focus ring |
| `selection` | `#F0DCCD` | `#4B3022` | Text and row selection |
| `selection_text` | `#1F1C18` | `#ECE8E1` | |
| `hover` | `#E6E2DB` | `#2A2824` | Neutral hover wash |
| `pressed` | `#DCD7CE` | `#33302B` | Neutral pressed wash, inactive selection |
| `scrim` | `#1F1C18` @ 40% | `#000000` @ 65% | Modal backdrop |
| `shadow` | `#1F1C18` @ 15% | `#000000` @ 50% | Drop-shadow colour |

Tooltips are inverted in light mode (`#1F1C18` on `#F4F2EE` text) and use
`#3A3732` / `#F4F1EB` in dark mode.

On a primary (accent) or danger button, the focus ring uses `text` instead
of `focus_ring`, so it stays visible against the fill.

### 4.2 OCR overlay palette

Overlay boxes are drawn on top of page images. The stroke is opaque and
`stroke_width` = 1.5 px. The fill uses the same hue at alpha 38/255 (≈15%),
or 64/255 when hovered. **Confidence is never shown by colour alone:** the
stroke style also changes (solid = high, dashed = medium, dotted = low).

| Token | Light | Dark | Meaning |
|---|---|---|---|
| `conf_high` | `#2E7D4F` | `#5FCB8A` | ≥ 90% (solid) |
| `conf_medium` | `#B07A00` | `#F0C04A` | 60–90% (dashed 4/3) |
| `conf_low` | `#C2362B` | `#FF7A6E` | < 60% (dotted 1/3) |
| `block_text` | `#2F6FB0` | `#6FAEF0` | Paragraph / line |
| `block_title` | `#A3471A` | `#F09A62` | Heading |
| `block_table` | `#7A5AA8` | `#B497E6` | Table region / cells |
| `block_figure` | `#2D8A86` | `#5CC9C2` | Figure / image |
| `block_list` | `#6B7A2E` | `#B6C75A` | List |
| `block_handwriting` | `#B8457A` | `#F08BB8` | Handwriting |
| `selected` | `#1F1C18` | `#FFFFFF` | Selected box (2 px, plus handles) |

### 4.3 Contrast verification (WCAG 2.2 AA)

Ratios are computed with the WCAG relative-luminance formula, straight from
`tokens.py`. Text needs ≥ 4.5:1. Focus rings and control boundaries
(1.4.11 non-text contrast) need ≥ 3:1. **All 114 checks (57 pairs × 2 themes) pass**, so text-sized
use of every status colour is safe on every ground.

| Foreground | Background | Min | Light | Dark |
|---|---|---|---|---|
| `text` | `bg` | 4.5:1 | 15.18 | 14.94 |
| `text` | `surface` | 4.5:1 | 16.27 | 14.10 |
| `text` | `surface_alt` | 4.5:1 | 14.00 | 15.45 |
| `text` | `surface_raised` | 4.5:1 | 16.97 | 12.69 |
| `text` | `surface_sunken` | 4.5:1 | 14.39 | 15.57 |
| `text_muted` | `bg` | 4.5:1 | 6.29 | 6.79 |
| `text_muted` | `surface` | 4.5:1 | 6.74 | 6.41 |
| `text_muted` | `surface_alt` | 4.5:1 | 5.81 | 7.02 |
| `text_muted` | `surface_raised` | 4.5:1 | 7.04 | 5.77 |
| `text_muted` | `surface_sunken` | 4.5:1 | 5.97 | 7.08 |
| `accent` | `bg` | 4.5:1 | 5.41 | 6.89 |
| `accent` | `surface` | 4.5:1 | 5.80 | 6.50 |
| `accent` | `surface_alt` | 4.5:1 | 4.99 | 7.12 |
| `accent` | `surface_raised` | 4.5:1 | 6.05 | 5.85 |
| `accent` | `surface_sunken` | 4.5:1 | 5.13 | 7.18 |
| `success` | `bg` | 4.5:1 | 5.73 | 8.44 |
| `success` | `surface` | 4.5:1 | 6.14 | 7.97 |
| `success` | `surface_alt` | 4.5:1 | 5.28 | 8.73 |
| `success` | `surface_raised` | 4.5:1 | 6.40 | 7.17 |
| `success` | `surface_sunken` | 4.5:1 | 5.43 | 8.80 |
| `warning` | `bg` | 4.5:1 | 5.48 | 9.43 |
| `warning` | `surface` | 4.5:1 | 5.88 | 8.90 |
| `warning` | `surface_alt` | 4.5:1 | 5.06 | 9.74 |
| `warning` | `surface_raised` | 4.5:1 | 6.13 | 8.00 |
| `warning` | `surface_sunken` | 4.5:1 | 5.20 | 9.82 |
| `danger` | `bg` | 4.5:1 | 5.87 | 6.80 |
| `danger` | `surface` | 4.5:1 | 6.29 | 6.42 |
| `danger` | `surface_alt` | 4.5:1 | 5.42 | 7.03 |
| `danger` | `surface_raised` | 4.5:1 | 6.57 | 5.77 |
| `danger` | `surface_sunken` | 4.5:1 | 5.57 | 7.08 |
| `info` | `bg` | 4.5:1 | 6.37 | 8.26 |
| `info` | `surface` | 4.5:1 | 6.82 | 7.80 |
| `info` | `surface_alt` | 4.5:1 | 5.87 | 8.54 |
| `info` | `surface_raised` | 4.5:1 | 7.12 | 7.01 |
| `info` | `surface_sunken` | 4.5:1 | 6.04 | 8.61 |
| `accent_text` | `accent` | 4.5:1 | 6.05 | 7.15 |
| `accent_text` | `accent_hover` | 4.5:1 | 7.58 | 8.83 |
| `accent_text` | `accent_pressed` | 4.5:1 | 9.59 | 5.76 |
| `danger_text` | `danger` | 4.5:1 | 6.57 | 7.23 |
| `danger_text` | `danger_hover` | 4.5:1 | 8.33 | 8.77 |
| `accent` | `accent_subtle` | 4.5:1 | 4.96 | 5.68 |
| `text` | `accent_subtle` | 4.5:1 | 13.93 | 12.32 |
| `success` | `success_subtle` | 4.5:1 | 5.42 | 6.85 |
| `warning` | `warning_subtle` | 4.5:1 | 5.18 | 7.73 |
| `danger` | `danger_subtle` | 4.5:1 | 5.26 | 5.90 |
| `info` | `info_subtle` | 4.5:1 | 5.84 | 7.14 |
| `selection_text` | `selection` | 4.5:1 | 12.79 | 9.85 |
| `text` | `hover` | 4.5:1 | 13.14 | 12.05 |
| `text` | `pressed` | 4.5:1 | 11.84 | 10.76 |
| `text_muted` | `hover` | 4.5:1 | 5.45 | 5.48 |
| `focus_ring` | `bg` | 3:1 | 5.41 | 6.89 |
| `focus_ring` | `surface` | 3:1 | 5.80 | 6.50 |
| `focus_ring` | `surface_raised` | 3:1 | 6.05 | 5.85 |
| `border_strong` | `surface` | 3:1 | 3.40 | 3.67 |
| `border_strong` | `surface_raised` | 3:1 | 3.55 | 3.30 |
| `border_strong` | `bg` | 3:1 | 3.17 | 3.89 |
| tooltip text | tooltip bg | 4.5:1 | 15.18 | 10.51 |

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

The UI uses each platform's native face, so Quarry feels at home everywhere.
Extracted text uses a monospace, so columns, receipts and tables keep their
alignment.

| | macOS | Windows | Linux |
|---|---|---|---|
| UI | SF Pro (`.AppleSystemUIFont`) | Segoe UI Variable → Segoe UI | Inter → Noto Sans → Cantarell → DejaVu Sans |
| Mono | SF Mono → Menlo | Cascadia Mono → Consolas | JetBrains Mono → Noto Sans Mono → DejaVu Sans Mono |

`apply_theme()` picks the first family that is installed (via QFontDatabase)
and passes it into the stylesheet.

| Token | px | Weight | Use |
|---|---|---|---|
| `display` | 26 | 600 | Empty states, onboarding |
| `heading` | 20 | 600 | Page headings |
| `title` | 15 | 600 | Card, panel and dialog titles |
| `body_large` | 14 | 400 | Extracted text (mono) |
| `body` | 13 | 400 / 500 | Default UI text; buttons at 500 |
| `small` | 12 | 400 | Tooltips, status bar, table headers (600) |
| `caption` | 11 | 400 / 600 | Badges, meta, overlines |

Line height is 1.45 for body text and 1.55 for extracted text. Use weight and
size for emphasis, never colour alone. Overline labels are sentence case and
not tracked out.

## 6. Spacing, radius, elevation

**Spacing** follows a 4 px scale: `2, 4, 6, 8, 12, 16, 20, 24, 32, 40`
(`xxs … page`). Controls are 32 px tall (26 px small, 40 px large). The
sidebar is 232 px wide and the toolbar 44 px tall. Inside cards, use 16 px of
padding and 12 px gaps between rows.

**Radius:** `sm 4` (checkboxes, badges, scroll handles) · `md 6` (buttons,
inputs) · `lg 8` (cards, menus, views) · `xl 12` (dialogs, dropzone) ·
`pill 999`. Radii stay small: this is cut stone, not pebbles.

**Elevation:** almost everything is flat (level 0) and separated by a 1 px
`border` and a tone step. Qt stylesheets can't draw shadows, so apply them
with `QGraphicsDropShadowEffect` and `palette.shadow`, and only on things
that float:

| Level | Blur | Y offset | Alpha × shadow | Use |
|---|---|---|---|---|
| 0 | 0 | 0 | 0 | Default |
| 1 | 8 | 1 | 0.6 | Toasts, dragged card |
| 2 | 18 | 4 | 0.8 | Menus, popovers |
| 3 | 32 | 10 | 1.0 | Dialogs |

## 7. Motion

Motion explains a change. It never decorates. Respect the OS reduce-motion
setting by setting durations to 0.

| Token | ms | Easing (`QEasingCurve`) | Use |
|---|---|---|---|
| `instant` | 80 | OutCubic | Hover and press colour changes |
| `fast` | 140 | OutCubic | Checkmarks, chevrons, toggles |
| `base` | 200 | InOutCubic | Panel slide, list insert / remove, sidebar collapse |
| `slow` | 280 | OutCubic in / InCubic out | Dialogs, page transitions |
| `progress_pulse` | 1400 | Linear | Indeterminate progress sweep |

Elements enter with ease-out and leave with ease-in, and leaving is about 20%
faster than entering. Nothing bounces or overshoots. Animate opacity and
position, never size of text.

## 8. Iconography

The set is in `assets/icons/`. Each icon is drawn for Quarry on a 24 px grid
with a 2 px live-area margin. It uses a 1.75 px stroke with round caps and
joins and `stroke="currentColor"`. Solid details (dots, the contrast half)
use `fill="currentColor"`. `icon(name, color, size)` tints them.

- **Sizes:** 16 px (inline, buttons) and 18 px (sidebar, toolbar). 24 px is
  for empty states. Don't scale strokes; ask for the size you need.
- **Colour:** `text` by default, `text_muted` for inactive navigation,
  `accent` for the selected nav item, `accent_text` on primary buttons, and
  status colours only next to status text.
- **No wands or sparkles.** Image enhancement is the **contrast** glyph
  (`enhance`).
- **Document glyphs** share one silhouette with a folded corner, which echoes
  the mark's chisel cut. File types are told apart by their contents (rows,
  grid, braces), never by tiny lettering.
- Icon-only buttons always get a tooltip and an accessible name.

**Names:** `add`, `check`, `chevron-down`, `chevron-left`,
`chevron-right`, `chevron-up`, `clock`, `close`, `copy`, `csv`,
`drag-handle`, `enhance`, `error`, `export`, `eye`, `file`, `fit`,
`folder`, `globe`, `handwriting`, `history`, `image`, `import`, `info`,
`json`, `layers`, `library`, `minus`, `moon`, `more`, `pause`, `pdf`,
`play`, `queue`, `retry`, `rotate`, `scan`, `search`, `settings`,
`sidebar-toggle`, `stop`, `sun`, `table`, `text`, `text-file`, `trash`,
`warning`, `xlsx`, `zoom-in`, `zoom-out`.
**Aliases:** `cancel`→stop, `language`→globe, `pen`→handwriting,
`start`→play, `delete`→trash, `plus`→add, `contrast`→enhance,
`excel`/`spreadsheet`→xlsx, `sidebar`→sidebar-toggle, and others listed
in `icons.ALIASES`.

![Icon set](brand/icons.png)

## 9. Using the theme in code

```python
from quarry.ui.theme import apply_theme, icon, restyle

apply_theme(app, "system")                 # "light" | "dark" | "system"; optional scale=1.0
btn.setProperty("variant", "primary")      # before first show, or:
restyle(dropzone, active=True)             # set dynamic properties + re-polish
btn.setIcon(icon("import", color=LIGHT.accent_text, size=16))
```

The stylesheet responds to these dynamic properties:

| Widget | Property = values |
|---|---|
| QPushButton | `variant` = primary · secondary (default) · ghost · danger; `btnSize` = sm · lg (32 px default, 26 sm, 40 lg); `iconOnly` = true (square); `role` = nav (checkable sidebar item, 36 px) |
| QToolButton | ghost by default; `variant` = primary · secondary · danger; `btnSize` = sm · lg (28 px square default, 26 sm, 40 lg); `role` = nav |
| QFrame / QWidget | `role` = card · dropzone · sidebar · inspector · toolbar · statusbar · panel · canvas · divider. A card also takes `interactive` = true and `selected` = true; a dropzone takes `active` = true. A plain QWidget needs `WA_StyledBackground`. |
| QLabel | `textStyle` = display · heading · title · body · muted · caption · overline · mono; `tone` = accent · success · warning · danger · info · muted; `role` = badge (combine with `tone`) · kbd |
| QLineEdit | `role` = search; `invalid` = true |
| QTextEdit / QPlainTextEdit | `role` = extracted (mono reading view) · code; `invalid` = true |
| QProgressBar | 6 px bar by default; `tone` = success · warning · danger; `barSize` = lg (18 px with text) |
| QTabBar / QTabWidget | underline tabs by default; `variant` = segmented |
| QListView / QListWidget | `role` = nav |

The size hooks are `btnSize` / `barSize`, not `size`: every QWidget already has a
built-in `size` property, so a `[size="sm"]` selector never matches. Heights are
outer heights (border + padding included) and don't change when the 2 px focus
ring or the `invalid` border appears; line edits, combos and spin boxes are 32 px.

Focus rings are 2 px. Qt has no `:focus-visible`, so give buttons
`Qt.TabFocus` so that a mouse click doesn't leave a ring behind.
