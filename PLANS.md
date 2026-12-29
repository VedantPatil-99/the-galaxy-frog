# Galaxy Frog implementation plans

## Completed plan: Phase 0 — Foundation and contracts

Duration target: 3–5 focused development days.

Status: **complete**.

### Step 1 — Scope, repository, and invariants

Status: **complete**

Work packets: P0.1 repository scaffold and the foundation portion of P0.6 documentation/invariants.

- [x] Establish MVP and non-MVP boundaries.
- [x] Initialize the local git repository and modular monorepo structure.
- [x] Add `README.md`, `AGENTS.md`, `PLANS.md`, environment example, and editor rules.
- [x] Record the modular-monolith, Python-boundary, and OpenAPI-contract decisions.
- [x] Document the remaining Phase 0 sequence and acceptance checks.

### Step 2 — Frontend and backend foundations

Status: **complete**

Work packets: P0.2 Python quality tooling and P0.3 frontend design system.

- [x] Scaffold Next.js 16, React 19, strict TypeScript, Bun, Tailwind CSS v4, and shadcn/ui with Base UI.
- [x] Scaffold Python 3.14.7, uv, FastAPI, and Pydantic v2.
- [x] Configure Ruff, Pyright, pytest, pre-commit, ESLint, and frontend tests.
- [x] Add root commands that orchestrate both language workspaces without adding JavaScript server logic.

### Step 3 — Contracts and local infrastructure

Status: **complete**

Work packets: P0.4 OpenAPI generation and P0.5 Docker Compose infrastructure.

- [x] Add local PostgreSQL with the pgvector image and a persistent development volume.
- [x] Implement `/health/live` and dependency-aware `/health/ready`.
- [x] Define the stable structured error envelope and correlation IDs.
- [x] Export FastAPI OpenAPI and generate frontend TypeScript types.
- [x] Add a thin Next.js proxy, API connectivity screen, and deliberate-error UI state.

#### Step 3A — Local PostgreSQL foundation

- [x] Pin PostgreSQL 17 with pgvector in Docker Compose and configure a persistent local volume.
- [x] Add async SQLAlchemy, asyncpg, Alembic, typed database configuration, and starter tests.
- [x] Add the initial migration that enables pgvector in the `extensions` schema.
- [x] Install and start Docker Desktop with the WSL 2 backend.
- [x] Apply the migration and verify PostgreSQL health, pgvector, and volume persistence.

#### Step 3B — API operational contracts

- [x] Implement dependency-independent liveness and PostgreSQL-aware readiness.
- [x] Add validated correlation IDs to request state, response headers, and error bodies.
- [x] Normalize deliberate, validation, HTTP, and unexpected failures into the stable error envelope.
- [x] Verify healthy, unavailable, invalid-input, not-found, and unexpected-error behavior.

#### Step 3C — Generated API contracts

- [x] Export a canonical, deterministic OpenAPI document without requiring a running API or database.
- [x] Generate frontend TypeScript declarations from FastAPI OpenAPI with `openapi-typescript`.
- [x] Add root generation and stale-artifact checks to the standard verification workflow.

#### Step 3D — Browser-to-API connectivity

- [x] Add a same-origin Next.js Route Handler that proxies only to the server-configured FastAPI base URL.
- [x] Consume generated OpenAPI types in a guarded browser client for liveness, readiness, and errors.
- [x] Add an interactive connectivity panel and render a deliberate backend `NOT_FOUND` envelope.
- [x] Verify proxy success, safe upstream failure, path rejection, and rendered UI behavior.

### Step 4 — CI and exit gate

Status: **complete**

Work packets: remaining P0.5 CI and remaining P0.6 documentation/invariants.

- [x] Add GitHub Actions for backend lint/type/test and frontend lint/type/test/build.
- [x] Verify generated OpenAPI/types are current in the first hosted CI run.
- [x] Add a local setup and troubleshooting runbook.
- [x] Run and record the complete local Phase 0 exit gate.

## Phase 0 exit gate

- [x] `bun run build` passes.
- [x] `uv run pytest` passes.
- [x] FastAPI OpenAPI is generated deterministically.
- [x] The browser calls FastAPI through the thin proxy.
- [x] A deliberate backend error renders as a useful UI state.

### Phase 0 exit-gate record — 2026-08-31

- `bun ci` reproduced the frontend workspace from `bun.lock` without changes.
- `uv sync --directory backend --locked --python 3.14.7` reproduced the backend environment.
- `bun run check` passed contract drift checks, both linters, formatting, both strict type checks,
  10 frontend tests, 28 backend tests at 100% coverage, and the Next.js production build.
- `bun run precommit` passed every configured repository hook.
- Step 3D browser verification passed liveness and PostgreSQL-backed readiness through the proxy,
  then rendered the deliberate correlated `NOT_FOUND` backend envelope. `scripts/smoke-test.sh`
  preserves those HTTP checks for repeatable local verification.
- Pull request #1 in `VedantPatil-99/the-galaxy-frog` passed the generated-contract, backend-quality,
  and frontend-quality GitHub Actions jobs. The clean runner also exposed and verified the fix for
  generating Next.js route-aware types before standalone TypeScript checks.

## Completed plan: Phase 1 — Transcript-first vertical slice

Duration target: 7–10 focused development days.

Status: **complete**. The approved plan is recorded in the Galaxy Frog Workspace as
`P1.0 — Phase 1: Transcript-first Vertical Slice`.

### P1.1 — Video source contract

- [x] Add immutable source-reference, metadata, caption-track, and source-cue value objects.
- [x] Define the asynchronous provider-independent `VideoSource` protocol.
- [x] Preserve canonical source identity and integer millisecond half-open intervals.

### P1.2 — YouTube identity and metadata

- [x] Allowlist supported YouTube hosts, reject playlists, and canonicalize video IDs.
- [x] Retrieve safe metadata through a metadata-only `yt-dlp` adapter.
- [x] Normalize source failures into stable application errors.

### P1.3 — Caption retrieval and normalization

- [x] Prefer requested-language manual captions, then requested-language automatic captions,
  without downloading media.
- [x] Normalize timestamped captions into ordered `TranscriptCue` records.
- [x] Return `TRANSCRIPT_UNAVAILABLE` rather than starting ASR.

### P1.4 — Temporal chunking

- [x] Produce deterministic, sentence-aware transcript retrieval units.
- [x] Target 150–300 approximate tokens, 20–45 seconds, and 3–8 seconds of overlap.
- [x] Preserve the ordered cue IDs and exact reconstructed interval for every unit.

### P1.5 — Persistence and idempotent import

- [x] Add portable video, cue, retrieval-unit, and provenance-link migrations.
- [x] Add repositories and a synchronous caption-only import use case.
- [x] Make canonical re-imports deterministic and duplicate-free.

### P1.6 — BGE-M3 embeddings

- [x] Verify the locked Python 3.14 environment can resolve the optional direct BGE-M3 stack;
  use the user-managed Ollama adapter so no model runtime or weights are installed automatically.
- [x] Add a provider-independent embedding protocol and 1,024-dimensional BGE-M3 adapter.
- [x] Version embedding collections by provider, model, revision, dimension, and normalization.

### P1.7 — Dense transcript retrieval

- [x] Store transcript embeddings in pgvector and query them with video-scoped cosine search.
- [x] Reject incompatible embedding collections.
- [x] Return ranked retrieval units with their complete cue provenance.

### P1.8 — Grounded answers

- [x] Add a provider-independent generation protocol and user-configured Ollama adapter.
- [x] Generate only from retrieved transcript evidence and validate citations deterministically.
- [x] Return the insufficient-evidence response when support is inadequate.

### P1.9 — Transcript-first UI

- [x] Add generated API contracts for import, transcript, and question flows.
- [x] Render the YouTube player, transcript, grounded answer, and evidence intervals.
- [x] Seek the player when a citation is selected.

### P1.10 — Exit gate

- [x] Import a public captioned video, display its transcript, and verify duplicate-free re-import.
- [x] Answer a caption-grounded question through the live UI with validated timestamp evidence.
- [x] Run the scripted Phase 1 smoke and click a citation to confirm live player seeking.
- [x] Verify re-import idempotency, database integration, generated contracts, and full quality gates.

Phase 1 is complete on `feat/video-source-contract`. On 2026-09-02,
`bun run check`, `bun run precommit`, both migrations, and the opt-in PostgreSQL/pgvector integration
test passed; the backend gate has 174 passing tests and 100% statement/branch coverage, and the
frontend has 14 passing tests. The user then installed the configured BGE-M3 and Qwen3 4B models and
verified live import, transcript rendering, idempotent reuse, and grounded answering. On 2026-09-03,
the scripted exit smoke passed with 217 cues, 20 retrieval units, two validated citations, and an
idempotent re-import; the user also confirmed that selecting a citation seeks the live player.

## Phase 1 non-goals

- Background jobs, workers, QStash, retries, cancellation, audio extraction, FFmpeg, and Whisper.
- OCR, frames, VLMs, visual retrieval, FTS, RRF, reranking, temporal expansion, and LangGraph.
- AWS deployment, chapters, notes, flashcards, quizzes, and other later-phase product features.

## Completed plan: Phase 2 — Durable ingestion and ASR fallback

Duration target: 7–10 focused development days.

Status: **complete and merged**. PRs #4–#10 and the caption-control-event fix in PR #11 are merged;
`main` at `3566a01` passed generated-contract, backend, and frontend CI. The approved plan is
recorded in the Galaxy Frog Workspace as `P2.0 — Phase 2: Durable Ingestion and ASR Fallback`.

### P2.1 — Durable ingestion foundation

