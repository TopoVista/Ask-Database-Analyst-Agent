# Release checklist

- [x] Deterministic local replay, reports, CLI, and package metadata implemented.
- [x] Public Agensi terms, format reference, and creator guides rechecked on
  2026-11-29; see `MARKETPLACE_RECHECK_2026-11-29.md`.
- [x] Add the owner-authorized MIT license for Platform/shared engine and separate commercial notices for original premium materials.
- [x] Build wheel/sdist and install from artifacts in a clean environment.
- [x] Test MCP initialization, discovery, replay, report verification, and access rejection with an actual stdio client.
- [x] Test the generated Agensi temporary-script adapter outside the repository.
- [ ] Validate Linux and any claimed agent-host configuration.
- [x] Generate and inspect the single-skill ZIP: 6 text files, 7,572 bytes, no prohibited artifacts or secret-pattern matches.
- [x] Generate SHA-256 checksums for wheel, source distribution, and ZIP.
- [x] Build and validate the separately versioned `0.1.1` archive that removes
  the current-package off-platform-routing text while preserving 0.1.0.
- [ ] Complete creator account, eligible payout/KYC setup, manual upload, and
  independent review/approval.

The 2026-11-29 public recheck confirms security scanning/review guidance and
creator-controlled account/payout requirements, but the current Terms describe
buyer delivery through a connected signed-in agent rather than a verified
buyer-downloadable ZIP. Treat local archives as compatibility candidates, not
approved Agensi deliverables. The frozen 0.1.0 archive must not be uploaded
until its external-routing wording is resolved in an approved new version.
Recheck the live creator flow immediately before submission because marketplace
rules and host capabilities can change.
