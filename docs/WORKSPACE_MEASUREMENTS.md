# Galaxy Frog workspace measurements

Add an entry when an active feature is implemented or tested. Record the date, feature,
environment, fixture or workload, sample count, and measurement boundary. Include input
size, page or source counts, or media duration when they explain the result. Break down
measured stages and explain observed bottlenecks when there is evidence for them.

Record throughput over the actual observation window. Record accuracy with the metric,
denominator, and labeled ground truth. Distinguish browser, API, database, and provider
timings. Label simulations and unavailable values. Keep private queries and source
content out of this log.

## 2026-11-22 · W3.4 notebook keyword search

- **Workload** — Local Windows FastAPI with in-process HTTP, simulated authentication,
  and real PostgreSQL 17. The notebook had two assigned video records, including a
  one-second transcript fixture with one cue and one retrieval unit, a pasted text
  source, a two-page PDF with one saved OCR page, and one DOCX. The searchable text
  totaled 200 Unicode characters. No media download, document parsing, or cloud call
  was part of the timed path.
- **Sample** — 30 serial requests after a warm-up. Six labeled queries ran five times
  each. Nearest-rank p95 uses the 29th result of the 30 samples.
- **Latency** — API request median 10.50 ms and p95 17.44 ms, measured through ASGI
  from client submission until the response was received. SQL execution and fetching
  rows took a median 1.52 ms and p95 5.32 ms. The API measurement also includes mock
  authentication, ownership checks, evidence projection, and response handling.
- **Throughput** — 86.49 requests/s over a 0.3469 s serial observation window that
  includes the fixture assertions. This sample describes the fixture at concurrency
  one. Hosted capacity and large notebooks still need measurements.
- **Accuracy** — All 40 expected matches were returned with zero extra matches
  across the labeled repetitions (precision 40/40, recall 40/40). Ten expected
  empty responses remained empty. Five citation checks verified the stored video
  interval and cue lineage, pasted block, PDF page, DOCX block, and saved OCR block.
  The fixture evaluates keyword matches and citation integrity.
- **Browser** — The search badge showed 218 ms in one local Chrome run against a
  fixture with a deliberate 200 ms response delay. The browser check confirmed
  the badge reflected the wait, the OCR match opened page 2, and the layout reflowed
  at 390 px.

Reproduce the local API measurement with the current migrations applied.

```bash
RUN_DATABASE_INTEGRATION=1 uv run --directory backend python -m pytest -s --no-cov \
  tests/integration/test_workspace_sources.py::test_keyword_search_opens_owned_evidence_and_measures_labeled_queries
```

## 2026-11-22 · W3.5 answers from selected passages

- **API fixture** — Eight warm serial requests through local FastAPI and PostgreSQL, with
  simulated authentication and a simulated model. The three selected passages totaled
  112 characters across a one-second video record, one pasted note, and a one-page PDF.
- **Median elapsed time** — 27.04 ms for the API request, 3.64 ms for reloading and preparing
  evidence, 11.71 ms for the simulated generation stage, and 0.08 ms for citation validation.
  The API measured additional request, authorization, and response handling around those stages.
- **Citation checks** — All 24 expected citations resolved to their selected original evidence.
  The same fixture rejected drafts containing an unknown passage reference or a fabricated quote.
- **Browser fixture** — The answer badge showed 277 ms with a deliberate 250 ms response delay.
  Headless Chrome checked that passage selection was required, the citation opened its exact
  PDF page, focus moved to the preview, and the layout reflowed at 390 px.

### Installed model on the local Windows machine

Three serial calls used Ollama 0.40.13 with `qwen3:4b`. Each repeated the same synthetic question
and three passages totaling 116 characters from a three-second video record, one PDF page,
and a pasted note. These timings cover the adapter's HTTP round trip and a separate citation
check. The API fixture above measures the notebook database path.

- **First call after process start** — 11.84 s round trip. Ollama reported 6.17 s for model load,
  258 ms for prompt evaluation, and 5.37 s for generating 123 output tokens. Citation validation
  took 1.83 ms.
- **Two warm calls** — 5.46 s and 5.65 s round trips. Reported load took 5.4–6.6 ms,
  prompt evaluation took 68–70 ms, and decoding took 5.36–5.54 s. That is 22.2–23.0
  output tokens/s, calculated from 123 tokens and each call's decoding duration. Citation
  validation took 0.034–0.042 ms.
