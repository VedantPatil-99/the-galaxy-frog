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
