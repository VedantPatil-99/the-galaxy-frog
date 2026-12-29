"use client"

import { useEffect, useId, useRef, useState } from "react"

import { Button } from "@/components/ui/button"
import { ApiClientError } from "@/lib/api/client"
import type { WorkspaceSearchHit, WorkspaceTextSource, WorkspaceTurn } from "@/lib/api/workspace"
import { useWorkspaceSession } from "@/lib/workspace-session-context"

export function isWithdrawnFailure(failure: WorkspaceTurn["run"]["failure"]) {
  return failure === "evidence_unavailable" || failure === "access_changed"
}

export function mergeTurns(current: WorkspaceTurn[], updates: WorkspaceTurn[]) {
  const index = new Map(current.map(turn => [turn.turn_id, turn]))
  for (const turn of updates) {
    const saved = index.get(turn.turn_id)
    if (saved?.run.revision === turn.run.revision && isWithdrawnFailure(saved.run.failure)
      && turn.run.status === "completed") continue
    if (!saved || turn.run.revision >= saved.run.revision) index.set(turn.turn_id, turn)
  }
  return [...index.values()].sort((first, second) => first.sequence - second.sequence)
}

function active(turn: WorkspaceTurn) {
  return turn.run.status === "queued" || turn.run.status === "preparing" || turn.run.status === "running"
}

export interface CitationInspectOrigin {
  invokerId?: string
  fallbackIds?: string[]
  label?: string
  turnId?: string
  sourceId?: string
  versionId?: string
}

export function citationLocationLabel(evidence: NonNullable<WorkspaceTurn["run"]["evidence"]>) {
  return `Characters ${evidence.start_char}–${evidence.end_char}`
}

export async function executeTurnInspect(params: {
  notebookId: string
  chatId?: string
  turn: WorkspaceTurn
  invokerId?: string
  reference?: string
  signal: AbortSignal
  online: boolean
  isCurrent: () => boolean
  getWorkspaceRun: (notebookId: string, chatId: string, runId: string, signal: AbortSignal) => Promise<WorkspaceTurn>
  onTurns: (update: (current: WorkspaceTurn[]) => WorkspaceTurn[]) => void
  onError: (message: string) => void
  onExpired?: () => void
  open: (hit: WorkspaceSearchHit, origin?: CitationInspectOrigin) => void
  withdraw: (source: WorkspaceTextSource) => void
}) {
  const {
    notebookId,
    chatId,
    turn,
    invokerId,
    reference,
    signal,
    online,
    isCurrent,
    getWorkspaceRun,
    onTurns,
    onError,
    onExpired,
    open,
    withdraw,
  } = params
  const source = turn.run.evidence?.source
  if (!chatId || (!source && !reference) || !online || !isCurrent()) return
  onError("")
  try {
    const latest = await getWorkspaceRun(notebookId, chatId, turn.run.run_id, signal)
    if (signal.aborted || !isCurrent()) return
    if (latest.turn_id !== turn.turn_id || latest.run.run_id !== turn.run.run_id) return
    onTurns(current => mergeTurns(current, [latest]))
    if (reference && latest.run.status === "completed") {
      const item = latest.run.evidence_items.find(passage => passage.reference === reference)
      if (!item?.source || item.start_char == null || item.end_char == null) return
      const block = { block_id: item.evidence_id, start_char: item.start_char, end_char: item.end_char, text: item.excerpt }
      const origin = { invokerId, fallbackIds: [`sources-btn-${turn.turn_id}`, `run-status-${turn.run.run_id}`],
        label: item.title, turnId: turn.turn_id, sourceId: item.source_id, versionId: item.version_id }
      if (item.kind === "text" && "title" in item.source) {
        open({ kind: "text", source: item.source, block }, origin)
      } else if ((item.kind === "document" || item.kind === "page_ocr") && "filename" in item.source && item.section_number) {
        open({ kind: item.kind, source: item.source, block, section_number: item.section_number, page_number: item.page_number ?? null }, origin)
      }
      return
    }
    const evidence = latest.run.evidence
    if (latest.run.status !== "completed" || !latest.run.answer || !evidence) {
      if (source) withdraw(source)
      return
    }
    open(
      {
        kind: "text", source: evidence.source,
        block: { block_id: evidence.block_id, start_char: evidence.start_char, end_char: evidence.end_char, text: evidence.excerpt },
      },
      {
        invokerId,
        fallbackIds: [`sources-btn-${turn.turn_id}`, `run-status-${turn.run.run_id}`],
        label: evidence.source.title,
        turnId: turn.turn_id,
        sourceId: evidence.source.source_id,
        versionId: evidence.source.version_id,
      },
    )
  } catch (caught) {
    if (signal.aborted || !isCurrent()) return
    if (caught instanceof ApiClientError && caught.status === 401) {
      onExpired?.()
      return
    }
    if (caught instanceof ApiClientError && (caught.status === 403 || caught.status === 404)) {
      onTurns(current => current.filter(saved => saved.turn_id !== turn.turn_id))
      if (source) withdraw(source)
    }
    onError("Could not open the saved evidence.")
  }
}

