import { describe, expect, test } from "bun:test";
import { renderToStaticMarkup } from "react-dom/server";

import {
  defaultManualTarget,
  evaluateDraftStatus,
  WorkspaceConfigureRunForm,
} from "@/components/workspace-configure-run-modal";
import type { WorkspaceChat, WorkspaceRunOptionsResponse } from "@/lib/api/workspace";
import { createWorkspaceSession } from "@/lib/api/workspace-session";

const READY_OPTIONS: WorkspaceRunOptionsResponse = {
  chat_id: "chat-1",
  effective_execution: {
    mode: "automatic",
    automatic_policy: "local_only",
    manual_target: null,
  },
  has_pending_override: false,
  effective_status: "ready",
  effective_source_scope_status: "ready",
  eligible_source_count: 1,
  source_candidates: [],
  effective_reason_code: null,
  effective_reason: null,
  effective_target: {
    provider: "ollama",
    model: "qwen3:8b",
    required_revision: "sha256:rev1",
  },
  preferences: {
    execution: {
      mode: "automatic",
      automatic_policy: "local_only",
      manual_target: null,
    },
    revision: 0,
    updated_at: "2026-12-13T12:00:00Z",
  },
  pending_settings: {
    execution: null,
    revision: 0,
  },
  capabilities: {
    supports_response_options: false,
    supports_manual_cloud: false,
    supports_cloud_fallback: false,
    unsupported_notice: "Response style and retrieval depth are controlled by server policy.",
  },
  automatic_policies: [
    {
      policy: "local_only",
      label: "Local only",
      description: "Run answers exclusively in local Ollama. Cloud providers are excluded.",
      status: "ready",
      reason_code: null,
      reason: null,
      candidate_order: ["ollama"],
    },
    {
      policy: "local_with_cloud_fallback",
      label: "Local with approved Gemini fallback",
      description: "Try local Ollama first, then offer reviewed Gemini fallback if local fails.",
      status: "unavailable",
      reason_code: "cloud_fallback_disabled",
      reason: "Automatic cloud fallback is gated until reviewed cloud fallback is enabled.",
      candidate_order: ["ollama", "gemini"],
    },
  ],
  candidates: [
    {
      provider: "ollama",
      label: "Ollama · qwen3:8b",
      model: "qwen3:8b",
      required_revision: "sha256:rev1",
      installed_revision: "sha256:rev1",
      status: "ready",
      reason_code: null,
      reason: null,
      available_under_automatic: true,
      available_under_manual: true,
    },
    {
      provider: "ollama",
      label: "Ollama · bge-m3:latest",
      model: "bge-m3:latest",
      required_revision: null,
      installed_revision: "sha256:embed",
      status: "incompatible",
      reason_code: "unsupported_local_model",
      reason: "bge-m3:latest is installed in Ollama but is not configured for local workspace answer generation.",
      available_under_automatic: false,
      available_under_manual: false,
    },
    {
      provider: "gemini",
      label: "Gemini · gemini-2.5-flash",
      model: "gemini-2.5-flash",
      required_revision: null,
      installed_revision: null,
      status: "policy_excluded",
      reason_code: "excluded_by_local_only_policy",
      reason: "Excluded by the Local only automatic policy.",
      available_under_automatic: false,
      available_under_manual: false,
    },
  ],
  evidence_summary: "Answers stay grounded in the pinned passage attached to the question in this composer.",
};

