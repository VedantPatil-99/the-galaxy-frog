import { describe, expect, test } from "bun:test";

import {
  clearPendingRunSettingsRecovery,
  pendingRunSettingsStorageKey,
  readPendingRunSettingsRecovery,
  writePendingRunSettingsRecovery,
} from "@/lib/workspace-pending-settings-recovery";

function createMemoryStorage(): Storage {
  const map = new Map<string, string>();
  return {
    get length() {
      return map.size;
    },
    clear() {
      map.clear();
    },
    getItem(key) {
      return map.get(key) ?? null;
    },
    key(index) {
      return [...map.keys()][index] ?? null;
    },
    removeItem(key) {
      map.delete(key);
    },
    setItem(key, value) {
      map.set(key, value);
    },
  };
}

describe("workspace pending run settings recovery", () => {
  test("isolates recovery entries per account, notebook, and chat", () => {
    const storage = createMemoryStorage();
    const scopeA = { accountId: "acct-a", notebookId: "nb-1", chatId: "chat-1" };
    const scopeB = { accountId: "acct-b", notebookId: "nb-1", chatId: "chat-1" };
    const scopeA2 = { accountId: "acct-a", notebookId: "nb-1", chatId: "chat-2" };

    expect(pendingRunSettingsStorageKey(scopeA)).not.toBe(pendingRunSettingsStorageKey(scopeB));

    writePendingRunSettingsRecovery(
      scopeA,
      {
        execution: {
          mode: "manual",
          automatic_policy: "local_only",
          manual_target: { provider: "ollama", model: "qwen3:8b", required_revision: "sha256:1" },
        },
        basePreferencesRevision: 2,
        basePendingRevision: 1,
        updatedAt: 1700000000000,
      },
      storage,
    );

    const recovered = readPendingRunSettingsRecovery(scopeA, storage);
    expect(recovered?.execution?.mode).toBe("manual");
    expect(recovered?.execution?.manual_target?.model).toBe("qwen3:8b");
    expect(recovered?.basePreferencesRevision).toBe(2);
    expect(recovered?.basePendingRevision).toBe(1);

    expect(readPendingRunSettingsRecovery(scopeB, storage)).toBeNull();
    expect(readPendingRunSettingsRecovery(scopeA2, storage)).toBeNull();

    clearPendingRunSettingsRecovery(scopeA, storage);
    expect(readPendingRunSettingsRecovery(scopeA, storage)).toBeNull();
  });

  test("rejects malformed records and tolerates blocked browser storage", () => {
    const storage = createMemoryStorage();
    const scope = { accountId: "acct-a", notebookId: "nb-1", chatId: "chat-1" };
    const key = pendingRunSettingsStorageKey(scope);

    storage.setItem(key, "{invalid-json");
    expect(readPendingRunSettingsRecovery(scope, storage)).toBeNull();

    storage.setItem(
      key,
      JSON.stringify({
        execution: { mode: "manual", automatic_policy: "local_only", manual_target: null },
        basePreferencesRevision: 0,
        basePendingRevision: 0,
        updatedAt: 1,
      }),
    );
    expect(readPendingRunSettingsRecovery(scope, storage)).toBeNull();

    storage.setItem(
      key,
      JSON.stringify({
        execution: { mode: "automatic", automatic_policy: "local_only", manual_target: { provider: "ollama", model: "x" } },
        basePreferencesRevision: 0,
        basePendingRevision: 0,
        updatedAt: 1,
      }),
    );
    expect(readPendingRunSettingsRecovery(scope, storage)).toBeNull();

    const blockedStorage: Storage = {
      length: 0,
      clear() {},
      key() {
        return null;
      },
      getItem() {
        throw new Error("blocked");
      },
      setItem() {
        throw new Error("blocked");
      },
      removeItem() {
        throw new Error("blocked");
      },
    };
    expect(() =>
      writePendingRunSettingsRecovery(
        scope,
        {
          execution: { mode: "automatic", automatic_policy: "local_only", manual_target: null },
          basePreferencesRevision: 0,
          basePendingRevision: 0,
          updatedAt: 1,
        },
        blockedStorage,
      ),
    ).not.toThrow();
    expect(readPendingRunSettingsRecovery(scope, blockedStorage)).toBeNull();
    expect(() => clearPendingRunSettingsRecovery(scope, blockedStorage)).not.toThrow();
  });
});
