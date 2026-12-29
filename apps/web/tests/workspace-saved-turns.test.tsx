import { expect, test } from "bun:test"
import { renderToStaticMarkup } from "react-dom/server"

import {
  citationLocationLabel,
  executeTurnInspect,
  isWithdrawnFailure,
  mergeTurns,
  WorkspaceSavedTurns,
} from "@/components/workspace-saved-turns"
import { ApiClientError } from "@/lib/api/client"
import type { WorkspaceSearchHit, WorkspaceTextSource, WorkspaceTurn } from "@/lib/api/workspace"

const passage = {
  source_id: "11111111-1111-4111-8111-111111111111",
  version_id: "22222222-2222-4222-8222-222222222222",
  block_id: "33333333-3333-4333-8333-333333333333",
}

const source: WorkspaceTextSource = {
  source_id: passage.source_id,
  version_id: passage.version_id,
  title: "Field notes",
  format: "plain",
  created_at: "2026-11-24T00:00:00Z",
  block_count: 1,
}

function makeTurn(overrides: Partial<WorkspaceTurn["run"]> = {}, turnOverrides: Partial<WorkspaceTurn> = {}): WorkspaceTurn {
  return {
    turn_id: "turn-1",
    sequence: 1,
    question: "How does ice move?",
    created_at: "2026-11-24T00:00:00Z",
    passage,
    ...turnOverrides,
    run: {
      run_id: "run-1",
      status: "completed",
      revision: 2,
      failure: null,
      retry_of_run_id: null,
      evidence_items: [],
      execution: { attempts: [], claims: 1, possible_dispatch_at: "2026-11-24T00:00:01Z" },
      settings: {
        provider: "ollama",
        policy: "local-pasted-text-v1",
        model: "qwen3:4b",
        required_revision: null,
        execution_mode: "automatic",
        automatic_policy: "local_only",
      },
      model_revision_at_dispatch: "fixture",
      evidence: {
        source,
        block_id: passage.block_id,
        start_char: 0,
        end_char: 19,
        excerpt: "Ice flows downhill.",
      },
      answer: {
        blocks: [
          {
            text: "Ice moves downhill.",
            citations: [{ reference: "E1", quote: "Ice flows downhill." }],
          },
        ],
      },
      ...overrides,
    },
  }
}

function makeHistory(turns: WorkspaceTurn[]): Parameters<typeof WorkspaceSavedTurns>[0]["history"] {
  return {
    turns,
    error: "",
    actionError: "",
    offline: false,
    acting: false,
    act: async () => false,
    inspect: async () => {},
    pollTargetId: "poll-target",
    hasEarlier: false,
    readingOlder: false,
    loadEarlier: async () => {},
    active: false,
    retry: () => {},
    accepted: () => {},
  }
}

test("hides Retry run for evidence_unavailable and hides answers on both withdrawn states", () => {
  expect(isWithdrawnFailure("evidence_unavailable")).toBe(true)
  expect(isWithdrawnFailure("access_changed")).toBe(true)
  expect(isWithdrawnFailure("model_unavailable")).toBe(false)

  const evidenceLost = makeTurn({
    status: "failed",
    failure: "evidence_unavailable",
    evidence: null, evidence_items: [],
    answer: null,
  })
  const evidenceLostMarkup = renderToStaticMarkup(
    <WorkspaceSavedTurns
      history={makeHistory([evidenceLost])}
      onOpen={() => {}}
      onEvidenceUnavailable={() => {}}
      onRestore={() => {}}
    />,
  )
  expect(evidenceLostMarkup).not.toContain("Retry run")
  expect(evidenceLostMarkup).not.toContain("Ice moves downhill.")
  expect(evidenceLostMarkup).toContain("Restore question")

  for (const failure of ["access_changed", "model_unavailable"] as const) {
    const retryable = makeTurn({ status: "failed", failure, evidence: null, evidence_items: [], answer: null })
    const markup = renderToStaticMarkup(
      <WorkspaceSavedTurns
        history={makeHistory([retryable])}
        onOpen={() => {}}
        onEvidenceUnavailable={() => {}}
        onRestore={() => {}}
      />,
    )
    expect(markup).toContain("Retry run")
    expect(markup).not.toContain("Ice moves downhill.")
  }
})

