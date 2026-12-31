# Proposed definition classification after migration 025

Design only. No migration, consumer change, production backend restart or permission
change is part of this work.

At PR #52, the origin foreign key protects a referenced definition, but deleting
the origin leaves the definition intact. Both dormant binding entry points can
then return `LEGACY_UNCHANGED`. Neither the SQL hash nor the capture witness
establishes how a definition was created.

## Additive PostgreSQL rollout

1. Keep authoring disabled. Drain definition writers and exclude concurrent
   writes through cutover. Inventory definitions against a trusted pre-authoring
   snapshot or independently audited creation history. Add a nullable
   `metric_definitions.origin_kind` with **no default**.
2. Backfill `legacy` only for confirmed pre-authoring IDs with no origin.
   Reconcile any existing authored IDs against independent creation records
   and intact, matching provenance before marking them `authored`. Missing
   history, missing evidence, unexpected origins, mixed histories or conflicts
   halt cutover. Keep unresolved rows unavailable. Never infer legacy by
   subtracting the origin table from the definitions table.
3. Reconcile counts and identities again under lock. Enforce non-null and a
   closed check for the two values. Use database triggers to reject marker
   changes, definition reparenting, new legacy inserts and origin updates or
   deletions. Protect metric workspace ownership too. Preserve 025's primary
   key, restrictive foreign keys and workspace request uniqueness.
4. Add deferred constraint triggers on **both** tables. At commit, check the
   final pair by definition ID under the definition lock. Require exactly one
   origin for authored and zero for legacy. Match the metric workspace, source
   workspace and reference version's source. Validate existing rows explicitly
   before enabling the triggers for ongoing writes. Reject incompatible old
   writers, including any that omit the marker.
5. Before enabling writes, test direct invalid writes, retries, races and
   rollback on isolated PostgreSQL. Upgrade all readers and workers first.
   If rollout fails, keep authoring off and retain markers and evidence.
   Never roll back to absence-based routing with authored data present.

## Future writes and reads

Within the existing owner-checked workspace transaction, recheck membership,
reference and expected revision. Classify and verify any retry or parent before
reuse. Insert the definition with the server-set `authored` marker and its
origin in that same transaction. Commit both or roll back both. No legacy
conversion or client-supplied marker. Any future non-authored writer needs a
separately reviewed classification before it can resume.

Authorize each use. Load the definition, owning metric and complete origin in
one consistent snapshot. Check origin existence by definition ID alone so a
workspace mismatch cannot hide a row. A failed, filtered, ambiguous or skipped
lookup must block. Only a confirmed empty lookup can become `None`.

For the proposed replay gate, use `classify_for_replay` on each trusted pair.
Stored markers remain strictly lowercase. The helper maps `DefinitionKind.LEGACY`
to `LEGACY` and `DefinitionKind.AUTHORED_REQUIRES_BINDING` to `AUTHORED`.
A classification error stops the entire replay request. Neither label
authorizes execution.

Classify every revision before binding, including both comparison inputs.
Block classification errors and mixed pairs. Only explicit legacy without an
origin retains the old path. Authored shape still requires full digest, SQL,
source and reference checks, bounded manifest and object verification, physical
schema compatibility and applicable chronology checks. Grain and period remain
attested. Apply this before replay, observations, schedules, workers, shadow
runs, promotion, lineage and receipt/export generation.

## Lifecycle and retention

Promotion, retirement and revocation preserve origin kind and historical actor.
Recheck current authority and lifecycle at use, including queued work. Revoked
access or unavailable evidence blocks use. Retain linked definitions, origins,
actor attribution, sources, reference versions and capture evidence together.
Block cascading loss. Require a separately reviewed archival or erasure policy
before enabling writes. Never strip provenance to keep a definition usable or
rewrite historical receipts.