- **Fixture accuracy** — All three answers included both labeled facts and six citations
  in total validated. The citations pointed to the original video unit and PDF page.
  This sample measures one repeated question with known answers.
  [Ollama timing fields](https://docs.ollama.com/api/generate)

Reproduce the API fixture with the current local migrations applied.

```bash
RUN_DATABASE_INTEGRATION=1 uv run --directory backend python -m pytest -s --no-cov \
  tests/integration/test_workspace_sources.py::test_workspace_answer_validates_selected_passages_and_times_each_stage
```

## 2026-11-22 · W3.6 local semantic indexing and search

- **Database and API fixture** — Real local PostgreSQL 17 with simulated authentication and
  deterministic vectors. The notebook held 18 passages across a one-second video, a two-page
  PDF with one saved OCR page, and a pasted note. Two index batches saved 16 and 2 passages.
- **Index stages** — The two API calls took 99.08 ms and 58.19 ms. Preparation took 11.15 ms
  and 13.41 ms, the simulated embedding stage took 21.19 ms and 11.52 ms, and database writes
  took 48.61 ms and 14.22 ms. Remaining elapsed time includes request handling and coverage.
- **Retrieval** — Twelve warm API queries had a 31.77 ms median request time, with 10.33 ms
  in the simulated embedding stage and 9.63 ms for the database query and collection check.
  All 12 labeled targets ranked first. Each returned page or video link retained its original
  evidence. This fixture measures the database path with controlled vectors.
- **Installed model** — A separate local Ollama run used 1,024-dimensional `bge-m3:latest`
  (digest prefix `790764642607`). Two batches reused the same eight synthetic passages,
  totaling 377 characters. Embedding took 3.87 s on the first call and 154 ms on the warm call,
  or 2.1 and 51.8 passages/s respectively. Eight warm query embeddings took a median 42.04 ms.
  Each of the four labeled paraphrases ran twice. The expected passage ranked first in all
  eight trials, with mean reciprocal rank 1.0. This model sample measures embedding and ranking
  on a small labeled corpus.
- **Browser fixture** — The indexing and search badges showed 204 ms and 188 ms against
  a local fixture with 180 ms of deliberate wait in each response. The browser checked
  coverage before enabling search and opened the returned OCR passage on its original page.

Reproduce the database fixture with the current local migrations applied.

```bash
RUN_DATABASE_INTEGRATION=1 uv run --directory backend python -m pytest -s --no-cov \
  tests/integration/test_workspace_sources.py::test_local_semantic_index_preserves_sources_and_model_revision
```

## 2026-11-22 · W3.7 Gemini embedding previews and confirmation

- **Workload** — Local PostgreSQL 17 and FastAPI with simulated authentication and a simulated
  Gemini model. One index batch sent 147 UTF-8 bytes of prepared text across three passages
  from a one-second video record, a one-page PDF, and a pasted note. The new collection used
  1,536-dimensional fixture vectors.
- **Index confirmation** — 182.47 ms for one API request that included synchronization with a
  concurrent confirmation attempt. The recorded stages were 59.03 ms for preparation and quota
  admission, 43.06 ms for the simulated dispatch stage, and 44.53 ms for saving and closing the
  receipt. The concurrent confirmation was rejected before dispatch.
- **Search confirmation** — Three serial fixture queries had a 201.74 ms median API time,
  including 13.10 ms for simulated embedding and 32.40 ms for the database search and active
  collection check. The expected PDF page ranked first in all three. The fixture also checked
  expiry, edited queries, duplicate confirmation, quota limits, and uncertain provider outcomes.
  It verifies application behavior with controlled vectors.
- **Browser fixture** — Headless Chrome showed 193 ms for index confirmation and 199 ms for
  search confirmation, each with a deliberate 180 ms response delay. The browser verified both
  confirmation gates, the displayed cost estimate and text scope, and the citation's PDF page.

Reproduce the local fixture with the current migrations applied.

```bash
RUN_DATABASE_INTEGRATION=1 uv run --directory backend python -m pytest -s --no-cov \
  tests/integration/test_workspace_sources.py::test_gemini_embeddings_require_current_once_only_cloud_confirmation
```

## 2026-11-22 · W3.8 Cohere Embed v4

- **Workload** — Local PostgreSQL 17 and FastAPI on Windows, with simulated authentication
  and a simulated Cohere HTTP response. One two-passage rebuild transformed 53 UTF-8 bytes
  from a one-second video record and a pasted note into 1,536-dimensional fixture vectors.
  Each simulated provider dispatch waited 7 ms before returning the deterministic vectors.
- **Preview and indexing** — The local preview took 30.20 ms. One confirmed rebuild took
  121.37 ms, or 16.5 passages per second across the API request. The measured stages
  were 44.32 ms for preparing and claiming the receipt, 12.85 ms for simulated embedding and
  response validation, and 36.06 ms for saving vectors and closing the receipt.
- **Search and accuracy** — Three repeats of a 24-byte query had a median 76.47 ms API time,
  including 15.11 ms in simulated embedding and 13.77 ms for the database search and active
  collection check. The expected source ranked first all three times. Each result retained
  the original transcript unit, caption, and half-open interval. This measures ranking and
  citation behavior with controlled vectors. Live Cohere latency, billing, and relevance
  were unmeasured.
- **Browser fixture** — Headless Chrome displayed 191 ms for indexing and 195 ms for search,
  each with a deliberate 180 ms fixture delay. The browser verified cancellation, confirmation
  before each send, cost and input disclosure, 390 px reflow, and opening the cited OCR page.

Reproduce the local fixture with the current migrations applied.

```bash
RUN_DATABASE_INTEGRATION=1 uv run --directory backend python -m pytest -s --no-cov \
  tests/integration/test_workspace_sources.py::test_cohere_rebuild_and_search_bind_consent_to_profile_and_rate
```

## 2026-11-22 · W4.1 Chat drafts

- **Workload** — Windows, FastAPI, and local PostgreSQL 17 with simulated authentication.
  One chat received eight sequential saves of 811 UTF-8 bytes each. The prompts contained
  Unicode, line breaks, and leading whitespace. Each save was followed by a chat detail read.
- **API timing** — Median draft save was 27.42 ms. Median chat detail read was 23.15 ms.
  These measurements include the HTTP handler, authorization, and database work through
  the ASGI test client. The save also includes transaction commit.
- **Correctness** — All eight reads matched the saved text and revision exactly. Two
  concurrent writes of different text against the same revision resulted in one save
  and one conflict. The fixture also verified replay, clearing, private response caching
  headers, and account and notebook isolation.
- **Browser fixture** — Headless Chrome observed the saved status 512 ms after one edit.
  This includes the 350 ms debounce, a deliberate 50 ms fixture response delay, and DOM
  sampling at 250 ms intervals. Chrome verified both conflict resolution choices, independent
  drafts across chats, layout switches, restoration after refresh, and reflow at 390, 768,
  and 1,024 px. The existing answer badge showed 261 ms with a deliberate 250 ms fixture
  delay, and its citation reopened the original PDF page.

Reproduce the local fixture with the current migrations applied.

```bash
RUN_DATABASE_INTEGRATION=1 uv run --directory backend python -m pytest -s --no-cov \
  tests/integration/test_workspace_sources.py::test_workspace_chats_scope_and_compare_prompt_draft_revisions
```

### W4.1 follow-up · Browser draft recovery

- **Workload** — Headless Chrome on Windows, with synthetic chat, draft, and sign-in
  fixtures. Eight edits of 27 UTF-8 bytes each measured the synchronous browser
  storage write. The median and maximum were about 0.1 ms at the browser's timer
  resolution. This excludes the autosave delay and server request.
- **Recovery** — Seven checks restored the exact input across immediate refresh,
  browser Back and Forward, chat picker switching, closing a tab, same-account
  sign-in, and reopening a quick question. The fixture also confirmed separate
  account state, conflict review, removal of the recovery copy after server
  acknowledgement, and the pencil on both pending and synced drafts.
- **Sign-out** — With a deliberately stalled 1.8-second fixture write, the browser
  initiated sign-out 754 ms after the fixture received the draft request and
  recovered the edit after sign-in. This measures the wait before sign-out, excluding
  the sign-out request itself.

### W4.1 follow-up · Account isolation across tabs

- **Browser regression** — Headless Chrome ran two tabs against the production Next.js
  build with two synthetic accounts, a saved chat, a one-page document preview, and
  an unsynced 25-byte question. The fixture held a notebook response and an Auth refresh
  across sign-in as the second account. Both tabs discarded the previous account's
  view, Back cleared both account-tagged and pre-update history entries, and the old
  preview URL could no longer be loaded. Sign-out reached both tabs and preserved the
  pending sign-in link. The first owner's draft returned only after that owner signed
  back in. The draft then survived refresh.
- **Server regression** — FastAPI rejected reads and writes from a tab whose expected
  account differed from its verified bearer. No notebook was created under the
  replacement account. The same operation succeeded for the verified owner.

Reproduce the browser check from the repository root after `bun run build` with
`bun scripts/workspace-account-isolation.ts`. The fixture uses local transports
and synthetic Auth responses, without live sign-in or provider requests.

## W4.2 evidence and provider feasibility

Verification for [#28](https://github.com/VedantPatil-99/the-galaxy-frog/issues/28) on
2026-11-23. The fixture tests use synthetic notebook content and provider transports.
The feasibility gate covers the local launch slice and records where later routes must
stay disabled. It does not introduce a durable run, new storage, or provider routing.

| Decision | Evidence and safe default | Ticket |
| --- | --- | --- |
| Start with a pasted-text passage | FastAPI exposes an owner-scoped lookup by notebook, source and exact version. A save with changed text creates a second source/version, even with the same title. The prior pasted text and Unicode character spans can be recovered by its original version and block ID. Pin the tuple at acceptance, recheck the exact version and slice before dispatch, and fail closed for missing or mismatched identities. Store the bounded excerpt that was actually sent and validate quotes against it. | [#29](https://github.com/VedantPatil-99/the-galaxy-frog/issues/29) |
| Gate other source types | Existing document section APIs carry version IDs. OCR adds separate processing lineage. Notebook video reads expose the current transcript by video ID, with original intervals and cues, without a notebook-scoped historical transcript-version read. A cue ID and current URL alone cannot prove exact reconstruction after change. Keep PDFs, OCR, and video outside #29. In #31, enable each source type only after exact content identity, replay, and withdrawal tests pass. | [#31](https://github.com/VedantPatil-99/the-galaxy-frog/issues/31), [#34](https://github.com/VedantPatil-99/the-galaxy-frog/issues/34) |
| Distinguish source removal from withdrawal | Current FastAPI requests verify the bearer and workspace invitation before checking notebook ownership. Version reads deny missing or inaccessible versions, and private responses use `no-store`. An invalid bearer returns 401. A verified email outside the invitation list returns 403 before source lookup. There is no workspace route that removes or permanently deletes a source, and no chat dependency notification to reuse. These HTTP checks do not signal an in-flight worker. | [#29](https://github.com/VedantPatil-99/the-galaxy-frog/issues/29), [#31](https://github.com/VedantPatil-99/the-galaxy-frog/issues/31) |
| Treat ambiguous dispatch as unknown | Controlled HTTP distinguishes what the transport experienced. The Ollama caller sees the same `GenerationProviderError` for refusal, HTTP rejection, read timeout and response loss. Gemini emits structured auth, rate, quota, invalid-input and setup outcomes for applicable HTTP responses. Unclassified HTTP and network failures stay unknown. A completed response with invalid output, safety refusal or a model mismatch is a different outcome from no dispatch and does not permit fallback. | [#29](https://github.com/VedantPatil-99/the-galaxy-frog/issues/29), [#30](https://github.com/VedantPatil-99/the-galaxy-frog/issues/30), [#37](https://github.com/VedantPatil-99/the-galaxy-frog/issues/37) |
| Protect a possible dispatch across worker loss | Existing Gemini embeddings commit the receipt claim and quota reservation before dispatch. Existing Study verifies lease and consent before a call. These are precedents for committing a possible-dispatch marker behind a live fence before I/O. A lost worker before that marker can be reclaimed. At or after the marker without conclusive completion, record unknown, suppress automatic retries or substitutions, and retain possible usage. The chat-specific state machine, publication fence and Stop races still need their own tests. | [#29](https://github.com/VedantPatil-99/the-galaxy-frog/issues/29), [#30](https://github.com/VedantPatil-99/the-galaxy-frog/issues/30), [#36](https://github.com/VedantPatil-99/the-galaxy-frog/issues/36) |
| Gate Gemini on verified project eligibility | The local interactive Gemini configuration has generation disabled and no configured interactive key/project pair or selected model. Public rates and terms establish a basis for a review. They do not establish this workspace's billing tier, active quotas, or applicable private-data terms. Keep Manual Gemini and Automatic cloud fallback ineligible for real notebook data until those are verified for the interactive project. A separate embedding or Study project cannot satisfy the gate. | [#35](https://github.com/VedantPatil-99/the-galaxy-frog/issues/35), [#36](https://github.com/VedantPatil-99/the-galaxy-frog/issues/36), [#37](https://github.com/VedantPatil-99/the-galaxy-frog/issues/37) |

### Required evidence lifecycle

- At acceptance record every source the provider could see, including uncited input, and its
  version and locator. For the first local slice, require the notebook and pinned text
  dependency to be authorized at read, dispatch and publish. Reject stale references rather
  than reconstructing from a new search or the current source. Workspace account rows
  retain the verified subject ID and creation time. An existing row alone does not
  prove current invitation eligibility. The worker needs an authoritative authorization
  check or a revocable server-owned grant. Keep bearer tokens out of run storage and
  block dispatch if current authorization cannot be established.
- #31 needs one transactional signal for dependency changes. Source removal should stop
  future retrieval while allowing still-authorized historical reads. A permanent deletion
  or owner-access loss must make dependent runs immediately unreadable and unpublishable.
  Recheck under the same database fence at dispatch claim and publication. An already
  dispatched request may still reach the provider.
- Retain bounded private evidence for authorized replay while its dependency is available.
  Scrub materialized excerpts, prepared payloads, and whole affected answer blocks on
  permanent erasure, including when the source was never cited. Keep content-free status
  and identifiers only where needed to deny replay or explain withdrawal. Access loss
  immediately denies reads and writes. Permanent erasure also requires physical purge.
  Keep a source type disabled if its lifecycle cannot supply these guarantees. The
  user-facing permanent deletion flow and impact preview remain later work.

### Dispatch and quota constraints

- A failed local readiness check or lease/consent/permission check before I/O establishes
  that the attempt did not dispatch. For #29, map the existing generic Ollama transport
  exception after the marker to unknown. Its message does not justify retrying or switching.
  For #37, allow an observed rejection only if the provider contract establishes that
  execution did not occur. Treat response loss, timeout, unclassified 5xx, and abandoned
  marked attempts as unknown. A rate-limit or quota code is useful for recovery. Any
  fallback still needs the specific documented rejection and approved transition policy.
- The Ollama adapter issues one POST and its owned HTTPX client uses the default zero
  connection retries, with redirects disabled. Gemini's owned SDK client sets one attempt,
  disables redirects, and uses a stateless Interactions call with storage and continuation
  off. Controlled response tests count actual dispatches at the transport seam. Do not rely
  on defaults when injecting a new transport or inferring that an interrupted call was free.
- Google's unpaid terms can allow product-improvement use and prohibit sensitive,
  confidential or personal inputs. Google's paid terms limit prompt/response logging to
  specified purposes. Verify what applies to the interactive project and prepared content
  before enabling it. Google publishes project-level request/token limits and tier-specific
  rates. Capture the actual project's active limits and the exact model, endpoint,
  service tier, unit, currency and rate effective date. A zero estimate and
  `store=False` do not establish approved data use. [Google terms](https://ai.google.dev/gemini-api/terms)
  · [Google rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)
- A bounded local estimate can combine the existing UTF-8 prompt bytes, JSON schema bytes
  and explicit overhead reserve with a defensible billed-output bound for the chosen
  model/endpoint, including thinking tokens. As a worked example, the published Standard
  paid text rate for Gemini 3.5 Flash-Lite was USD 0.30 per million input tokens and USD
  2.50 per million output tokens including thinking on the verification date. Applying
  those rates to a synthetic 6,144 input-token reservation and 4,096 billable output
  tokens gives an estimated USD 0.0120832. This confirms the arithmetic and the
  feasibility of a local estimate. It does not guarantee tokenization, billing, or
  the billed-output bound for the interactive project. Apply a local input size bound,
  verify the billed-output bound before enabling paid dispatch, version the reviewed rate,
  and block stale or missing estimates. Do not call cloud token counting during preflight.
  [Google pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.5-flash-lite)
  · [Google token guidance](https://ai.google.dev/gemini-api/docs/tokens)
- Reuse the existing PostgreSQL project quota reservation and its atomic RPM, input TPM
  and RPD checks. Those counters track local admission. A separate app spending limit and
  reservation for the approved payload and model must be bound to a single run. Record
  observed usage separately from the estimate and leave an ambiguous reservation open
  until reconciled. Report the privacy and pricing gate in both execution modes.

### Local verification

- The version pin fixture reopens the exact 10-character excerpt at offsets `[7, 17)`
  after a changed paste with the same title. Pasted text is append-only through the
  current API. There is no in-place replacement. A crossed source/version pair and
  another account receive 404. The invalid session receives 401 and the same account
  with a verified email outside the allowlist receives 403. After removing the
  original fixture row, the previously valid pin returns 404, with the new copy still
  available. The successful response is marked `no-store`.
- Controlled Ollama and Gemini tests submit one transport attempt per failure case.
  The embedding interruption fixture exercises cancellation after an existing receipt
  is claimed. It checks that retries are blocked inside and after the pending-claim
  window, and that another confirmation still hits the reserved daily quota. This
  approximates interruption at the provider boundary. It does not exercise a W4.2
  worker or a live provider.
- The controlled provider, routing and ingestion regression group passed 99 tests.
  The complete frontend suite passed 61 tests. Backend typechecking and both generated
  API checks passed.
- Headless Chrome on Windows ran the current Next.js client with simulated workspace
  Auth, source, draft and answer responses. One draft opened at each of 1440 and 390 CSS
  px. One selected-passage answer opened the original second PDF page, and refresh
  restored the same draft. A separate initial-load fixture used a 25-byte draft,
  one two-page PDF, and a 27-byte hit from page 2. It checked reflow and draft
  restoration on three direct notebook/chat URL visits per width at 320, 390, 768 and
  1440 CSS px. Elapsed time was the browser's navigation-relative timer at the first
  sample with the expected draft in the composer. It took 3.57–4.50 s on 11 repeats and
  12.63 s on the first development-server visit, which included compilation.
  These are fixture diagnostics,
  outside the W4.2 performance gates. No provider requests or charges were involved.

To repeat the browser journey, run the existing workspace client against a local test API
with a simulated creator session, a chat with a seeded draft, and one two-page PDF fixture.
Return a keyword hit on page 2 and a deterministic local answer that cites an exact quote
from that hit. At desktop and narrow mobile widths, open the chat, check the seeded draft
and absence of horizontal overflow, search for the quote, select the hit, and use **Ask
with Ollama**. Open the resulting citation, confirm page 2, and refresh to recover the
same draft. Use controlled responses for the answer and page preview.

Reproduce the focused API and transport checks against an already migrated **local**
PostgreSQL database. The real-model and media integrations remain disabled.

```bash
RUN_DATABASE_INTEGRATION=1 uv run --no-sync --directory backend python -m pytest --no-cov \
  tests/integration/test_workspace_http_ownership.py::test_pinned_pasted_passage_survives_a_new_copy_and_rejects_an_invalid_session \
  tests/integration/test_workspace_sources.py::test_interrupted_cloud_embedding_dispatch_leaves_the_receipt_claimed \
  tests/integration/test_provider_quota_postgres.py \
  tests/integration/test_study_provider_fencing.py \
  tests/test_workspace_answer_provider.py tests/test_gemini_generation.py
```

## W4.2 first saved Ollama answer

Verification for [#29](https://github.com/VedantPatil-99/the-galaxy-frog/issues/29)
uses disposable local PostgreSQL 17, migration `20261123_0028`, and synthetic Auth and
Ollama responses. The API tests exercise duplicate admission, draft revision conflicts,
cross-account access, provider failure and validation of the saved excerpt. The provider
receives one question and at most 1,200 Unicode characters from the pinned block.

The browser regression passed with draft recovery, a lost 202 response after admission,
same-key replay after refresh, saved-answer reload, exact citation navigation, and the
existing quick-question path. It used a 1440 × 960 headless Chrome window against a
production Next.js build and the actual FastAPI and worker code. One notebook, one
pasted-text source and one named chat produced one durable dispatch and one separate
quick-question dispatch. The controlled provider stayed pending until the browser
reopened the run. These checks used synthetic Auth and generation. W4.2 latency budgets
and live-provider acceptance have their own gates.

From the repository root, point `DATABASE_URL` at a disposable loopback PostgreSQL
database, then run:

```bash
bun run db:migrate
bun run build
bun scripts/workspace-durable-ollama.ts
```

## W4.2 Stop and run recovery

[Issue #30](https://github.com/VedantPatil-99/the-galaxy-frog/issues/30) uses the same
local PostgreSQL 17 fixture, with additive migration `20261124_0029` following
`20261123_0028`. Two controlled workers exercise lease renewal, crashes before and
after the possible-dispatch marker, stale-worker fencing, and both orders of Stop
and publication. The pre-dispatch fixture reaches three claims and sends zero
questions. The expired-dispatch and Stop fixtures keep at most one possible send.

One production Chrome session ran at 1440 × 960 and 390 × 844 against real FastAPI
and PostgreSQL with controlled Auth and Ollama. A held run exercised a fresh
history read after reconnect, Stop and status focus, refresh, and Back and Forward.
At the mobile width, the hidden conversation made no run-detail reads during the
2.6-second observation window. Returning to the conversation refreshed history.
One linked retry reopened a validated answer with the original pin. The original
run stayed stopped. The fixture made exactly two dispatches across the original
run and its retry. Restore preserved a newer draft and returned focus to the
composer when restoring into an empty draft. The lost-acknowledgement, exact
citation, and quick-question regression passed in the same session. The separate
two-account, two-tab isolation regression also passed.

Use `bun scripts/workspace-durable-ollama.ts` after migrating a disposable local
database and running `bun run build`. Timing in these controlled-worker tests uses
explicit holds and shortened leases. The broad workload and live-provider acceptance
belong to their separate gates.

## W4.2 Evidence provenance and withdrawal

[Issue #31](https://github.com/VedantPatil-99/the-galaxy-frog/issues/31) used disposable
PostgreSQL 17 with migration `20261124_0030` applied after `20261124_0029`.
Authenticated API and controlled Ollama fixtures use one pinned pasted-text block per run.
They cover replacement with the same title, forged block and mismatched version IDs,
erasure of a dependency when the answer has zero citations, and refusal across notebook
and account boundaries. Source removal leaves exact historical reads intact and excludes
the original version from new retrieval and durable admission.

Deletion before dispatch makes no provider call. Deletion or loss of notebook scope after
dispatch leaves one possible dispatch and no published answer. A deletion after publication
advances the run revision, clears the answer and evidence, and returns the same withdrawn
projection from history, run detail, and same-key replay. Private reads retain `Cache-Control:
no-store`.

The production Chrome fixture opened the original citation, withdrew the exact version in
PostgreSQL, and retried the already-rendered citation. The conversation withheld the answer
and the existing preview closed. Reload preserved the withdrawn state and the newer draft.
The fixture also reran the W4.2 Stop/reconnect and quick-question paths. A separate
two-account, two-tab browser fixture passed. Both browser fixtures used the local stack
and synthetic Auth. Run `bun scripts/workspace-durable-ollama.ts` with a migrated disposable
loopback database and a production web build.

Follow-up hardening and local verification (2026-12-12, Windows 11, PostgreSQL 17 on `127.0.0.1`):
migration `20261124_0030` converts `uq_workspace_text_paste` to a partial unique index
`WHERE removed_at IS NULL` so re-pasting previously removed text creates a fresh active version
without un-removing old pins, and passed `upgrade` / `downgrade` / `upgrade` on PostgreSQL.
Integration and frontend checks also verified unsupported PDF/video pin rejection (`409
WORKSPACE_EVIDENCE_SELECTION_STALE`), post-removal retry and `/semantic-index` exclusion, forged
citation locator rejection (`answer_unverified`), `1,200`-char excerpt truncation, mid-run auth
expiry fail-closed, post-completion tampered evidence/pin readback fail-closed, guessed `run_id`
and cross-account retry refusal (`404`), and `WorkspaceTextPreview` revalidation when hidden panes
become visible. Full local checks after the final edit: `bun run contracts:check`, `bun run lint`,
`bun run format:check`, `pyright` (0 errors), `next typegen` + `tsc --noEmit`, `bun run test:web`
(69 passed across 17 files), `next build` (12 static routes), backend `pytest` with
`RUN_DATABASE_INTEGRATION=1` (1,717 passed, 4 optional provider skips, 100.00% statement/branch
coverage across 11,711 statements and 2,674 branches in 94.76s), `bun
scripts/workspace-durable-ollama.ts`, and `bun scripts/workspace-account-isolation.ts`.

## W4.2 Inspect saved citations

[Issue #32](https://github.com/VedantPatil-99/the-galaxy-frog/issues/32) implemented and
verified citation inspection from saved answers using the local PostgreSQL 17, FastAPI,
Next.js production build, and headless Chrome fixture stack (`bun
scripts/workspace-inspect-citations.ts`, `bun scripts/workspace-durable-ollama.ts`, and `bun
scripts/workspace-account-isolation.ts`, with Impeccable + Modern Web Guidance accessibility
checks).

Browser and component checks verified:
- Inline citation and per-answer `Sources` disclosure controls (`aria-expanded`, conditional
  `aria-controls`, space-separated accessible label `"Sources (N) for answer ..."`), empty
  uncited `"Inspect examined passage"` fallback, `"access_changed"` / withdrawn unavailable
  states, and completed answers without attached evidence.
- Exact `1,200`-character pinned version excerpt opening (`"Inspecting · Original field
  notes"`, `"Characters 0–1200"`) isolated from a same-titled replacement source version.
- Explicit light and dark themes (`ThemeToggle`), `:focus-visible` outlines/rings on interactive
  controls and headings across Notebook, Focus, and mobile `390px`/`320px` layouts without
  horizontal overflow, plus `Return to answer` and `Escape` reading-position (`scrollY`) and
  invoking-focus restoration.
- Fail-closed HTTP `403` preview/run inspection (`"Source unavailable"` with zero cached
  excerpt on `/versions/`; `"Could not open the saved evidence."` with turn pruning and
  focusable `pollTargetId` fallback on `/runs/`), in-place chat switching clearing stale origin
  state without aborting or reloading chats, and in-place source withdrawal unmounting active
  citations into `Sources (unavailable)` with focus restored to `#sources-btn-{turn_id}`.

Full local verification against `127.0.0.1/galaxy_frog_w42_antigravity`: `bun run
contracts:check`, `bun run lint`, `bun run format:check` (353 files formatted), `pyright` (0
errors), `next typegen` + `tsc --noEmit`, `bun run test:web` (70 passed across 17 files),
`next build` (12 static/dynamic routes), `RUN_DATABASE_INTEGRATION=1` backend `pytest` (1,717
passed, 4 skipped optional provider tests, 100.00% statement/branch coverage across 11,711
statements and 2,674 branches), and all three headless Chrome test scripts. Live NVDA/Narrator
screen-reader manual passes remain outside this automated run.


## W4.2 Configure local execution and remember chat preferences

Measured 2026-12-13 on branch `feat/w42-configure-local`.

- **Environment & Workload**: Windows host + PostgreSQL 17 (`127.0.0.1:5432/galaxy_frog_w42_antigravity`, Alembic head `20261213_0031`), fake local Ollama server (`fixture-local:4b`, `fixture-digest`, plus incompatible `bge-m3:latest`), Next.js 16.3.3 production build, headless Chrome (1440×960, 768×900, 390×844, 320×640; light & dark themes). External Gemini/cloud calls = `0`.
- **Verification Coverage & Timing**:
  - Backend full suite (`RUN_DATABASE_INTEGRATION=1 uv run --no-sync --directory backend python -m pytest`): `1728 passed, 4 skipped` in `109.90s`; statement + branch coverage `100.00%` (`12069` statements, `2766` branches, `0` missed, `205` files complete, including real `httpx.ConnectError` `ollama_unreachable` probing via `inspect_ollama_models`).
  - Migration `20261213_0031_workspace_chat_preferences`: clean `upgrade` -> `downgrade 20261124_0030` -> `upgrade` against PostgreSQL.
  - Web unit tests (`bun run test:web`): `77 passed, 0 failed` (`430` assertions across `19` files in `1.40s`, including `parseWorkspaceRunExecutionConfig` and `workspace-draft-recovery` execution persistence).
  - Chrome E2E (`scripts/workspace-configure-local.ts`): `PASS` covering modal entry/Escape/Cancel focus return, ArrowRight keyboard switching, disabled incompatible/excluded options with `aria-describedby`, `.workspace-portal` computed CSS tokens in light (`rgb(24, 109, 101)`) and dark (`rgb(143, 209, 193)`) themes, `0` horizontal overflow (`320–1440px`), pending override recovery across reload + offline/online sync, full-reload dropped-ack `Manual` replay, one-shot reset after confirmed turn, per-chat Remember isolation, per-account `localStorage` isolation, conflict edit preservation + reload, Restore question guard, real `ollama_unreachable` blocking, and `0` Gemini network requests.
  - Regression E2E (`workspace-account-isolation.ts`, `workspace-durable-ollama.ts`, `workspace-inspect-citations.ts`) + contracts/format/lint/typecheck/build/`pre_commit`: all `PASS`.
- **Boundaries & Caveats**: Local provider behavior validated using fake Ollama HTTP/worker test doubles; cloud Gemini execution (`#35`–`#37`) and automatic fallback (`#37`) remain gated and excluded from this measurement.

## W4.2 scoped evidence and reviewed Gemini

2026-12-29. The implementation used Issue #27 and the merged Configure Run baseline
`7e03a73`. Tests ran on Windows, PostgreSQL 17 with pgvector, FastAPI, the production
Next.js build, headless Chrome, synthetic Auth and application-controlled Ollama and
Gemini adapters. Migration `20261213_0032` applied to fresh disposable loopback databases.

- The consolidated backend run reported 1,728 passes, four skips and five failures in
  481.18 seconds. All five failures were outdated API inventory, response or probe
  fixtures. After reconciling the fixtures, the backend unit suite passed 1,639 tests
  in 46.19 seconds and the targeted PostgreSQL rerun passed eight tests in 55.67 seconds.
  The PostgreSQL rerun included five controlled cases for Manual Gemini, Automatic
  pre-dispatch fallback, uncertain local dispatch, Stop, and quota exhaustion. Cases
  used two synthetic text sources and concurrent duplicate submissions. They verified
  cross-account rejection, exact excerpt selection, same-key replay, and that withdrawing
  the examined source withheld the answer. There were zero Gemini calls during preparation
  and zero live cloud requests.
- OpenAPI generation and synchronization, backend Ruff and Pyright, frontend ESLint and
  TypeScript, and the Next.js production build passed. The web suite passed 77 tests.
  Windows sandbox restrictions affected Git Bash and local file fixture paths in the
  initial checks. Those checks passed outside that restriction.
- Production-build Chrome passed the durable local and account-isolation journeys,
  including dropped acknowledgement, same-key replay, Stop and reconnect, mobile
  polling, original citation readback, withdrawal, quick questions and newer-draft
  preservation. The Configure Run regression passed keyboard and responsive checks
  from 320 to 1440 CSS px. The additional controlled Gemini journey verified that a
  hidden source selection persisted across filters, review disclosed only the included
  excerpt, Cancel returned focus to Send, and explicit approval saved one answer with a
  Gemini attempt. Each script exercised one browser journey. The account fixture used
  two tabs.

Suite elapsed times above include fixture setup and cleanup and do not measure per-stage
latency. The 100-source/20,000-passage performance workload, 100-request contention,
spoken screen-reader output, coverage enforcement, hosted CI, production database
roles, and live Ollama/Gemini timing and billing acceptance were outside these results.
Durable video replay remains gated. [Migration and rollout](adr/0017-workspace-chats-and-drafts.md#rollout)

### W4.2 owner browser check

2026-12-29. The owner checked the local Chrome fixture with simulated Gemini and confirmed
that the layout, keyboard navigation, focus return, and saved citation worked as expected.