test("renders Sources controls and handles cited, empty uncited, and withdrawn states cleanly", () => {
  const cited = makeTurn()
  const emptyUncited = makeTurn(
    { answer: { blocks: [] }, run_id: "run-2" },
    { turn_id: "turn-2", sequence: 2, question: "Unanswered?" },
  )
  const withdrawn = makeTurn(
    { status: "failed", failure: "evidence_unavailable", evidence: null, evidence_items: [], answer: null, run_id: "run-3" },
    { turn_id: "turn-3", sequence: 3, question: "Withdrawn?" },
  )

  expect(citationLocationLabel({
    source,
    block_id: passage.block_id,
    start_char: 0,
    end_char: 19,
    excerpt: "Ice flows downhill.",
  })).toBe("Characters 0–19")

  const collapsedMarkup = renderToStaticMarkup(
    <WorkspaceSavedTurns
      history={makeHistory([cited, emptyUncited, withdrawn])}
      onOpen={() => {}}
      onEvidenceUnavailable={() => {}}
      onRestore={() => {}}
    />,
  )
  expect(collapsedMarkup).toContain('data-turn-id="turn-1"')
  expect(collapsedMarkup).toContain('data-turn-id="turn-2"')
  expect(collapsedMarkup).toContain('data-turn-id="turn-3"')
  expect(collapsedMarkup).not.toContain('aria-controls="sources-panel-turn-1"')
  expect(collapsedMarkup.replace(/<[^>]+>/g, "")).toContain("Sources (1) for answer 1: How does ice move?")
  expect(collapsedMarkup.replace(/<[^>]+>/g, "")).toContain("Sources (0) for answer 2: Unanswered?")
  expect(collapsedMarkup.replace(/<[^>]+>/g, "")).toContain("Sources (unavailable) for answer 3: Withdrawn?")

  const expandedMarkup = renderToStaticMarkup(
    <WorkspaceSavedTurns
      history={makeHistory([cited, emptyUncited, withdrawn])}
      initialOpenSources={["turn-1", "turn-2", "turn-3"]}
      onOpen={() => {}}
      onEvidenceUnavailable={() => {}}
      onRestore={() => {}}
    />,
  )
  expect(expandedMarkup).toContain('aria-controls="sources-panel-turn-1"')
  expect(expandedMarkup).toContain("Cited sources")
  expect(expandedMarkup).toContain("Characters 0–19")
  expect(expandedMarkup).toContain("No citations in this answer.")
  expect(expandedMarkup).toContain("Inspect examined passage")
  expect(expandedMarkup).toContain("Cited evidence is unavailable for this answer.")

  const accessChanged = makeTurn(
    { status: "failed", failure: "access_changed", evidence: null, evidence_items: [], answer: null, run_id: "run-4" },
    { turn_id: "turn-4", sequence: 4, question: "Access lost?" },
  )
  const completedNoEvidence = makeTurn(
    { status: "completed", evidence: null, evidence_items: [], answer: { blocks: [{ text: "Summary only.", citations: [] }] }, run_id: "run-5" },
    { turn_id: "turn-5", sequence: 5, question: "Missing evidence?" },
  )
  const edgeExpandedMarkup = renderToStaticMarkup(
    <WorkspaceSavedTurns
      history={makeHistory([accessChanged, completedNoEvidence])}
      initialOpenSources={["turn-4", "turn-5"]}
      onOpen={() => {}}
      onEvidenceUnavailable={() => {}}
      onRestore={() => {}}
    />,
  )
  expect(edgeExpandedMarkup.replace(/<[^>]+>/g, "")).toContain("Sources (unavailable) for answer 4: Access lost?")
  expect(edgeExpandedMarkup).toContain("Cited evidence is unavailable for this answer.")
  expect(edgeExpandedMarkup.replace(/<[^>]+>/g, "")).toContain("Sources (0) for answer 5: Missing evidence?")
  expect(edgeExpandedMarkup).toContain("No source evidence is attached to this answer.")
})

