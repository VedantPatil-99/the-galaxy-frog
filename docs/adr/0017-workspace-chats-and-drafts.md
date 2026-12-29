# 0017. Store private chats and revisioned prompt drafts

Accepted 2026-11-22.

W4.1 creates a chat table under the owning notebook. FastAPI verifies the notebook owner
before loading, creating, renaming, or saving a chat. Each lookup includes the notebook ID.
Row-level security is enabled with no direct browser policy. PostgreSQL is authoritative
and the browser uses the existing authenticated FastAPI proxy.

The chat list returns names, timestamps, and whether each chat has draft text. It uses an
index starting with the notebook ID. One chat detail loads its prompt. The picker reflects
pending browser edits immediately and uses the chat URL for Back and Forward navigation.
A create request has a client-generated chat ID so
retrying the same creation reopens it. A draft save compares the revision in a single
database update. Identical retries return the current revision. Different text from a
stale revision gets a conflict. The browser preserves the local edit during review and
uses the revision of the reviewed copy if the user confirms replacement.

The editor records each unsynced edit in browser storage before the 350 ms server-save
debounce. Recovery keys include the verified account, notebook, and chat. Returning to
the same account in the same browser restores the remembered composer. The last recovery
copy remains on the device until the server acknowledges that exact edit or the user
chooses the saved version after a conflict. A save acknowledgement leaves newer edits
available for recovery. Quick questions use a notebook-specific browser draft.

The editor attempts a server save on blur, navigation, and when connectivity returns.
Sign-out allows up to 750 ms for the active save and then proceeds. A recovery copy may
remain in the browser profile after sign-out. The app opens it only inside the matching
authenticated workspace. Browser profile access or clearing site data affects these
copies. The URL stores only the chat and notebook IDs or the quick-question selection.

The existing selected-passage answer operation continues to validate citations before display.
W4.2 introduces durable answer history and generation runs using the chat identity.

