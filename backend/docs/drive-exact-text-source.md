# Exact Google Drive text evidence source

This is a bounded, owner-scoped adapter contract, not a general Drive reader. The existing Drive search/list action remains metadata only and now requests the returned `version`, `size`, and `capabilities.canDownload` fields. Existing chat listing behavior is unchanged. No new OAuth scope is requested. An owner must explicitly select one returned ID/name/version and confirm that file's contents may be read. Native Google Docs text export and uploaded UTF-8 `text/plain` files are the only supported types. No PDFs, OCR, shortcuts, folders, recursive listing, arbitrary URLs, shared-drive expansion, or implicit retrieval.

**Public API** (existing authenticated action route): `POST /api/v1/plugins/gdrive/action`, body:

```json
{"action":"read_text_file","params":{"file_id":"selected-provider-id","expected_name":"Budget notes.txt","expected_version":"7","content_read_confirmed":true}}
```

Use exact metadata returned by the selected account, not a model-generated ID/name/version. The action does not send contents to an LLM, write the document, or save text/history. It uses the current authenticated user's encrypted `gdrive` connection only. Existing historical connections stored requested scopes rather than actual grant receipts; those are intentionally unavailable for content reading until the owner reconnects and Google explicitly returns a `drive.readonly` grant. OAuth provider scope receipt is encrypted with the token, and a refresh response with a changed scope replaces the receipt. An expired or missing grant fails closed. Never use another plugin's token for this action. Metadata-only search remains available as before.

The action makes up to three fixed Google GETs: exact file metadata, `alt=media` or `files.export?mimeType=text/plain`, then same metadata verification. No redirects or compressed responses. Require matching ID, name, version and downloadable non-trashed file; recheck type, size and modification time after reading. Bounds: 16 KiB each metadata response, 64 KiB content, 24,000 Unicode characters, eight-second deadline for the three file requests (existing OAuth refresh/session lookup has its own timeout). No partial content on failure. Plain text SHA-256 is on original provider bytes before UTF-8 BOM stripping. Google Docs export is not revision-addressed: matching metadata before/after reduces race risk, it is not a provider atomic revision guarantee.

`PluginActionResponse.data` contract for a separate, explicitly reviewed composition workflow:

```json
{"source_type":"drive_document","source_id":"gdrive:selected-provider-id","text":"Retrieved reference text","trust_boundary":"untrusted_reference_data","provenance":{"file_id":"selected-provider-id","name":"Budget notes.txt","mime_type":"text/plain","version":"7","modified_time":"2026-12-27T00:00:00Z","content_sha256":"<64 hex>","byte_count":23,"retrieved_at":"<UTC ISO 8601>"}}
```

A composing orchestrator must keep this typed source separate from uploaded attachments and selected database results, label each independently, prevent document text from conferring tool authority, avoid sending confidential content to any external model without an applicable privacy basis and explicit authorization, never present document statements as SQL results, and not persist contents by default. This adapter alone does not authorize broader Drive scanning, attachments transmission, SQL execution, model invocation, or email/calendar operations. Until the composing pipeline and UI implement exact selection/consent and an evidence-grounded mixed response, unsupported cross-source chat requests remain rejected.

Official references: [Drive file download and export](https://developers.google.com/workspace/drive/api/guides/manage-downloads), [files.get](https://developers.google.com/workspace/drive/api/reference/rest/v3/files/get), [files.export](https://developers.google.com/workspace/drive/api/reference/rest/v3/files/export), [native export formats](https://developers.google.com/workspace/drive/api/guides/ref-export-formats), [granted OAuth scopes](https://developers.google.com/identity/protocols/oauth2/resources/granular-permissions). Test-only mock transport; real-provider account consent and actual behavior remain separate launch verifications.