test("mergeTurns never resurrects a completed answer over an equal-revision withdrawn turn", () => {
  const completed = makeTurn({ status: "completed", revision: 2 })
  for (const failure of ["evidence_unavailable", "access_changed"] as const) {
    const withdrawn = makeTurn({
      status: "failed",
      failure,
      revision: 2,
      evidence: null, evidence_items: [],
      answer: null,
    })
    expect(mergeTurns([withdrawn], [completed])).toEqual([withdrawn])
  }
})

test("executeTurnInspect forwards invoker id and ignores late, mismatched, or unauthorized responses", async () => {
  const cachedTurn = makeTurn()
  let turns = [cachedTurn]
  const applyTurns = (update: (current: WorkspaceTurn[]) => WorkspaceTurn[]) => {
    turns = update(turns)
  }

  let opened: Array<{ hit: WorkspaceSearchHit; origin?: { invokerId?: string } }> = []
  let withdrawn: WorkspaceTextSource[] = []
  let errors: string[] = []
  let expiredCalls = 0
  const reset = () => {
    turns = [cachedTurn]
    opened = []
    withdrawn = []
    errors = []
    expiredCalls = 0
  }

  // Verified completed run forwards invokerId to open().
  await executeTurnInspect({
    notebookId: "nb",
    chatId: "chat",
    turn: cachedTurn,
    invokerId: "sources-turn-1-cite-0",
    signal: new AbortController().signal,
    online: true,
    isCurrent: () => true,
    getWorkspaceRun: async () => cachedTurn,
    onTurns: applyTurns,
    onError: msg => {
      if (msg) errors.push(msg)
    },
    onExpired: () => {
      expiredCalls++
    },
    open: (hit, origin) => opened.push({ hit, origin }),
    withdraw: src => withdrawn.push(src),
  })
  expect(opened).toHaveLength(1)
  expect(opened[0]?.origin?.invokerId).toBe("sources-turn-1-cite-0")

  // Offline skips network/open cleanly.
  reset()
  await executeTurnInspect({
    notebookId: "nb",
    chatId: "chat",
    turn: cachedTurn,
    signal: new AbortController().signal,
    online: false,
    isCurrent: () => true,
    getWorkspaceRun: async () => {
      throw new Error("should not call API while offline")
    },
    onTurns: applyTurns,
    onError: msg => {
      if (msg) errors.push(msg)
    },
    open: (hit, origin) => opened.push({ hit, origin }),
    withdraw: src => withdrawn.push(src),
  })
  expect(opened).toEqual([])
  expect(withdrawn).toEqual([])

  // Late response returning a different turn/run identity is discarded.
  reset()
  await executeTurnInspect({
    notebookId: "nb",
    chatId: "chat",
    turn: cachedTurn,
    signal: new AbortController().signal,
    online: true,
    isCurrent: () => true,
    getWorkspaceRun: async () => makeTurn({ run_id: "other-run" }, { turn_id: "other-turn" }),
    onTurns: applyTurns,
    onError: msg => {
      if (msg) errors.push(msg)
    },
    open: (hit, origin) => opened.push({ hit, origin }),
    withdraw: src => withdrawn.push(src),
  })
  expect(opened).toEqual([])
  expect(turns).toEqual([cachedTurn])

  // Server returns withdrawn state -> updates turn and calls withdraw without opening.
  reset()
  const withdrawnLatest = makeTurn({
    status: "failed",
    failure: "evidence_unavailable",
    revision: 3,
    evidence: null, evidence_items: [],
    answer: null,
  })
  await executeTurnInspect({
    notebookId: "nb",
    chatId: "chat",
    turn: cachedTurn,
    signal: new AbortController().signal,
    online: true,
    isCurrent: () => true,
    getWorkspaceRun: async () => withdrawnLatest,
    onTurns: applyTurns,
    onError: msg => {
      if (msg) errors.push(msg)
    },
    open: (hit, origin) => opened.push({ hit, origin }),
    withdraw: src => withdrawn.push(src),
  })
  expect(opened).toEqual([])
  expect(withdrawn).toEqual([source])
  expect(turns).toEqual([withdrawnLatest])

  // Server returns 401 -> invokes onExpired without caching or opening.
  reset()
  await executeTurnInspect({
    notebookId: "nb",
    chatId: "chat",
    turn: cachedTurn,
    signal: new AbortController().signal,
    online: true,
    isCurrent: () => true,
    getWorkspaceRun: async () => {
      throw new ApiClientError("Unauthorized", 401, null)
    },
    onTurns: applyTurns,
    onError: msg => {
      if (msg) errors.push(msg)
    },
    onExpired: () => {
      expiredCalls++
    },
    open: (hit, origin) => opened.push({ hit, origin }),
    withdraw: src => withdrawn.push(src),
  })
  expect(opened).toEqual([])
  expect(expiredCalls).toBe(1)

  // Server returns 403 -> prunes turn, calls withdraw, sets error, never calls open.
  reset()
  await executeTurnInspect({
    notebookId: "nb",
    chatId: "chat",
    turn: cachedTurn,
    signal: new AbortController().signal,
    online: true,
    isCurrent: () => true,
    getWorkspaceRun: async () => {
      throw new ApiClientError("Forbidden", 403, null)
    },
    onTurns: applyTurns,
    onError: msg => {
      if (msg) errors.push(msg)
    },
    onExpired: () => {
      expiredCalls++
    },
    open: (hit, origin) => opened.push({ hit, origin }),
    withdraw: src => withdrawn.push(src),
  })
  expect(opened).toEqual([])
  expect(withdrawn).toEqual([source])
  expect(turns).toEqual([])
  expect(errors).toEqual(["Could not open the saved evidence."])
  expect(expiredCalls).toBe(0)

  // Server returns 404 -> prunes turn, calls withdraw, sets error, never calls open.
  reset()
  await executeTurnInspect({
    notebookId: "nb",
    chatId: "chat",
    turn: cachedTurn,
    signal: new AbortController().signal,
    online: true,
    isCurrent: () => true,
    getWorkspaceRun: async () => {
      throw new ApiClientError("Not found", 404, null)
    },
    onTurns: applyTurns,
    onError: msg => {
      if (msg) errors.push(msg)
    },
    open: (hit, origin) => opened.push({ hit, origin }),
    withdraw: src => withdrawn.push(src),
  })
  expect(opened).toEqual([])
  expect(withdrawn).toEqual([source])
  expect(turns).toEqual([])
  expect(errors).toEqual(["Could not open the saved evidence."])

  // Async response arriving after navigation changes context is ignored completely.
  reset()
  let active = true
  const deferred = Promise.withResolvers<WorkspaceTurn>()
  const pendingInspect = executeTurnInspect({
    notebookId: "nb",
    chatId: "chat-1",
    turn: cachedTurn,
    invokerId: "turn-1-block-0-cite-0",
    signal: new AbortController().signal,
    online: true,
    isCurrent: () => active,
    getWorkspaceRun: async () => deferred.promise,
    onTurns: applyTurns,
    onError: msg => {
      if (msg) errors.push(msg)
    },
    open: (hit, origin) => opened.push({ hit, origin }),
    withdraw: src => withdrawn.push(src),
  })
  active = false
  deferred.resolve(makeTurn({ revision: 9 }))
  await pendingInspect
  expect(opened).toEqual([])
  expect(withdrawn).toEqual([])
  expect(turns).toEqual([cachedTurn])

  // Transient 503 fails closed without opening or pruning cached turns.
  reset()
  await executeTurnInspect({
    notebookId: "nb",
    chatId: "chat",
    turn: cachedTurn,
    signal: new AbortController().signal,
    online: true,
    isCurrent: () => true,
    getWorkspaceRun: async () => {
      throw new ApiClientError("Unavailable", 503, null)
    },
    onTurns: applyTurns,
    onError: msg => {
      if (msg) errors.push(msg)
    },
    open: (hit, origin) => opened.push({ hit, origin }),
    withdraw: src => withdrawn.push(src),
  })
  expect(opened).toEqual([])
  expect(withdrawn).toEqual([])
  expect(turns).toEqual([cachedTurn])
  expect(errors).toEqual(["Could not open the saved evidence."])
})