export function useWorkspaceTurns(notebookId: string, chatId?: string, onExpired?: () => void) {
  const session = useWorkspaceSession()
  const { listWorkspaceTurns, getWorkspaceRun, stopWorkspaceRun, retryWorkspaceRun } = session.api
  const [turns, setTurns] = useState<WorkspaceTurn[]>([])
  const [next, setNext] = useState<number | null>()
  const [readingOlder, setReadingOlder] = useState(false)
  const [error, setError] = useState("")
  const [actionError, setActionError] = useState("")
  const [offline, setOffline] = useState(() => typeof navigator !== "undefined" && !navigator.onLine)
  const [acting, setActing] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const pollTargetId = useId()
  const action = useRef<AbortController | null>(null)
  const evidenceRequest = useRef<AbortController | null>(null)
  const activeContext = useRef({ notebookId, chatId })
  const retryKeys = useRef(new Map<string, string>())
  const mostRecentPageSequence = useRef(0)
  const knownActiveRun = useRef<string | null>(null)
  const withdrawFocusQueue = useRef<string[] | null>(null)

  useEffect(() => {
    activeContext.current = { notebookId, chatId }
    return () => {
      action.current?.abort()
      evidenceRequest.current?.abort()
      withdrawFocusQueue.current = null
    }
  }, [notebookId, chatId])

  useEffect(() => {
    const ids = withdrawFocusQueue.current
    if (!ids) return
    withdrawFocusQueue.current = null
    if (typeof document === "undefined") return
    if (document.activeElement && document.activeElement !== document.body) return
    const target = ids.map(id => document.getElementById(id)).find(node => node && node.getClientRects().length > 0)
    target?.focus({ preventScroll: true })
  }, [turns])

  async function inspect(
    turn: WorkspaceTurn,
    open: (hit: WorkspaceSearchHit, origin?: CitationInspectOrigin) => void,
    withdraw: (source: WorkspaceTextSource) => void,
    invokerId?: string,
    reference?: string,
  ) {
    if (!chatId || (!turn.run.evidence?.source && !reference) || !navigator.onLine || !session.isCurrent()) return
    evidenceRequest.current?.abort()
    const controller = new AbortController()
    evidenceRequest.current = controller
    const targetNotebook = notebookId
    const targetChat = chatId
    const hadInvokerFocus = typeof document !== "undefined"
      && Boolean(invokerId)
      && document.activeElement?.id === invokerId
    try {
      await executeTurnInspect({
        notebookId,
        chatId,
        turn,
        invokerId,
        reference,
        signal: controller.signal,
        online: navigator.onLine,
        isCurrent: () => session.isCurrent()
          && activeContext.current.notebookId === targetNotebook
          && activeContext.current.chatId === targetChat,
        getWorkspaceRun,
        onTurns: setTurns,
        onError: setActionError,
        onExpired,
        open,
        withdraw: src => {
          withdraw(src)
          if (hadInvokerFocus) {
            withdrawFocusQueue.current = [
              `sources-btn-${turn.turn_id}`,
              `run-status-${turn.run.run_id}`,
              pollTargetId,
            ]
          }
        },
      })
    } finally {
      if (evidenceRequest.current === controller) evidenceRequest.current = null
    }
  }

  useEffect(() => {
    if (!chatId) return
    const id = chatId
    let pending: AbortController | null = null
    let timer = 0
    let delay = 750
    let activeRunId = knownActiveRun.current
    const pollTarget = document.getElementById(pollTargetId)
    const paneVisible = () => Boolean(pollTarget?.getClientRects().length)
    const visible = () => document.visibilityState === "visible" && navigator.onLine && paneVisible()
    function pause() {
      window.clearTimeout(timer)
      pending?.abort()
      pending = null
    }
    function schedule(full = false, reconciliationAttempts = 0) {
      if ((!activeRunId && reconciliationAttempts === 0) || !visible()) return
      timer = window.setTimeout(() => { void read(full, reconciliationAttempts) }, delay)
      delay = Math.min(delay + 350, 2_500)
    }
    async function readRun(runId: string, signal: AbortSignal) {
      try {
        return [await getWorkspaceRun(notebookId, id, runId, signal)]
      } catch (caught) {
        if (!(caught instanceof ApiClientError) || caught.status !== 404) throw caught
        if (!signal.aborted) setTurns(turns => turns.filter(turn => turn.run.run_id !== runId))
        return []
      }
    }
    async function read(full: boolean, reconciliationAttempts = 0) {
      if (pending || !visible()) return
      const controller = new AbortController()
      pending = controller
      try {
        let current: WorkspaceTurn[]
        const pointRunId = full ? null : activeRunId
        if (pointRunId) {
          current = await readRun(pointRunId, controller.signal)
        } else {
          const page = await listWorkspaceTurns(notebookId, id, null, controller.signal)
          if (controller.signal.aborted) return
          const previous = mostRecentPageSequence.current
          const gap = previous > 0 && (page.turns[0]?.sequence ?? 0) > previous + 1
          // A new page can start after a gap if the chat advanced while this tab was away.
          setNext(cursor => cursor === undefined || gap ? page.next_before : cursor)
          mostRecentPageSequence.current = Math.max(previous, page.turns.at(-1)?.sequence ?? 0)
          current = page.turns
          if (activeRunId && !current.some(turn => turn.run.run_id === activeRunId)) {
            const missed = await readRun(activeRunId, controller.signal)
            current = [...current, ...missed]
          }
        }
        if (controller.signal.aborted) return
        setTurns(turns => mergeTurns(turns, current))
        activeRunId = current.find(active)?.run.run_id ?? null
        knownActiveRun.current = activeRunId
        setError("")
        if (pointRunId && !activeRunId) schedule(true, 3)
        else schedule()
      } catch (caught) {
        if (!controller.signal.aborted && session.isCurrent()) {
          setError(caught instanceof Error ? caught.message : "Could not load the saved conversation.")
          schedule(full, Math.max(0, reconciliationAttempts - 1))
        }
      } finally {
        if (pending === controller) pending = null
      }
    }
    function resume() {
      setOffline(!navigator.onLine)
      pause()
      delay = 750
      if (visible()) void read(true)
    }
    window.addEventListener("online", resume)
    window.addEventListener("offline", resume)
    window.addEventListener("focus", resume)
    document.addEventListener("visibilitychange", resume)
    let wasVisible = paneVisible()
    const panes = new ResizeObserver(() => {
      const nowVisible = paneVisible()
      if (wasVisible !== nowVisible) {
        wasVisible = nowVisible
        resume()
      }
    })
    if (pollTarget) panes.observe(pollTarget)
    void read(true)
    return () => {
      pause()
      panes.disconnect()
      window.removeEventListener("online", resume)
      window.removeEventListener("offline", resume)
      window.removeEventListener("focus", resume)
      document.removeEventListener("visibilitychange", resume)
    }
  }, [chatId, getWorkspaceRun, listWorkspaceTurns, notebookId, pollTargetId, refresh, session])

  async function loadEarlier() {
    if (!chatId || next == null || readingOlder) return
    setReadingOlder(true)
    try {
      const page = await listWorkspaceTurns(notebookId, chatId, next, session.signal)
      setTurns(current => mergeTurns(current, page.turns))
      setNext(cursor => cursor === next ? page.next_before : cursor)
      setError("")
    } catch (caught) {
      if (session.isCurrent()) setError(caught instanceof Error ? caught.message : "Could not load earlier turns.")
    } finally {
      if (session.isCurrent()) setReadingOlder(false)
    }
  }

  function accepted(turn: WorkspaceTurn) {
    if (active(turn)) knownActiveRun.current = turn.run.run_id
    else if (knownActiveRun.current === turn.run.run_id) knownActiveRun.current = null
    setTurns(current => mergeTurns(current, [turn]))
    setRefresh(current => current + 1)
  }

  async function act(kind: "stop" | "retry", turn: WorkspaceTurn) {
    if (!chatId || action.current || !session.isCurrent()) return false
    const controller = new AbortController()
    action.current = controller
    const runId = turn.run.run_id
    const scope = `galaxy-frog:run-retry:${session.accountId}:${notebookId}:${chatId}:${runId}`
    function retryKey() {
      const current = retryKeys.current.get(runId) ?? crypto.randomUUID()
      let key = current
      try {
        key = window.sessionStorage.getItem(scope) ?? current
        window.sessionStorage.setItem(scope, key)
      } catch { /* The current chat can still retry with its in-memory key. */ }
      retryKeys.current.set(runId, key)
      return key
    }
    function forgetRetry() {
      retryKeys.current.delete(runId)
      try { window.sessionStorage.removeItem(scope) } catch { /* Storage can be disabled. */ }
    }
    setActing(true)
    setActionError("")
    try {
      const result = kind === "stop"
        ? await stopWorkspaceRun(notebookId, chatId, runId, controller.signal)
        : await retryWorkspaceRun(notebookId, chatId, runId, retryKey(), controller.signal)
      if (kind === "retry") forgetRetry()
      accepted(result)
      return true
    } catch (caught) {
      if (controller.signal.aborted || !session.isCurrent()) return false
      const unknown = caught instanceof ApiClientError && (caught.status === 0 || caught.status >= 500
        || (caught.status >= 200 && caught.status < 300))
      if (kind === "retry" && !unknown) forgetRetry()
      setActionError(unknown ? "The request could not be confirmed. Reload the conversation or try the same action again."
        : caught instanceof Error ? caught.message : "The run action could not finish.")
      setRefresh(current => current + 1)
      return false
    } finally {
      action.current = null
      if (!controller.signal.aborted) setActing(false)
    }
  }

  return {
    turns, error, actionError, offline, acting, act, inspect, pollTargetId, hasEarlier: next != null, readingOlder, loadEarlier,
    active: turns.some(active),
    retry: () => setRefresh(current => current + 1),
    accepted,
  }
}

