# MetricTrace Design System

## 1. Design Principles

- **Restraint over decoration**: Flat architectural surfaces (`#111315`–`#202326`) separated by `1px` borders (`#303438`). Shadows are reserved strictly for elevated overlays, menus, and modal dialogs (`--shadow-overlay`).
- **Evidence before aesthetics**: Never render decorative donut charts, invented KPI sparklines, arbitrary progress bars, or simulated live indicators.
- **Single primary accent**: Champagne brass (`#D5B98C`, hover `#E2C69D`) marks primary actions and active selections. Semantic colors (`#78A98B`, `#C6A15B`, `#D47A73`, `#7F9AB3`) communicate real system or verification states only.

## 2. Color Tokens (`globals.css` & `tailwind.config.ts`)

| Token | Hex | Role |
| --- | --- | --- |
| `--bg` / `--bg-deep` | `#111315` | Application canvas |
| `--bg-nav` | `#141618` | Sidebar & header navigation surface |
| `--panel` | `#191C1F` | Primary surface |
| `--panel-secondary` | `#202326` | Secondary / nested analytical surface |
| `--border` | `#303438` | Primary `1px` dividing line |
| `--border-strong` | `#41464A` | Focused / active border |
| `--fg` | `#ECEBE7` | Primary text |
| `--fg-secondary` | `#B3B6B9` | Secondary text |
| `--fg-muted` | `#969CA2` | Muted metadata & captions |
| `--accent` | `#D5B98C` | Primary brand accent |
| `--accent-strong` | `#E2C69D` | Hover / active accent |
| `--accent-fg` | `#111315` | Text on accent fill |
| `--success` | `#78A98B` | Verified / PASS / completed |
| `--warning` | `#C6A15B` | Warning / partial / unverified claim |
| `--danger` | `#D47A73` | Error / FAIL / contradicted |
| `--info` | `#7F9AB3` | Restrained informational state |

## 3. Typography

- **Interface font**: `IBM Plex Sans` (`--font-sans`), weights `400`, `500`, `600`, natural sentence-case headings.
- **Monospace font**: `IBM Plex Mono` (`--font-mono`) for SQL, hashes, identifiers, execution durations, version numbers, and tabular financial figures (`font-variant-numeric: tabular-nums`).
- **Scale**:
  - Page title: `26–32 px`
  - Major section title: `18–22 px`
  - Component title: `14–16 px`
  - Body text: `13–15 px`
  - Technical metadata: `11–13 px`

## 4. Spacing & Geometry

- **Spacing scale**: `4, 8, 12, 16, 24, 32, 48, 64 px`.
- **Border radii**:
  - Small controls (`xs`/`sm` buttons, badges, chips): `4 px`
  - Standard controls (`md`/`lg` buttons, inputs, panels): `6 px`
  - Larger dialogs and drawers: `8 px`

## 5. Motion

- **Hover / focus**: `120–150 ms` (`cubic-bezier(0.22, 1, 0.36, 1)`).
- **UI & panel transitions**: `160–240 ms`.
- **Artifact reveals**: `250–350 ms`.
- **Accessibility**: `@media (prefers-reduced-motion: reduce)` collapses all transitions and animations.
