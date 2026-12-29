"use client";

import * as React from "react";
import { Dialog } from "@base-ui/react/dialog";
import { ArrowsClockwiseIcon } from "@phosphor-icons/react/dist/csr/ArrowsClockwise";
import { CaretDownIcon } from "@phosphor-icons/react/dist/csr/CaretDown";
import { SlidersHorizontalIcon } from "@phosphor-icons/react/dist/csr/SlidersHorizontal";
import { WarningCircleIcon } from "@phosphor-icons/react/dist/csr/WarningCircle";
import { XIcon } from "@phosphor-icons/react/dist/csr/X";

import { Button } from "@/components/ui/button";
import type {
  WorkspaceAutomaticPolicy,
  WorkspaceExecutionMode,
  WorkspaceOptionAvailability,
  WorkspaceRunCandidateOption,
  WorkspaceRunExecutionConfig,
  WorkspaceRunOptionsResponse,
  WorkspaceRunTarget,
} from "@/lib/api/workspace";

type SourceScope = NonNullable<WorkspaceRunExecutionConfig["source_scope"]>;
type Passage = NonNullable<SourceScope["passages"]>[number];

export type WorkspaceConfigureRunDraft = {
  mode: WorkspaceExecutionMode;
  automatic_policy: WorkspaceAutomaticPolicy;
  manual_target?: WorkspaceRunTarget | null;
};

export type WorkspaceConfigureRunModalProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  triggerRef?: React.RefObject<HTMLElement | null>;
  selectedPassages?: Passage[];
  options: WorkspaceRunOptionsResponse | null;
  loading: boolean;
  loadError: string | null;
  activeExecution: WorkspaceRunExecutionConfig;
  hasPendingOverride: boolean;
  onRetryLoad: () => void;
  onApply: (payload: {
    execution: WorkspaceRunExecutionConfig;
    rememberForChat: boolean;
  }) => Promise<void>;
  saving: boolean;
  saveError: { code: string | null; message: string } | null;
  onReloadLatest: () => void;
};

function statusLabel(status: WorkspaceOptionAvailability): string {
  switch (status) {
    case "ready":
      return "Ready";
    case "unavailable":
      return "Unavailable";
    case "incompatible":
      return "Incompatible";
    case "policy_excluded":
      return "Excluded by policy";
    default:
      return "Unavailable";
  }
}

function statusBadgeClass(status: WorkspaceOptionAvailability): string {
  switch (status) {
    case "ready":
      return "border-primary/40 bg-secondary text-secondary-foreground";
    case "unavailable":
      return "border-amber-700/35 bg-amber-500/15 text-amber-950 dark:border-amber-400/35 dark:text-amber-200";
    case "incompatible":
      return "border-destructive/40 bg-destructive/10 text-destructive";
    case "policy_excluded":
      return "border-border bg-muted text-muted-foreground";
    default:
      return "border-border bg-muted text-muted-foreground";
  }
}

function isSameManualCandidate(
  target: WorkspaceRunTarget | null | undefined,
  candidate: WorkspaceRunCandidateOption,
): boolean {
  if (!target) return false;
  if (target.provider !== candidate.provider || target.model !== candidate.model) return false;
  const targetRevision = target.required_revision ?? null;
  const candidateRevision = candidate.required_revision ?? null;
  if (targetRevision !== candidateRevision) return false;
  if (
    targetRevision !== null &&
    candidate.installed_revision !== null &&
    candidate.installed_revision !== undefined &&
    candidate.installed_revision !== targetRevision
  ) {
    return false;
  }
  return true;
}

export function defaultManualTarget(
  options: WorkspaceRunOptionsResponse | null,
  current: WorkspaceConfigureRunDraft,
): WorkspaceRunTarget | null {
  if (current.manual_target && options) {
    const readyCurrent = options.candidates.find(
      (c) => c.available_under_manual && isSameManualCandidate(current.manual_target, c),
    );
    if (readyCurrent) {
      return {
        provider: readyCurrent.provider,
        model: readyCurrent.model,
        required_revision: readyCurrent.required_revision ?? null,
      };
    }
  }
  const readyCandidate = options?.candidates.find((c) => c.available_under_manual);
  if (readyCandidate) {
    return {
      provider: readyCandidate.provider,
      model: readyCandidate.model,
      required_revision: readyCandidate.required_revision ?? null,
    };
  }
  return null;
}