const failures = {
  cloud_review_required: "Review the current Gemini request before sending again.",
  cloud_quota_unavailable: "The Gemini project quota could not be reserved. Restore the question to try again later.",
  provider_rejected: "Gemini rejected this request. Restore the question to choose a model and review a new run.",
  access_changed: "This answer is unavailable because workspace access changed.",
  evidence_unavailable: "The pinned passage is unavailable. Select an available passage for a new question.",
  model_unavailable: "The configured local Ollama model is unavailable. Check the model and try a new question.",
  answer_unverified: "Ollama returned an answer whose evidence could not be verified.",
  dispatch_unknown: "Ollama may have received this request. Review the run before sending a new question.",
  recovery_exhausted: "The worker could not prepare this run after three claims. You can retry it.",
} satisfies Record<NonNullable<WorkspaceTurn["run"]["failure"]>, string>

export function WorkspaceSavedTurns({ history, onOpen, onEvidenceUnavailable, onRestore, initialOpenSources }: {
  history: ReturnType<typeof useWorkspaceTurns>
  onOpen: (hit: WorkspaceSearchHit, origin?: CitationInspectOrigin) => void
  onEvidenceUnavailable: (source: WorkspaceTextSource) => void
  onRestore: (question: string, settings?: WorkspaceTurn["run"]["settings"], execution?: WorkspaceTurn["run"]["requested_execution"]) => void
  initialOpenSources?: string[]
}) {
  const [openSources, setOpenSources] = useState<Record<string, boolean>>(() => Object.fromEntries(
    (initialOpenSources ?? []).map(id => [id, true]),
  ))
  const latest = history.turns.at(-1)

  function toggleSources(turnId: string) {
    setOpenSources(current => ({ ...current, [turnId]: !current[turnId] }))
  }

  return <div id={history.pollTargetId} tabIndex={-1} className="space-y-3 rounded px-2 pt-3 focus-visible:outline-2 focus-visible:outline-ring" aria-label="Saved conversation">
    {history.offline && <p role="status" className="text-sm text-muted-foreground">Offline. Run status will refresh when you reconnect.</p>}
    {history.actionError && <p role="alert" className="text-sm text-destructive">{history.actionError}</p>}
    {history.error && <div className="space-y-1">
      <p role="alert" className="text-sm text-destructive">{history.error}</p>
      <Button type="button" variant="outline" className="min-h-11" onClick={history.retry}>Reload conversation</Button>
    </div>}
    {history.hasEarlier && <Button type="button" variant="outline" className="min-h-11" disabled={history.readingOlder} onClick={() => { void history.loadEarlier() }}>Load earlier turns</Button>}
    <ol className="space-y-4">
      {history.turns.map(turn => {
        const { run } = turn
        const evidence = run.evidence
        const examined = run.evidence_items ?? []
        const attempts = run.execution.attempts ?? []
        const latestAttempt = attempts.at(-1)
        const recipient = latestAttempt?.provider === "gemini" || run.settings.provider === "gemini" ? "Gemini" : "Ollama"
        const scoped = examined.length > 0
        const status = run.status === "queued" ? `Queued for ${recipient}`
          : run.status === "preparing" ? "Preparing authorized evidence"
          : run.status === "running" ? `Running in ${recipient}`
          : run.status === "completed" ? `Saved answer · ${latestAttempt?.model ?? run.settings.model}`
          : run.status === "stopped" ? "Run stopped"
          : run.failure ? failures[run.failure] : "The run ended without a saved answer."
        const recoverable = run.status === "stopped" || run.status === "failed" || run.status === "uncertain"
        const retried = history.turns.some(previous => previous.run.retry_of_run_id === run.run_id)
        const citations = (evidence || scoped) && run.answer
          ? run.answer.blocks.flatMap(block => block.citations)
          : []
        const withdrawn = isWithdrawnFailure(run.failure)
        const hasSourcesAction = run.status === "completed" || withdrawn
        const sourcesOpen = Boolean(openSources[turn.turn_id])
        const sourcesButtonId = `sources-btn-${turn.turn_id}`
        const sourcesPanelId = `sources-panel-${turn.turn_id}`
        const modeLabel = run.settings.execution_mode === "manual"
          ? `Manual · ${run.settings.model}`
          : run.settings.automatic_policy === "local_with_cloud_fallback"
            ? `Automatic (local with fallback) · ${run.settings.model}`
            : `Automatic (local only) · ${run.settings.model}`
        return <li key={turn.turn_id} data-turn-id={turn.turn_id} className="space-y-2 border-s-2 border-border ps-3">
          <p className="text-sm font-medium whitespace-pre-wrap wrap-anywhere">{turn.question}</p>
          <p id={`run-status-${run.run_id}`} tabIndex={-1} role={latest?.turn_id === turn.turn_id ? "status" : undefined} className="text-sm text-muted-foreground wrap-anywhere">{status}</p>
          <p className="text-xs text-muted-foreground wrap-anywhere">Execution: {modeLabel}</p>
          {run.status === "stopped" && run.execution.possible_dispatch_at && <p className="text-sm text-muted-foreground">{recipient} may already have received this question.</p>}
          {run.settings.cloud_model && attempts.length > 0 && <details className="text-xs">
            <summary className="cursor-pointer">Execution attempts</summary>
            <ol className="mt-1 space-y-1">
              {attempts.map((attempt, index) => <li key={index}>
                {attempt.provider === "gemini" ? "Gemini" : "Ollama"} · {attempt.model} · {attempt.status.replaceAll("_", " ")}
                {attempt.usage && <span> · {attempt.usage.input_tokens ?? "—"} input and {attempt.usage.output_tokens ?? "—"} output tokens reported</span>}
              </li>)}
            </ol>
          </details>}
          {active(turn) && <Button type="button" variant="outline" className="min-h-11" aria-disabled={history.acting || history.offline} onClick={async event => {
            if (history.acting || history.offline) return
            const button = event.currentTarget
            const focusStartedHere = document.activeElement === button
            if (await history.act("stop", turn) && focusStartedHere && (document.activeElement === button || document.activeElement === document.body)) {
              document.getElementById(`run-status-${run.run_id}`)?.focus()
            }
          }}>Stop</Button>}
          {run.answer?.blocks.length === 0 && <p className="text-sm">The pinned passage could not establish an answer.</p>}
          {scoped && run.answer?.blocks.map((block, index) => <div key={index} className="space-y-1">
            <p className="text-sm leading-6 whitespace-pre-wrap wrap-anywhere">{block.text}</p>
            <ul className="space-y-1">
              {block.citations.map((citation, number) => {
                const item = examined.find(passage => passage.reference === citation.reference)
                return item && <li key={number}>
                  <button id={`scoped-${turn.turn_id}-${index}-${number}`} type="button" aria-disabled={history.offline}
                    className="block min-h-11 w-full rounded-md px-2 py-2 text-left text-xs hover:bg-accent"
                    onClick={event => { void history.inspect(turn, onOpen, onEvidenceUnavailable, event.currentTarget.id, citation.reference) }}>
                    {item.title} · “{citation.quote}”
                  </button>
                </li>
              })}
            </ul>
          </div>)}
          {evidence && run.answer?.blocks.map((block, index) => <div key={index} className="space-y-1">
            <p className="text-sm leading-6 whitespace-pre-wrap wrap-anywhere">{block.text}</p>
            <ul className="space-y-1">
              {block.citations.map((citation, number) => <li key={number}>
                <button id={`turn-${turn.turn_id}-block-${index}-cite-${number}`} type="button" aria-disabled={history.offline} className="block min-h-11 w-full rounded-md px-2 py-2 text-left hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring" onClick={event => { void history.inspect(turn, onOpen, onEvidenceUnavailable, event.currentTarget.id) }}>
                  <span className="block text-xs font-semibold text-primary wrap-anywhere">{evidence.source.title}</span>
                  <span className="block text-xs text-muted-foreground wrap-anywhere">“{citation.quote}”</span>
                </button>
              </li>)}
            </ul>
          </div>)}
          {(hasSourcesAction || recoverable) && <div className="flex flex-wrap gap-2">
            {hasSourcesAction && <Button id={sourcesButtonId} type="button" variant="outline" className="min-h-11 gap-1.5" aria-expanded={sourcesOpen} aria-controls={sourcesOpen ? sourcesPanelId : undefined} onClick={() => toggleSources(turn.turn_id)}>
              <span>Sources</span>{" "}
              <span className="text-xs text-muted-foreground tabular-nums">({withdrawn ? "unavailable" : citations.length})</span>
              <span className="sr-only"> for answer {turn.sequence}: {turn.question}</span>
            </Button>}
            {recoverable && <Button type="button" variant="ghost" className="min-h-11" onClick={() => onRestore(turn.question, run.settings, run.requested_execution)}>Restore question</Button>}
            {recoverable && !run.settings.cloud_model && !retried && run.failure !== "evidence_unavailable" && <Button type="button" variant="outline" className="min-h-11" disabled={history.acting || history.active || history.offline} onClick={() => { void history.act("retry", turn) }}>Retry run</Button>}
          </div>}
          {hasSourcesAction && sourcesOpen && <div id={sourcesPanelId} className="space-y-1.5 pt-1">
            {withdrawn ? (
              <p role="status" className="text-sm text-muted-foreground">Cited evidence is unavailable for this answer.</p>
            ) : scoped ? (
              <ul aria-label="Examined sources" className="divide-y rounded-md border">
                {examined.map(item => <li key={item.reference}>
                  <button id={`scoped-${turn.turn_id}-source-${item.reference}`} type="button" aria-disabled={history.offline}
                    className="block min-h-11 w-full px-2 py-2 text-left text-xs hover:bg-accent"
                    onClick={event => { void history.inspect(turn, onOpen, onEvidenceUnavailable, event.currentTarget.id, item.reference) }}>
                    {item.title}{item.page_number ? ` · Page ${item.page_number}` : item.section_number ? ` · Section ${item.section_number}` : ""}
                  </button>
                </li>)}
              </ul>
            ) : !evidence ? (
              <p role="status" className="text-sm text-muted-foreground">No source evidence is attached to this answer.</p>
            ) : citations.length === 0 ? (
              <div className="space-y-1.5 rounded-md border bg-card/50 p-2.5">
                <p className="text-sm text-muted-foreground">No citations in this answer.</p>
                <button id={`sources-${turn.turn_id}-examined`} type="button" aria-disabled={history.offline} className="block min-h-11 w-full rounded-md px-2 py-2 text-left hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring" onClick={event => { void history.inspect(turn, onOpen, onEvidenceUnavailable, event.currentTarget.id) }}>
                  <span className="block text-xs font-semibold text-primary wrap-anywhere">Inspect examined passage · {evidence.source.title}</span>
                  <span className="block text-xs text-muted-foreground tabular-nums">{citationLocationLabel(evidence)}</span>
                </button>
              </div>
            ) : (
              <ul aria-label="Cited sources" className="divide-y rounded-md border bg-card/50">
                {citations.map((citation, index) => <li key={index}>
                  <button id={`sources-${turn.turn_id}-cite-${index}`} type="button" aria-disabled={history.offline} className="block min-h-11 w-full rounded-md px-2 py-2 text-left hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring" onClick={event => { void history.inspect(turn, onOpen, onEvidenceUnavailable, event.currentTarget.id) }}>
                    <span className="block text-xs font-semibold text-primary wrap-anywhere">{evidence.source.title} · <span className="font-normal text-muted-foreground tabular-nums">{citationLocationLabel(evidence)}</span></span>
                    <span className="block text-xs text-muted-foreground wrap-anywhere">“{citation.quote}”</span>
                  </button>
                </li>)}
              </ul>
            )}
          </div>}
        </li>
      })}
    </ol>
  </div>
}
