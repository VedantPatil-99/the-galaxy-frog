"use client"

import { ArrowLeftIcon } from "@phosphor-icons/react/dist/csr/ArrowLeft"
import { BookOpenIcon } from "@phosphor-icons/react/dist/csr/BookOpen"
import { PlusIcon } from "@phosphor-icons/react/dist/csr/Plus"
import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react"

import { Button } from "@/components/ui/button"
import { Disclosure } from "@/components/ui/disclosure"
import type { CitationInspectOrigin } from "@/components/workspace-saved-turns"
import { WorkspaceShell, type WorkspacePane } from "@/components/workspace-shell"
import { workspaceAuthAction } from "@/components/workspace-sign-in"
import { WorkspaceDocumentPreview, WorkspaceDocuments } from "@/components/workspace-documents"
import { WorkspaceSourceSearch } from "@/components/workspace-source-search"
import { WorkspaceSemanticSearch } from "@/components/workspace-semantic-search"
import { WorkspaceTextPreview, WorkspaceTextSources } from "@/components/workspace-text-sources"
import { ApiClientError } from "@/lib/api/client"
import type { Notebook, WorkspaceDocument, WorkspaceSearchHit, WorkspaceSource, WorkspaceTextSource, WorkspaceTranscript } from "@/lib/api/workspace"
import { useWorkspaceSession } from "@/lib/workspace-session-context"
import { timestamp } from "@/lib/timestamp"
import type { DraftFlushRef } from "@/lib/use-workspace-draft"
import { clearWorkspaceLocation, readComposerLocation, setWorkspaceLocation } from "@/lib/workspace-draft-recovery"
import { YOUTUBE_PLAYER_ORIGIN } from "@/lib/youtube-player"

function youtubePreview(source: WorkspaceSource, milliseconds: number) {
  if (source.source_kind !== "youtube" || !source.canonical_url) return null
  try {
    const url = new URL(source.canonical_url)
    const id = url.hostname === "youtu.be"
      ? url.pathname.slice(1)
      : ["www.youtube.com", "youtube.com", "m.youtube.com"].includes(url.hostname) ? url.searchParams.get("v") : null
    if (url.protocol !== "https:" || !id || !/^[\w-]{11}$/.test(id)) return null
    return `${YOUTUBE_PLAYER_ORIGIN}/embed/${id}?rel=0&start=${Math.floor(milliseconds / 1000)}`
  } catch {
    return null
  }
}

function errorText(error: unknown) {
  return error instanceof Error ? error.message : "Something went wrong. Try again."
}

export interface PreviewFocus {
  count: number
  preventScroll: boolean
}

