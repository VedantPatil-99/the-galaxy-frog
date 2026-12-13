"use client"

import { MagnifyingGlassIcon } from "@phosphor-icons/react/dist/csr/MagnifyingGlass"
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react"

import { Button } from "@/components/ui/button"
import { Disclosure } from "@/components/ui/disclosure"
import { WorkspaceChatPicker } from "@/components/workspace-chat-picker"
import { evaluateDraftStatus, WorkspaceConfigureRunModal } from "@/components/workspace-configure-run-modal"
import { ElapsedBadge, EvidenceMatchButton, evidenceId, location, sourceTitle } from "@/components/workspace-evidence-display"
import { WorkspaceSavedTurns, type CitationInspectOrigin, useWorkspaceTurns } from "@/components/workspace-saved-turns"
import { ApiClientError } from "@/lib/api/client"
import type {
  WorkspaceAnswer,
  WorkspaceChat,
  WorkspaceChatPreferences,
  WorkspacePendingRunSettings,
  WorkspaceRunExecutionConfig,
  WorkspaceRunOptionsResponse,
  WorkspaceSearchHit,
  WorkspaceTextSource,
  WorkspaceTurn,
  WorkspaceTurnIntent,
} from "@/lib/api/workspace"
import { useWorkspaceSession } from "@/lib/workspace-session-context"
import { useWorkspaceDraft, type DraftFlushRef } from "@/lib/use-workspace-draft"
import { readPendingTurn, writePendingTurn } from "@/lib/workspace-draft-recovery"
import {
  clearPendingRunSettingsRecovery,
  readPendingRunSettingsRecovery,
  writePendingRunSettingsRecovery,
} from "@/lib/workspace-pending-settings-recovery"

const maxPassages = 6

function executionLabel(execution: WorkspaceRunExecutionConfig): string {
  if (execution.mode === "manual" && execution.manual_target) {
    const providerName = execution.manual_target.provider === "ollama" ? "Ollama" : "Gemini"
    return `Manual · ${providerName} · ${execution.manual_target.model}`
  }
  return execution.automatic_policy === "local_with_cloud_fallback"
    ? "Automatic · Local with Gemini fallback"
    : "Automatic · Local only"
}

function executionsEqual(
  left: WorkspaceRunExecutionConfig | null | undefined,
  right: WorkspaceRunExecutionConfig | null | undefined,
): boolean {
  if (!left || !right) return left === right
  return (
    left.mode === right.mode &&
    left.automatic_policy === right.automatic_policy &&
    left.manual_target?.provider === right.manual_target?.provider &&
    left.manual_target?.model === right.manual_target?.model &&
    (left.manual_target?.required_revision ?? null) === (right.manual_target?.required_revision ?? null)
  )
}

function executionFromSavedSettings(
  settings: WorkspaceTurn["run"]["settings"] | undefined,
): WorkspaceRunExecutionConfig | null {
  if (!settings) return null
  if (settings.execution_mode === "manual") {
    return {
      mode: "manual",
      automatic_policy: settings.automatic_policy ?? "local_only",
      manual_target: {
        provider: settings.provider,
        model: settings.model,
        required_revision: settings.required_revision ?? null,
      },
    }
  }
  return {
    mode: "automatic",
    automatic_policy: settings.automatic_policy ?? "local_only",
    manual_target: null,
  }
}

