---
version: ledger
colors:
  background: "#f4f6f5"
  foreground: "#182f31"
  panel: "#ffffff"
  navigation: "#e5eeeb"
  accent: "#126458"
  success: "#14694d"
  danger: "#a43f35"
typography:
  interface:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
  display:
    fontFamily: "Georgia, Times New Roman, serif"
  evidence:
    fontFamily: "IBM Plex Mono, ui-monospace, monospace"
rounded:
  card: "2px"
  control: "2px"
spacing:
  page: "clamp(16px, 4vw, 48px)"
  section: "1.75rem"
components:
  evidence-register:
    backgroundColor: "panel"
  replay-result:
    fontFamily: "evidence"
---

## Visual world: the audited ledger
MetricTrace's native object is a financial/data reconciliation worksheet. The product is not a decorative analytics dashboard. The visual system is cool paper, ink and deep teal rules, with a compact archival navigation rail, restrained semantic color, broad whitespace at narrative edges and dense tabular evidence. The public local calculator uses an editorial masthead and a dark evidence figure; the private shell uses the same metric assurance identity with light operational surfaces. No generic gradients, metric filler, or decorative status chips.

## Type
IBM Plex Sans is the interface voice and IBM Plex Mono the exact values, identifiers and hashes. Georgia is an intentional, widely available editorial contrast for the report title only; not a decorative body or third-party font request. Numeric amounts use tabular figures. Large headings explain the specific business decision, not a category slogan.

## Color and states
Ink and teal provide the main action hierarchy. Red means recorded breach/error/negative warning; green means validated result; amber means unavailable or uncertain. Color is always paired with text. A missing value is never displayed as zero or green. Use the CSS tokens in ledger.css; avoid old dark literal surface colors in private UI. Keep storage limits and local vs private evidence explicit.

## Hierarchy and interaction
Daily metric workspace, replay, contracts and receipts are primary navigation; existing operations/data and expert tools remain reachable. The daily inbox is a four-column register, not repeated generic cards; mobile shows labeled records. Replay is a 2×2 worksheet with independently inspectable identity, exact allocation and report comparability. Public hero computes the bundled local synthetic fixture via existing engine, then lets users select A/B/C/D with real included rows, rule and exact amount; the visual allocation bridge is just the ratio of actual synthetic contributions and exact labels, not a data-dependent claim about a user's workspace. Editable review below remains independent and no receipt is generated until the explicit compare action. Accessible focus and reduced-motion preserved. Private signed-out pages explain the workflow and access state without fabricated private values.
## Verification
This is a presentation-only redesign from merged main; no backend, permission, storage, or API changes. Preserve the existing report-comparison and tenant/actor scope logic, all existing controls and local review behavior. Preview desktop/mobile and keyboard interaction, signed-out private gate, account-specific evidence in approved fixtures and production build before release. Do not merge based on a static screenshot or a generic design score.