function candidateKey(candidate: Pick<WorkspaceRunCandidateOption, "provider" | "model">): string {
  return `${candidate.provider}::${candidate.model}`;
}

export function evaluateDraftStatus(
  options: WorkspaceRunOptionsResponse | null,
  draftExecution: WorkspaceConfigureRunDraft,
): WorkspaceOptionAvailability {
  if (!options) return "unavailable";
  if (draftExecution.mode === "automatic") {
    const policyOpt = options.automatic_policies.find(
      (p) => p.policy === draftExecution.automatic_policy,
    );
    return policyOpt?.status ?? "unavailable";
  }
  if (!draftExecution.manual_target) return "unavailable";
  const match = options.candidates.find(
    (c) =>
      c.provider === draftExecution.manual_target?.provider &&
      c.model === draftExecution.manual_target?.model,
  );
  if (!match) return "unavailable";
  if (
    draftExecution.manual_target.required_revision &&
    match.installed_revision &&
    match.installed_revision !== draftExecution.manual_target.required_revision
  ) {
    return "incompatible";
  }
  if (
    (draftExecution.manual_target.required_revision ?? null) !==
      (match.required_revision ?? null) &&
    draftExecution.manual_target.required_revision
  ) {
    return "incompatible";
  }
  return match.status;
}