function SourcePreview({ notebookId, source, match, focusTrigger, onExpired }: {
  notebookId: string
  source: WorkspaceSource
  match: Extract<WorkspaceSearchHit, { kind: "video" }> | null
  focusTrigger?: PreviewFocus
  onExpired: () => void
}) {
  const session = useWorkspaceSession()
  const { getOwnedTranscript } = session.api
  const heading = useRef<HTMLHeadingElement>(null)
  const [transcript, setTranscript] = useState<WorkspaceTranscript | null>(null)
  const seekKey = `${source.video_id}:${match?.start_ms ?? 0}:${focusTrigger?.count ?? 0}`
  const [seekState, setSeekState] = useState<{ key: string; value: number }>({ key: seekKey, value: match?.start_ms ?? 0 })
  const seek = seekState.key === seekKey ? seekState.value : (match?.start_ms ?? 0)
  const [error, setError] = useState("")
  const [attempt, setAttempt] = useState(0)
  const src = youtubePreview(source, seek)

  useEffect(() => {
    if (!focusTrigger?.count) return
    const preventScroll = focusTrigger.preventScroll
    const frame = window.requestAnimationFrame(() => {
      if (heading.current?.getClientRects().length) heading.current.focus({ preventScroll })
    })
    return () => window.cancelAnimationFrame(frame)
  }, [focusTrigger])

  useEffect(() => {
    const request = new AbortController()
    void getOwnedTranscript(notebookId, source.video_id, request.signal).then(data => {
      if (request.signal.aborted || !session.isCurrent()) return
      setError("")
      setTranscript(data)
    }).catch((caught: unknown) => {
      if (request.signal.aborted || !session.isCurrent()) return
      setTranscript(null)
      if (caught instanceof ApiClientError && caught.status === 401) onExpired()
      else setError(errorText(caught))
    })
    return () => request.abort()
  }, [attempt, getOwnedTranscript, notebookId, onExpired, session, source.video_id])

  return (
    <div className="space-y-4">
      <div>
        <h2 ref={heading} tabIndex={-1} className="rounded text-xl font-semibold focus-visible:outline-2 focus-visible:outline-ring">{source.title}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{timestamp(source.duration_ms)} · {source.source_kind === "youtube" ? "YouTube" : "Video"}</p>
      </div>
      {src ? <iframe className="aspect-video w-full rounded-lg bg-black" title={`Preview of ${source.title}`} src={src} allowFullScreen /> : null}
      {match && transcript && !error ? <div className="border-s-2 border-primary ps-3">
        <p className="text-xs tabular-nums text-muted-foreground">{timestamp(match.start_ms)}–{timestamp(match.end_ms)}</p>
        <p className="text-sm leading-6 whitespace-pre-wrap wrap-anywhere">{match.text}</p>
      </div> : null}
      <Disclosure label="Full transcript" details={transcript ? `${transcript.cues.length} cues` : undefined} keepMounted={false}>
        {error ? (
          <div className="px-2 text-sm">
            <p role="alert" className="text-destructive">{error}</p>
            <Button type="button" variant="outline" className="mt-2 min-h-11" onClick={() => { setError(""); setAttempt(attempt + 1) }}>Retry transcript</Button>
          </div>
        ) : transcript ? (
          <ul className="max-h-96 divide-y overflow-y-auto">
            {transcript.cues.map(cue => (
              <li key={cue.cue_id} className="space-y-1 px-2 py-2.5">
                {src ? (
                  <Button type="button" variant="secondary" className="min-h-11 font-mono" onClick={() => setSeekState({ key: seekKey, value: cue.start_ms })}>{timestamp(cue.start_ms)}–{timestamp(cue.end_ms)}</Button>
                ) : <p className="font-mono text-xs text-primary">{timestamp(cue.start_ms)}–{timestamp(cue.end_ms)}</p>}
                <p className="text-sm leading-6">{cue.text}</p>
                <p className="text-xs text-muted-foreground">{cue.origin === "asr" ? "Speech transcript" : `${cue.caption_kind ?? "Source"} caption`}</p>
              </li>
            ))}
          </ul>
        ) : <p role="status" className="px-2 text-sm text-muted-foreground">Loading transcript…</p>}
      </Disclosure>
    </div>
  )
}

type SelectedSource = WorkspaceSource | WorkspaceTextSource | WorkspaceDocument

