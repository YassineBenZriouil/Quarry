# ADR 0010 — UI built on the ybz design system

Status: accepted · 2026-11 · replaces the visual identity in the 2.0 brand guide

## Context
Quarry 2.0 shipped with its own brand: an "oxide" rust-orange accent (`#A3471A`), warm
greys for the light and dark themes, a stone texture and decorative icon tiles. The same
author also builds Life Toolbox (LTB) and FlipClock, and both already share one visual
language: Apple-HIG derived, black and white, flat, no shadows, with `#ff3b30` as the only
colour, meaning "error".

Keeping a separate Quarry brand had costs:

* It was a second set of tokens, previews and rules to maintain, for one product.
* Quarry looked unrelated to the author's other products, although all three come from
  the same person and are shown side by side in the same portfolio.
* The warm accent competed with the user's documents, which are the content the UI
  should defer to.

The system has no repository of its own yet. LTB's tokens (`context/design.md`,
`src/index.css`, the `--c-*` custom properties) are the de-facto source, and FlipClock
shows how the system applies outside the web (its Options dialog, toolbar and toggles).
A `ybz-design-system` repo is planned and will become the canonical source.

## Decision
Quarry adopts the ybz design system and drops its own brand. Only the mark (three stacked
slabs with a chisel cut) and the wordmark remain Quarry-specific, and both are now
monochrome. The details are in [docs/brand.md](../brand.md).

* **Tokens one to one with LTB.** `src/quarry/ui/theme/tokens.py` defines `bg`,
  `surface_1`, `surface_2`, `border_main`, `border_sub`, `border_in`, `hover`, `active`,
  `text_1` … `text_6`, `btn_bg`, `btn_text`, `error` and `scrim` with LTB's exact values
  in both themes. Dark is the default. Type is the SF Pro stack on macOS, Segoe UI
  Variable on Windows and common sans-serifs on Linux, with the LTB scale.
* **Legacy role aliases kept.** The semantic roles that UI code already uses (`surface`,
  `text_muted`, `accent`, `success`, `warning`, `danger` …) stay as aliases onto the new
  tokens, so existing widgets keep working. `accent` is now `text_1`: white in dark,
  near-black in light. New code uses the token names.
* **Qt mapping through dynamic properties.** Components map to the system through
  properties the stylesheet matches: `variant` (primary, secondary, ghost, danger),
  `role` (card, sidebar, nav, well, dropzone, badge …), `textStyle` (headline, label,
  value …), `tone`, `btnSize` and `invalid`. `restyle()` sets them and re-polishes.
* **Layout from LTB and FlipClock.** A 200 px LTB-style sidebar, pages with a 32 px
  headline and cards, one primary action per screen, Settings and dialogs laid out like
  FlipClock's Options dialog.
* **Motion.** Nothing longer than 300 ms, no entrance animations, an error shake on
  invalid input, and all durations set to 0 when the app setting or the OS asks for
  reduced motion.
* **What Qt can't match.** QSS has no `letter-spacing`, `text-transform`, opacity,
  `:focus-visible`, outline offset or transitions. Quarry works around these with an
  event filter for tracking and uppercase, precomputed hover and pressed colours, a
  border-based focus ring (a double border on the primary button to fake the offset),
  and `QPropertyAnimation` where a transition matters. Button tracking, fractional font
  sizes, rounded tooltip corners and the browser's exact dash pattern are not matched.
  The full list is in docs/brand.md §9.

## Consequences
+ Quarry, LTB and FlipClock look like one family, and one set of rules covers all three.
+ Fewer decisions to maintain in Quarry: no brand palette, no texture, no previews of a
  second identity.
+ The document is the only thing with colour on screen, so OCR results are easier to read.
+ Red has one meaning everywhere, including the OCR overlay, where it marks
  low-confidence words.
− Quarry has no brand colour. It is recognisable only by its mark, wordmark and layout.
− The light-mode contrast exceptions in LTB's palette are inherited as they are
  (`text_3`, `text_5`, `text_4` on hover and active, red copy, red-filled buttons, input
  borders). They are documented with workarounds in docs/brand.md §4.4 and left for the
  shared repo to fix.
− Dialogs are frameless to match FlipClock, so Quarry draws its own title and close
  button and loses some native window behaviour.
− Letter-spacing and uppercase labels depend on an event filter, which costs a little
  per widget and only covers `QLabel[textStyle]` and `QHeaderView`.
− Until the `ybz-design-system` repo exists, the tokens are copied by hand and must be
  kept in sync with LTB. When the repo exists, Quarry's tokens should be generated
  from it.