export function WorkspaceConfigureRunForm({
  scope,
  selectedPassages,
  onScopeChange,
  options,
  loading,
  loadError,
  activeMode,
  draftExecution,
  rememberForChat,
  hasPendingOverride,
  saving,
  saveError,
  onModeChange,
  onPolicyChange,
  onCandidateSelect,
  onRememberChange,
  onCancel,
  onSubmit,
  onRetryLoad,
  onReloadLatest,
}: {
  scope?: SourceScope;
  selectedPassages?: Passage[];
  onScopeChange?: (scope: SourceScope) => void;
  options: WorkspaceRunOptionsResponse | null;
  loading: boolean;
  loadError: string | null;
  activeMode?: WorkspaceExecutionMode;
  draftExecution: WorkspaceConfigureRunDraft;
  rememberForChat: boolean;
  hasPendingOverride: boolean;
  saving: boolean;
  saveError: { code: string | null; message: string } | null;
  onModeChange: (mode: "automatic" | "manual") => void;
  onPolicyChange: (policy: WorkspaceAutomaticPolicy) => void;
  onCandidateSelect: (candidate: WorkspaceRunCandidateOption) => void;
  onRememberChange: (remember: boolean) => void;
  onCancel: () => void;
  onSubmit: (event: React.FormEvent) => void;
  onRetryLoad: () => void;
  onReloadLatest: () => void;
}) {
  const modeAutoId = React.useId();
  const modeManualId = React.useId();
  const policyPrefix = React.useId();
  const candidatePrefix = React.useId();
  const rememberId = React.useId();
  const [sourceFilter, setSourceFilter] = React.useState("");
  const sources = scope?.sources ?? [];
  const passages = scope?.passages ?? [];
  const scopeInvalid = (scope?.mode === "specific_sources" && (
    !sources.length || sources.some(source => !options?.source_candidates?.some(candidate =>
      candidate.eligible && candidate.kind === source.kind && candidate.source_id === source.source_id
      && (!source.expected_version_id || candidate.version_id === source.expected_version_id)))
  )) || (scope?.mode === "selected_passages" && !passages.length);

  const selectedPolicy = React.useMemo(
    () =>
      options?.automatic_policies.find((p) => p.policy === draftExecution.automatic_policy) ?? null,
    [options, draftExecution.automatic_policy],
  );

  const selectedCandidate = React.useMemo(() => {
    if (!options) return null;
    if (draftExecution.mode === "manual") {
      if (!draftExecution.manual_target) return null;
      const target = draftExecution.manual_target;
      return (
        options.candidates.find((c) => c.provider === target.provider && c.model === target.model) ??
        null
      );
    }
    return options.candidates.find((c) => c.available_under_automatic) ?? options.candidates[0] ?? null;
  }, [options, draftExecution]);

  const effectiveDraftStatus = React.useMemo(
    () => evaluateDraftStatus(options, draftExecution),
    [options, draftExecution],
  );

  const automaticOrderCandidates = React.useMemo(() => {
    if (!options) return [];
    const order = selectedPolicy?.candidate_order ?? ["ollama"];
    const listed = new Set<string>();
    const activeChain: WorkspaceRunCandidateOption[] = [];
    for (const provider of order) {
      const candidate = options.candidates.find(
        (c) =>
          c.provider === provider &&
          (c.available_under_automatic || c.reason_code !== "unsupported_local_model"),
      );
      if (candidate) {
        activeChain.push(candidate);
        listed.add(candidateKey(candidate));
      }
    }
    return {
      activeChain,
      otherCandidates: options.candidates.filter((c) => !listed.has(candidateKey(c))),
    };
  }, [options, selectedPolicy]);

  const blockingGuidance = React.useMemo(() => {
    if (!options) return null;
    if (draftExecution.mode === "manual") {
      if (!draftExecution.manual_target) {
        return "No compatible candidate is ready for Manual selection. Choose Automatic or verify local Ollama and the configured model.";
      }
      if (effectiveDraftStatus !== "ready") {
        const reason =
          options.effective_reason ??
          selectedCandidate?.reason ??
          "The selected target is unavailable or incompatible.";
        return `${reason} Choose a ready candidate above, switch to Automatic, or verify local Ollama setup.`;
      }
      return null;
    }
    if (
      draftExecution.automatic_policy === "local_with_cloud_fallback" &&
      !options.capabilities.supports_cloud_fallback
    ) {
      return (
        selectedPolicy?.reason ??
        "Automatic cloud fallback is gated until reviewed cloud fallback is enabled."
      );
    }
    if (effectiveDraftStatus !== "ready") {
      const reason =
        selectedPolicy?.reason ??
        options.effective_reason ??
        "All configured execution candidates are currently unavailable.";
      return `${reason} Start local Ollama and ensure the configured model is installed before sending.`;
    }
    return null;
  }, [options, draftExecution, effectiveDraftStatus, selectedCandidate, selectedPolicy]);

  const canApply = React.useMemo(() => {
    if (saving || loading || !options || Boolean(loadError)) return false;
    if (draftExecution.mode === "manual") {
      return (
        draftExecution.manual_target !== null &&
        draftExecution.manual_target !== undefined &&
        effectiveDraftStatus === "ready" &&
        Boolean(selectedCandidate?.available_under_manual)
      );
    }
    if (
      draftExecution.automatic_policy === "local_with_cloud_fallback" &&
      !options.capabilities.supports_cloud_fallback
    ) {
      return false;
    }
    if (effectiveDraftStatus !== "ready") {
      // Allow recovering back to Automatic Local only when replacing a stale Manual selection.
      return activeMode === "manual" && draftExecution.automatic_policy === "local_only";
    }
    return true;
  }, [
    saving,
    loading,
    options,
    loadError,
    draftExecution,
    effectiveDraftStatus,
    selectedCandidate,
    activeMode,
  ]);

  const isConflict =
    saveError?.code === "WORKSPACE_PREFERENCE_CONFLICT" ||
    saveError?.code === "WORKSPACE_RUN_SETTINGS_CONFLICT";

  const activeChain = Array.isArray(automaticOrderCandidates)
    ? []
    : automaticOrderCandidates.activeChain;
  const otherCandidates = Array.isArray(automaticOrderCandidates)
    ? []
    : automaticOrderCandidates.otherCandidates;

  return (
    <form onSubmit={onSubmit} className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 space-y-5 overflow-y-auto overscroll-contain px-5 py-4">
        {loading && !options ? (
          <div className="rounded-lg border border-border bg-muted/40 p-4 text-sm text-muted-foreground">
            Inspecting local execution availability…
          </div>
        ) : null}

        {loadError ? (
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
          >
            <span>{loadError}</span>
            <Button type="button" variant="outline" size="sm" onClick={onRetryLoad}>
              <ArrowsClockwiseIcon className="mr-1.5 size-3.5" aria-hidden="true" />
              Retry
            </Button>
          </div>
        ) : null}

        {saveError ? (
          <div
            role="alert"
            className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
          >
            <div className="flex min-w-0 flex-1 items-start gap-2">
              <WarningCircleIcon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              <span>{saveError.message}</span>
            </div>
            {isConflict ? (
              <Button type="button" variant="outline" size="sm" onClick={onReloadLatest}>
                Reload latest settings
              </Button>
            ) : null}
          </div>
        ) : null}

        {hasPendingOverride ? (
          <div className="rounded-lg border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
            Active next-question settings differ from this chat&apos;s remembered preference.
          </div>
        ) : null}

        <fieldset className="space-y-2.5">
          <legend className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
            Execution mode
          </legend>
          <div className="grid gap-2 sm:grid-cols-2">
            <label
              htmlFor={modeAutoId}
              className="flex min-h-11 cursor-pointer items-start gap-2.5 rounded-lg border border-border p-3 transition-colors hover:bg-muted/40 has-[:checked]:border-primary has-[:checked]:bg-primary/5 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-ring"
            >
              <input
                id={modeAutoId}
                type="radio"
                name="execution-mode"
                value="automatic"
                checked={draftExecution.mode === "automatic"}
                onChange={() => onModeChange("automatic")}
                className="mt-0.5 size-4 accent-primary"
              />
              <span className="min-w-0">
                <span className="block text-sm font-medium">Automatic</span>
                <span className="block text-xs leading-relaxed text-muted-foreground">
                  Follow server policy order across ready targets.
                </span>
              </span>
            </label>
            <label
              htmlFor={modeManualId}
              className="flex min-h-11 cursor-pointer items-start gap-2.5 rounded-lg border border-border p-3 transition-colors hover:bg-muted/40 has-[:checked]:border-primary has-[:checked]:bg-primary/5 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-ring"
            >
              <input
                id={modeManualId}
                type="radio"
                name="execution-mode"
                value="manual"
                checked={draftExecution.mode === "manual"}
                onChange={() => onModeChange("manual")}
                className="mt-0.5 size-4 accent-primary"
              />
              <span className="min-w-0">
                <span className="block text-sm font-medium">Manual</span>
                <span className="block text-xs leading-relaxed text-muted-foreground">
                  Pin a specific provider and model target.
                </span>
              </span>
            </label>
          </div>
        </fieldset>

        {options && draftExecution.mode === "automatic" ? (
          <div className="space-y-4">
            <fieldset className="space-y-2.5">
              <legend className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
                Automatic policy
              </legend>
              <div className="space-y-2">
                {options.automatic_policies.map((policyOption) => {
                  const gated =
                    policyOption.policy === "local_with_cloud_fallback" &&
                    !options.capabilities.supports_cloud_fallback;
                  const inputId = `${policyPrefix}-${policyOption.policy}-input`;
                  const reasonId = `${policyPrefix}-${policyOption.policy}`;
                  return (
                    <label
                      key={policyOption.policy}
                      htmlFor={inputId}
                      className={`flex min-h-11 items-start gap-2.5 rounded-lg border border-border p-3 transition-colors ${
                        gated
                          ? "cursor-not-allowed opacity-75"
                          : "cursor-pointer hover:bg-muted/40"
                      } has-[:checked]:border-primary has-[:checked]:bg-primary/5 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-ring`}
                    >
                      <input
                        id={inputId}
                        type="radio"
                        name="automatic-policy"
                        value={policyOption.policy}
                        checked={draftExecution.automatic_policy === policyOption.policy}
                        disabled={gated}
                        aria-describedby={policyOption.reason ? reasonId : undefined}
                        onChange={() => onPolicyChange(policyOption.policy)}
                        className="mt-0.5 size-4 accent-primary"
                      />
                      <span className="min-w-0 flex-1">
                        <span className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-sm font-medium">{policyOption.label}</span>
                          <span
                            className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${statusBadgeClass(
                              policyOption.status,
                            )}`}
                          >
                            {gated ? "Gated" : statusLabel(policyOption.status)}
                          </span>
                        </span>
                        <span className="mt-0.5 block text-xs leading-relaxed text-muted-foreground">
                          {policyOption.description}
                        </span>
                        {policyOption.reason ? (
                          <span
                            id={reasonId}
                            className="mt-1 block text-xs text-muted-foreground"
                          >
                            {policyOption.reason}
                          </span>
                        ) : null}
                      </span>
                    </label>
                  );
                })}
              </div>
            </fieldset>

            <div className="space-y-3 rounded-lg border border-border bg-muted/25 p-3">
              <div className="space-y-2">
                <div className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
                  Execution order
                </div>
                <ol className="space-y-2 text-xs">
                  {activeChain.map((candidate, index) => (
                    <li
                      key={candidateKey(candidate)}
                      className="flex flex-wrap items-start justify-between gap-2"
                    >
                      <div className="min-w-0 flex-1">
                        <span className="font-medium text-foreground">
                          {index + 1}. {candidate.label}
                        </span>
                        {candidate.reason ? (
                          <p className="mt-0.5 text-muted-foreground">{candidate.reason}</p>
                        ) : null}
                      </div>
                      <span
                        className={`inline-flex shrink-0 items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${statusBadgeClass(
                          candidate.status,
                        )}`}
                      >
                        {statusLabel(candidate.status)}
                      </span>
                    </li>
                  ))}
                </ol>
              </div>
              {otherCandidates.length > 0 ? (
                <div className="space-y-2 border-t border-border pt-2.5">
                  <div className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
                    Excluded &amp; incompatible candidates
                  </div>
                  <ul className="space-y-2 text-xs">
                    {otherCandidates.map((candidate) => (
                      <li
                        key={candidateKey(candidate)}
                        className="flex flex-wrap items-start justify-between gap-2"
                      >
                        <div className="min-w-0 flex-1">
                          <span className="font-medium text-foreground">{candidate.label}</span>
                          {candidate.reason ? (
                            <p className="mt-0.5 text-muted-foreground">{candidate.reason}</p>
                          ) : null}
                        </div>
                        <span
                          className={`inline-flex shrink-0 items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${statusBadgeClass(
                            candidate.status,
                          )}`}
                        >
                          {statusLabel(candidate.status)}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          </div>
        ) : null}

        {options && draftExecution.mode === "manual" ? (
          <fieldset className="space-y-2.5">
            <legend className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
              Model &amp; provider target
            </legend>
            <div className="space-y-2">
              {options.candidates.map((candidate, index) => {
                const selected = isSameManualCandidate(draftExecution.manual_target, candidate);
                const selectable = candidate.available_under_manual;
                const inputId = `${candidatePrefix}-${index}-input`;
                const descId = `${candidatePrefix}-${candidateKey(candidate)}`;
                return (
                  <label
                    key={candidateKey(candidate)}
                    htmlFor={inputId}
                    className={`flex min-h-11 items-start gap-2.5 rounded-lg border border-border p-3 transition-colors ${
                      selectable
                        ? "cursor-pointer hover:bg-muted/40"
                        : "cursor-not-allowed opacity-75"
                    } has-[:checked]:border-primary has-[:checked]:bg-primary/5 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-ring`}
                  >
                    <input
                      id={inputId}
                      type="radio"
                      name="manual-candidate"
                      value={candidateKey(candidate)}
                      checked={selected}
                      disabled={!selectable}
                      aria-describedby={candidate.reason ? descId : undefined}
                      onChange={() => onCandidateSelect(candidate)}
                      className="mt-0.5 size-4 accent-primary"
                    />
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-sm font-medium">{candidate.label}</span>
                        <span
                          className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${statusBadgeClass(
                            candidate.status,
                          )}`}
                        >
                          {statusLabel(candidate.status)}
                        </span>
                      </span>
                      {candidate.required_revision ? (
                        <span className="mt-0.5 block font-mono text-[11px] text-muted-foreground">
                          Pinned revision: {candidate.required_revision}
                        </span>
                      ) : null}
                      {candidate.reason ? (
                        <span
                          id={descId}
                          className="mt-1 block text-xs leading-relaxed text-muted-foreground"
                        >
                          {candidate.reason}
                        </span>
                      ) : null}
                    </span>
                  </label>
                );
              })}
            </div>
          </fieldset>
        ) : null}

        {blockingGuidance ? (
          <div
            role="status"
            className="flex items-start gap-2 rounded-lg border border-amber-700/35 bg-amber-500/10 p-3 text-xs leading-relaxed text-amber-950 dark:border-amber-400/35 dark:text-amber-200"
          >
            <WarningCircleIcon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <span>{blockingGuidance}</span>
          </div>
        ) : null}

        <details className="group rounded-lg border border-border bg-muted/20">
          <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-2 px-3 py-2 text-xs font-medium text-foreground select-none">
            <span>Evidence &amp; retrieval</span>
            <CaretDownIcon
              className="size-4 text-muted-foreground transition-transform group-open:rotate-180"
              aria-hidden="true"
            />
          </summary>
          <div className="space-y-1.5 border-t border-border px-3 py-2.5 text-xs leading-relaxed text-muted-foreground">
            {onScopeChange && scope ? <>
              <label className="block text-foreground">
                Source scope
                <select className="mt-1 min-h-11 w-full rounded-md border bg-background px-2" value={scope.mode}
                  onChange={event => {
                    const mode = event.target.value as SourceScope["mode"];
                    onScopeChange(mode === "selected_passages"
                      ? { mode, sources: [], passages: selectedPassages?.length ? selectedPassages : passages }
                      : mode === "specific_sources" ? { mode, sources, passages: [] } : { mode, sources: [], passages: [] });
                  }}>
                  <option value="all_eligible">All eligible sources</option>
                  <option value="specific_sources">Selected sources</option>
                  <option value="selected_passages" disabled={!selectedPassages?.length && !passages.length}>Exact selected passages</option>
                </select>
              </label>
              {scope.mode === "specific_sources" && <fieldset className="mt-2 min-w-0">
                <legend className="font-medium text-foreground">Select sources</legend>
                <label className="block">Filter by source name
                  <input type="search" value={sourceFilter} onChange={event => setSourceFilter(event.target.value)}
                    className="mt-1 min-h-11 w-full rounded-md border bg-background px-2 text-foreground" />
                </label>
                <p role="status">{sources.length} selected across all sources</p>
                <div className="max-h-44 overflow-y-auto">
                  {options?.source_candidates?.filter(candidate => candidate.title.toLowerCase().includes(sourceFilter.trim().toLowerCase())).map(candidate => {
                    const matches = (source: typeof sources[number]) => source.kind === candidate.kind && source.source_id === candidate.source_id;
                    const selected = sources.some(matches);
                    return <label key={candidate.source_id} className="flex min-h-11 items-center gap-2 py-1">
                      <input type="checkbox" checked={selected} disabled={!candidate.eligible && !selected}
                        onChange={() => onScopeChange({ mode: "specific_sources", passages: [],
                          sources: selected ? sources.filter(source => !matches(source)) : [...sources, {
                            kind: candidate.kind, source_id: candidate.source_id, expected_version_id: candidate.version_id,
                          }],
                        })} />
                      <span className="min-w-0 wrap-anywhere">{candidate.title}
                        {candidate.ineligible_reason && <span className="block">{candidate.ineligible_reason}</span>}
                      </span>
                    </label>;
                  })}
                  {sources.filter(source => !options?.source_candidates?.some(candidate => candidate.kind === source.kind && candidate.source_id === source.source_id)).map(source =>
                    <label key={source.source_id} className="flex min-h-11 items-center gap-2">
                      <input type="checkbox" checked onChange={() => onScopeChange({ mode: "specific_sources", passages: [],
                        sources: sources.filter(item => item !== source),
                      })} />
                      Removed source
                    </label>
                  )}
                </div>
              </fieldset>}
              {scope.mode === "selected_passages" && <p>{passages.length} passages for this question</p>}
              {scopeInvalid && <p>Choose current evidence before applying.</p>}
            </> : <p>{options?.evidence_summary}</p>}
          </div>
        </details>

        {options ? (
          <div className="space-y-2 rounded-lg border border-border bg-muted/30 p-3">
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-foreground">
                <SlidersHorizontalIcon
                  className="size-3.5 text-muted-foreground"
                  aria-hidden="true"
                />
                Run summary
              </span>
              <span
                className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${statusBadgeClass(
                  effectiveDraftStatus,
                )}`}
              >
                {statusLabel(effectiveDraftStatus)}
              </span>
            </div>
            <p className="text-xs leading-relaxed text-foreground">
              {draftExecution.mode === "automatic"
                ? `Automatic (${draftExecution.automatic_policy === "local_only" ? "Local only" : "Local with Gemini fallback"}) · ${selectedCandidate?.label ?? "No ready target"}`
                : draftExecution.manual_target
                  ? `Manual · ${draftExecution.manual_target.provider === "ollama" ? "Ollama" : "Gemini"} · ${draftExecution.manual_target.model}`
                  : "Manual · No target selected"}
            </p>
            <p className="text-xs text-muted-foreground">
              {rememberForChat
                ? "Scope: Remember as default for this chat."
                : "Scope: Apply to the next question in this chat only."}
            </p>
            {!options.capabilities.supports_response_options ? (
              <p className="text-xs text-muted-foreground">
                {options.capabilities.unsupported_notice}
              </p>
            ) : null}
          </div>
        ) : null}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border bg-card px-5 py-3">
        <label
          htmlFor={rememberId}
          className="flex min-h-11 cursor-pointer items-center gap-2 text-xs font-medium text-foreground select-none"
        >
          <input
            id={rememberId}
            type="checkbox"
            checked={rememberForChat}
            onChange={(event) => onRememberChange(event.target.checked)}
            className="size-4 rounded accent-primary"
          />
          <span>Remember for this chat</span>
        </label>
        <div className="flex items-center gap-2">
          <Button type="button" variant="outline" onClick={onCancel} disabled={saving}>
            Cancel
          </Button>
          <Button type="submit" disabled={!canApply || scopeInvalid}>
            {saving ? "Applying…" : "Apply"}
          </Button>
        </div>
      </div>
    </form>
  );
}

export function WorkspaceConfigureRunModal({
  open,
  onOpenChange,
  triggerRef,
  selectedPassages,
  options,
  loading,
  loadError,
  activeExecution,
  hasPendingOverride,
  onRetryLoad,
  onApply,
  saving,
  saveError,
  onReloadLatest,
}: WorkspaceConfigureRunModalProps) {
  const [draftExecution, setDraftExecution] =
    React.useState<WorkspaceConfigureRunDraft>(activeExecution);
  const [scope, setScope] = React.useState<SourceScope>(activeExecution.source_scope ?? { mode: "all_eligible", sources: [], passages: [] });
  const [rememberForChat, setRememberForChat] = React.useState(false);
  const wasOpenRef = React.useRef(false);

  React.useEffect(() => {
    if (open && !wasOpenRef.current) {
      setDraftExecution(structuredClone(activeExecution));
      setRememberForChat(false);
      setScope(activeExecution.source_scope ?? { mode: "all_eligible", sources: [], passages: [] });
    }
    wasOpenRef.current = open;
  }, [open, activeExecution]);

  const titleId = React.useId();
  const descriptionId = React.useId();

  const handleModeChange = (mode: "automatic" | "manual") => {
    if (mode === "automatic") {
      setDraftExecution((prev) => ({
        mode: "automatic",
        automatic_policy: prev.automatic_policy,
        manual_target: null,
      }));
      return;
    }
    setDraftExecution((prev) => ({
      mode: "manual",
      automatic_policy: prev.automatic_policy,
      manual_target: defaultManualTarget(options, prev),
    }));
  };

  const handlePolicyChange = (policy: WorkspaceAutomaticPolicy) => {
    setDraftExecution((prev) => ({
      mode: prev.mode,
      automatic_policy: policy,
      manual_target: prev.mode === "manual" ? prev.manual_target : null,
    }));
  };

  const handleCandidateSelect = (candidate: WorkspaceRunCandidateOption) => {
    setDraftExecution((prev) => ({
      mode: "manual",
      automatic_policy: prev.automatic_policy,
      manual_target: {
        provider: candidate.provider,
        model: candidate.model,
        required_revision: candidate.required_revision ?? null,
      },
    }));
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (draftExecution.mode === "manual") {
      if (!draftExecution.manual_target) return;
      await onApply({
        execution: {
          mode: "manual",
          automatic_policy: draftExecution.automatic_policy,
          manual_target: draftExecution.manual_target,
          source_scope: scope,
        },
        rememberForChat,
      });
      return;
    }
    await onApply({
      execution: {
        mode: "automatic",
        automatic_policy: draftExecution.automatic_policy,
        manual_target: null,
        source_scope: scope,
      },
      rememberForChat,
    });
  };

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange} modal>
      <Dialog.Portal>
        <Dialog.Backdrop className="workspace-portal fixed inset-0 z-50 bg-black/50 backdrop-blur-[1px] transition-opacity" />
        <Dialog.Popup
          aria-labelledby={titleId}
          aria-describedby={descriptionId}
          finalFocus={triggerRef}
          className="workspace-portal fixed top-1/2 left-1/2 z-50 flex max-h-[calc(100dvh-1.5rem)] w-[min(36rem,calc(100vw-1.5rem))] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-xl border border-border bg-card text-foreground shadow-2xl outline-none"
        >
          <div className="flex items-start justify-between gap-3 border-b border-border bg-card px-5 py-4">
            <div className="min-w-0">
              <Dialog.Title id={titleId} className="text-base font-semibold tracking-tight">
                Configure Run
              </Dialog.Title>
              <Dialog.Description
                id={descriptionId}
                className="mt-1 text-xs leading-relaxed text-muted-foreground"
              >
                Choose how the next answer runs. Server capability and policy checks stay strict;
                models are never silently substituted.
              </Dialog.Description>
            </div>
            <Dialog.Close
              render={
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  aria-label="Close configure run"
                  className="shrink-0"
                />
              }
            >
              <XIcon className="size-4" aria-hidden="true" />
            </Dialog.Close>
          </div>

          <WorkspaceConfigureRunForm
            scope={scope}
            selectedPassages={selectedPassages}
            onScopeChange={setScope}
            options={options}
            loading={loading}
            loadError={loadError}
            activeMode={activeExecution.mode}
            draftExecution={draftExecution}
            rememberForChat={rememberForChat}
            hasPendingOverride={hasPendingOverride}
            saving={saving}
            saveError={saveError}
            onModeChange={handleModeChange}
            onPolicyChange={handlePolicyChange}
            onCandidateSelect={handleCandidateSelect}
            onRememberChange={setRememberForChat}
            onCancel={() => onOpenChange(false)}
            onSubmit={handleSubmit}
            onRetryLoad={onRetryLoad}
            onReloadLatest={onReloadLatest}
          />
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
