# MetricTrace Frontend Design Audit

Date: 2026-11-29  
Branch: `codex/metrictrace-foundations`

## Scope Audited

Inspected across the Next.js App Router frontend (`frontend/src/app/`, `frontend/src/components/`), global styles (`globals.css`, `tailwind.config.ts`), Playwright visual suite (`e2e/visual-inspect.spec.ts`), and rendered desktop screenshots (`1280×720` / `1440×900`):

- Application shell: `layout.tsx`, `Sidebar.tsx`, `Header.tsx`, `ConnectionSelector.tsx`
- Investigation workspace: `ChatInterface.tsx`, `ExecutiveOverviewGrid.tsx`, `QueryInput.tsx`, `PdfUploadButton.tsx`, `ThinkingSteps.tsx`, `DocumentEvidencePanel.tsx`, `ResultsPanel.tsx`, `ChartRenderer.tsx`
- Specialist pages: `replay/page.tsx`, `dataset-diff/page.tsx`, `sql-regression/page.tsx`, `join-audit/page.tsx`, `contracts/page.tsx`, `shadow-runs/page.tsx`, `decision-receipts/page.tsx`, `incidents/page.tsx`, `lineage/page.tsx`, `investigations/page.tsx`, `sources/page.tsx`, `connections/page.tsx`, `datasets/page.tsx`, `schema/page.tsx`, `history/page.tsx`, `simulation/page.tsx`, `specialists/page.tsx`, `evaluation/page.tsx`
- Public landing & auth: `app/page.tsx`, `components/landing/ChartPreview.tsx`, `(auth)/sign-in/`, `(auth)/sign-up/`

## Concrete Findings

1. **Duplicated Navigation & Marketing Shell**
   - `Header.tsx` renders a second horizontal pill navigation bar (`Workspace`, `Investigations`, `Replay Lab`, `Data`, `Contracts`, `Alerts`) directly duplicating `Sidebar.tsx`.
   - `Header.tsx` displays a pulsing `"LIVE OS"` badge even when no database or live stream is active.
   - `Sidebar.tsx` renders a marketing subtitle under every navigation item, rainbow-colored icon badges, `"INVESTIGATION OS"` brand subtitle, and a bottom promotional `"EVIDENCE FIRST"` card with a blur glow.
2. **Decorative & Fabricated Dashboard Elements on Homepage**
   - `ExecutiveOverviewGrid.tsx` renders 5 KPI cards with decorative SVG sparklines (`Capabilities Ready: 10`, `Evidence Modes: 3`, `Verification Gates: 100%`, `DAG Budget: 6 Tasks`, `Contract Guard: Active`) that do not represent live user data.
   - Renders a decorative `"10 Modules"` donut chart and 4 arbitrary percentage progress bars (`96%`, `92%`, `88%`, `84%`) with no measured backing.
   - Because of the tall bento grid, at `1280×720` the bottom of the workflow table is pushed down behind the pinned composer bar, requiring scrolling before the user sees the composer clearly.
3. **Excessive AI-Template Visual Patterns**
   - Heavy `rounded-2xl` (16 px) radii on every card, button, and badge (`button.tsx`, `card.tsx`, `badge.tsx`).
   - Scattered `backdrop-blur-xl`, radial ambient gradients, `shadow-glow-accent`, `shadow-glow-blue`, `metric-value-accent` gradient text, `animate-pulse-glow` dots, and `hover:-translate-y-0.5` button lifts.
   - Generic AI copy (`"AI Investigation Copilot"`, `"Investigation OS"`, `"Ask MetricTrace"` with sparkle icon, `"LIVE OS"`).
4. **Typography & Contrast**
   - Uses `Space Grotesk` + `JetBrains Mono` with frequent `text-[10px] uppercase tracking-[0.22em]` micro-labels.
   - Replacing with `IBM Plex Sans` + `IBM Plex Mono` (with `tabular-nums` for all financial/numerical cells) and natural sentence-case headings improves technical legibility.
5. **Public Landing Page (`app/page.tsx`)**
   - Follows the generic AI SaaS template: centered hero, 3 blurred ambient blobs, 4-stat pill row, 6 identical feature cards, and generic CTA.
   - Should be replaced with an editorial, asymmetric product narrative centered on an interactive demonstration using the canonical four-way replay revenue fixture (`A=2,400,000`, `B=2,100,000`, `C=2,220,000`, `D=1,800,000`).
6. **Replay Lab & Specialist Pages**
   - `replay/page.tsx` uses heavy radial glow header backgrounds (`bg-[radial-gradient(...)]`), `rounded-2xl` nested cards, and `text-3xl` promotional hero framing instead of a compact, precision engineering matrix and waterfall decomposition.

## Target Direction

- **Palette**: Flat architectural dark surfaces (`#111315` canvas, `#141618` navigation, `#191C1F` primary surface, `#202326` secondary surface, `#303438` border, `#41464A` strong border), `#ECEBE7` primary text, `#B3B6B9` secondary text, `#969CA2` muted text, `#D5B98C` primary champagne-brass accent (`#E2C69D` strong), and semantic `#78A98B` / `#C6A15B` / `#D47A73`.
- **Geometry**: `4px` small controls, `6px` standard controls, `6–8px` panels, `8–10px` dialogs, thin `1px` dividing lines, zero decorative glows/gradients/blobs/donuts/progress bars.
- **Motion**: Restrained ease-out transitions (`120ms`–`280ms`) reflecting actual state changes, strictly respecting `prefers-reduced-motion`.