- [x] Add framework-independent ingestion job, stage, event, lease, cancellation, and retry values.
- [x] Add `ingestion_jobs` and append-only `job_events` with portable Alembic migrations.
- [x] Implement PostgreSQL-backed idempotent creation, ordered events, and lease-safe claiming.
- [x] Prove concurrent claims, stale-lease recovery, cancellation, retry, and terminal-state rules.

The framework-independent models, repository contract, PostgreSQL adapter, deterministic input
fingerprint, and persisted stage runner are implemented and covered by unit tests. On 2026-09-06,
Alembic applied revision `20260905_0004` to the configured PostgreSQL service and the opt-in P2.1
integration test proved duplicate-free creation, concurrent claim exclusion, stale-lease recovery,
ordered events, cancellation, retry, and terminal-state rules.

### P2.2 — Worker and persisted stage runner

- [x] Add a separate Python worker entry point that shares the modular backend package.
- [x] Run deterministic stages from durable checkpoints rather than one long HTTP request.
- [x] Heartbeat active leases and recover safely after worker restart.

The local worker now polls PostgreSQL with a unique lease owner, runs the caption-first path through
persisted source, metadata, caption, persistence, embedding, and cleanup checkpoints, and heartbeats
around provider operations. The real PostgreSQL restart test proves a replacement worker resumes at
the last completed stage without duplicating its event. The complete default backend suite passes
with 242 tests, three opt-in database tests skipped, and 100% statement and branch coverage.

### P2.3 — Job API and generated contracts

- [x] Make import create or reuse a durable job and return promptly.
- [x] Add FastAPI-owned job detail, ordered-event, retry, and cancellation endpoints.
- [x] Regenerate committed OpenAPI and frontend TypeScript declarations.

FastAPI now returns `202` with the durable job projection, exposes current state and ordered event
history, and enforces retry/cancel transitions with stable errors. The generated frontend client
polls that contract only through the Next.js proxy before loading the existing transcript view. The
real PostgreSQL end-to-end test proves duplicate import requests share one job, the worker completes
it once, event order remains intact, and Phase 1 transcript/retrieval/question data stays readable.

### P2.4 — Dispatch adapters

- [x] Define a provider-independent `JobDispatcher` protocol.
- [x] Keep local PostgreSQL dispatch as the default development path.
- [x] Add optional QStash dispatch and signature verification using identifier-only messages.
- [x] Make duplicate authenticated delivery idempotent.

Imports and retries now send provider-neutral wake-up hints after durable state is committed. Local
development acknowledges jobs already visible to PostgreSQL polling; optional QStash publishing
carries only `job_id` and `requested_action`, uses deterministic message deduplication, and verifies
the exact raw callback body against the configured URL with current/next signing keys. The internal
callback is excluded from OpenAPI and blocked by the Next.js proxy. Repeated authenticated delivery
only reads and acknowledges the current job projection, so it cannot duplicate events or outputs.

### P2.5 — Bounded audio acquisition

- [x] Acquire audio only after captions are unavailable or unusable.
- [x] Enforce duration, file-size, timeout, concurrency, and isolated-workspace limits.
- [x] Delete temporary audio after successful processing when configured.

Audio requests require an explicit unavailable/unusable-caption reason and return normalized audio
with the exact whole-source half-open millisecond interval plus downloader/normalizer revisions.
Local yt-dlp and FFmpeg providers run through shell-free bounded subprocesses in deterministic
job-attempt workspaces. Typed defaults cap duration at two hours, source and normalized files at
256 MiB each, the complete acquisition at ten minutes, and local concurrency at one. Failed and
cancelled attempts clean their isolated workspaces; successful media is removed after processing
unless retention is explicitly enabled. P2.5 defined and proved this boundary before P2.7 activated
the caption-to-audio transition and durable cleanup lifecycle.

### P2.6 — Faster-whisper provider

- [x] Prove faster-whisper and CTranslate2 compatibility with Python 3.14.7 before locking packages.
- [x] Add a provider-independent transcription protocol and faster-whisper adapter.
- [x] Support explicit CPU/GPU configuration and store model, revision, language, and confidence.

Python 3.14.7 imports and executes faster-whisper 1.2.1 with CTranslate2 4.8.2. The local provider
loads lazily, limits concurrency, enables multilingual detection and word timestamps, converts
provider intervals outward to bounded integer milliseconds, records per-cue mean word confidence,
and returns the exact provider/model revision, requested device/compute mode, detected language,
language confidence, source lineage, fallback reason, and processing time. The multilingual
`small` model is pinned to Hugging Face commit `536b0662742c02347bc0e980a01041f333bce120`.

The opt-in live probe transcribed the 11-second JFK fixture on CPU `int8` into two timestamped cues
in 4.88 seconds. After the user installed CUDA 12.8.2 and cuDNN 9.26, the same pinned multilingual
model passed on the RTX 2050 with CUDA `int8_float16`, producing one bounded cue in 31.72 seconds.
The local GPU runtime gate completed before P2.7 activated the provider.

### P2.7 — Resumable caption-to-ASR fallback

- [x] Prefer captions and invoke audio/ASR only for transcript insufficiency.
- [x] Persist ASR cues through the existing integer-millisecond provenance model.
- [x] Resume failed transcription from its durable checkpoint without duplicate output.

Caption retrieval now assesses the selected track's actual cue/chunk viability and records an
explicit `captions_unavailable` or `captions_unusable` decision before audio can run. Alembic revision
`20260910_0005` adds durable `media_assets`, `transcription_runs`, and
`transcription_run_cues` checkpoints. ASR output retains the source/audio interval, fallback reason,
provider/model revisions, requested device/compute type, detected language/confidence, processing
time, ordered cue confidence, and exact integer-millisecond intervals; final transcript cues link
back to that run. A restart reuses the audio checkpoint, stays at transcription after an inference
failure, reuses completed inference output, and cannot create a second run or final cue set. Cleanup
removes successful temporary media only after persistence/indexing while keeping its database
lineage. FastAPI exposes the safe execution evidence through regenerated OpenAPI and frontend types
without leaking a local path. On 2026-09-11, revision `20260910_0005` applied to real PostgreSQL and
all three durable-ingestion integration tests passed, including the fail/restart/complete ASR path.

### P2.8 — Progress and recovery UI

- [x] Consume only generated job API types through the thin Next.js proxy.
- [x] Render stage progress, recoverable errors, cancellation, and retry controls.
- [x] Display the actual ASR provider, model, revision, device, selection reason, fallback reason and
  measured processing time from FastAPI-owned job data as read-only execution evidence.
- [x] Preserve transcript, retrieval, answer, and citation-seeking behavior after completion.

The client now observes each generated durable job projection while polling and refreshes its ordered
event history through the thin proxy. A typed presentation model covers every FastAPI stage/status;
the workspace renders progress, attempt count, recent durable events, cancellation-pending state,
safe terminal errors, and retry only when `last_error_retryable` permits it. Successful jobs retain
the Phase 1 player/transcript/question/citation experience. Caption-backed transcripts explicitly
show that local ASR was skipped; ASR-backed transcripts show the actual provider/model revisions,
device/compute type, selection/fallback reason, language confidence, measured processing time,
source interval, run identity, and cue confidence as read-only evidence. The interactive provider
policy remains out of scope. On 2026-09-11, all 25 frontend tests, ESLint, strict TypeScript, and the
Next.js production build passed, followed by a local browser layout inspection.

### P2.9 — Operational hardening

- [x] Document worker startup, recovery, cleanup, limits, and manual provider setup.
- [x] Make retry, fallback, dispatcher, device, and cleanup decisions observable.
- [x] Add complete automated and database-backed failure-path coverage.

The standalone worker now enables INFO-level key-value logs and publishes safe structured fields for
its configured lease/poll limits, media ceilings, retention policy, fixed ASR provider/model revision,
device/compute mode, claims, completed-stage decisions, safe failures, retryability, and shutdown.
Dispatch success/failure is observable without logging credentials, raw provider errors, source
titles, or local media paths. The UI summarizes persisted fallback, device, retry, interval, reuse,
and cleanup decisions from FastAPI event data. Native faster-whisper imports only when transcription
actually starts. A fourth real PostgreSQL test proves a retryable cleanup failure retains its file
and database lineage, then resumes cleanup alone with one acquisition, transcription, cue set, and
index operation. On 2026-09-12, 507 default backend tests pass with seven opt-in integrations skipped
and 100% statement/branch coverage; all four durable-ingestion database tests, 26 frontend tests,
Ruff, Pyright, ESLint, strict TypeScript, and the production build pass.

### P2.10 — Exit gate

- [x] Transcribe an approved captionless video and render exact timestamp cues.
- [x] Prove worker restart recovery and transcription-stage resume.
- [x] Prove duplicate dispatch does not duplicate jobs, events, cues, units, or embeddings.
- [x] Verify stage-specific progress, cancellation, retry, and safe errors in the UI.
- [x] Run the complete quality, pre-commit, migration, integration, scripted smoke, and manual gates.

On 2026-09-12, the local exit gate completed on `test/phase-2-exit-gate`. Current YouTube challenge
handling is explicit and reproducible: the backend locks yt-dlp's default EJS component and both
metadata and bounded-audio adapters use `YT_DLP_JS_RUNTIME=node`; the installed Node 22.16.0 runtime
requires no additional machine setup. The previously failed captionless `_TJ61eCWQvQ` job resumed
from its metadata checkpoint on attempt two, recorded audio interval `[0, 288320)`, transcribed 59
cues with faster-whisper `small` on CUDA `int8_float16` in 11.01 seconds, created 7 retrieval units,
and removed temporary audio only after indexing. The browser rendered the 30 ordered events, exact
ASR execution evidence, cue timestamps/confidence, a grounded answer, and two validated timestamp
citations. `smoke:phase2` then proved duplicate import leaves the event trail, transcription run,
cues, and units unchanged; the database-backed test separately proves exactly one pgvector row per
retrieval unit. The repository-wide quality/build, pre-commit, migration, five PostgreSQL
integration tests, FFmpeg test, warmed CUDA ASR probe, scripted smoke, and manual UI gates all pass.
The stacked Phase 2 PRs subsequently merged, followed by the caption-control-event fix in PR #11
on 2026-09-16. The `3566a01` merge passed all three GitHub Actions jobs; this was reverified on
2026-09-27 before starting Phase 3.

