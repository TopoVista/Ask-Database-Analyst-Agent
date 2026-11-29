# Agensi marketplace recheck — 2026-11-29

This is a release-gate record, not an approval claim. It was rechecked against
the public [Agensi Terms of Service](https://www.agensi.io/terms) (last updated
2026-11-27), [SKILL.md format reference](https://www.agensi.io/learn/skill-md-format),
and [creator guides](https://www.agensi.io/learn/for-creators) on 2026-11-29.

## Confirmed public requirements and constraints

- An account is required to list skills. The Terms say an agent connects by
  signing in through Agensi's connector; only one agent can be connected at a
  time, and Agensi no longer supports agent API keys.
- Buyer delivery is through the connected agent. The Terms do not establish a
  buyer-downloadable, independently executable ZIP as the delivery mechanism.
- Marketplace examples and creator materials use `SKILL.md`, supporting files,
  security scanning, listing metadata, and review. They are guidance, not a
  guarantee that any particular host can execute a Python helper script.
- Agensi represents that published skills receive its security scanning and
  review. A local check, archive inspection, or checksum is not approval.
- Account sign-in, payout/KYC, listing metadata, and final submission remain
  creator-controlled external actions. No account, browser, payout, listing,
  or submission action was taken here.

## Packaging conclusion

The existing MetricTrace single-skill archives remain useful local-first,
reproducible artifacts: each has a `SKILL.md`, source/text-only contents,
declared Python dependencies, deterministic archive construction, checksum,
and extracted-runner tests. They are **not** currently claimed as verified
Agensi buyer-delivery artifacts. Their scripts require a compatible host with
authorized Python execution, local-file access, and dependency installation.

The prior 2026-11-28 notes about specific ZIP upload/file-count limits are not
repeated as current requirements because the public material reviewed on this
date did not provide authoritative limits. Recheck the live creator flow
immediately before any manual upload or submission.

## Frozen archive and external-routing boundary

`historical-metric-debugger.zip` remains frozen and must not be overwritten.
It must not be submitted without a separate compatibility review because older
copy refers to an external installed package for unsupported workflows. New
buyer-facing material must not require a seller-operated backend, access code,
or off-platform purchase/sign-up.

## Required manual gates before any submission

1. Recheck the live creator flow, terms, security requirements, and host
   execution capabilities on the intended submission date.
2. Review the exact staged archive for secrets, personal data, unsupported
   host assumptions, and external-routing language.
3. Complete account/payout/KYC requirements using the copyright holder's own
   information.
4. Review the listing preview and explicitly authorize any submission.

No listing was uploaded, submitted, approved, published, priced, or sold.