function NotebookSources({ notebook, pane, setPane, onExpired, galaxy, accountId, draftFlushRef }: {
  notebook: Notebook
  pane: WorkspacePane
  setPane: (pane: WorkspacePane) => void
  onExpired: () => void
  galaxy: ReactNode
  accountId: string
  draftFlushRef: DraftFlushRef
}) {
  const { listSources } = useWorkspaceSession().api
  const [sources, setSources] = useState<WorkspaceSource[]>([])
  const [after, setAfter] = useState<string | null>(null)
  const [nextAfter, setNextAfter] = useState<string | null>(null)
  const [selected, setSelected] = useState<SelectedSource | null>(null)
  const [match, setMatch] = useState<WorkspaceSearchHit | null>(null)
  const [inspectOrigin, setInspectOrigin] = useState<(CitationInspectOrigin & { scrollX: number; scrollY: number }) | null>(null)
  const [previewFocus, setPreviewFocus] = useState<PreviewFocus>({ count: 0, preventScroll: true })
  const returnFrames = useRef<number[]>([])
  const notebookHeadingId = "workspace-notebook-heading"
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const [attempt, setAttempt] = useState(0)

  function cancelReturnFrames() {
    for (const id of returnFrames.current) window.cancelAnimationFrame(id)
    returnFrames.current = []
  }

  const clearInspectOrigin = useCallback(() => {
    cancelReturnFrames()
    setInspectOrigin(null)
  }, [])

  useEffect(() => () => cancelReturnFrames(), [])

  useEffect(() => {
    const request = new AbortController()
    void listSources(notebook.notebook_id, after, request.signal).then(data => {
      if (request.signal.aborted) return
      setSources(current => after ? [...current, ...data.sources] : data.sources)
      setNextAfter(data.next_after)
      setSelected(current => current ?? data.sources[0] ?? null)
    }).catch((caught: unknown) => {
      if (request.signal.aborted) return
      if (caught instanceof ApiClientError && caught.status === 401) onExpired()
      else setError(errorText(caught))
    }).finally(() => {
      if (!request.signal.aborted) setLoading(false)
    })
    return () => request.abort()
  }, [after, attempt, listSources, notebook.notebook_id, onExpired])

  const selectedVideo = selected && "video_id" in selected ? selected : null
  const selectedText = selected && "title" in selected && "source_id" in selected ? selected : null
  const selectedDocument = selected && "filename" in selected ? selected : null

  function openSource(source: SelectedSource) {
    cancelReturnFrames()
    setMatch(null)
    setInspectOrigin(null)
    setPreviewFocus(current => ({ count: current.count + 1, preventScroll: true }))
    setSelected(source)
    setPane("sources")
  }

  function openMatch(hit: WorkspaceSearchHit, origin?: CitationInspectOrigin) {
    cancelReturnFrames()
    const scrollX = typeof window !== "undefined" ? window.scrollX : 0
    const scrollY = typeof window !== "undefined" ? window.scrollY : 0
    setMatch(hit)
    setSelected(hit.source)
    setInspectOrigin(origin ? { ...origin, scrollX, scrollY } : null)
    setPreviewFocus(current => ({ count: current.count + 1, preventScroll: !origin }))
    setPane("sources")
  }

  function returnToAnswer() {
    const saved = inspectOrigin
    cancelReturnFrames()
    setInspectOrigin(null)
    if (pane !== "work") setPane("work")
    if (!saved || typeof window === "undefined") return
    const first = window.requestAnimationFrame(() => {
      const second = window.requestAnimationFrame(() => {
        returnFrames.current = []
        window.scrollTo(saved.scrollX, saved.scrollY)
        const candidates = [saved.invokerId, ...(saved.fallbackIds ?? []), notebookHeadingId].filter((id): id is string => Boolean(id))
        const target = candidates.map(id => document.getElementById(id)).find(node => node && node.getClientRects().length > 0)
        if (target) {
          target.focus({ preventScroll: true })
          const rect = target.getBoundingClientRect()
          if (rect.top < 0 || rect.bottom > window.innerHeight) {
            target.scrollIntoView({ block: "nearest" })
          }
        }
      })
      returnFrames.current = [second]
    })
    returnFrames.current = [first]
  }

  function handlePaneChange(nextPane: WorkspacePane) {
    if (nextPane === "work" && inspectOrigin) {
      returnToAnswer()
      return
    }
    setPane(nextPane)
  }

  function closeWithdrawnPreview(source: WorkspaceTextSource) {
    const matches = (candidate: SelectedSource | null) => candidate && "source_id" in candidate
      && candidate.source_id === source.source_id && candidate.version_id === source.version_id
    const matchesOrigin = matches(selected)
      || matches(match?.source ?? null)
      || (inspectOrigin?.sourceId === source.source_id && inspectOrigin?.versionId === source.version_id)
    setSelected(current => matches(current) ? null : current)
    setMatch(current => matches(current?.source ?? null) ? null : current)
    if (matchesOrigin) {
      setInspectOrigin(current => current ? { ...current, label: undefined } : null)
    }
  }

  const previewBody = selectedVideo
    ? <SourcePreview key={match?.kind === "video" ? match.unit_id : selectedVideo.video_id} notebookId={notebook.notebook_id} source={selectedVideo} match={match?.kind === "video" ? match : null} focusTrigger={previewFocus} onExpired={onExpired} />
    : selectedText
      ? <WorkspaceTextPreview key={match?.kind === "text" ? match.block.block_id : selectedText.version_id} notebookId={notebook.notebook_id} source={selectedText} matchBlock={match?.kind === "text" ? match.block : undefined} focusTrigger={previewFocus} onExpired={onExpired} />
      : selectedDocument
        ? <WorkspaceDocumentPreview key={match?.kind === "document" || match?.kind === "page_ocr" ? match.block.block_id : selectedDocument.version_id} notebookId={notebook.notebook_id} source={selectedDocument} match={match?.kind === "document" || match?.kind === "page_ocr" ? match : undefined} focusTrigger={previewFocus} onExpired={onExpired} />
        : <p className="text-sm text-muted-foreground">{loading ? "Loading sources…" : "Select a source in the workspace to preview it here."}</p>

  const preview = (
    <div onKeyDown={event => {
      if (event.key === "Escape" && inspectOrigin && !event.defaultPrevented) {
        event.preventDefault()
        returnToAnswer()
      }
    }}>
      {inspectOrigin ? (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b pb-2.5">
          <p className="min-w-0 truncate text-xs text-muted-foreground">
            {inspectOrigin.label ? `Inspecting · ${inspectOrigin.label}` : "Evidence unavailable"}
          </p>
          <Button type="button" variant="outline" className="min-h-11 gap-1.5" onClick={returnToAnswer}>
            <ArrowLeftIcon aria-hidden="true" /> Return to answer
          </Button>
        </div>
      ) : null}
      {previewBody}
    </div>
  )

  return (
    <WorkspaceShell
      title={notebook.title}
      pane={pane}
      onPaneChange={handlePaneChange}
      galaxy={galaxy}
      preferenceKey={accountId}
      sources={preview}
    >
      <div className="space-y-5">
        <h1 id={notebookHeadingId} tabIndex={-1} className="rounded text-3xl font-semibold tracking-tight focus-visible:outline-2 focus-visible:outline-ring">{notebook.title}</h1>
        <WorkspaceSourceSearch accountId={accountId} notebookId={notebook.notebook_id} draftFlushRef={draftFlushRef} onOpen={openMatch} onEvidenceUnavailable={closeWithdrawnPreview} onChatChange={clearInspectOrigin} onExpired={onExpired} />
        <WorkspaceSemanticSearch notebookId={notebook.notebook_id} onOpen={openMatch} onExpired={onExpired} />
        <WorkspaceDocuments notebookId={notebook.notebook_id} selectedId={selectedDocument?.source_id} onSelect={openSource} onExpired={onExpired} />
        <WorkspaceTextSources notebookId={notebook.notebook_id} selectedId={selectedText?.source_id} onSelect={openSource} onExpired={onExpired} />
        <h2 className="text-base font-semibold">Videos</h2>
        {sources.length ? (
          <ul className="divide-y border-y">
            {sources.map(source => (
              <li key={source.video_id}>
                <Button variant="ghost" type="button" aria-pressed={source.video_id === selectedVideo?.video_id} className="min-h-12 w-full justify-between gap-3 px-2 text-left" onClick={() => openSource(source)}>
                  <span className="truncate">{source.title}</span>
                  <span className="font-mono text-xs text-muted-foreground">{timestamp(source.duration_ms)}</span>
                </Button>
              </li>
            ))}
          </ul>
        ) : !loading && !error ? <p className="text-sm text-muted-foreground">No videos assigned.</p> : null}
        {loading ? <p role="status" className="text-sm text-muted-foreground">Loading sources…</p> : null}
        {error ? (
          <div className="text-sm">
            <p role="alert" className="text-destructive">{error}</p>
            <Button variant="outline" className="mt-2 min-h-11" onClick={() => { setError(""); setLoading(true); setAttempt(attempt + 1) }}>Retry sources</Button>
          </div>
        ) : nextAfter ? (
          <Button variant="outline" disabled={loading} className="min-h-11" onClick={() => { setLoading(true); setAfter(nextAfter) }}>Load more sources</Button>
        ) : null}
      </div>
    </WorkspaceShell>
  )
}

