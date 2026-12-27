---
paths:
  - "frontend/**"
---

# Frontend design standard: editorial monochrome

The visual standard of the ReadingTracker frontend. The material cards are the reference
implementation: `frontend/src/styles/materials/card.css` and
`frontend/src/pages/materials/card/`. Bring a page to this standard when you rework it, and write
new surfaces to it from the start. Pages that have not been reworked yet (notes, reading log,
cards, forms) still carry the old look; do not restyle them as a side effect of other work.

## Direction

A reading tool that looks like a printed page: black, white and greys, serif headings, small quiet
labels, hairlines instead of boxes. Colour is rare and always means something. Density matters:
a card shows only what it needs and wastes no space under its last element.

## Hierarchy of a surface

Every card or panel is built from the same zones, top to bottom, each one optional:

1. **Eyebrow**: what kind of thing this is, its position in the list, a state word. Small
   capitals, muted, separated by a middle dot.
2. **Title**: the name of the thing, as a real heading element. Under it, one muted line of
   attribution (authors, source).
3. **Signal**: the one live measure of the surface, if it has one (the reading progress bar with
   its visible number).
4. **Facts**: everything else as label/value pairs in a grid.
5. **Tags**: chips. A second group of facts with a title of its own (the forecast, the analytics)
   may follow them.
6. **Footer**: a quiet toggle at the start, the single primary action at the end.

Never render data as a run of `Label: value` paragraphs of equal weight. Never prefix a title with
`Title:` or wrap it in quotes: the heading says what it is.

## Typography

- Headings of content: `var(--font-display)` (system serif, nothing downloaded), weight 700,
  `line-height: 1.15`, `letter-spacing: -0.015em`, `text-wrap: balance`, size `var(--text-lg)`.
- Everything else: `var(--font-body)`.
- Eyebrow and group titles: `var(--text-xs)`, weight 700, `letter-spacing: 0.08em`, uppercase,
  `var(--color-muted-text)`.
- Fact labels: `var(--text-xs)`, weight 500, muted, sentence case. Fact values: body size, weight
  500, `font-variant-numeric: tabular-nums`.
- Any number that sits in a column or changes in place uses `tabular-nums`.
- Do not add a web font. Titles are often in Russian: a display stack must cover Cyrillic.

## Colour

- Text is `--color-text`, secondary text is `--color-muted-text`, surfaces are `--color-surface`.
- Colour carries meaning only: `--color-success-text` for a reached state (`Outlined`),
  `--color-accent` for progress and focus, `--color-link` for links in facts, `--color-error-*`
  for errors. No decorative colour, no gradients, no coloured borders.
- A link that is the title of a card inherits the heading colour and underlines on hover.
- Every colour is a token in `frontend/src/styles/tokens.css` defined with `light-dark()`. Do not
  write a raw colour in a component stylesheet. Both themes are designed, neither is derived.

## Frame, depth and separation

- Frame: `1px solid var(--color-card-border)`, `border-radius: var(--radius-lg)`,
  `box-shadow: var(--shadow-card)`, `padding: var(--card-padding)`. The thick black border of the
  old cards is not used on a reworked surface.
- Zones are separated by a `1px solid var(--color-divider)` hairline with `var(--space-sm)` above
  the content, never by `<hr>` and never by a nested box.
- Chips: `border-radius: 999px`, `var(--color-chip-surface)`, `var(--text-sm)`.

## Spacing and layout

- A surface is a flex column with `gap: var(--space-sm)`. Children carry no vertical margin of
  their own: reset `p`, `h2`, `h3`, `dl`, `dd`, `ul` margins inside it.
- The space under the last element equals the padding of the surface, on every viewport.
  `e2e/layout.spec.ts` checks this for the material lists; extend the check to a surface you
  rework.
- Facts grid: `repeat(auto-fill, minmax(min(8.5rem, 100%), 1fr))`. Use `auto-fill`, not `auto-fit`,
  so that the columns of neighbouring cards line up.
- Lists stay in one column of `var(--content-width)`. Density comes from the grid inside a card,
  not from placing cards side by side.
- Only tokens for spacing, radius and type size. Sizes are `rem`-based: the root font size is the
  fluid unit of the site.

## Actions

- One primary action per surface, in the footer, at the end of the row: inverse fill
  (`--color-inverse` / `--color-on-inverse`), `var(--radius-sm)`, `1rem`, weight 600, no shadow,
  `min-height: var(--tap-min)`, `min-width: 9rem`.
- Secondary controls (disclosure toggles) are text buttons: muted, weight 600, `var(--text-sm)`,
  a chevron that rotates, text colour on hover.
- Under `47.9375rem` the action grows to fill the row next to the toggle.
- Everything tappable is at least `var(--tap-min)` in both dimensions.
- The per-item menu stays the `ActionsButton` in the top corner; keep the header text clear of it
  with `padding-inline-end: var(--tap-min)`.

## Motion

- Animate `transform` and `opacity` only. A hover lifts the surface by `translateY(-2px)` and
  fades in a deeper shadow that lives on a `::after` layer, so that the shadow is not repainted.
- Durations and easings come from the tokens (`--duration-fast`, `--duration-normal`,
  `--ease-out-expo`). List items enter with `.motion-rise-in` and `staggerStyle(index)`.
- Every animation and transition is switched off under `prefers-reduced-motion: reduce`.
- Content that arrives late keeps its place reserved: a surface does not change height when its
  data loads. The exception is a panel the reader opens, such as the analytics: it grows when its
  content arrives.

## Markup

- Title: `<h2>`; a group title inside the surface: `<h3>`. Facts: `<dl>` with a `<div>` per
  `<dt>`/`<dd>` pair. Tags: `<ul aria-label="Tags">`.
- Do not use `<header>` or `<footer>` inside a card: the site styles those elements globally as
  the page header and footer. Use a `div` with a class.
- A disclosure is a `<button aria-expanded aria-controls>` and a panel with `hidden`, not
  `<details>`, when the toggle has to share a row with something else.
- A value typed by a user becomes a link only when it parses as `http:` or `https:`; anything else
  is rendered as text. Open it with `target="_blank" rel="noopener noreferrer"`.

## Code

- Reuse the parts in `frontend/src/pages/materials/card/` (`MaterialCardHeader`, `MaterialFacts`,
  `MaterialTags`, `MaterialLink`, `MaterialCardFooter`). When a second domain needs them, move
  them to `frontend/src/components/` and rename them, instead of copying.
- Class names are BEM with the surface as the block (`material-card__title`). One stylesheet per
  surface under `frontend/src/styles/`, imported by the page or the component that uses it.
  `frontend/src/main.tsx` imports only the sheets every page needs.
- Scope the new look to a class added next to the old ones (`material material-card`). Do not edit
  a shared base rule in `style.css` to restyle one surface: it restyles the pages that have not
  been reworked.
- New tokens go to `tokens.css` first, then get used.

## Tests

- Assert on roles and structure, not on glued text: a heading by its name, a fact through
  `factValues(label)` from `frontend/src/test/facts.ts`, a toggle through
  `getByRole("button", { name })`.
- A visual change is checked on the screens the site is used on: the `mac-4k-*` and `iphone-*`
  Playwright projects, in the light and the dark theme. Take the screenshots with
  `SCREENSHOT_DIR=<dir> npx playwright test screenshots` and look at them.
- `npm run test:e2e` must stay green: it holds the contrast check for both themes, the
  no-horizontal-scroll check, the tap-target check and the padding check.
