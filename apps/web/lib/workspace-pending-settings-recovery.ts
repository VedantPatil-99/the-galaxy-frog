import type {
  WorkspaceRunExecutionConfig,
  WorkspaceRunProvider,
} from "@/lib/api/workspace";

export type PendingRunSettingsScope = {
  accountId: string;
  notebookId: string;
  chatId: string;
};

export type RecoveredPendingRunSettings = {
  execution: WorkspaceRunExecutionConfig | null;
  basePreferencesRevision: number;
  basePendingRevision: number;
  updatedAt: number;
};

const STORAGE_PREFIX = "galaxy-frog:workspace-pending-settings";

export function pendingRunSettingsStorageKey(scope: PendingRunSettingsScope): string {
  return `${STORAGE_PREFIX}:${scope.accountId}:${scope.notebookId}:${scope.chatId}`;
}

function isObjectRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isProvider(value: unknown): value is WorkspaceRunProvider {
  return value === "ollama" || value === "gemini";
}

function parseScope(value: unknown): WorkspaceRunExecutionConfig["source_scope"] | false {
  if (value === undefined) return undefined;
  if (!isObjectRecord(value)) return false;
  if (value.mode === "all_eligible") return { mode: value.mode, sources: [], passages: [] };
  if (value.mode === "specific_sources" && Array.isArray(value.sources)
    && value.sources.length > 0 && value.sources.length <= 200) {
    const sources = value.sources;
    if (sources.every(source => isObjectRecord(source)
      && (source.kind === "text" || source.kind === "document" || source.kind === "video")
      && typeof source.source_id === "string"
      && (source.expected_version_id == null || typeof source.expected_version_id === "string"))) {
      return { mode: value.mode, sources, passages: [] };
    }
  }
  if (value.mode === "selected_passages" && Array.isArray(value.passages)
    && value.passages.length > 0 && value.passages.length <= 6) {
    const passages = value.passages;
    if (passages.every(passage => isObjectRecord(passage)
      && (passage.kind === "text" || passage.kind === "document" || passage.kind === "page_ocr" || passage.kind === "video")
      && typeof passage.source_id === "string" && typeof passage.version_id === "string"
      && typeof passage.evidence_id === "string"
      && (passage.section_number == null || Number.isInteger(passage.section_number)))) {
      return { mode: value.mode, passages, sources: [] };
    }
  }
  return false;
}

export function parseWorkspaceRunExecutionConfig(
  value: unknown,
): WorkspaceRunExecutionConfig | null | undefined {
  if (value === null) return null;
  if (!isObjectRecord(value)) return undefined;
  if (value.mode !== "automatic" && value.mode !== "manual") return undefined;
  if (
    value.automatic_policy !== "local_only" &&
    value.automatic_policy !== "local_with_cloud_fallback"
  ) {
    return undefined;
  }
  const scope = parseScope(value.source_scope);
  if (scope === false) return undefined;
  const source = scope === undefined ? {} : { source_scope: scope };
  if (value.mode === "automatic") {
    if (value.manual_target !== null && value.manual_target !== undefined) return undefined;
    return {
      ...source,
      mode: "automatic",
      automatic_policy: value.automatic_policy,
      manual_target: null,
    };
  }
  if (!isObjectRecord(value.manual_target)) return undefined;
  if (!isProvider(value.manual_target.provider)) return undefined;
  if (typeof value.manual_target.model !== "string" || !value.manual_target.model.trim()) {
    return undefined;
  }
  const rev = value.manual_target.required_revision;
  if (rev !== null && rev !== undefined && typeof rev !== "string") return undefined;
  return {
    ...source,
    mode: "manual",
    automatic_policy: value.automatic_policy,
    manual_target: {
      provider: value.manual_target.provider,
      model: value.manual_target.model.trim(),
      required_revision: rev ?? null,
    },
  };
}

export function readPendingRunSettingsRecovery(
  scope: PendingRunSettingsScope,
  storage?: Pick<Storage, "getItem">,
): RecoveredPendingRunSettings | null {
  const store = storage ?? (typeof window !== "undefined" ? window.localStorage : undefined);
  if (!store) return null;
  let raw: string | null = null;
  try {
    raw = store.getItem(pendingRunSettingsStorageKey(scope));
  } catch {
    return null;
  }
  if (!raw) return null;
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!isObjectRecord(parsed)) return null;
    const execution = parseWorkspaceRunExecutionConfig(parsed.execution);
    if (execution === undefined) return null;
    if (
      typeof parsed.basePreferencesRevision !== "number" ||
      !Number.isInteger(parsed.basePreferencesRevision) ||
      parsed.basePreferencesRevision < 0
    ) {
      return null;
    }
    if (
      typeof parsed.basePendingRevision !== "number" ||
      !Number.isInteger(parsed.basePendingRevision) ||
      parsed.basePendingRevision < 0
    ) {
      return null;
    }
    if (typeof parsed.updatedAt !== "number" || !Number.isFinite(parsed.updatedAt)) {
      return null;
    }
    return {
      execution,
      basePreferencesRevision: parsed.basePreferencesRevision,
      basePendingRevision: parsed.basePendingRevision,
      updatedAt: parsed.updatedAt,
    };
  } catch {
    return null;
  }
}

export function writePendingRunSettingsRecovery(
  scope: PendingRunSettingsScope,
  entry: RecoveredPendingRunSettings,
  storage?: Pick<Storage, "setItem">,
): void {
  const store = storage ?? (typeof window !== "undefined" ? window.localStorage : undefined);
  if (!store) return;
  try {
    store.setItem(pendingRunSettingsStorageKey(scope), JSON.stringify(entry));
  } catch {
    // Ignore storage quota or private-mode access errors.
  }
}

export function clearPendingRunSettingsRecovery(
  scope: PendingRunSettingsScope,
  storage?: Pick<Storage, "removeItem">,
): void {
  const store = storage ?? (typeof window !== "undefined" ? window.localStorage : undefined);
  if (!store) return;
  try {
    store.removeItem(pendingRunSettingsStorageKey(scope));
  } catch {
    // Ignore storage access errors.
  }
}