Each verified browser session owns its mounted workspace, pending API requests and
draft acknowledgements. An account change aborts old requests, discards their responses,
and unmounts the previous workspace. The browser validates account ownership before
restoring chat or notebook navigation. Local recovery copies still use the verified
account, notebook and chat so the same owner can recover unsynced text after signing
back in. See [ADR 0010](0010-private-workspace-auth.md#w41-browser-account-changes).

## W4.2 first saved answer

A named chat can submit a saved draft with exactly one pasted-text source, version and
block. PostgreSQL serializes admissions per chat and enforces one active run. It stores
the ordered turn and queued run together with the model policy and a digest of the
validated passage, then clears only the accepted draft revision. An exact replay returns
the original turn and run. It never clears a later draft. A browser tab keeps an
unconfirmed submission briefly, scoped to the verified owner, notebook and chat.

The workspace worker freezes the exact excerpt and commits a possible-dispatch marker
before sending the question and excerpt to loopback Ollama. The worker uses an
admission grant capped at ten minutes and the verified access token's expiry. It checks
current worker Auth configuration, the creator allowlist, notebook ownership and evidence
before dispatch and publication. No bearer is persisted. The grant can outlive browser
sign-out until its expiry. Operators apply invitation changes to both API and worker.
[Supabase session semantics](https://supabase.com/docs/guides/auth/sessions)

The result stores only validated blocks and exact citation quotes. History withholds the
answer if the original version or passage is unavailable. Missing input, invalid output,
and uncertain dispatch are visible. An uncertain dispatch never runs again automatically.
The digest is observed at dispatch and checked again before publication. Existing quick
questions still use their established selected-passage path. Stop, the full withdrawal
lifecycle, durable video, and interactive Gemini have separate tickets.

## W4.2 Stop and recovery

The worker claims a queued turn into **preparing** and commits the possible-dispatch
marker with **running**, after evidence and model checks. It renews its 30-second
PostgreSQL lease every five seconds while it owns the run. A replacement worker may
reclaim an expired preparation, up to three total claims. A lost lease after the
dispatch marker settles as **uncertain**. The recovery path never repeats that dispatch.

Stop and publication lock the same run row. The first terminal commit determines the
visible result. A worker that loses its lease or sees Stop cancels its local wait on
the next heartbeat when possible. The persisted marker still discloses possible Ollama
execution. Run reads expose the claim count and marker timestamp separately from
questions, evidence and validated answer blocks.

An explicit retry creates a new ordered turn with a link to the previous run. The
server checks the original pin and digest, preserves the requested model and revision,
and issues fresh authorization. A retry uses its own submission key and leaves the
current draft revision alone. Restoring a question goes through the existing draft
revision checks. The web client polls only a visible, connected, active run and
merges projections by run revision.

## W4.2 Evidence withdrawal

For the one-passage Ollama run, the accepted source, version, block and digest record the
whole provider dependency even if the model returns zero citations. The worker checks
that same block at dispatch and publication. History verifies the exact saved excerpt against
its original version. Saving a replacement with the same title creates a different source
version and leaves the original citation identity intact.

The notebook marks a removed pasted-text version ineligible for new retrieval and admission.
Owners who retain access can read its original version and saved answers. Deletion, moving the
source outside the notebook, or loss of notebook ownership updates affected runs in the same
PostgreSQL transaction. It advances the run revision, clears stored answer and evidence, and
ends any active lease. It retains the turn identity, original pin, and possible-dispatch marker.
Workers lock the exact source and its owning notebook before updating the run, then recheck the
lease and grant before dispatch or publication. The provider call runs outside that transaction.
[PostgreSQL row locks](https://www.postgresql.org/docs/17/explicit-locking.html)

Existing browser citation actions re-read the authenticated run before opening a preview.
Source access is also checked by the exact-version preview endpoint. The full erasure workflow
and its impact preview remain later work. Durable generation still accepts only one pinned
pasted-text passage.


## Addendum — Issue `#33` (`20261213_0031`): Per-Account Defaults & Per-Chat Run Configuration

- `workspace_accounts` gains `default_run_preferences` (`JSONB`), snapshotted into `workspace_chats.preferences` (revisioned by `preferences_revision` + `preferences_updated_at`) when new chats are created so existing chats never leak preferences into new chats or sibling chats.
- `workspace_chats` gains `pending_settings` (`JSONB`, nullable) and `pending_settings_revision` for explicit next-question overrides applied without mutating remembered chat `preferences`.
- `WorkspaceChat` (`draft` kept strictly unchanged as `{text, revision}`) exposes `preferences` and `pending_settings`. Dedicated endpoints `GET /run-options`, `PUT /pending-settings`, and `PUT /preferences` enforce owner scoping (`404`), policy/capability gating (`409`), and optimistic revision concurrency (`409`).
- `WorkspaceTurnSubmit` accepts optional `execution` and `pending_settings_revision` (both bound into `fingerprint()`). Submitting a turn clears `pending_settings` (bumping `pending_settings_revision`) while keeping remembered `preferences` and prior runs' `settings` snapshots untouched; idempotent retries of an identical `submission_key` succeed even after `pending_settings_revision` advances.

## W4.2 Scoped evidence and reviewed Gemini

Configure Run can use all eligible sources, selected sources, or exact passages. Pasted
text, document extraction and completed page OCR are eligible. FastAPI resolves source
and block identities, freezes up to six excerpts of at most 1,200 characters and stores
the versions and dependency snapshot in the admission transaction. The worker rechecks
versions and the exact excerpts before dispatch and publication. History rechecks the
snapshot and citation inspection fetches the current authorized run before opening the
original locator. Ordinary pasted-text removal excludes future admission and preserves
authorized history. Source deletion and access withdrawal clear dependent evidence and
answers. Durable video execution stays gated.

Remember can update reusable preferences and the pending exact passages in one chat
transaction. The next accepted question clears pending settings under the existing chat and
draft revision checks. Earlier one-passage run fingerprints and read models remain valid.

Gemini preparation uses the same local snapshot. A review discloses the exact prompt,
response schema, recipient, model, trigger, terms, estimate and quota limits. The endpoint
calls no Gemini API, including for token estimates. It replaces the unaccepted review for
the chat. Unused reviews expire after five minutes or sooner if the session or verification
expires. The worker periodically purges expired unaccepted snapshots. Approval is checked
against saved draft and configuration revisions, exact provider input, the candidate and
its project policy, and is consumed in the same transaction that inserts the durable run.
Identical transport replays still resolve to the accepted turn.

Manual Gemini has one exact target. Automatic Gemini requires a separate server opt-in,
the owner's approved fallback policy and a determination that local Ollama is unavailable
before any possible dispatch. After a dispatch marker, ambiguity settles as uncertain.
There is no automatic replay or provider switch. The worker rechecks evidence, approval,
project configuration and quota before marking a Gemini attempt. PostgreSQL reserves the
account admission window, account dispatch window and shared project dispatch window
separately. Ambiguous provider attempts retain their quota reservation for the applicable
window. Actual reported token usage is stored with the settled attempt when available.

### Rollout

Apply migration `20261213_0032` after `20261213_0031` before starting the matching API,
worker and web build. Check the migration and backend database role on a copy of the
workspace schema. The migration adds private prepared inputs, scoped run references and
attempt history. Its downgrade removes scoped turns, so restore from a backup or use a
forward fix once scoped runs exist. Keep cloud disabled during rollout and verify the
owned source, saved citation and Stop journeys before enabling any Gemini route.

`WORKSPACE_GEMINI_TERMS` is optional JSON consumed by both FastAPI and the worker. Populate
it only after verifying the paid interactive project's credential, private-data eligibility,
rate card, thinking/output ceiling and project quota. The operator record requires
`project_id`, `model`, `credential_sha256`, UTC `verified_until`, literal true values for
`credentials_verified` and `private_content_permitted`, `tier` set to `paid`,
`terms_effective`, `processing_and_retention`, `pricing_effective`,
`input_usd_per_million`, `output_usd_per_million`, `output_token_limit`,
`project_limits` and `account_limits`. Each limits object requires
`requests_per_minute`, `input_tokens_per_minute` and `requests_per_day`. The attestation
must match the configured `GEMINI_API_KEY`, `GEMINI_PROJECT_ID` and
`GEMINI_GENERATION_MODEL`. Renew or remove it when terms, credentials, rates or limits
change. Set `WORKSPACE_GEMINI_AUTOMATIC_FALLBACK=true` only after separately accepting
the fallback route. The estimate uses a UTF-8 input bound and configured output ceiling.
Provider billing and project availability require separate acceptance.
[Gemini terms](https://aistudio.google.com/docs/terms) ·
[Gemini pricing](https://aistudio.google.com/docs/pricing) ·
[Gemini rate limits](https://aistudio.google.com/docs/rate-limits)