describe("WorkspaceConfigureRunForm markup and status helpers", () => {
  test("renders automatic mode without unsupported sliders and with collapsed evidence disclosure", () => {
    const markup = renderToStaticMarkup(
      <WorkspaceConfigureRunForm
        options={READY_OPTIONS}
        loading={false}
        loadError={null}
        draftExecution={READY_OPTIONS.effective_execution}
        rememberForChat={false}
        hasPendingOverride={false}
        saving={false}
        saveError={null}
        onModeChange={() => {}}
        onPolicyChange={() => {}}
        onCandidateSelect={() => {}}
        onRememberChange={() => {}}
        onCancel={() => {}}
        onSubmit={() => {}}
        onRetryLoad={() => {}}
        onReloadLatest={() => {}}
      />,
    );

    expect(markup).toContain("Execution mode");
    expect(markup).toContain("Automatic policy");
    expect(markup).toContain("Execution order");
    expect(markup).toContain("Excluded &amp; incompatible candidates");
    expect(markup).toContain("Remember for this chat");
    expect(markup).toContain("controlled by server policy");
    expect(markup).toContain("Evidence &amp; retrieval");
    expect(markup).toContain("overscroll-contain");
    expect(markup).not.toContain('open=""');
    expect(markup).not.toContain('type="range"');
    expect(markup).not.toContain("Temperature");
    expect(markup).toContain("disabled");
  });

  test("renders manual mode with disabled incompatible/excluded candidates and conflict reload action", () => {
    const manualExecution = {
      mode: "manual" as const,
      automatic_policy: "local_only" as const,
      manual_target: {
        provider: "ollama" as const,
        model: "qwen3:8b",
        required_revision: "sha256:rev1",
      },
    };
    const markup = renderToStaticMarkup(
      <WorkspaceConfigureRunForm
        options={READY_OPTIONS}
        loading={false}
        loadError={null}
        draftExecution={manualExecution}
        rememberForChat={true}
        hasPendingOverride={true}
        saving={false}
        saveError={{
          code: "WORKSPACE_PREFERENCE_CONFLICT",
          message: "Remembered chat preferences changed in another tab.",
        }}
        onModeChange={() => {}}
        onPolicyChange={() => {}}
        onCandidateSelect={() => {}}
        onRememberChange={() => {}}
        onCancel={() => {}}
        onSubmit={() => {}}
        onRetryLoad={() => {}}
        onReloadLatest={() => {}}
      />,
    );

    expect(markup).toContain("Model &amp; provider target");
    expect(markup).toContain("bge-m3:latest");
    expect(markup).toContain("Incompatible");
    expect(markup).toContain("Excluded by policy");
    expect(markup).toContain("Reload latest settings");
    expect(markup).toContain("Remember as default for this chat");
    expect(markup).toContain("differ from this chat&#x27;s remembered preference");
  });

  test("evaluates draft status strictly without silent substitution", () => {
    expect(evaluateDraftStatus(READY_OPTIONS, READY_OPTIONS.effective_execution)).toBe("ready");
    expect(
      evaluateDraftStatus(READY_OPTIONS, {
        mode: "manual",
        automatic_policy: "local_only",
        manual_target: { provider: "ollama", model: "qwen3:8b", required_revision: "sha256:wrong" },
      }),
    ).toBe("incompatible");
    expect(
      evaluateDraftStatus(READY_OPTIONS, {
        mode: "manual",
        automatic_policy: "local_only",
        manual_target: { provider: "ollama", model: "old-model", required_revision: null },
      }),
    ).toBe("unavailable");
    expect(defaultManualTarget(READY_OPTIONS, READY_OPTIONS.effective_execution)?.model).toBe("qwen3:8b");
    expect(
      defaultManualTarget(
        {
          ...READY_OPTIONS,
          candidates: READY_OPTIONS.candidates.map((c) => ({ ...c, available_under_manual: false })),
        },
        READY_OPTIONS.effective_execution,
      ),
    ).toBeNull();
  });

  test("blocks Apply and renders setup guidance for stale manual, empty selection, or unreachable local models", () => {
    const unavailableMarkup = renderToStaticMarkup(
      <WorkspaceConfigureRunForm
        options={{
          ...READY_OPTIONS,
          effective_status: "incompatible",
          effective_reason_code: "local_model_revision_mismatch",
          effective_reason: "Installed qwen3:8b revision does not match saved required revision.",
        }}
        loading={false}
        loadError={null}
        activeMode="manual"
        draftExecution={{
          mode: "manual",
          automatic_policy: "local_only",
          manual_target: { provider: "ollama", model: "qwen3:8b", required_revision: "sha256:old" },
        }}
        rememberForChat={false}
        hasPendingOverride={false}
        saving={false}
        saveError={null}
        onModeChange={() => {}}
        onPolicyChange={() => {}}
        onCandidateSelect={() => {}}
        onRememberChange={() => {}}
        onCancel={() => {}}
        onSubmit={() => {}}
        onRetryLoad={() => {}}
        onReloadLatest={() => {}}
      />,
    );
    expect(unavailableMarkup).toContain("Choose a ready candidate above");
    expect(unavailableMarkup).toMatch(/<button[^>]*type="submit"[^>]*disabled=""/);
    expect(unavailableMarkup).not.toContain('value="ollama::qwen3:8b" checked=""');

    const emptyManualMarkup = renderToStaticMarkup(
      <WorkspaceConfigureRunForm
        options={READY_OPTIONS}
        loading={false}
        loadError={null}
        activeMode="automatic"
        draftExecution={{
          mode: "manual",
          automatic_policy: "local_only",
          manual_target: null,
        }}
        rememberForChat={false}
        hasPendingOverride={false}
        saving={false}
        saveError={null}
        onModeChange={() => {}}
        onPolicyChange={() => {}}
        onCandidateSelect={() => {}}
        onRememberChange={() => {}}
        onCancel={() => {}}
        onSubmit={() => {}}
        onRetryLoad={() => {}}
        onReloadLatest={() => {}}
      />,
    );
    expect(emptyManualMarkup).toContain("Manual · No target selected");
    expect(emptyManualMarkup).toMatch(/<button[^>]*type="submit"[^>]*disabled=""/);
  });
});