function WorkspacePassageAnswer({ accountId, notebookId, chat, query, selected, draftFlushRef, onDraftPresence, onConsumed, onOpen, onEvidenceUnavailable, onExpired }: {
  accountId: string
  notebookId: string
  chat: WorkspaceChat | null
  query: string
  selected: WorkspaceSearchHit[]
  draftFlushRef: DraftFlushRef
  onDraftPresence: (chatId: string, present: boolean) => void
  onConsumed: (blockId: string) => void
  onOpen: (hit: WorkspaceSearchHit, origin?: CitationInspectOrigin) => void
  onEvidenceUnavailable: (source: WorkspaceTextSource) => void
  onExpired: () => void
}) {
  const {
    answerWorkspaceQuestion,
    getWorkspaceChat,
    getWorkspaceRunOptions,
    saveWorkspaceChatPreferences,
    saveWorkspacePendingRunSettings,
    submitWorkspaceTurn,
  } = useWorkspaceSession().api
  const field = useId()
  const request = useRef<AbortController | null>(null)
  const optionsRequest = useRef<AbortController | null>(null)
  const configureButtonRef = useRef<HTMLButtonElement | null>(null)
  const draft = useWorkspaceDraft({
    accountId, notebookId, chatId: chat?.chat_id, initial: chat?.draft, draftFlushRef, onExpired,
  })
  const [pending, setPending] = useState(false)
  const [error, setError] = useState("")
  const [result, setResult] = useState<{ question: string; answer: WorkspaceAnswer; elapsed: number } | null>(null)
  const chatId = chat?.chat_id ?? ""
  const [replay, setReplay] = useState(() => chatId ? readPendingTurn(accountId, notebookId, chatId) : null)
  const [preferences, setPreferences] = useState<WorkspaceChatPreferences | null>(() => chat?.preferences ?? null)
  const [serverPending, setServerPending] = useState<WorkspacePendingRunSettings | null>(() => chat?.pending_settings ?? null)
  const [localPendingOverride, setLocalPendingOverride] = useState<WorkspaceRunExecutionConfig | null>(() => {
    if (!chat || !chatId) return null
    const recovered = readPendingRunSettingsRecovery({ accountId, notebookId, chatId })
    if (!recovered || !recovered.execution) return null
    if (
      recovered.basePreferencesRevision !== chat.preferences.revision ||
      recovered.basePendingRevision !== chat.pending_settings.revision
    ) {
      return null
    }
    return recovered.execution
  })
  const [configureOpen, setConfigureOpen] = useState(false)
  const [runOptions, setRunOptions] = useState<WorkspaceRunOptionsResponse | null>(null)
  const [runOptionsLoading, setRunOptionsLoading] = useState(false)
  const [runOptionsError, setRunOptionsError] = useState<string | null>(null)
  const [savingConfig, setSavingConfig] = useState(false)
  const [saveConfigError, setSaveConfigError] = useState<{ code: string | null; message: string } | null>(null)
  const configureOpenRef = useRef(configureOpen)
  const localOverrideRef = useRef(localPendingOverride)
  const serverPendingRef = useRef(serverPending)
  const preferencesRef = useRef(preferences)
  useEffect(() => {
    configureOpenRef.current = configureOpen
    localOverrideRef.current = localPendingOverride
    serverPendingRef.current = serverPending
    preferencesRef.current = preferences
  }, [configureOpen, localPendingOverride, serverPending, preferences])
  const history = useWorkspaceTurns(notebookId, chat?.chat_id, onExpired)
  const hasDraft = Boolean(draft.text.trim())
  const passage = chat && selected.length === 1 && selected[0].kind === "text" ? selected[0] : null
  const activeExecution: WorkspaceRunExecutionConfig =
    localPendingOverride ??
    serverPending?.execution ??
    preferences?.execution ?? { mode: "automatic", automatic_policy: "local_only", manual_target: null }
  const hasPendingOverride = Boolean(localPendingOverride ?? serverPending?.execution)
  const effectiveOptionsStatus = localPendingOverride
    ? (runOptions ? evaluateDraftStatus(runOptions, localPendingOverride) : null)
    : (runOptions?.effective_status ?? null)
  const blockedByExecutionStatus = Boolean(
    !replay && passage && effectiveOptionsStatus !== null && effectiveOptionsStatus !== "ready",
  )

  useEffect(() => () => {
    request.current?.abort()
    optionsRequest.current?.abort()
  }, [])
  useEffect(() => onDraftPresence(chatId, hasDraft), [chatId, hasDraft, onDraftPresence])

  const loadRunOptions = useCallback(async () => {
    if (!chatId) return
    optionsRequest.current?.abort()
    const controller = new AbortController()
    optionsRequest.current = controller
    setRunOptionsLoading(true)
    setRunOptionsError(null)
    try {
      const response = await getWorkspaceRunOptions(notebookId, chatId, controller.signal)
      if (!controller.signal.aborted) {
        setRunOptions(response)
        if (!configureOpenRef.current && !localOverrideRef.current) {
          setPreferences(response.preferences)
          setServerPending(response.pending_settings)
        }
      }
    } catch (caught) {
      if (controller.signal.aborted) return
      if (caught instanceof ApiClientError && caught.status === 401) {
        setConfigureOpen(false)
        onExpired()
      } else {
        setRunOptionsError(caught instanceof Error ? caught.message : "Could not inspect execution options.")
      }
    } finally {
      if (optionsRequest.current === controller) optionsRequest.current = null
      if (!controller.signal.aborted) setRunOptionsLoading(false)
    }
  }, [chatId, getWorkspaceRunOptions, notebookId, onExpired])

  const syncOfflinePendingOverride = useCallback(async () => {
    const pendingOverride = localOverrideRef.current
    const currentPrefs = preferencesRef.current
    const currentPending = serverPendingRef.current
    if (!chatId || !pendingOverride || !currentPrefs || !currentPending) return
    if (typeof navigator !== "undefined" && !navigator.onLine) return
    try {
      const updatedPending = await saveWorkspacePendingRunSettings(notebookId, chatId, {
        execution: pendingOverride,
        expected_revision: currentPending.revision,
      })
      setServerPending(updatedPending)
      setLocalPendingOverride(null)
      writePendingRunSettingsRecovery(
        { accountId, notebookId, chatId },
        {
          execution: updatedPending.execution ?? null,
          basePreferencesRevision: currentPrefs.revision,
          basePendingRevision: updatedPending.revision,
          updatedAt: Date.now(),
        },
      )
      void loadRunOptions()
    } catch (caught) {
      if (caught instanceof ApiClientError && caught.status === 401) {
        onExpired()
      }
    }
  }, [accountId, chatId, loadRunOptions, notebookId, onExpired, saveWorkspacePendingRunSettings])

  useEffect(() => {
    if (!chatId) return
    const controller = new AbortController()
    void getWorkspaceRunOptions(notebookId, chatId, controller.signal).then((response) => {
      if (controller.signal.aborted) return
      setRunOptions(response)
      setRunOptionsError(null)
      if (!configureOpenRef.current && !localOverrideRef.current) {
        setPreferences(response.preferences)
        setServerPending(response.pending_settings)
      }
    }).catch((caught: unknown) => {
      if (controller.signal.aborted) return
      if (caught instanceof ApiClientError && caught.status === 401) {
        setConfigureOpen(false)
        onExpired()
      } else {
        setRunOptionsError(caught instanceof Error ? caught.message : "Could not inspect execution options.")
      }
    })
    if (localOverrideRef.current) {
      void syncOfflinePendingOverride()
    }
    const onOnline = () => {
      void syncOfflinePendingOverride().then(() => loadRunOptions())
    }
    window.addEventListener("online", onOnline)
    return () => {
      controller.abort()
      window.removeEventListener("online", onOnline)
    }
  }, [chatId, getWorkspaceRunOptions, loadRunOptions, notebookId, onExpired, syncOfflinePendingOverride])

  async function applyRunConfiguration({
    execution,
    rememberForChat,
  }: {
    execution: WorkspaceRunExecutionConfig
    rememberForChat: boolean
  }) {
    if (!chatId || !preferences || !serverPending) return
    setSavingConfig(true)
    setSaveConfigError(null)
    try {
      if (rememberForChat) {
        const updatedChat = await saveWorkspaceChatPreferences(notebookId, chatId, {
          execution,
          expected_revision: preferences.revision,
        })
        setPreferences(updatedChat.preferences)
        setServerPending(updatedChat.pending_settings)
        setLocalPendingOverride(null)
        clearPendingRunSettingsRecovery({ accountId, notebookId, chatId })
      } else {
        writePendingRunSettingsRecovery(
          { accountId, notebookId, chatId },
          {
            execution,
            basePreferencesRevision: preferences.revision,
            basePendingRevision: serverPending.revision,
            updatedAt: Date.now(),
          },
        )
        const updatedPending = await saveWorkspacePendingRunSettings(notebookId, chatId, {
          execution,
          expected_revision: serverPending.revision,
        })
        setServerPending(updatedPending)
        setLocalPendingOverride(null)
        writePendingRunSettingsRecovery(
          { accountId, notebookId, chatId },
          {
            execution: updatedPending.execution ?? null,
            basePreferencesRevision: preferences.revision,
            basePendingRevision: updatedPending.revision,
            updatedAt: Date.now(),
          },
        )
      }
      setConfigureOpen(false)
      void loadRunOptions()
    } catch (caught) {
      if (caught instanceof ApiClientError && caught.status === 401) {
        setConfigureOpen(false)
        onExpired()
        return
      }
      const isOfflineOrTransport =
        !rememberForChat &&
        ((caught instanceof ApiClientError && caught.status === 0) ||
          (typeof navigator !== "undefined" && !navigator.onLine))
      if (isOfflineOrTransport) {
        setLocalPendingOverride(execution)
        setConfigureOpen(false)
        return
      }
      if (!rememberForChat) {
        clearPendingRunSettingsRecovery({ accountId, notebookId, chatId })
      }
      setSaveConfigError({
        code: caught instanceof ApiClientError ? caught.response?.error.code ?? null : null,
        message: caught instanceof Error ? caught.message : "Could not save run settings.",
      })
    } finally {
      setSavingConfig(false)
    }
  }

  async function reloadLatestConfig() {
    if (!chatId) return
    setRunOptionsLoading(true)
    try {
      const latestChat = await getWorkspaceChat(notebookId, chatId)
      setPreferences(latestChat.preferences)
      setServerPending(latestChat.pending_settings)
      setLocalPendingOverride(null)
      if (latestChat.pending_settings.execution === null) {
        clearPendingRunSettingsRecovery({ accountId, notebookId, chatId })
      }
      setSaveConfigError(null)
      await loadRunOptions()
    } catch (caught) {
      setRunOptionsLoading(false)
      if (caught instanceof ApiClientError && caught.status === 401) {
        setConfigureOpen(false)
        onExpired()
      } else {
        setSaveConfigError({
          code: null,
          message: caught instanceof Error ? caught.message : "Could not reload latest chat settings.",
        })
      }
    }
  }

  async function saveTurn(signal: AbortSignal) {
    const clickedText = draft.text
    const submission = await draft.prepareSubmission(replay ? { text: replay.question, revision: replay.draft_revision } : undefined)
    if (!submission) throw new Error("Save or reconcile the draft before sending.")
    if (!replay && submission.text !== clickedText) {
      draft.finishSubmission(submission, false)
      throw new Error("Your question changed while the draft saved. Review the draft and Send again.")
    }
    const intent: WorkspaceTurnIntent | null = replay ?? (passage && {
      submission_key: crypto.randomUUID(), question: submission.text, draft_revision: submission.revision,
      passage: { source_id: passage.source.source_id, version_id: passage.source.version_id, block_id: passage.block.block_id },
      execution: activeExecution,
      pending_settings_revision: localPendingOverride ? null : (serverPending?.revision ?? null),
    })
    if (!intent) {
      draft.finishSubmission(submission, false)
      return
    }
    writePendingTurn(accountId, notebookId, chatId, intent)
    try {
      const saved = await submitWorkspaceTurn(notebookId, chatId, intent, signal)
      draft.finishSubmission(submission, true)
      writePendingTurn(accountId, notebookId, chatId, null)
      clearPendingRunSettingsRecovery({ accountId, notebookId, chatId })
      setLocalPendingOverride(null)
      setServerPending(current => current ? { execution: null, revision: current.execution !== null ? current.revision + 1 : current.revision } : current)
      setReplay(null)
      history.accepted(saved)
      onConsumed(intent.passage.block_id)
      void loadRunOptions()
    } catch (caught) {
      const uncertain = caught instanceof ApiClientError && (caught.status === 0 || caught.status >= 500
        || (caught.status >= 200 && caught.status < 300))
      const conflict = caught instanceof ApiClientError && caught.response?.error.code === "WORKSPACE_DRAFT_CONFLICT"
      const settingsConflict = caught instanceof ApiClientError && caught.response?.error.code === "WORKSPACE_RUN_SETTINGS_CONFLICT"
      draft.finishSubmission(submission, false, conflict)
      if (!signal.aborted) {
        if (settingsConflict) {
          void reloadLatestConfig()
        }
        if (!uncertain) writePendingTurn(accountId, notebookId, chatId, null)
        setReplay(uncertain ? intent : null)
        if (uncertain) {
          history.retry()
          throw new Error("The connection ended before Send was confirmed. Check the same submission.")
        }
      }
      throw caught
    }
  }

  async function answer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const submitted = draft.text.trim()
    if (!canSend || request.current) return
    const controller = new AbortController()
    request.current = controller
    setPending(true)
    setError("")
    setResult(null)
    const started = performance.now()
    try {
      if (passage || replay) {
        await saveTurn(controller.signal)
        return
      }
      const response = await answerWorkspaceQuestion(notebookId, query, submitted, selected.map(evidenceId), controller.signal)
      if (!controller.signal.aborted) {
        setResult({ question: submitted, answer: response, elapsed: performance.now() - started })
      }
    } catch (caught) {
      if (controller.signal.aborted) return
      if (caught instanceof ApiClientError && caught.status === 401) onExpired()
      else setError(caught instanceof Error ? caught.message : "The answer could not finish.")
    } finally {
      request.current = null
      if (!controller.signal.aborted) setPending(false)
    }
  }

  const canSend = !pending && (Boolean(replay) || (selected.length > 0 && hasDraft && !(passage && history.active) && !blockedByExecutionStatus))
  const durable = Boolean(chat && (passage || replay || !selected.length))
  const statusText = {
    saved: draft.text ? "Draft saved" : "",
    saving: "Saving draft…",
    browser: "Saved in this browser",
    offline: draft.keptOnDevice ? "Kept in this browser" : "Draft offline",
    conflict: "Draft conflict",
    error: draft.keptOnDevice ? "Kept in this browser" : "Draft save failed",
  }[draft.status]
  const body = (
    <>
      <form onSubmit={answer} className="space-y-2 px-2 pt-2">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <label htmlFor={field} className="text-sm font-medium">Question</label>
          <span role="status" className="text-xs text-muted-foreground">{statusText}</span>
        </div>
        <textarea id={field} rows={3} required={!replay} maxLength={1_000} value={draft.text} onChange={event => draft.edit(event.target.value)}
          onBlur={() => { void draft.flush() }} onKeyDown={event => {
            if (canSend && event.key === "Enter" && !event.shiftKey && !event.altKey && !event.ctrlKey && !event.metaKey
              && !event.nativeEvent.isComposing && window.matchMedia("(pointer: fine)").matches) {
              event.preventDefault()
              event.currentTarget.form?.requestSubmit()
            }
          }}
          className="w-full rounded-md border border-input bg-card px-3 py-2 text-sm focus-visible:outline-2 focus-visible:outline-ring" />
        {draft.status === "offline" || draft.status === "error" ? (
          <Button type="button" variant="outline" className="min-h-11" onClick={() => {
            if (chat) void draft.flush()
            else draft.edit(draft.text)
          }}>Retry draft save</Button>
        ) : null}
        {draft.deviceWriteFailed ? <p className="text-xs text-muted-foreground">Browser storage is unavailable.</p> : null}
        {draft.status === "conflict" ? <div className="space-y-2 rounded-md border border-border bg-card px-3 py-2 text-sm">
          {draft.remote ? <>
            <p className="font-medium">Saved draft</p>
            <p className="max-h-32 overflow-auto whitespace-pre-wrap wrap-anywhere text-muted-foreground">{draft.remote.text || "Empty draft"}</p>
            <div className="flex flex-wrap gap-2">
              <Button type="button" variant="outline" className="min-h-11" onClick={() => draft.resolve(true)}>Use saved draft</Button>
              <Button type="button" variant="outline" className="min-h-11" onClick={() => draft.resolve(false)}>Save my draft</Button>
            </div>
          </> : <>
            <p>A newer draft is saved. Your text is still in the editor.</p>
            <Button type="button" variant="outline" className="min-h-11" disabled={draft.reviewing} onClick={() => { void draft.compare() }}>Review saved draft</Button>
            {draft.reviewError ? <p role="alert" className="text-destructive">{draft.reviewError}</p> : null}
          </>}
        </div> : null}
        {chat ? (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-muted/25 px-3 py-2 text-xs">
            <div className="min-w-0 flex-1 space-y-0.5">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="font-medium text-foreground wrap-anywhere">
                  {executionLabel(activeExecution)}
                </span>
                {hasPendingOverride ? (
                  <span className="inline-flex items-center rounded-full border border-border bg-card px-2 py-0.5 text-[11px] font-medium text-muted-foreground">
                    Next question only
                  </span>
                ) : null}
                {effectiveOptionsStatus && effectiveOptionsStatus !== "ready" ? (
                  <span className="inline-flex items-center rounded-full border border-destructive/40 bg-destructive/10 px-2 py-0.5 text-[11px] font-medium text-destructive">
                    {effectiveOptionsStatus === "incompatible" ? "Incompatible" : "Unavailable"}
                  </span>
                ) : null}
              </div>
              {effectiveOptionsStatus && effectiveOptionsStatus !== "ready" ? (
                <p className="text-[11px] text-destructive wrap-anywhere">
                  {runOptions?.effective_reason ?? "Selected execution configuration is unavailable."} Open Configure Run to choose a ready option or verify local Ollama setup.
                </p>
              ) : runOptions?.effective_reason ? (
                <p className="text-[11px] text-muted-foreground wrap-anywhere">{runOptions.effective_reason}</p>
              ) : null}
            </div>
            <Button
              ref={configureButtonRef}
              type="button"
              variant="outline"
              className="min-h-11 shrink-0"
              onClick={() => {
                setSaveConfigError(null)
                setConfigureOpen(true)
                void loadRunOptions()
              }}
            >
              Configure Run
            </Button>
          </div>
        ) : null}
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <Button type="submit" className="min-h-11" disabled={!canSend}>{replay ? "Check submission" : durable ? "Send" : "Ask with Ollama"}</Button>
          {pending ? <p role="status" className="text-sm text-muted-foreground">{durable ? "Saving question…" : "Reading the selected passages…"}</p> : null}
          {!selected.length ? <p className="text-sm text-muted-foreground">Search for passages and select evidence to ask.</p> : null}
          {chat && selected.length > 0 && !durable ? <p className="text-sm text-muted-foreground">Select one pasted-text passage to save the answer in this chat.</p> : null}
        </div>
        {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
      </form>
      {chat ? (
        <WorkspaceConfigureRunModal
          open={configureOpen}
          onOpenChange={(nextOpen) => {
            if (!nextOpen) setSaveConfigError(null)
            setConfigureOpen(nextOpen)
          }}
          triggerRef={configureButtonRef}
          options={runOptions}
          loading={runOptionsLoading}
          loadError={runOptionsError}
          activeExecution={activeExecution}
          hasPendingOverride={hasPendingOverride}
          onRetryLoad={() => { void loadRunOptions() }}
          onApply={applyRunConfiguration}
          saving={savingConfig}
          saveError={saveConfigError}
          onReloadLatest={() => { void reloadLatestConfig() }}
        />
      ) : null}
      {chat ? <WorkspaceSavedTurns history={history} onOpen={onOpen} onEvidenceUnavailable={onEvidenceUnavailable} onRestore={(question, restoredSettings) => {
        if (draft.text || draft.status === "conflict" || pending) {
          setError("Your current draft is still in the editor. Review it before restoring a previous question.")
          return
        }
        const restoredExecution = executionFromSavedSettings(restoredSettings)
        if (hasPendingOverride && restoredExecution && !executionsEqual(restoredExecution, activeExecution)) {
          setError("Your active next-question run settings differ from that run. Apply or reset them before restoring.")
          return
        }
        setError("")
        draft.edit(question)
        if (restoredExecution && preferences && serverPending) {
          const matchesRemembered = executionsEqual(restoredExecution, preferences.execution)
          if (!matchesRemembered) {
            setLocalPendingOverride(restoredExecution)
            writePendingRunSettingsRecovery(
              { accountId, notebookId, chatId },
              {
                execution: restoredExecution,
                basePreferencesRevision: preferences.revision,
                basePendingRevision: serverPending.revision,
                updatedAt: Date.now(),
              },
            )
            void saveWorkspacePendingRunSettings(notebookId, chatId, {
              execution: restoredExecution,
              expected_revision: serverPending.revision,
            }).then((updatedPending) => {
              setServerPending(updatedPending)
              setLocalPendingOverride(null)
              writePendingRunSettingsRecovery(
                { accountId, notebookId, chatId },
                {
                  execution: updatedPending.execution ?? null,
                  basePreferencesRevision: preferences.revision,
                  basePendingRevision: updatedPending.revision,
                  updatedAt: Date.now(),
                },
              )
            }).catch(() => {
              // Local recovery already stores the restored next-question execution.
            })
          }
        }
        document.getElementById(field)?.focus()
      }} /> : null}
      {result ? (
        <div className="space-y-3 px-2 pt-4">
          <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-sm text-muted-foreground">
            <p role="status" className="min-w-0 wrap-anywhere">{result.answer.blocks.length ? `${chat ? "Session answer" : "Answer"} · ${result.answer.model}` : "The selected passages could not establish an answer."}</p>
            <ElapsedBadge elapsed={result.elapsed} operation="Answer" />
          </div>
          {result.answer.blocks.length ? <p className="text-sm font-medium wrap-anywhere">{result.question}</p> : null}
          {result.answer.blocks.map((block, blockIndex) => (
            <div key={blockIndex} className="space-y-1 border-s-2 border-border ps-3">
              <p className="text-sm leading-6 whitespace-pre-wrap wrap-anywhere">{block.text}</p>
              <ul className="space-y-1">
                {block.citations.map((citation, citationIndex) => (
                  <li key={`${evidenceId(citation.evidence)}-${citationIndex}`}>
                    <button id={`${field}-ans-${blockIndex}-cite-${citationIndex}`} type="button" onClick={event => onOpen(citation.evidence, { invokerId: event.currentTarget.id, label: sourceTitle(citation.evidence) })} className="block min-h-11 w-full rounded-md px-2 py-2 text-left hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring">
                      <span className="block text-xs font-semibold text-primary wrap-anywhere">{sourceTitle(citation.evidence)} · {location(citation.evidence)}</span>
                      <span className="block text-xs leading-5 text-muted-foreground wrap-anywhere">“{citation.quote}”</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      ) : null}
    </>
  )
  return chat ? (
    <section aria-label="Chat question" className="space-y-2 border-t pb-2">{body}</section>
  ) : (
    <Disclosure label="Ask about selected passages" details={`${selected.length} selected`} defaultOpen={draft.recovered}>{body}</Disclosure>
  )
}

export function WorkspaceSourceSearch({ accountId, notebookId, draftFlushRef, onOpen, onEvidenceUnavailable, onChatChange, onExpired }: {
  accountId: string
  notebookId: string
  draftFlushRef: DraftFlushRef
  onOpen: (hit: WorkspaceSearchHit, origin?: CitationInspectOrigin) => void
  onEvidenceUnavailable: (source: WorkspaceTextSource) => void
  onChatChange?: () => void
  onExpired: () => void
}) {
  const { searchWorkspaceSources } = useWorkspaceSession().api
  const field = useId()
  const request = useRef<AbortController | null>(null)
  const [query, setQuery] = useState("")
  const [result, setResult] = useState<{ query: string; hits: WorkspaceSearchHit[]; elapsed: number } | null>(null)
  const [selected, setSelected] = useState<string[]>([])
  const [chat, setChat] = useState<WorkspaceChat | null | undefined>(undefined)
  const chatSelection = useRef<string | null | undefined>(undefined)
  const [draftPresence, setDraftPresence] = useState<Record<string, boolean>>({})
  const [pending, setPending] = useState(false)
  const [error, setError] = useState("")

  const onChatChangeRef = useRef(onChatChange)
  useEffect(() => {
    onChatChangeRef.current = onChatChange
  }, [onChatChange])
  useEffect(() => () => request.current?.abort(), [])
  const selectChat = useCallback((next: WorkspaceChat | null) => {
    if (chatSelection.current !== (next?.chat_id ?? null)) {
      setSelected([])
      onChatChangeRef.current?.()
    }
    chatSelection.current = next?.chat_id ?? null
    setChat(next)
  }, [])
  const markDraft = useCallback((chatId: string, present: boolean) => {
    setDraftPresence(current => current[chatId] === present ? current : { ...current, [chatId]: present })
  }, [])

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const submitted = query.trim()
    if (!submitted || request.current) return
    const controller = new AbortController()
    request.current = controller
    setPending(true)
    setResult(null)
    setSelected([])
    setError("")
    const started = performance.now()
    try {
      const response = await searchWorkspaceSources(notebookId, submitted, controller.signal)
      if (!controller.signal.aborted) {
        setResult({ query: submitted, hits: response.hits, elapsed: performance.now() - started })
      }
    } catch (caught) {
      if (controller.signal.aborted) return
      if (caught instanceof ApiClientError && caught.status === 401) onExpired()
      else setError(caught instanceof Error ? caught.message : "Search could not finish. Try again.")
    } finally {
      request.current = null
      if (!controller.signal.aborted) setPending(false)
    }
  }

  return (
    <section className="space-y-2.5" aria-labelledby={`${field}-label`}>
      <WorkspaceChatPicker accountId={accountId} notebookId={notebookId} draftPresence={draftPresence} onSelect={selectChat} onExpired={onExpired} />
      <label htmlFor={field} id={`${field}-label`} className="block text-base font-semibold">Find words in sources</label>
      <form onSubmit={search} className="flex flex-wrap items-center gap-2">
        <input id={field} type="search" maxLength={160} required value={query} onChange={event => setQuery(event.target.value)} className="min-h-11 min-w-32 flex-1 rounded-md border border-input bg-card px-3 text-sm focus-visible:outline-2 focus-visible:outline-ring" />
        <Button type="submit" variant="secondary" disabled={pending || !query.trim()} className="min-h-11 gap-1.5"><MagnifyingGlassIcon aria-hidden="true" /> Search</Button>
      </form>
      {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
      {pending ? <p role="status" className="text-sm text-muted-foreground">Searching sources…</p> : null}
      {result ? (
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-sm text-muted-foreground">
          <p role="status" className="min-w-0 wrap-anywhere">{result.hits.length ? `${result.hits.length} shown` : "No matches"} for “{result.query}”</p>
          <ElapsedBadge elapsed={result.elapsed} operation="Search" />
        </div>
      ) : null}
      {chat !== undefined ? (
        <WorkspacePassageAnswer key={chat?.chat_id ?? "one-shot"} accountId={accountId} notebookId={notebookId} chat={chat} query={result?.query ?? ""} selected={result?.hits.filter(hit => selected.includes(evidenceId(hit))) ?? []} draftFlushRef={draftFlushRef} onDraftPresence={markDraft} onConsumed={blockId => setSelected(current => current.filter(id => id !== blockId))} onOpen={onOpen} onEvidenceUnavailable={onEvidenceUnavailable} onExpired={onExpired} />
      ) : null}
      {result?.hits.length ? (
        <ul className="divide-y border-y">
          {result.hits.map(hit => (
            <li key={evidenceId(hit)} className="grid grid-cols-[2.75rem_minmax(0,1fr)] items-start">
              <label className="flex min-h-11 items-center justify-center">
                <span className="sr-only">Use {sourceTitle(hit)} · {location(hit)} in answer</span>
                <input type="checkbox" className="size-4 accent-primary" checked={selected.includes(evidenceId(hit))} disabled={selected.length >= maxPassages && !selected.includes(evidenceId(hit))} onChange={event => {
                  const id = evidenceId(hit)
                  const checked = event.target.checked
                  setSelected(current => checked ? [...current, id] : current.filter(value => value !== id))
                }} />
              </label>
              <EvidenceMatchButton hit={hit} onOpen={onOpen} />
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  )
}
