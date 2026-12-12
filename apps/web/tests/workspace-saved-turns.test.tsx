import { expect, test } from "bun:test"
import { renderToStaticMarkup } from "react-dom/server"

import {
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

function makeTurn(overrides: Partial<WorkspaceTurn["run"]> = {}): WorkspaceTurn {
  return {
    turn_id: "turn-1",
    sequence: 1,
    question: "How does ice move?",
    created_at: "2026-11-24T00:00:00Z",
    passage,
    run: {
      run_id: "run-1",
      status: "completed",
      revision: 2,
      failure: null,
      retry_of_run_id: null,
      execution: { claims: 1, possible_dispatch_at: "2026-11-24T00:00:01Z" },
      settings: {
        provider: "ollama",
        policy: "local-pasted-text-v1",
        model: "qwen3:4b",
        required_revision: null,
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
    evidence: null,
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
    const retryable = makeTurn({ status: "failed", failure, evidence: null, answer: null })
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

test("mergeTurns never resurrects a completed answer over an equal-revision withdrawn turn", () => {
  const completed = makeTurn({ status: "completed", revision: 2 })
  for (const failure of ["evidence_unavailable", "access_changed"] as const) {
    const withdrawn = makeTurn({
      status: "failed",
      failure,
      revision: 2,
      evidence: null,
      answer: null,
    })
    expect(mergeTurns([withdrawn], [completed])).toEqual([withdrawn])
  }
})

test("executeTurnInspect opens verified evidence and fails closed on withdrawal or HTTP error", async () => {
  const cachedTurn = makeTurn()
  let turns = [cachedTurn]
  const applyTurns = (update: (current: WorkspaceTurn[]) => WorkspaceTurn[]) => {
    turns = update(turns)
  }

  let opened: WorkspaceSearchHit[] = []
  let withdrawn: WorkspaceTextSource[] = []
  let errors: string[] = []
  const reset = () => {
    turns = [cachedTurn]
    opened = []
    withdrawn = []
    errors = []
  }

  // Offline skips network/open cleanly.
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
    open: hit => opened.push(hit),
    withdraw: src => withdrawn.push(src),
  })
  expect(opened).toEqual([])
  expect(withdrawn).toEqual([])

  // Server returns withdrawn state -> updates turn and calls withdraw without opening.
  reset()
  const withdrawnLatest = makeTurn({
    status: "failed",
    failure: "evidence_unavailable",
    revision: 3,
    evidence: null,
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
    open: hit => opened.push(hit),
    withdraw: src => withdrawn.push(src),
  })
  expect(opened).toEqual([])
  expect(withdrawn).toEqual([source])
  expect(turns).toEqual([withdrawnLatest])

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
    open: hit => opened.push(hit),
    withdraw: src => withdrawn.push(src),
  })
  expect(opened).toEqual([])
  expect(withdrawn).toEqual([source])
  expect(turns).toEqual([])
  expect(errors).toEqual(["Could not open the saved evidence."])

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
    open: hit => opened.push(hit),
    withdraw: src => withdrawn.push(src),
  })
  expect(opened).toEqual([])
  expect(withdrawn).toEqual([])
  expect(turns).toEqual([cachedTurn])
  expect(errors).toEqual(["Could not open the saved evidence."])
})
