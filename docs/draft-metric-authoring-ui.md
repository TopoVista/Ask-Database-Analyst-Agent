# Dormant metric-definition authoring UI (standalone test prototype)

**Not integrated, not a live capability. Do not render this component in a user workspace until the authoring endpoint and every consumer binding gate are independently verified and released.** No new public path, fake endpoint, network, storage, provider, query, source mutation, or automatic action is introduced.

The isolated component consumes a typed owner/authorized ready capture/table context and optional existing authored definition. It validates count or exact numeric sum and a single optional permitted text equality filter; it displays the owner's declared report interval/grain as unverified scope. Candidate identity, source, reference, period, grain and unit are fixed; an unchanged rule cannot be appended. A first baseline must be attested as the previously reported rule. The review step creates one opaque request ID and captures exact inputs before the explicit callback. Before callback, fresh context hash and expected version are compared; changed inputs fail closed; same request ID is reused after a callback error, and pending work cannot submit twice.

Tests use a mock callback only. The future adapter must use authoritative server owner/ready capture state, correct current scope and latest version, and treat all UI validation as advisory. The server independently validates provenance, author permission, exact snapshot metadata, idempotency, and consumer manifest/semantic coverage. A future integrated parent should key the component by authenticated workspace/metric identity and reset it on account switch, never retain a prior context or question across accounts; do not claim this component establishes security isolation on its own.

## Proof
- 17 pure Node test cases (exact typed payload, required/invalid dates and metadata, owner denial, candidate no-op, stale review).
- 2 actual isolated Playwright browser tests (390px and 1440px; required error focus, review heading focus, zero horizontal overflow, explicit callback, failure/retry same exact payload, pending duplicate guard, candidate stale version and unavailable workspace). Screenshots are mock/synthetic only.
- TypeScript no-emit check.
- No route, API or shared style file was edited.

Run from frontend with installed lockfile dependencies:
- node --test tests/metric-authoring.test.cjs
- node --test tests/metric-authoring-browser.test.cjs (use METRICTRACE_TEST_BROWSER for an existing separate headless Chromium/Brave executable; optional METRICTRACE_PROOF_DIR for synthetic screenshots)
- node node_modules/typescript/bin/tsc --noEmit --incremental false

Final rerun: 19/19 total tests passed, targeted ESLint passed, complete frontend TypeScript no-emit passed. Actual desktop/mobile synthetic screenshot proof visually inspected. No production deployment/build was requested or performed.