describe("workspace run options client endpoints", () => {
  test("reads run options, saves pending settings, and saves remembered chat preferences", async () => {
    const calls: Array<{ path: string; method: string; body: unknown }> = [];
    const updatedChat: WorkspaceChat = {
      chat_id: "chat-1",
      title: "Chat 1",
      has_draft: false,
      created_at: "2026-12-13T12:00:00Z",
      updated_at: "2026-12-13T12:01:00Z",
      draft: { text: "", revision: 0 },
      preferences: {
        execution: {
          mode: "manual",
          automatic_policy: "local_only",
          manual_target: { provider: "ollama", model: "qwen3:8b", required_revision: "sha256:rev1" },
        },
        revision: 1,
        updated_at: "2026-12-13T12:01:00Z",
      },
      pending_settings: { execution: null, revision: 1 },
    };

    const session = createWorkspaceSession(
      "41abef09-2585-4d88-8001-68a1574a1a3e",
      "marker",
      () => {},
      () => "marker",
      async (path, init) => {
        calls.push({
          path: String(path),
          method: init?.method ?? "GET",
          body: init?.body ? JSON.parse(String(init.body)) : null,
        });
        if (String(path).endsWith("/run-options")) {
          return Response.json(READY_OPTIONS);
        }
        if (String(path).endsWith("/pending-settings")) {
          return Response.json({
            execution: updatedChat.preferences.execution,
            revision: 1,
          });
        }
        return Response.json(updatedChat);
      },
    );

    const opts = await session.api.getWorkspaceRunOptions("nb-1", "chat-1", session.signal);
    expect(opts.effective_status).toBe("ready");

    const pending = await session.api.saveWorkspacePendingRunSettings(
      "nb-1",
      "chat-1",
      { execution: updatedChat.preferences.execution, expected_revision: 0 },
      session.signal,
    );
    expect(pending.revision).toBe(1);

    const savedChat = await session.api.saveWorkspaceChatPreferences(
      "nb-1",
      "chat-1",
      { execution: updatedChat.preferences.execution, expected_revision: 0 },
      session.signal,
    );
    expect(savedChat.preferences.revision).toBe(1);

    expect(calls.map((c) => [c.method, c.path])).toEqual([
      ["GET", "/api/proxy/v1/workspace/notebooks/nb-1/chats/chat-1/run-options"],
      ["PUT", "/api/proxy/v1/workspace/notebooks/nb-1/chats/chat-1/pending-settings"],
      ["PUT", "/api/proxy/v1/workspace/notebooks/nb-1/chats/chat-1/preferences"],
    ]);
  });
});