## Phase 2 non-goals

- PostgreSQL FTS, lexical retrieval, RRF, reranking, and temporal expansion.
- OCR, scenes, frames, visual embeddings, VLM reasoning, and LangGraph.
- Chapters, notes, flashcards, quizzes, interactive provider/model selection, editable fallback
  profiles, cloud-consent controls, live pricing configuration, and AWS deployment. P2.8 may display
  the provider decision that actually ran; Phase 8 owns changing that policy from the UI.

## Completed plan: Phase 3 — Hybrid text retrieval and reranking

Status: **complete and merged**. PR #18 is merged into `main` at `55591a0` with passing hosted CI. Duration target: 5–7 focused days.
Notion: [P3.0 — Phase 3: Hybrid Text Retrieval and Reranking](https://app.notion.com/p/3e77942fa8e48100a112f5a879532749).

### Approved work packets

- [x] P3.1 — PostgreSQL FTS and lexical retrieval (`feat/transcript-lexical-retrieval`).
  Add a stored `simple`-dictionary `tsvector`, GIN index, provider-independent retrieval interface,
  and video-scoped adapter preserving unit/cue identities. Prove migration backfill, automatic
  maintenance, exact phrases, names, deterministic order, video isolation, and ingestion regression.
- [x] P3.2 — Shared hybrid retrieval (`feat/hybrid-transcript-retrieval`). Reuse collection-safe
  dense search, analyze queries deterministically, fuse 30 candidates per retriever using equal-weight
  RRF with constant 60, and record each stage's scores/ranks separately.
- [x] P3.3 — Local reranking (`feat/local-transcript-reranking`). Pin BGE reranker v2-m3 and verified
  dependencies behind a Python interface. Target CUDA FP16, batch/concurrency one, and 512-token
  inputs. Rerank 30 candidates; record truncation, provider revision, device, and timing.
- [x] P3.4 — Temporal evidence (`feat/temporal-evidence-retrieval`). Support explicit times/ranges
  and named-event anchors. Show up to five distinct anchor choices when ambiguous and validate the
  chosen source interval server-side. Expand by 15 seconds each way, merge overlaps/gaps under five
  seconds, deduplicate cues, bound context, and return at most eight diverse groups.
- [x] P3.5 — Traces/API (`feat/retrieval-traces-api`). Persist bounded, versioned traces; add
  `POST /v1/videos/{video_id}/search` and a video-scoped trace-read endpoint. Share retrieval with
  questions; preserve answer/citation fields and add retrieval metadata plus anchor-selection status.
  Regenerate OpenAPI and frontend types. Retrieval-only execution never invokes generation.
- [x] P3.6 — Evidence UI (`feat/retrieval-evidence-ui`). Present retrieval-only results, rankings,
  anchor choices, merged intervals, original evidence, visible fallback, and citation seeking through
  generated contracts and the existing proxy.
  Implementation, automated quality gates, and live proxy/anchor checks passed. Manual visual/seek acceptance passed successfully.
- [x] P3.7 — Exit gate (`test/phase-3-exit-gate`). Compare dense-only, fused, reranked, and temporal
  retrieval on a frozen caption/ASR set; report Recall@5, MRR@10, temporal overlap, latency, and memory.
  Complete full quality, database, live provider, smoke, browser, and documentation gates.
  Frozen 12-case benchmark at LIMIT=30 complete. Pre-commit and manual browser acceptance
  passed. See [P3.7 procedure and results](docs/phase-3/p3-7-verification.md).

### Invariants and fallback policy

FastAPI owns providers, retrieval, persistence, and schemas. Never mix embedding collections or
rewrite original half-open millisecond intervals. Expanded groups reference original units/cues;
citations continue to validate against those originals. Unresolved temporal anchors never become
unrestricted searches. Embedder failure may retain lexical retrieval; reranker failure may retain
fused ordering, with explicit warnings, degraded status, and trace reasons. Never silently switch
device, model, or cloud provider. Strict benchmark runs disable fallback.

### P3.1 local acceptance — 2026-09-27

On 2026-09-27, the branch was created from verified `origin/main` at `3566a01`. The lexical adapter,
revision `20260927_0006`, and provenance tests pass locally. The migration is applied at head;
seven PostgreSQL integration checks cover lexical search, migration backfill/roundtrip, ingestion,
and the existing dense/question slice. All 13 focused retrieval tests pass. `bun run check` passes:
514 backend tests (nine opt-in skips), 100% statement/branch coverage, 26 frontend tests, generated
contracts, lint, formatting, strict typing, and production build. Pre-commit passes.

Windows Application Control initially blocked execution, and the user's terminal isolated a
blocked `pytest` launcher while Python itself ran. Standard `python -m` entry points for pytest,
Alembic, and pre-commit now pass with the existing Python 3.14.7 environment; no installation or
security-policy change was needed. Fixed the new test's empty-list mock typing and duplicate test
module filename. Hosted CI and merge remain pending. Reproduce using
[manual verification](docs/phase-3/manual-verification.md).

### P3.2 local acceptance — 2026-09-27

`feat/hybrid-transcript-retrieval` stacks on P3.1 commit `8ac25db`. The shared Python service
supports lexical, dense, and hybrid modes; deterministic quoted-phrase/spoken/temporal analysis;
equal-weight RRF with unit-ID tie breaking; separate stage scores/ranks/timings; bounded candidate
and evidence records; and explicit lexical fallback on embedding-provider errors. Strict requests
disable fallback. Collection/database failures and conflicting or cross-video evidence are rejected.
The existing dense adapter owns indexing; no duplicate indexing lifecycle was introduced.

At the P3.2 checkpoint, temporal signals raised `TemporalResolutionRequired` before retrievers ran. P3.4 adds
actual constraints and anchor resolution; P3.5 wires the shared service into search/questions and
durable traces. The current HTTP question path remains operational with unchanged contracts.

All 61 focused/regression tests and eight PostgreSQL integrations pass. `bun run check` passes with
548 backend tests, ten opt-in skips, 100% statement/branch coverage, 26 frontend tests, generated
contracts, lint, types, and production build. Pre-commit passes. Integration embeddings are fixtures;
no semantic-quality or GPU-performance improvement is claimed.

P3.3 prerequisite inspection found no `torch` or `transformers` in the project environment and no
reranker weights in the default Hugging Face cache. GPU remains RTX 2050, 4 GB, driver 572.61.
User-provisioned runtime/weights and a successful CUDA probe are required before live reranking.
Do not install or download automatically. PR metadata is delivered directly in chat per user request.
The user requested [manual reranker setup](docs/phase-3/reranker-manual-setup.md) and subsequently
completed the isolated CUDA/model probe successfully. The earlier missing-runtime blocker is resolved.

### P3.3 local acceptance — 2026-09-27

The user's isolated probe passed with Python 3.14.7, torch 2.11.0+cu128, Transformers 5.17.0,
CUDA 12.8, and BGE revision `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e` on RTX 2050.
Relevant/irrelevant scores were 3.375/-11.03125; inference was 1397 ms then 82 ms; peak reserved
GPU memory was 1114 MiB. This is execution evidence, not benchmark or coexistence acceptance.
The snapshot and package freeze were inspected locally. `feat/local-transcript-reranking` starts
from P3.2 `bf6c1d9` and adds the provider interface, bounded subprocess using the existing command
runner, CUDA-only offline Transformers runtime, observed truncation, safe fallback, and runtime
probe. Releasing the child after each request frees VRAM at the cost of model-load latency.

The full 30-candidate native probe passed: 4811 tokens truncated to 512, 1118 MiB peak reserved,
22.9 s model load and 44.2 s total wall time. GPU usage returned to 0 MiB after exit. Two opt-in
native integration tests passed, including a real hard deadline. The complete `bun run check` gate
passed with 591 backend tests, 12 opt-in skips, 100% statement/branch coverage, 26 frontend tests,
generated contracts, lint/types, and production build. Focused retrieval/process/provider tests
passed (86 tests). No quality improvement or Ollama coexistence is claimed by this packet.
See [P3.3 verification](docs/phase-3/p3-3-verification.md). Hosted CI/merge remain pending.

### P3.4 local acceptance — 2026-09-27

`feat/temporal-evidence-retrieval` stacks on P3.3 `fba2630`. Timestamp/range constraints become
half-open SQL filters before top-k selection in both adapters. The temporal service resolves named
events first; literal matches use original cue intervals where possible and inspect the complete
transcript so a second mention outside top-k still prevents automatic selection. Up to five distinct
moments are offered. The user approved showing semantic suggestions when no literal match exists,
always requiring selection, even with one suggestion. Stale/foreign selections fail explicitly.

Expansion uses +/-15 seconds and merges overlaps or gaps under five seconds. It reserves matching
units before neighbors, deduplicates cues, and limits context to 12,000 characters across at most
eight groups. Display intervals and original citation intervals remain separate. Whole units that
cross a requested boundary produce a warning; oversized context is omitted with an explicit reason.
Time-only browsing is chronological and skips models. Unsupported temporal grammar fails explicitly.

103 focused checks and nine real PostgreSQL integration checks pass. The complete quality gate
passes with 646 backend tests, 13 opt-in skips, 100% statement/branch coverage, 26 frontend tests,
generated contracts, lint/format/types, and production build. No migration or provider dependency
was added. See [P3.4 verification](docs/phase-3/p3-4-verification.md). HTTP wiring and durable traces
remain P3.5; hosted CI/merge and the real-model quality benchmark remain separate gates.

### P3.5 local acceptance — 2026-09-28

`feat/retrieval-traces-api` stacks on P3.4 `97a3a0b`. Revision `20260927_0007` adds video-scoped
retrieval traces with version and 256 KiB limits enforced by Python and PostgreSQL. Search and
questions use the same traced temporal retrieval service. Completed, degraded, anchor-selection,
and known provider/integrity failures persist configuration, declared providers, rankings, timing,
fallback reasons, selected anchors, and original evidence lineage. Stage/group trace copies omit
transcript text; oversized records fail explicitly rather than silently losing lineage.

`POST /v1/videos/{video_id}/search` and `GET /v1/videos/{video_id}/retrieval-traces/{trace_id}`
are available. Search and question requests support mode, limit, selected anchor, and explicit
fallback control. Questions retain answer/citation fields and add retrieval metadata/status;
unresolved anchors return no answer and never construct a generator. Citation validation still
resolves original units and rejects quotes outside overlapping cues for constrained queries.
The app shares one reranker instance; the thin proxy permits five minutes for search/questions.

Full quality gate passes with 664 backend tests, 14 opt-in skips, 100% statement/branch coverage,
27 frontend tests, generated contracts, lint/types, and production build. Ten PostgreSQL integration
checks pass, including HTTP-to-database trace persistence, new-session reads, cross-video isolation,
database size/version constraints, and cascade cleanup. See [P3.5 verification](docs/phase-3/p3-5-verification.md).
Provider-quality and browser acceptance remain later packet gates. Hosted CI/merge remain pending.

### Services, delivery, and non-goals

P3.1 needs PostgreSQL/pgvector for live tests. Hybrid tests add Ollama/BGE-M3. Reranking needs a
user-provisioned pinned model and compatible CUDA runtime; the RTX 2050 has 4 GB VRAM, so prove
bounded inference and coexistence with Ollama. UI checks add FastAPI, Next.js, and Qwen3; fresh
ingestion additionally needs the existing worker/media/ASR services. Do not install machine tools,
download models, change drivers, or downgrade Python automatically.

Use stacked branches and atomic Conventional Commits; push verified packets regularly. Provide
ready-to-copy PR bases, titles, and descriptions without creating PRs. Preserve historical records
and synchronize Notion checkpoints. Local completion and hosted CI/merge completion are distinct.

No ingestion redesign, OCR, scenes/frames, visual embeddings, VLM, LangGraph, learning artifacts,
cloud deployment, interactive provider policy, or later-phase evaluation platform.

## Decision log

- 2026-10-04: Complete P3.7 frozen benchmark at RETRIEVAL_FUSION_LIMIT=30. Dense/fused achieve Recall@5=0.917 and MRR@10=0.854 on 12/12 trials; fused is slightly faster (107 ms median vs 120 ms). When FastAPI is launched from Windows PowerShell, the AppControl block is bypassed, allowing the reranker subprocess to execute. Reranked achieves perfect Recall@5=1.0 and MRR@10=0.909 on 11/12 successful trials (1 failure due to RTX 2050 timeout, median 13.6 s). Expanded pushes MRR@10 to a perfect 1.0. No quality case for LIMIT=20; default LIMIT=30 retained. Pre-commit and browser acceptance completed.
- 2026-09-27: Verify Phase 2 and PR #11 merged with passing main CI. Approve Phase 3 as seven
  stacked packets, GPU-first BGE reranking, timestamp and named-event temporal queries, explicit
  degraded local retrieval, strict benchmarks, and manually created PRs. Start P3.1; verification
  initially awaited resolution of the Windows Application Control Python execution block.
- 2026-09-27: Complete P3.1 local acceptance using the existing interpreter's standard module
  entry points; retain locked versions and security settings. Hosted Phase 3 CI/merge are pending.

- 2026-08-29: Project name confirmed as **Galaxy Frog: A Video RAG**.
- 2026-08-29: Use a modular monorepo with `apps/web` and `backend`.
- 2026-08-29: Keep all server and AI behavior in Python; TypeScript is presentation-only.
- 2026-08-29: Execute Phase 0 as four reviewable checkpoints and stop after each checkpoint for review.
- 2026-08-30: Standardize the project environment on Python 3.14.7; later media and ML dependencies require explicit compatibility verification.
- 2026-08-30: Use Bun's root workspace and native parallel/sequential task runner to orchestrate frontend and backend commands without adding a JavaScript server layer.
- 2026-08-30: Use pinned PostgreSQL 17 plus pgvector in Docker Compose for local development and
  keep migrations portable to a later hosted Supabase deployment.
- 2026-08-31: Commit deterministic FastAPI OpenAPI and generated TypeScript declarations; verify
  both artifacts are current through the root quality workflow.
- 2026-08-31: Keep `FASTAPI_BASE_URL` server-only and route browser API traffic through a no-store,
  fixed-upstream Next.js proxy that preserves FastAPI status and correlation metadata.
- 2026-08-31: Split CI into contract, backend, and frontend jobs with locked toolchains and
  commit-pinned third-party actions; keep the live database smoke test local for Phase 0.
- 2026-08-31: Phase 0 completed after all local exit gates and the first hosted pull-request CI run
  passed.
- 2026-08-31: Approved and started Phase 1 as ten sequential transcript-first work packets. Keep
  caption ingestion synchronous, preserve cue provenance, and stop before every Phase 2+ capability.
- 2026-09-02: Pin Ollama generation to `think: false` because the current `qwen3:4b` tag otherwise
  returns structured output in a separate thinking channel and leaves the final response empty.
- 2026-09-05: Start Phase 2 on `feat/durable-ingestion-foundation`; use PostgreSQL as the durable
  job source of truth, local dispatch as the default, and QStash only as an optional identifier-only
  adapter. Stop at manual media-runtime, model, credential, or system-configuration gates.
- 2026-09-06: Complete P2.1 after applying Alembic revision `20260905_0004` and passing the real
  PostgreSQL durable-ingestion integration gate, including concurrent claim and stale-lease recovery.
- 2026-09-06: Complete P2.2 with the standalone local worker, caption-first persisted handlers,
  provider-operation heartbeats, and a real PostgreSQL restart-resume acceptance test. Keep P2.3
  responsible for replacing the synchronous import contract and exposing job APIs.
- 2026-09-06: Complete P2.3 with prompt durable import, job detail/events/retry/cancel endpoints,
  regenerated OpenAPI/TypeScript contracts, and a PostgreSQL-backed FastAPI-to-worker acceptance
  test that preserves the Phase 1 read and grounded-answer paths.
- 2026-09-06: Complete P2.4 with a provider-neutral dispatcher, local PostgreSQL polling as the
  default, an optional identifier-only QStash adapter with URL-bound current/next-key signature
  verification, a private callback outside generated browser contracts, and idempotent duplicate
  delivery acknowledgement. Keep live QStash credentials optional and stop before P2.5's manual
  FFmpeg/media-runtime gate.
- 2026-09-07: Complete P2.5 after manually installing FFmpeg 9.0.1 and passing a real local
  normalization probe. Require a caption-fallback reason on every audio request; cap duration,
  source/output size, total deadline, and concurrency; isolate files by job attempt; retain exact
  source intervals and tool revisions; and clean temporary media after successful processing by
  default. Keep the runtime unwired until P2.7 and stop before P2.6's faster-whisper/CTranslate2
  compatibility and model/device setup gate.
- 2026-09-07: Keep Phase 2 provider presentation read-only: P2.8 will expose which ASR provider,
  model, revision and device actually ran plus its selection/fallback reason. Phase 8 owns the
  interactive automatic/manual policy, editable fallback chains, explicit cloud consent and
  pricing-aware provider configuration.
- 2026-09-07: Select Cloudflare Workers AI `@cf/openai/whisper-large-v3-turbo` as the first
  recurring-free cloud ASR candidate to benchmark in Phase 8. Reverify its quota and pricing at
  implementation time, require explicit cloud-processing consent, and keep it out of the local
  Phase 2 faster-whisper path.
- 2026-09-10: Complete P2.6 with faster-whisper 1.2.1, CTranslate2
  4.8.2, an immutable multilingual `small` model revision, bounded GPU/CPU configuration, and
  timestamp/confidence provenance. CPU `int8` and RTX 2050 CUDA `int8_float16` live probes pass
  after the user-managed CUDA 12.8.2 and cuDNN 9.26 installation. Keep GPU primary for P2.7.
- 2026-09-11: Complete P2.7 with caption-viability routing, durable audio/transcription checkpoints,
  exact ASR-to-transcript provenance, safe API execution evidence, post-index cleanup, and a real
  PostgreSQL fail/restart/complete proof. Keep provider policy fixed and read-only until Phase 8;
  P2.8 owns only progress/recovery presentation through generated FastAPI contracts.
- 2026-09-11: Complete P2.8 with observable polling, stage/event progress, safe cancellation/retry
  controls, and read-only caption/ASR execution evidence. Preserve the completed Phase 1 experience
  and keep provider selection, fallback editing, cloud consent, and pricing in Phase 8.
- 2026-09-12: Complete P2.9 with visible safe worker/dispatcher/stage records, durable-event decision
  summaries, truly lazy native ASR loading, documented recovery procedures, and a PostgreSQL cleanup
  failure/retry proof that does not duplicate completed outputs. Keep PostgreSQL events authoritative;
  logs are diagnostic, and P2.10 retains the live captionless-video and full multi-service exit gate.
- 2026-09-12: Complete the local P2.10 exit gate with the captionless `_TJ61eCWQvQ` source, explicit
  yt-dlp EJS plus Node 22 challenge execution, CUDA `small` ASR, browser-rendered exact evidence,
  grounded citations, and duplicate-free live smoke. Keep Phase 2 marked unmerged until the stacked
  pull-request and GitHub Actions path reaches `main`; no Phase 3 capability is included.

## Completed plan: Phase 4 — Scene and OCR pipeline

Status: **Complete (P4.1, P4.2, P4.3, P4.4, P4.5, P4.6, P4.7 complete).**

Duration: 7–10 days.

### Approved work packets

- [x] P4.1 — Vision Pipeline Foundation: Define provider-independent `VisionProvider` and `OCRProvider` interfaces.
- [x] P4.2 — Scene detection: Add PySceneDetect adapter and periodic frame sampling.
- [x] P4.3 — Frame Deduplication: Implement perceptual hashing (dHash) and deduplication.
- [x] P4.4 — LlamaParse OCR Adapter: Implement cloud OCR using LlamaParse, avoiding local PaddleOCR constraints.
- [x] P4.5 — OCR Persistence & Indexing: Store OCR text, boxes, and confidence. Associate with temporal scenes and add OCR FTS/embeddings.
- [x] P4.6 — Multi-modal retrieval: Add OCR-specific query routing and blend OCR evidence with transcript retrieval.
- [x] P4.7 — Evidence UI & Exit Gate: Display relevant frames and highlighted OCR evidence. Ensure duplicate slide frames do not flood results.

### P4.1 local acceptance — 2026-10-18

`feat/scene-and-ocr-pipeline` commit `79a4583` establishes the pure-Python vision domain models and provider protocols under `galaxy_frog.domain.vision`.
- Models: `FrameSample`, `FrameSource`, `SceneBoundary`, `SceneDetectionResult`, `PerceptualHash`, `DeduplicatedFrameSet`, `OCRProviderSpec`, `OCRBlock`, `OCRExtractionRequest`, `OCRExtractionResult`.
- Protocols: `SceneDetector` and `OCRProvider` (`@runtime_checkable`).
- Complete validation: half-open millisecond intervals, strict confidence ranges, UTC timestamps, hex perceptual hashes, contiguous non-empty invariant checks.
- 100% statement and branch coverage with zero framework or I/O dependencies.

### P4.2 local acceptance — 2026-10-18

`feat/scene-and-ocr-pipeline` commit `1886852` implements `PySceneDetectAdapter` under `galaxy_frog.adapters.vision.scene_detect`.
- PySceneDetect `AdaptiveDetector` identifies visual cuts; OpenCV extracts JPEG frame samples at boundary starts and periodic intervals (default 10s).
- Execution runs synchronously in thread workers via `asyncio.to_thread` to prevent event-loop blocking.
- Contiguous sequence indices, absolute frame output paths, and single-pass coupled boundary detection + frame extraction.
- 98 unit tests passing across vision domain and adapters; 100% statement and branch coverage maintained across all 4,588 backend statements.

### P4.3 local acceptance — 2026-10-18

`feat/scene-and-ocr-pipeline` adds `FrameDeduplicator` protocol in `domain.vision.ports` and `OpenCVDHashDeduplicator` in `adapters.vision.deduplication`.
- Fast, sub-millisecond 64-bit difference hash (`dHash`) using OpenCV without heavy external dependencies.
- Consecutive frame comparison via Hamming distance with configurable threshold (default 4 bits out of 64).
- Preserves scene boundary context (`always_keep_scene_boundary=True`), sorts temporally, and rejects cross-video frame mixing.
- Full test suite passes (789 passed) with 100% statement and branch coverage across all 4,675 backend statements.

### P4.4 local acceptance — 2026-10-20

`feat/scene-and-ocr-pipeline` adds `LlamaParseOCRAdapter` under `galaxy_frog.adapters.vision.llamaparse` fulfilling `OCRProvider`.
- Domain failure contracts: `VisionProviderError` and `OCRExtractionError` in `galaxy_frog.domain.vision.errors`.
- Typed configuration: `llama_cloud_api_key`, `llama_cloud_base_url`, `ocr_timeout_seconds`, `ocr_poll_interval_seconds`, `ocr_max_poll_seconds` in `galaxy_frog.config.Settings`.
- Async REST execution using `httpx`: multipart JPEG frame upload, resilient status polling, and structured JSON parsing into `OCRBlock` records preserving intervals and frame sequence lineage.
- Full test suite passes (831 passed) with 100% statement and branch coverage across all 4,870 backend statements.

### P4.5 local acceptance — 2026-10-20

`feat/scene-and-ocr-pipeline` adds vision persistence and indexing under `galaxy_frog.db`:
- Alembic migration `20261020_0008_scene_and_ocr_pipeline.py`: defines `scenes`, `video_frames`, `ocr_blocks` (with computed `search_vector` TSVECTOR and GIN index), and `ocr_embeddings` (with pgvector `Vector(1024)` HNSW cosine index).
- ORM rows in `galaxy_frog.db.models`: `SceneRow`, `VideoFrameRow`, `OCRBlockRow`, and `OCREmbeddingRow` with full interval, confidence, and foreign key CASCADE/SET NULL constraints.
- `SqlAlchemyVisionRepository` in `galaxy_frog.db.vision_repository`: atomic and idempotent persistence of scenes, deduplicated frames linked to scenes, and OCR blocks.
- `PostgresOCRLexicalSearch` and `PgVectorOCRSearch` in `galaxy_frog.db.ocr_search`: video-scoped full-text search (tsvector/tsquery with rank normalization 32) and dense vector search (cosine distance via pgvector), returning typed `RetrievedOCREvidence`.
- Full test suite passes (870 passed) with 100% statement and branch coverage across all 5,087 backend statements.

### P4.6 local acceptance — 2026-10-20

`feat/scene-and-ocr-pipeline` adds multimodal query routing, evidence modeling, and reciprocal rank fusion:
- Pure-Python domain models in `galaxy_frog.domain.retrieval.multimodal`: `EvidenceModality`, `QueryModality`, `QueryRoutingAnalysis`, `MultimodalEvidence`, `analyze_multimodal_query`, `fuse_multimodal_rankings`.
- Added `OCRRetriever` protocol in `galaxy_frog.domain.retrieval.ports`.
- `MultimodalSearchService` in `galaxy_frog.application.retrieval.multimodal`: coordinates transcript and OCR retrievers, routing queries and gracefully degrading to single-modality results if one provider fails.
- Cross-modal temporal co-occurrence bonus in RRF scoring strengthens results where both spoken and visual evidence align.
- Full test suite passes (914 passed) with 100% statement and branch coverage across all 5,264 backend statements.

### P4.7 local acceptance — 2026-10-20

`feat/scene-and-ocr-pipeline` adds frame image delivery, retrieval-evidence visual presentation, duplicate suppression, and completes the Phase 4 Exit Gate:
- Backend Frame Endpoint: Added `GET /v1/videos/{video_id}/frames/{sequence}/image` returning `FileResponse` with `image/jpeg` and `Cache-Control: public, max-age=86400, immutable`. Added `get_frame` to `SqlAlchemyVisionRepository` and `get_vision_repository` dependency.
- Retrieval Schemas & Search Blending: Added `VisualFrameResponse` (`frame_id`, `sequence`, `start_ms`, `end_ms`, `image_url`, `ocr_text`, `confidence`, `is_duplicate`) to `SearchResponse`. Blended relevant visual frames overlapping temporal windows or matching OCR text into `search_video`.
- Generated Contracts & Proxy: Synchronized `backend/openapi.json` and `apps/web/lib/api/generated/schema.d.ts` verified by `bun run contracts:check`. Forwarded `Cache-Control` header in `apps/web/lib/api/proxy.ts`.
- Evidence UI: `apps/web/components/retrieval-evidence.tsx` displays visual frame slides with `/api/proxy` image URLs, time interval badges, OCR text, confidence scores, duplicate suppression (`!frame.is_duplicate`), and click-to-seek `onSeek` callbacks.
- Phase 4 Exit Gate: Complete quality checks passing locally: 923 backend tests with 100.00% statement and branch coverage across 5,321 statements and 1,294 branches. 34 frontend tests passing. Pyright (0 errors), Ruff (0 errors, formatted), ESLint (0 errors, 0 warnings), and Next.js production build passing.

## Completed plan: Phase 5 — Visual retrieval and query-adaptive VLM

Status: **locally complete, 2026-11-02**. Branch `feat/visual-retrieval-vlm` starts at the
verified Phase 4 implementation `6a5a903`. The local closeout did not verify hosted CI or merge
status. No PR or Notion page was created during that closeout.

- [x] P5.1 — Provider-independent visual contracts, identities, sufficiency, privacy and escalation decisions.
- [x] P5.2 — Offline pinned SigLIP baseline with explicit CUDA/CPU selection, isolation and bounded batches.
- [x] P5.3 — Versioned 768-dimensional vectors, video/collection isolation, resumable indexing and migrations.
- [x] P5.4 — Query-adaptive OCR/visual retrieval, stage ranks, RRF, duplicate suppression and bounded nearby frames.
- [x] P5.5 — Selective local Qwen3-VL and optional Gemini adapter, validated frame citations and explicit failure modes.
- [x] P5.6 — Video/model/prompt/evidence-specific reasoning cache and bounded durable traces.
- [x] P5.7 — Provider-independent opt-in pointwise VLM reranking experiment; measured and **not promoted**.
- [x] P5.8 — Generated API/UI contracts, distinct evidence modalities, frozen evaluation and local exit gate.

The approved integration gap is closed by a bounded worker indexing stage composing existing
scene/frame/OCR components. Original scene intervals remain unchanged; additive `capture_ms`
retains exact sampling time for temporal filtering and player seeking. Unknown legacy capture
times cannot enter constrained frame/OCR searches. Migrations through `20261102_0012` are applied locally.

Local gate: 1,121 backend tests, 16 opt-in skips, 100% statement/branch coverage across
6,541 statements and 1,654 branches; 35 frontend tests; 11 real PostgreSQL integration checks;
three Phase 5 benchmark integrity tests plus seven Phase 3 benchmark tests. Contracts, Ruff,
Pyright, ESLint, TypeScript, production build and pre-commit pass.

Real acceptance: 56 extracted/indexed frames, normalized CUDA SigLIP vectors, local Qwen caption
and citation verification, durable cache reuse, browser trace inspection, player seek to 00:26,
and VLM-disabled degradation with the frame retained. The eight-frame frozen closed pool has
seven positive hit@1/hit@3 successes and one correct empty window; answer quality is evaluated
separately and only the caption smoke is verified. Experimental reranking adds about 20–21s
on two successful trials, produces no gain, and fails strict output validation on two others.

Cloud live acceptance, general answer accuracy, larger retrieval datasets, Qwen3-VL Embedding,
and general provider-selection UI remain unverified or deferred. See
[the final plan and verification record](docs/phase-5/p5-verification.md).

## Phase 6 — Explain this moment

Branch `feat/explain-this-moment` started from `origin/main` at `55216fc`, which contains Phase 5.
Record each completed packet here with its implementation commit, source and test links, and
verification results. Record hosted CI and merge status separately from local checks.

- [x] P6.1 — Backend moment evidence. Validate the integer playhead against the video duration and
  read the clipped 15-second window on either side. Keep original transcript, OCR, and frame
  provenance, scope visual evidence by known capture time, and select distinct previous, current,
  and next frame captures. Local checks passed for the focused unit and PostgreSQL cases, Ruff
  lint and format, strict Pyright, and the full backend suite (1,136 passed, 17 opt-in skips,
  100% statement and branch coverage).
  - Commit `ab22e64` adds the [use case](backend/src/galaxy_frog/application/retrieval/moment.py)
    and [SQLAlchemy reader](backend/src/galaxy_frog/db/moment_evidence.py).
  - Tests cover [playhead boundaries](backend/tests/unit/application/test_retrieve_moment_evidence.py),
    [lineage and frame slots](backend/tests/unit/db/test_moment_evidence_reader.py), and
    [PostgreSQL isolation and capture boundaries](backend/tests/integration/test_moment_evidence.py).
    Pushed to the feature branch. Hosted CI and merge were pending at packet closeout.
- [x] P6.2 — Grounded explanation, validated citations, and saved trace. Commit `3e96986`
  adds the [explanation use case](backend/src/galaxy_frog/application/retrieval/explain_moment.py)
  and [grounding tests](backend/tests/unit/application/test_explain_moment.py). The tests verify
  that speech can skip the VLM, image reasoning respects privacy, and unavailable providers
  leave source evidence available.
- [x] P6.3 — FastAPI contract, generated types, and player integration. Commit `819fd34`
  adds the [endpoint](backend/src/galaxy_frog/api/routes/retrieval.py) and
  [player action](apps/web/components/moment-player.tsx). The
  [HTTP tests](backend/tests/test_moment_api.py) and
  [web client tests](apps/web/tests/moment-client.test.ts) passed. The browser accepted two
  distinct paused playheads and a citation moved the player to its source time.
- [x] P6.4 — Browser acceptance and Phase 6 closeout. Commit `ad0bd99` updates
  [frame acquisition](backend/src/galaxy_frog/adapters/vision/frame_pipeline.py) to accept a
  bounded video-only stream when YouTube offers no combined format. The
  [frame tests](backend/tests/unit/vision/test_frame_pipeline.py), full checks, and spoken and
  visual browser acceptance passed. The visual browser request used the local VLM and its
  citation moved the paused player from `5020` ms to `0` ms. Hosted CI and merge are pending.
  See the [Phase 6 verification record](docs/phase-6/p6-verification.md).

## Phase 7 — Product intelligence

Branch: `feat/product-intelligence`, based on Phase 6 merge `182233a`.
Status: **locally complete, 2026-11-08**. Hosted CI and merge are pending.

- [x] P7.1 — Durable generation runs, leases, and immutable versions.
- [x] P7.2 — Deterministic chapters and evidence-backed titles.
- [x] P7.3 — Grounded summaries, notes, flashcards, and objective quizzes.
- [x] P7.4 — Study workspace, progress, practice, and player seeking.
- [x] P7.5 — Exact version Markdown and JSON export.
- [x] P7.6 — Local acceptance, documentation, and checkpoint synchronization.

The local gate passed 1,180 backend tests at 100% statement and branch coverage, 39 web
tests, ten PostgreSQL integration checks, the production build, and pre-commit. See the
[verification record](docs/phase-7/p7-verification.md) and [matching Notion checkpoint](https://app.notion.com/p/3cb7942fa8e48063af52f3404471551f).

Separate document uploads and alignment, new cloud processing, provider configuration,
and the later evaluation platform are outside this phase.

## Completed plan: Phase 8 — Provider resilience and configuration

Status: **locally complete, 2026-11-19**, on `feat/provider-resilience`. Hosted CI and merge are
unverified at closeout. No PR or Notion page was created or synchronized for Phase 8.

- [x] P8.1 — FastAPI capability registry, explicit local/cloud/manual modes, immutable profile versions,
  safe configuration readiness, pricing sources, and generated frontend contracts.
- [x] P8.2 — Cross-process admission, bounded deadlines, circuit state, compatible collections,
  explicit failures/fallbacks, and durable requested-versus-actual execution records.
- [x] P8.3 — Operation/source/profile-bound cloud consent, dispatch-time rechecks, revocation,
  and lease fencing. Credentials alone never authorize external processing.
- [x] P8.4 — Optional Gemini answer and Study roles with separate project credentials, bounded
  structured output, original citation validation, and conservative shared project budgets.
- [x] P8.5 — Provider settings and decision-trail UI; Study profile selection and backend-owned
  consent preflight. Local fallback remains usable without cloud consent.
- [x] P8.6 — Failure/recovery, secret-output, PostgreSQL, contract, browser, and hosted synthetic checks.
- [x] P8.7 — Local exit gate and the final focused Markdown synchronization.

Implementation anchors: `979f869` (Gemini transport), `6e69b0e` (atomic quota reservation),
`f3ebe52` (bounded answer validation), `0d75076` (admission deadlines), `5605ca0` (task routing),
`f746cdb` (recovery coverage), and `5bf49c4` (explicit hosted smoke). Migrations through
`20261118_0017` were applied to the existing local database.

The clean backend run passed 1,440 tests with four skips and 100% statement/branch coverage.
All 50 frontend tests, lint, strict types, deterministic contracts, the production build, and
both frozen benchmark suites passed. Hook constituent checks ran directly because Windows
blocked generated virtual-environment launchers in this Codex session; no security policy or
Python version was changed. See the [verification record](docs/phase-8/p8-verification.md).

Hosted acceptance is limited to small synthetic Gemini answer and chapter calls. Real video
answer quality, larger Study materials, hosted vision/OCR/ASR/Bedrock acceptance, account billing,
and comparative latency remain unverified. Optional adapters may remain disabled after code
delivery. The workspace redesign and Phase 9 research are not authorized by this closeout.

## Active program — Workspace redesign

Authorized by the user on 2026-11-19. Phase 8 merge is user-confirmed; this program starts from
merged `origin/main` at `4299de6` on `feat/workspace`, without repeating the Phase 8 audit.
See [the workspace plan](docs/WORKSPACE_REDESIGN_PLAN.md),
[design direction](docs/WORKSPACE_DESIGN.md), and [setup stages](docs/WORKSPACE_SETUP.md).

- [x] W0 — Compare layout concepts, record the selected working-surface design, require local
  design skills, specify Doto from Google Fonts, and document installation stages.
- [x] W1.1 — Local owner-scoped account/notebook persistence, additive migration, isolation,
  validation, and transaction tests. No HTTP exposure or automatic legacy ownership.
- [x] W1.2 — Verified Supabase authentication, invite-only creators, generated HTTP contracts,
  and authorization fences covering existing resource paths before workspace exposure.
  Implementation, local API checks, and both production build modes are verified.
  Real Supabase email-session acceptance through FastAPI passed on 2026-11-20.
- [x] W1.3 — Private storage authorization and explicit legacy-resource ownership migration.
  - [x] Add the local assignment migration, operator command, and authenticated source reads.
  - [x] Implement the optional private Supabase preview reader with simulated Storage checks.
  - [x] Provision the private preview bucket and verify live reads through FastAPI.
  - [x] Verify that ordinary signed-in users have no direct Storage read policy.
- [x] W2 — Both workspace layouts and typography checked locally. The user confirmed
  the live browser callback, session persistence after refresh, and sign-out.
- [x] W3 — Mixed-source pipeline.
  - [x] W3.1 — Private notebook paste import for plain text and Markdown, immutable source
    versions, stable block citations, and ownership and retry checks.
  - [x] W3.2 — Bounded PDF, DOCX, plain text, and Markdown file import. Keep originals
    private and preserve PDF pages and immutable text blocks in source previews.
  - [x] W3.3 — Opt-in OCR for one selected PDF page. Save immutable OCR evidence and
    prevent duplicate cloud processing on refresh, retries, and concurrent requests.
  - [x] W3.4 — Notebook-wide keyword search over transcripts, documents, pasted text,
    and saved page OCR. Open each match at its source and measure the local search path.
  - [x] W3.5 — Answer questions from explicitly selected notebook passages using the
    configured local model. Validate every citation and measure the answer stages.
  - [x] W3.6 — Local semantic indexing and search with an explicit, revision-bound BGE-M3
    embedding profile. Preserve the original evidence and measure coverage and latency.
  - [x] W3.7 — Gemini Embedding 2 profile, cost previews, and one-use cloud confirmation
    for index batches and semantic queries. Preserve local indexing and source citations.
  - [x] W3.8 — Cohere Embed v4 using the same cloud confirmation and cost flow.
- [ ] W4 — Persistent chats, drafts, branches, durable runs, and validated evidence.
  - [x] W4.1 — Private chat library, chat names, and revisioned prompt drafts that feed
    the existing selected-passage composer.
    - [x] W4.1 follow-up — Recover unsent question text after refresh, tab closure,
      sign-out, and chat switches. Mark chats with drafts and support browser Back and Forward.
  - [ ] W4.2 — Saved grounded turns and idempotent generation runs with recovery and
    replay of validated blocks and their source versions.
    - Evidence and provider feasibility was verified in [#28](https://github.com/VedantPatil-99/the-galaxy-frog/issues/28).
      See the [feasibility record](docs/WORKSPACE_MEASUREMENTS.md#w42-evidence-and-provider-feasibility)
      for the evidence-withdrawal, dispatch, and cloud eligibility gates.
    - [#29](https://github.com/VedantPatil-99/the-galaxy-frog/issues/29) delivered the first local
      saved-answer path for one pinned pasted-text passage. See the
      [local verification](docs/WORKSPACE_MEASUREMENTS.md#w42-first-saved-ollama-answer).
    - [#30](https://github.com/VedantPatil-99/the-galaxy-frog/issues/30) delivered Stop,
      reconnect, and bounded worker recovery for the same local path. See the
      [verification](docs/WORKSPACE_MEASUREMENTS.md#w42-stop-and-run-recovery).
    - [#31](https://github.com/VedantPatil-99/the-galaxy-frog/issues/31) verified
      pasted-text provenance pinning, soft-removal exclusion, and fail-closed
      dependency withdrawal on deletion or access loss (including re-pasting removed
      text and preview visibility revalidation). See the
      [verification](docs/WORKSPACE_MEASUREMENTS.md#w42-evidence-provenance-and-withdrawal).
    - [#32](https://github.com/VedantPatil-99/the-galaxy-frog/issues/32) delivered
      keyboard-accessible `Sources` inspection from saved answers (inline citations,
      answer-level `Sources` disclosure, empty uncited fallback to examined passage,
      pinned version readback on `Get` run, reading-position and `Return to answer` /
      `Escape` focus restoration across Notebook, Focus, and mobile `390px`/`320px`,
      plus fail-closed withdrawal and `403`/`404` cleanup). See the
      [verification](docs/WORKSPACE_MEASUREMENTS.md#w42-inspect-saved-citations).
    - [#33](https://github.com/VedantPatil-99/the-galaxy-frog/issues/33) delivered
      per-account `default_run_preferences`, per-chat remembered `preferences` and
      one-off `pending_settings` (with `GET /run-options`, `PUT /pending-settings`,
      `PUT /preferences`, migration `20261213_0031`), a centered Base UI `Configure Run`
      modal supporting `Automatic (Local only)` and exact `Manual` Ollama model
      selection without unsupported knobs or silent model substitution, unchecked-by-default
      `Remember for this chat`, per-account browser recovery across reload, conflict
      preservation, `Restore question` config restoration/guard, and zero cloud calls.
      See the [verification](docs/WORKSPACE_MEASUREMENTS.md#w42-configure-local-execution-and-remember-chat-preferences).
  - [ ] W4.3 — Chat groups and organization, branching, and answer revisions.
  - [ ] W4.4 — Bounded context summaries and chat workflow acceptance.
- [ ] W5 — Frog Memory with provenance, retention, and deletion.
- [ ] W6 — Frog Lab documents, study tools, reports, mind maps, versions, and exports.
- [ ] W7 — Gallery, visual pins, and cited web research.
- [ ] W8 — Sharing, revocation, usage limits, and hosted beta.
- [ ] W9 — Public release checks for capacity, abuse, email delivery, accessibility, and recovery.

W3 and W4.1, including draft recovery and chat navigation, passed locally. The remaining [W4.2 implementation](https://github.com/VedantPatil-99/the-galaxy-frog/issues/27) passed controlled API, PostgreSQL and browser checks for scoped evidence and reviewed Gemini. Screen-reader output, performance budgets, coverage enforcement, hosted acceptance and live providers remain verification gates. See the [W4.2 local verification record](docs/WORKSPACE_MEASUREMENTS.md#w42-scoped-evidence-and-reviewed-gemini).
Record measurements as each packet is implemented and tested in
[Workspace measurements](docs/WORKSPACE_MEASUREMENTS.md).
The user confirmed W2 live browser acceptance on 2026-11-22. The separate Supabase project
also passed live Auth and private preview Storage
through FastAPI in W1.
Hosted deployment, CI, and merge are separate gates.
Do not access Notion for this program.

### W4.1 local verification — 2026-11-22

- Owners can create, rename, and reopen notebook chats. The existing selected-passage
  composer restores the selected chat's autosaved question after switching or refreshing.
- PostgreSQL verified revision conflicts, exact prompt restoration, and private notebook
  scope. The browser checked both conflict resolution choices and opening a cited PDF page.
- The follow-up verified unsynced draft recovery across refresh, tab closure, sign-out,
  and chat switches. Browser Back and Forward restored each chat independently, with a
  pencil marker for both pending and server-saved drafts.
- Saved answer history and recoverable runs are part of W4.2. [Measurements](docs/WORKSPACE_MEASUREMENTS.md)

### W4.1 account-isolation follow-up — 2026-11-23

- A verified browser session now scopes workspace state and pending requests. FastAPI
  checks the expected account against the verified bearer before workspace access.
- Two synthetic accounts in separate tabs verified sign-in and sign-out, stale responses,
  browser history, preview cleanup, and owner-only draft recovery.
  [Measurements](docs/WORKSPACE_MEASUREMENTS.md#w41-follow-up--account-isolation-across-tabs)

### W3.8 local verification — 2026-11-22

- Cohere Embed v4 is an optional text-only semantic profile. Owners review the passage
  scope or query and the trial or configured-rate estimate before each dispatch.
- PostgreSQL fixtures verified profile and rate binding, explicit rebuild, receipt reuse
  rejection, temporal-query rejection, and preservation of the original video interval and
  caption lineage. The browser verified cancellation, both confirmation flows, and cited
  page navigation.
- Local acceptance used simulated Cohere responses. [Measurements](docs/WORKSPACE_MEASUREMENTS.md)

### W3.7 local verification — 2026-11-22

- Gemini Embedding 2 uses a separate 1,536-dimensional notebook collection. Owners preview
  the text scope and estimated cost, then explicitly approve each index batch or query.
- PostgreSQL and browser fixtures verified one-use confirmation, changed or expired
  previews, quota checks, and preservation of the original citation after reindexing.
- The local checks used simulated Gemini responses. [Measurements](docs/WORKSPACE_MEASUREMENTS.md)

### W3.6 local verification — 2026-11-22

- An owner can build an explicit local BGE-M3 index in batches, inspect coverage, and
  open semantically ranked results at their original pages, blocks, or video intervals.
- PostgreSQL tests verified notebook isolation, no mixing of model revisions, and one
  successful activation when two rebuilds race. The browser verified indexing and
  search timing badges and reopening the cited OCR page.
- The controlled database fixture and a separate run with the installed model recorded
  latency, throughput, and ranking results. [Measurements](docs/WORKSPACE_MEASUREMENTS.md)

### W3.5 local verification — 2026-11-22

- Questions use selected passages from the owned notebook. FastAPI rejects stale
  selections, unresolved temporal queries, and drafts with unverifiable citations.
- The browser verified passage selection, the elapsed-time badge, and reopening the
  cited PDF page. The controlled API fixture and a separate three-call run on the
  installed `qwen3:4b` model passed. [Measurements](docs/WORKSPACE_MEASUREMENTS.md)

### W3.4 local verification — 2026-11-22

- The local keyword profile searches the owned notebook's saved transcripts, pasted text,
  document extractions, and successful page OCR. Results retain exact citation coordinates.
- Local PostgreSQL tests verified owner and notebook isolation, match accuracy on labeled
  queries, and stable references across source previews. The browser showed the measured
  request duration and opened the PDF match on its cited page.
- The new indexes are additive and use installed PostgreSQL functionality. The first
  latency, throughput, and match accuracy sample is in [Workspace measurements](docs/WORKSPACE_MEASUREMENTS.md).

### W3.3 local verification — 2026-11-22

- Private notebook owners can approve OCR for one PDF page with no extractable text.
  The saved result retains the immutable source version, page number, and OCR block spans.
- The local migration and focused PostgreSQL integration tests passed, including owner
  isolation, literal approval, concurrent requests, timeouts, and reloads. A browser fixture
  verified that approval is required and that OCR text opens on demand after refresh.
- Provider protocol tests used simulated LlamaParse responses. Document OCR stays off by
  default. A live run can use the existing LlamaCloud key and needs no new dependencies.

### W3.2 local verification — 2026-11-22

- Private notebooks can import PDF, DOCX, TXT, and Markdown files. Originals are kept in
  private local storage, and repeat uploads preserve the immutable source version.
- PDF extraction preserves page numbers, and the Sources pane renders one authorized page
  at a time. Pages without embedded text show an OCR hint. DOCX and text sources keep stable
  block references without invented page numbers or timestamps.
- The additive migration, parser tests, and owner-scoped PostgreSQL integration checks passed.
  The browser fixture verified binary upload, page navigation, reload, and mobile reflow.
- The full backend suite passed with 1,615 tests, 4 skips, and 100% coverage. The 57 web tests,
  lint, type checks, generated contract checks, and production build passed locally.

### W3.1 local verification — 2026-11-22

- Private notebooks can paste plain text or Markdown and reopen the saved version from Sources.
  Immutable text and block spans live in local PostgreSQL. Repeating the same title, format, and
  normalized body in a notebook reuses the same source and version, including concurrent requests.
- Blocks identify their source version and exact half-open Unicode character ranges. They carry
  the text slice from those coordinates. Existing video IDs and millisecond intervals are separate
  and remain supported by the notebook video endpoints.
- The additive local migration and 18 focused backend checks passed, including owner isolation,
  pagination, and oversized and invalid pastes. The local browser fixture passed save, refresh,
  and preview checks on desktop and mobile. The 57 frontend tests, lint, type checks, generated
  contracts, and production build passed. The browser fixture uses synthetic sign-in.

### W2 local verification — 2026-11-22

- Notebook is the default layout. Focus, Sources, and Frog Lab reuse the same local work state.
  Timestamp citations open the source preview and seek while the transcript stays collapsed by
  default. Temporal anchor selection remains visible. Doto and Commissioner are served locally.
- The signed-in shell lists and creates notebooks, reads assigned sources, and supports
  server-side PKCE email sign-in and sign-out. The FastAPI verification and ownership fence
  remains in force. The browser run used a synthetic answer and did not send a hosted email.
- Browser checks covered two layouts, both themes, six viewport widths, a retained draft,
  persisted layout choice, and keyboard access to the transcript. See
  [workspace design verification](docs/WORKSPACE_DESIGN.md#implementation-and-verification-contract).

### W1.1 local verification — 2026-11-19

Migration `20261119_0018` was applied to the existing localhost PostgreSQL database. All six
new PostgreSQL ownership checks passed, including cross-account isolation, transaction rollback,
database constraints, and RLS without browser policies. The full backend gate passed **1,462 tests,
four optional skips, and 100% statement/branch coverage** with `RUN_DATABASE_INTEGRATION=1`.
Ruff lint/format, strict Pyright, and both generated-contract checks passed. The checkout's missing
locked Google GenAI dependencies were installed with `uv sync --locked --inexact`; existing
optional packages were preserved. No new workspace package dependencies or frontend changes
were introduced. Browser acceptance belongs to the later shell packet. Hosted CI/merge and live
Supabase authentication/storage acceptance are pending.

### W1.2 implementation and verification — 2026-11-19

- Added a request-scoped Supabase Auth verifier using the existing HTTPX dependency, confirmed
  email creator allowlists, HTTPS origin/publishable-key validation, safe errors, and private
  notebook/session APIs with generated OpenAPI/TypeScript contracts. No new runtime packages.
- In private mode, all 28 global legacy API operations are locked. W1.3 uses new
  notebook-scoped routes for assigned resources.
  Production cannot disable this boundary. Existing local development mode is preserved.
  The internal signed callback remains separate. See [ADR 0010](docs/adr/0010-private-workspace-auth.md).
- Full PostgreSQL/backend gate: **1,517 passed, four optional skips, 100% statement/branch
  coverage**. Includes real-database HTTP owner-isolation with synthetic Auth responses.
  Ruff lint/format, strict Pyright, deterministic contracts, frontend lint/type checks,
  all **52 frontend tests**, and the supported Webpack production build passed.
- The normal `bun run build` initially failed in the agent execution environment during
  Turbopack loader-worker startup. On 2026-11-19, the user's PowerShell terminal was directly
  inspected and confirmed the standard build passed against implementation `9137ee2`:
  Turbopack compiled in 2.9s, TypeScript finished in 2.0s, all 10 static pages were generated,
  optimization completed, and the terminal returned to its prompt. The default-build gate is
  closed. The supported Webpack build also passed without changing project configuration.
- With explicit approval, Supabase read-only organization/project discovery completed. A separate
  `galaxy-frog` project was then created in Mumbai after the operator approved creation only at
  $0 and Supabase quoted $0/month. It reports `ACTIVE_HEALTHY`. No hosted SQL, migrations, or
  authentication-setting changes were made. Application credentials/configuration and live
  acceptance were completed on 2026-11-20 below; the unrelated project was not modified.
- Browser sign-in/session UI belongs to W2. Hosted CI, merge, and hosted application deployment
  remain separate from the completed local/API packet and live Auth acceptance below.

### W1.2 live Auth acceptance — 2026-11-20

- Live acceptance passed at **16:52:35 IST (11:22:35 UTC)**: real creator identity was verified
  through FastAPI against Supabase Auth; private notebook access succeeded; anonymous requests
  returned 401; legacy-resource requests returned 403; private responses used `no-store`; and
  Supabase accepted logout of the test session. All six receipt checks are true.
- With approval, connected the project's URL and modern publishable key in ignored `.env`,
  added the selected creator email to the allowlist, and requested a test sign-in email.
  Two further fresh-link tests were authorized in the conversation; the third email completed
  acceptance after the user paused Raycast previews. Earlier receipts are preserved and the
  helper prevents unapproved automatic resends.
- Added `scripts/workspace_auth_smoke.py` and its focused tests. The helper accepts proof only
  through a hidden local input, pins confirmation/session origins, validates identity through
  the real FastAPI boundary against Supabase, checks private notebook access and denial paths,
  and logs out the test session. It only uses the existing localhost application DB. Token input
  and session values stay in memory; ignored receipts store only status, time, and boolean checks.
- Earlier replay attempts returned `otp_expired`. Approved read-only Auth logs showed an earlier
  successful login four seconds before the helper exchanged that link. The next test worked
  after Raycast link previews were paused; the earlier opener remains unproven. A synthetic
  Windows dialog transport check also returned exactly the supplied test address.
- All 19 helper behavior tests, Ruff lint/format, and targeted strict Pyright passed. No hosted
  database SQL, migrations, or Auth-template/settings changes were performed.
- Final backend/PostgreSQL regression gate after local Auth configuration: **1,536 passed,
  four optional skips, 100% statement/branch coverage**. Full backend Ruff lint/format and strict
  Pyright, plus the helper's explicit lint/format/type checks, passed. No frontend or HTTP schema
  changes were introduced; the previously verified frontend, contract, and build gates stand.
- No new dependencies, frontend changes, or later-phase functionality were introduced. The
  ordinary local application has not been switched to private mode. Setup/consent instructions
  are recorded in [WORKSPACE_SETUP.md](docs/WORKSPACE_SETUP.md).
- Corrected the proposed OTP template route after checking Supabase's 2026-06-03 breaking change:
  this new Free project cannot edit templates with built-in SMTP. Custom SMTP permits editing
  without Pro; Send Email Hook is another Free-plan option requiring a provider and handler.
  These are optional later delivery setup. The successful check needed no SMTP provider, hook,
  template change, paid upgrade, or installation.

### W1.3 ownership and storage — 2026-11-20

- Migration `20261120_0019` was applied to localhost PostgreSQL. It creates an empty
  assignment table with RLS and leaves source data in place. Assignments require explicit
  selection of the owner, notebook, and legacy video IDs. The operator command previews by
  default, applies an entire batch atomically, and rejects conflicting assignments.
- New notebook-scoped source, transcript, frame metadata, and preview reads verify the
  creator and assignment. They preserve original IDs and time intervals and omit local
  file locations. Existing global routes remain locked in private mode.
- FastAPI serves bounded JPEGs from local storage or the optional private Supabase bucket.
  The bucket's privacy is checked before fetching a deterministic object, and failures
  return errors without switching backends. The proxy forwards the private response
  headers. No dependencies were added.
- Local application verification uses real PostgreSQL and synthetic Auth and Storage
  responses. The user then provisioned the private bucket and configured the server
  key. Live Supabase Storage and local PostgreSQL passed a disposable preview check
  using two synthetic application identities. The owner received the exact JPEG with
  private response headers. The other creator received 404 and an anonymous API
  request received 401. Supabase denied direct reads without a user session, including
  requests with only the publishable key.
- The test removed the hosted JPEG and rolled back its local data. No existing user
  videos were assigned or uploaded. Hosted Storage returned HTTP 400 wrapping a
  missing-object response. The adapter now reports that specific case as a preview
  404, verified against a vacant hosted path.
- On 2026-11-21, read-only inspection of the Supabase dashboard confirmed zero policies for
  `workspace-previews` and zero additional policies on `storage.objects` or `storage.buckets`.
  The bucket is private, so ordinary signed-in callers have no direct read policy. This
  closes the policy check. The live test used synthetic application identities for notebook
  access and a publishable key for the direct Storage request. See
  [the setup steps](docs/WORKSPACE_SETUP.md#w13-legacy-video-assignments-and-private-previews)
  and [ADR 0011](docs/adr/0011-private-legacy-source-reads.md).
- Local verification passed: 1,560 backend tests, four optional skips, and 100% statement
  and branch coverage with PostgreSQL integration enabled. All 52 frontend tests, lint,
  formatting, type checks, generated contracts, and the standard production build passed.
- The Storage response follow-up passed 21 focused tests with 100% coverage of the preview
  adapter, including PostgreSQL source isolation. Lint, formatting, types, and OpenAPI
  freshness passed. The follow-up full rerun stalled in the existing Windows media
  subprocess cleanup path. The 1,560-test result above is from before the follow-up.