export function PrivateWorkspace({ accountId, onExpired }: { accountId: string; onExpired: () => void }) {
  const session = useWorkspaceSession()
  const { createNotebook, getNotebooks } = session.api
  const draftFlushRef = useRef<(() => Promise<void>) | null>(null)
  const [notebooks, setNotebooks] = useState<Notebook[] | null>(null)
  const [selected, setSelected] = useState<string | null>(() => typeof window === "undefined"
    ? null
    : new URLSearchParams(window.location.search).get("notebook") ?? readComposerLocation(accountId).get("notebook"))
  const [pane, setPane] = useState<WorkspacePane>("work")
  const [title, setTitle] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const request = new AbortController()
    void getNotebooks(request.signal).then(data => {
      if (request.signal.aborted || !session.isCurrent()) return
      const requested = new URLSearchParams(window.location.search).get("notebook")
      if (requested && !data.some(notebook => notebook.notebook_id === requested)) clearWorkspaceLocation()
      setNotebooks(data)
    }).catch((caught: unknown) => {
      if (request.signal.aborted) return
      if (caught instanceof ApiClientError && caught.status === 401) onExpired()
      else setError(errorText(caught))
    })
    return () => request.abort()
  }, [attempt, getNotebooks, onExpired, session])

  useEffect(() => {
    function restoreNotebook() {
      setSelected(new URLSearchParams(window.location.search).get("notebook"))
      setPane("work")
    }
    window.addEventListener("popstate", restoreNotebook)
    return () => window.removeEventListener("popstate", restoreNotebook)
  }, [])

  function chooseNotebook(id: string) {
    if (!session.isCurrent()) return
    const url = new URL(window.location.href)
    if (notebook?.notebook_id !== id) {
      url.searchParams.delete("chat")
      url.searchParams.set("notebook", id)
      setWorkspaceLocation(accountId, url, "pushState")
    }
    setSelected(id)
    setPane("work")
  }

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!title.trim()) return
    setBusy(true)
    setError("")
    try {
      const created = await createNotebook(title.trim())
      if (!session.isCurrent()) return
      setNotebooks(current => [created, ...(current ?? [])])
      setTitle("")
      chooseNotebook(created.notebook_id)
    } catch (caught) {
      if (caught instanceof ApiClientError && caught.status === 401) onExpired()
      else setError(errorText(caught))
    } finally {
      setBusy(false)
    }
  }

  async function signOut() {
    setBusy(true)
    setError("")
    try {
      const save = draftFlushRef.current?.()
      if (save) {
        let timer: number | undefined
        // An unavailable API should not delay sign-out beyond the brief sync attempt.
        const deadline = new Promise<void>(resolve => { timer = window.setTimeout(resolve, 750) })
        await Promise.race([save, deadline]).finally(() => window.clearTimeout(timer))
      }
      if (!session.isCurrent()) return
      await workspaceAuthAction("sign-out", { session: session.marker })
      onExpired()
    } catch (caught) {
      if (caught instanceof ApiClientError && caught.status === 409) onExpired()
      else if (session.isCurrent()) setError(errorText(caught))
    } finally {
      setBusy(false)
    }
  }

  const notebook = notebooks?.find(item => item.notebook_id === selected) ?? notebooks?.[0]
  const galaxy = (
    <div className="space-y-3">
      <h2 className="px-2 text-sm font-semibold">Notebooks</h2>
      {notebooks?.length ? <ul className="space-y-1">
        {notebooks.map(item => (
          <li key={item.notebook_id}>
            <Button type="button" variant={notebook?.notebook_id === item.notebook_id ? "secondary" : "ghost"} className="min-h-11 w-full justify-start px-2" aria-current={notebook?.notebook_id === item.notebook_id ? "page" : undefined} onClick={() => chooseNotebook(item.notebook_id)}>
              <span className="truncate">{item.title}</span>
            </Button>
          </li>
        ))}
      </ul> : null}
      {notebooks ? <Disclosure label="New notebook">
        <form onSubmit={create} className="space-y-2 px-1">
          <label htmlFor="notebook-title" className="text-sm">Notebook name</label>
          <input id="notebook-title" required maxLength={120} value={title} onChange={event => setTitle(event.target.value)} className="min-h-11 w-full rounded-md border border-input bg-card px-2 text-sm" />
          <Button type="submit" disabled={busy || !title.trim()} className="min-h-11 w-full"><PlusIcon aria-hidden="true" /> Create</Button>
        </form>
      </Disclosure> : null}
      {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
      <Button type="button" disabled={busy} variant="ghost" className="min-h-11" onClick={() => { void signOut() }}>Sign out</Button>
    </div>
  )

  if (notebook) {
    return <NotebookSources key={notebook.notebook_id} notebook={notebook} pane={pane} setPane={setPane} onExpired={onExpired} galaxy={galaxy} accountId={accountId} draftFlushRef={draftFlushRef} />
  }

  return (
    <WorkspaceShell title="Private workspace" pane={pane} onPaneChange={setPane} galaxy={galaxy} preferenceKey={accountId}>
      {notebooks === null ? (
        error ? <Button variant="outline" className="min-h-11" onClick={() => { setError(""); setAttempt(attempt + 1) }}>Retry notebooks</Button>
          : <p role="status" className="text-muted-foreground">Loading notebooks…</p>
      ) : (
        <div className="space-y-3">
          <BookOpenIcon aria-hidden="true" className="size-8 text-primary" />
          <h1 className="text-3xl font-semibold tracking-tight">Start a notebook</h1>
          <p className="text-muted-foreground">Use New notebook in the Notebooks panel to give it a name.</p>
          <Button type="button" variant="outline" onClick={() => setPane("galaxy")} className="min-h-11 min-[52rem]:hidden">Open notebooks</Button>
        </div>
      )}
    </WorkspaceShell>
  )
}
