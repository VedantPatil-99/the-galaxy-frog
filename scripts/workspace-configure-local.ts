import assert from "node:assert/strict"
import { mkdtemp, rm } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"

import { openWorkspaceTab, until } from "./workspace-browser-test"

const root = join(import.meta.dir, "..")
const databaseUrl =
  process.env.DATABASE_URL ??
  "postgresql+asyncpg://galaxy_frog:LordKrishna09@127.0.0.1:5432/galaxy_frog_w42_antigravity"
const accountId = crypto.randomUUID()
const createdAt = "2026-12-13T12:00:00Z"
const encode = (value: unknown) => Buffer.from(JSON.stringify(value)).toString("base64url")
const accessToken = `${encode({ alg: "HS256", typ: "JWT" })}.${encode({
  sub: accountId,
  email: "creator@example.com",
  exp: Math.floor(Date.now() / 1_000) + 3600,
})}.fixture`

let geminiCalls = 0
let ollamaTagsRequests = 0
let ollamaChatRequests = 0
let ollamaTagsStatus = 200
let ollamaTagsRevision = "fixture-digest"
let holdNextAnswer: PromiseWithResolvers<void> | null = null

const ollama = Bun.serve({
  hostname: "127.0.0.1",
  port: 0,
  async fetch(request) {
    const url = new URL(request.url)
    if (url.pathname === "/api/tags") {
      ollamaTagsRequests++
      if (ollamaTagsStatus !== 200) {
        return new Response("Ollama unavailable", { status: ollamaTagsStatus })
      }
      return Response.json({
        models: [
          { name: "fixture-local:4b", model: "fixture-local:4b", digest: ollamaTagsRevision },
          { name: "bge-m3:latest", model: "bge-m3:latest", digest: "embed-digest" },
        ],
      })
    }
    if (url.pathname === "/api/generate") {
      ollamaChatRequests++
      if (holdNextAnswer) await holdNextAnswer.promise
      const quote = "Alpine snowpack melted weeks earlier than historical baselines."
      return Response.json({
        model: "fixture-local:4b",
        response: JSON.stringify({
          blocks: [
            {
              text: `The field note reports: ${quote}`,
              citations: [{ reference: "E1", quote }],
            },
          ],
        }),
        done: true,
        load_duration: 10,
        prompt_eval_duration: 20,
        eval_duration: 30,
        prompt_eval_count: 15,
        eval_count: 12,
      })
    }
    if (url.hostname.includes("generativelanguage.googleapis.com")) {
      geminiCalls++
    }
    return new Response("Not found", { status: 404 })
  },
})

const authFixture = Bun.serve({
  hostname: "127.0.0.1",
  port: 0,
  async fetch(request) {
    const url = new URL(request.url)
    if (url.pathname === "/auth/v1/otp") return Response.json({})
    if (url.pathname === "/auth/v1/token") {
      return Response.json({
        access_token: accessToken,
        refresh_token: "refresh-fixture",
        token_type: "bearer",
        expires_in: 3600,
        expires_at: Math.floor(Date.now() / 1_000) + 3600,
        user: {
          id: accountId,
          email: "creator@example.com",
          role: "authenticated",
          aud: "authenticated",
          created_at: createdAt,
          app_metadata: {},
          user_metadata: {},
        },
      })
    }
    if (url.pathname === "/auth/v1/logout") return new Response(null, { status: 204 })
    return new Response("Not found", { status: 404 })
  },
})

function freePort() {
  const probe = Bun.serve({ hostname: "127.0.0.1", port: 0, fetch: () => new Response(null) })
  const port = probe.port
  probe.stop(true)
  return port
}

const apiPort = freePort()
const webPort = freePort()
const apiOrigin = `http://127.0.0.1:${apiPort}`
const webOrigin = `http://127.0.0.1:${webPort}`
const profile = await mkdtemp(join(tmpdir(), "galaxy-frog-configure-local-"))
const chromeBin =
  process.env.WORKSPACE_TEST_CHROME ??
  Bun.which("google-chrome") ??
  "C:/Program Files/Google/Chrome/Application/chrome.exe"

const pythonBin =
  process.platform === "win32"
    ? join(root, "backend", ".venv", "Scripts", "python.exe")
    : join(root, "backend", ".venv", "bin", "python")

const api = Bun.spawn(
  [
    pythonBin,
    "-m",
    "uvicorn",
    "tests.workspace_browser_app:app",
    "--host",
    "127.0.0.1",
    "--port",
    String(apiPort),
  ],
  {
    cwd: join(root, "backend"),
    env: {
      ...process.env,
      DATABASE_URL: databaseUrl,
      WORKSPACE_BROWSER_ACCOUNT: accountId,
      WORKSPACE_BROWSER_TOKEN: accessToken,
      WORKSPACE_BROWSER_OLLAMA: ollama.url.origin,
    },
    stdout: "inherit",
    stderr: "inherit",
  },
)

const web = Bun.spawn(
  [
    process.execPath,
    "--preload",
    join(import.meta.dir, "workspace-auth-fixture.ts"),
    "node_modules/next/dist/bin/next",
    "start",
    "-p",
    String(webPort),
    "-H",
    "127.0.0.1",
  ],
  {
    cwd: join(root, "apps", "web"),
    env: {
      ...process.env,
      FASTAPI_BASE_URL: apiOrigin,
      WORKSPACE_TEST_AUTH_UPSTREAM: authFixture.url.origin,
      WORKSPACE_WEB_ORIGIN: webOrigin,
      SUPABASE_URL: "https://workspace-fixture.test",
      SUPABASE_PUBLISHABLE_KEY: "sb_publishable_workspace_fixture",
    },
    stdout: "inherit",
    stderr: "inherit",
  },
)

const chrome = Bun.spawn(
  [
    chromeBin,
    "--headless=new",
    "--remote-debugging-port=0",
    `--user-data-dir=${profile}`,
    "--window-size=1440,960",
    "--no-first-run",
    "--disable-background-networking",
    "about:blank",
  ],
  { stdout: "ignore", stderr: "inherit" },
)

const sockets: WebSocket[] = []

async function verifyModalViewport(tab: Awaited<ReturnType<typeof openWorkspaceTab>>, width: number, height: number) {
  await tab.command("Emulation.setDeviceMetricsOverride", {
    width,
    height,
    deviceScaleFactor: 1,
    mobile: width < 640,
  })
  const metrics = await tab.evaluate(`(() => {
    const popup = document.querySelector('[role="dialog"]');
    const rect = popup.getBoundingClientRect();
    const apply = Array.from(popup.querySelectorAll('button')).find(b => b.textContent.trim() === 'Apply');
    const applyRect = apply.getBoundingClientRect();
    return {
      overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      fitsHeight: rect.bottom <= window.innerHeight + 1 && rect.top >= -1,
      fitsWidth: rect.right <= window.innerWidth + 1 && rect.left >= -1,
      applyVisible: applyRect.bottom <= window.innerHeight + 1 && applyRect.height >= 32,
      sliders: popup.querySelectorAll('input[type="range"]').length,
    };
  })()`)
  assert.ok(metrics.overflowX <= 0, `Unexpected horizontal overflow at ${width}x${height}: ${metrics.overflowX}`)
  assert.ok(metrics.fitsHeight && metrics.fitsWidth, `Modal clipped viewport at ${width}x${height}`)
  assert.ok(metrics.applyVisible, `Apply button not reachable at ${width}x${height}`)
  assert.equal(metrics.sliders, 0)
}

try {
  await until("Backend workspace API", async () => (await fetch(`${apiOrigin}/v1/workspace/status`)).ok)
  await until("Next.js workspace UI", async () => (await fetch(`${webOrigin}/api/proxy/v1/workspace/status`)).ok)
  const debuggerPort = await until("Chrome DevTools", async () =>
    (await Bun.file(join(profile, "DevToolsActivePort")).text()).split(/\r?\n/)[0],
  )
  const debuggerOrigin = `http://127.0.0.1:${debuggerPort}`
  const tab = await openWorkspaceTab(debuggerOrigin, webOrigin, sockets)

  await tab.go("/")
  await tab.visible("Sign in to your workspace")
  assert.equal(
    await tab.evaluate(`(async () => (await fetch('/api/auth', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'email-link', email: 'creator@example.com' })
    })).status)()`),
    200,
  )
  await tab.go("/auth/callback?code=configure-local")
  await tab.visible("Start a notebook")

  // Create notebook + paste text source
  await tab.click("New notebook")
  await tab.type("#notebook-title", "Hydrology Fieldbook")
  await tab.click("Create")
  await tab.visible("Hydrology Fieldbook")

  await until("text paste controls", async () =>
    tab.evaluate(`Boolean(Array.from(document.querySelectorAll('button, summary')).find(el => el.textContent.includes('Paste text')))`),
  )
  await tab.evaluate(`(() => {
    const toggle = Array.from(document.querySelectorAll('button, summary')).find(el => el.textContent.includes('Paste text'));
    toggle.click();
  })()`)
  const pasteTitleSel = await until("paste title input selector", () =>
    tab.evaluate(`(() => {
      const inputs = Array.from(document.querySelectorAll('input:not([type="search"]):not([type="checkbox"]):not([type="radio"]):not([type="file"])'))
        .filter(el => el.checkVisibility() && el.id !== 'notebook-title');
      if (!inputs.length) return null;
      if (!inputs[0].id) inputs[0].id = 'gf-paste-title';
      return '#' + CSS.escape(inputs[0].id);
    })()`),
  )
  const pasteBodySel = await until("paste body textarea selector", () =>
    tab.evaluate(`(() => {
      const area = Array.from(document.querySelectorAll('textarea'))
        .find(el => el.checkVisibility() && !el.closest('[aria-label="Chat question"]'));
      if (!area) return null;
      if (!area.id) area.id = 'gf-paste-body';
      return '#' + CSS.escape(area.id);
    })()`),
  )
  await tab.type(pasteTitleSel, "Alpine Snowpack Note")
  await tab.type(pasteBodySel, "Alpine snowpack melted weeks earlier than historical baselines.")
  await tab.evaluate(`(() => {
    const area = document.querySelector(${JSON.stringify(pasteBodySel)});
    const form = area.closest('form');
    const submit = form.querySelector('button[type="submit"]');
    submit.click();
  })()`)
  await tab.visible("Alpine Snowpack Note")

  // Ensure a chat is selected (auto-created or via New chat)
  await until("Configure Run button visible", async () => {
    const hasBtn = await tab.evaluate(`Boolean(Array.from(document.querySelectorAll('button')).find(b => b.textContent.trim() === 'Configure Run' && b.checkVisibility()))`)
    if (hasBtn) return true
    await tab.evaluate(`(() => {
      const btn = Array.from(document.querySelectorAll('button')).find(b => b.textContent.includes('New chat') && b.checkVisibility());
      if (btn) btn.click();
    })()`)
    return false
  })
  await tab.visible("Configure Run")
  await tab.visible("Automatic · Local only")

  // Search and select pinned passage
  await tab.type('input[type="search"]', "Alpine")
  await tab.click("Search")
  await until("search result checkbox", () =>
    tab.evaluate(`Boolean(document.querySelector('ul input[type="checkbox"]'))`),
  )
  await tab.evaluate(`document.querySelector('ul input[type="checkbox"]').click()`)

  // Open Configure Run modal -> check keyboard/viewport/theme/cancel-discard/focus-return
  await tab.evaluate(`
    (() => {
      const btn = Array.from(document.querySelectorAll('button')).find(b => b.textContent.trim() === 'Configure Run');
      window.__cfgBtn = btn;
      btn.click();
    })()
  `)
  await until("Configure Run dialog", () =>
    tab.evaluate(`Boolean(document.querySelector('[role="dialog"]'))`),
  )
  await until("Configure Run modal content", () =>
    tab.evaluate(`document.querySelector('[role="dialog"]')?.textContent.includes('Execution mode')`),
  )
  const entryFocusInsideDialog = await until("focus moved inside dialog on entry", () =>
    tab.evaluate(`(() => {
      const dlg = document.querySelector('[role="dialog"]');
      return Boolean(dlg && dlg.contains(document.activeElement));
    })()`),
  )
  assert.equal(entryFocusInsideDialog, true)
  await tab.visible("Local only")
  await tab.visible("Evidence & retrieval")
  await tab.visible("controlled by server policy")

  // Verify light + dark theme workspace CSS tokens & responsive bounds at 1440, 768, 390, 320
  const startedDark = await tab.evaluate(`document.documentElement.classList.contains('dark')`)
  await tab.evaluate(`document.documentElement.classList.remove('dark')`)
  await until("modal primary color switches to workspace light teal", async () => {
    const bg = await tab.evaluate(`getComputedStyle(document.querySelector('[role="dialog"] button[type="submit"]')).backgroundColor`)
    return bg === "rgb(24, 109, 101)"
  })
  await verifyModalViewport(tab, 1440, 960)
  await verifyModalViewport(tab, 768, 900)
  await verifyModalViewport(tab, 390, 844)
  await tab.evaluate(`document.documentElement.classList.add('dark')`)
  await until("modal primary color switches to workspace dark teal", async () => {
    const bg = await tab.evaluate(`getComputedStyle(document.querySelector('[role="dialog"] button[type="submit"]')).backgroundColor`)
    return bg === "rgb(143, 209, 193)"
  })
  await verifyModalViewport(tab, 320, 640)
  await tab.evaluate(`document.documentElement.classList.toggle('dark', ${Boolean(startedDark)})`)
  await verifyModalViewport(tab, 1440, 960)

  // Verify Remember unchecked initially, evidence collapsed, disabled incompatible/excluded radios
  const initialModalChecks = await tab.evaluate(`(() => {
    const dlg = document.querySelector('[role="dialog"]');
    const rem = dlg.querySelector('input[type="checkbox"]');
    const details = dlg.querySelector('details');
    const fallback = dlg.querySelector('input[value="local_with_cloud_fallback"]');
    return {
      rememberChecked: rem.checked,
      detailsOpen: details.open,
      fallbackDisabled: fallback.disabled,
      fallbackDescribedBy: Boolean(fallback.getAttribute('aria-describedby')),
    };
  })()`)
  assert.equal(initialModalChecks.rememberChecked, false)
  assert.equal(initialModalChecks.detailsOpen, false)
  assert.equal(initialModalChecks.fallbackDisabled, true)
  assert.equal(initialModalChecks.fallbackDescribedBy, true)

  // Make un-applied edits via keyboard ArrowRight + Space, then press Escape -> edits discarded and focus restored!
  await tab.evaluate(`document.querySelector('[role="dialog"] input[value="automatic"]').focus()`)
  await tab.command("Input.dispatchKeyEvent", { type: "keyDown", key: "ArrowRight", code: "ArrowRight", windowsVirtualKeyCode: 39 })
  await tab.command("Input.dispatchKeyEvent", { type: "keyUp", key: "ArrowRight", code: "ArrowRight", windowsVirtualKeyCode: 39 })
  await until("keyboard ArrowRight switched to Manual", () =>
    tab.evaluate(`document.querySelector('[role="dialog"] input[value="manual"]')?.checked`),
  )
  await tab.evaluate(`document.querySelector('[role="dialog"] input[type="checkbox"]').click()`)
  await tab.command("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 })
  await tab.command("Input.dispatchKeyEvent", { type: "keyUp", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 })
  await until("Configure Run closed on Escape", () =>
    tab.evaluate(`!document.querySelector('[role="dialog"]')`),
  )
  const focusReturned = await tab.evaluate(`document.activeElement === window.__cfgBtn`)
  assert.equal(focusReturned, true, "Focus did not return to Configure Run button after Escape")

  // Reopen -> edits discarded, Remember still unchecked; test Cancel also discards & restores focus
  await tab.click("Configure Run")
  await until("Configure Run reopened for Cancel check", () =>
    tab.evaluate(`Boolean(document.querySelector('[role="dialog"]'))`),
  )
  await tab.evaluate(`(() => {
    const dlg = document.querySelector('[role="dialog"]');
    dlg.querySelector('input[value="manual"]').click();
    dlg.querySelector('input[type="checkbox"]').click();
  })()`)
  await tab.click("Cancel")
  await until("Configure Run closed on Cancel", () =>
    tab.evaluate(`!document.querySelector('[role="dialog"]')`),
  )
  assert.equal(
    await tab.evaluate(`document.activeElement === window.__cfgBtn`),
    true,
    "Focus did not return to Configure Run button after Cancel",
  )

  // Reopen -> edits discarded, Remember still unchecked; switch to Manual + Apply with Remember OFF
  await tab.click("Configure Run")
  await until("Configure Run reopened", () =>
    tab.evaluate(`Boolean(document.querySelector('[role="dialog"]'))`),
  )
  const reopenedState = await tab.evaluate(`(() => {
    const dlg = document.querySelector('[role="dialog"]');
    return {
      autoChecked: dlg.querySelector('input[value="automatic"]').checked,
      rememberChecked: dlg.querySelector('input[type="checkbox"]').checked,
    };
  })()`)
  assert.equal(reopenedState.autoChecked, true)
  assert.equal(reopenedState.rememberChecked, false)

  await tab.evaluate(`(() => {
    const dlg = document.querySelector('[role="dialog"]');
    dlg.querySelector('input[value="manual"]').click();
  })()`)
  await until("Manual target list visible", () =>
    tab.evaluate(`document.querySelector('[role="dialog"]').innerText.includes('bge-m3:latest')`),
  )
  const candidateStates = await tab.evaluate(`(() => {
    const dlg = document.querySelector('[role="dialog"]');
    const bge = dlg.querySelector('input[value="ollama::bge-m3:latest"]');
    const gem = dlg.querySelector('input[value^="gemini::"]');
    const local = dlg.querySelector('input[value="ollama::fixture-local:4b"]');
    return {
      bgeDisabled: bge.disabled,
      gemDisabled: gem.disabled,
      localChecked: local.checked,
      localDisabled: local.disabled,
    };
  })()`)
  assert.equal(candidateStates.bgeDisabled, true)
  assert.equal(candidateStates.gemDisabled, true)
  assert.equal(candidateStates.localDisabled, false)
  assert.equal(candidateStates.localChecked, true)

  await tab.click("Apply")
  await until("Configure Run closed after Apply", () =>
    tab.evaluate(`!document.querySelector('[role="dialog"]')`),
  )
  await tab.visible("Manual · Ollama · fixture-local:4b")
  await tab.visible("Next question only")

  // Reload page -> one-off pending override recovers!
  await tab.go("/")
  await tab.visible("Hydrology Fieldbook")
  await tab.visible("Next question only")
  await tab.visible("Manual · Ollama · fixture-local:4b")

  // Pin passage again, submit question -> saved turn uses Manual, next question reverts to Automatic!
  await tab.type('input[type="search"]', "Alpine")
  await tab.click("Search")
  await until("search checkbox after reload", () =>
    tab.evaluate(`Boolean(document.querySelector('ul input[type="checkbox"]'))`),
  )
  await tab.evaluate(`document.querySelector('ul input[type="checkbox"]').click()`)
  await tab.type('[aria-label="Chat question"] textarea', "When did snowpack melt?")
  await tab.click("Send")
  // tests.workspace_browser_app intentionally drops the very first 202 acknowledgement once;
  // reload the full page BEFORE clicking Check submission to verify sessionStorage preserves execution & pending_settings_revision!
  await tab.visible("Check submission")
  await tab.command("Page.reload")
  await tab.visible("Check submission")
  await tab.click("Check submission")
  await tab.visible("Saved answer · fixture-local:4b")
  await tab.visible("Execution: Manual · fixture-local:4b")
  const clearedAfterSend = await until("Next question only cleared after Send confirmation", () =>
    tab.evaluate(`!document.body.innerText.includes('Next question only')`),
  )
  assert.equal(clearedAfterSend, true)
  await tab.visible("Automatic · Local only")

  // Test offline Apply -> reload recovery -> online reconnect auto-sync to server
  await tab.click("Configure Run")
  await until("dialog for offline Apply", () => tab.evaluate(`Boolean(document.querySelector('[role="dialog"]'))`))
  await tab.evaluate(`document.querySelector('[role="dialog"] input[value="manual"]').click()`)
  await tab.command("Network.enable")
  const conn = { latency: 0, downloadThroughput: -1, uploadThroughput: -1 }
  await tab.command("Network.emulateNetworkConditions", { ...conn, offline: true })
  await tab.click("Apply")
  await until("dialog closed offline", () => tab.evaluate(`!document.querySelector('[role="dialog"]')`))
  await tab.visible("Manual · Ollama · fixture-local:4b")
  await tab.visible("Next question only")
  await tab.command("Network.emulateNetworkConditions", { ...conn, offline: false })
  await tab.command("Page.reload")
  await tab.visible("Manual · Ollama · fixture-local:4b")
  await tab.visible("Next question only")
  // Verify reconnect auto-sync wrote pending_settings back to PostgreSQL cleanly
  await until("reconnect auto-sync saved pending_settings on server", async () => {
    const nbs = (await (await fetch(`${apiOrigin}/v1/workspace/notebooks`, {
      headers: { Authorization: `Bearer ${accessToken}` },
    })).json()).notebooks
    const cs = (await (await fetch(`${apiOrigin}/v1/workspace/notebooks/${nbs[0].notebook_id}/chats`, {
      headers: { Authorization: `Bearer ${accessToken}` },
    })).json()).chats
    const detail = await (await fetch(`${apiOrigin}/v1/workspace/notebooks/${nbs[0].notebook_id}/chats/${cs[0].chat_id}`, {
      headers: { Authorization: `Bearer ${accessToken}` },
    })).json()
    return detail.pending_settings?.execution?.mode === "manual"
  })

  // Test real unreachable Ollama -> composer blocks Send & modal explains why + blocks invalid Apply
  ollamaTagsStatus = 503
  await tab.command("Page.reload")
  await tab.visible("Local Ollama service is unreachable.")
  await tab.visible("Unavailable")
  await tab.type('input[type="search"]', "Alpine")
  await tab.click("Search")
  await until("search checkbox during unreachable check", () =>
    tab.evaluate(`Boolean(document.querySelector('ul input[type="checkbox"]'))`),
  )
  await tab.evaluate(`document.querySelector('ul input[type="checkbox"]').click()`)
  await tab.type('[aria-label="Chat question"] textarea', "Blocked while Ollama down")
  const sendDisabledWhenUnavailable = await tab.evaluate(`Array.from(document.querySelectorAll('button')).find(b => b.textContent.trim() === 'Send')?.disabled`)
  assert.equal(sendDisabledWhenUnavailable, true, "Send must be disabled when execution status is unavailable")
  await tab.click("Configure Run")
  await until("dialog shows unreachable guidance", () =>
    tab.evaluate(`document.querySelector('[role="dialog"]')?.innerText.includes('Local Ollama service is unreachable.')`),
  )
  const applyDisabledUnavailable = await tab.evaluate(`document.querySelector('[role="dialog"] button[type="submit"]')?.disabled`)
  assert.equal(applyDisabledUnavailable, true, "Apply must be disabled when selected Manual candidate is unavailable")

  // Test revision mismatch renders Incompatible & disables Apply cleanly
  ollamaTagsStatus = 200
  ollamaTagsRevision = "stale-digest"
  await tab.click("Cancel")
  await until("dialog closed before mismatch check", () => tab.evaluate(`!document.querySelector('[role="dialog"]')`))
  await tab.click("Configure Run")
  await until("dialog shows revision mismatch guidance", () =>
    tab.evaluate(`document.querySelector('[role="dialog"]')?.innerText.includes('Incompatible') && document.querySelector('[role="dialog"] button[type="submit"]')?.disabled`),
  )
  ollamaTagsRevision = "fixture-digest"
  await tab.click("Cancel")
  await until("dialog closed after mismatch check", () => tab.evaluate(`!document.querySelector('[role="dialog"]')`))
  await tab.command("Page.reload")
  await tab.visible("Hydrology Fieldbook")
  // Clear draft from earlier blocked test so Restore question checks later stay clean
  await tab.evaluate(`(() => {
    const area = document.querySelector('[aria-label="Chat question"] textarea');
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
    setter.call(area, '');
    area.dispatchEvent(new Event('input', { bubbles: true }));
  })()`)
  await until("draft cleared before remember check", () =>
    tab.evaluate(`document.querySelector('[aria-label="Chat question"] textarea')?.value === ''`),
  )

  // Now check Remember for this chat on Chat 1 -> switch to Manual & Remember
  await tab.click("Configure Run")
  await until("dialog for remember", () => tab.evaluate(`Boolean(document.querySelector('[role="dialog"]'))`))
  await tab.evaluate(`(() => {
    const dlg = document.querySelector('[role="dialog"]');
    dlg.querySelector('input[value="manual"]').click();
    dlg.querySelector('input[type="checkbox"]').click();
  })()`)
  await tab.click("Apply")
  await until("dialog closed after remember", () => tab.evaluate(`!document.querySelector('[role="dialog"]')`))
  await tab.visible("Manual · Ollama · fixture-local:4b")

  // Reload and verify remembered preference persists on Chat 1
  await tab.go("/")
  await tab.visible("Hydrology Fieldbook")
  await tab.visible("Manual · Ollama · fixture-local:4b")

  // Create Chat 2 -> inherits account default (Automatic · Local only), isolated from Chat 1!
  await tab.evaluate(`(() => {
    const btn = Array.from(document.querySelectorAll('button')).find(b => b.textContent.includes('New chat') && b.checkVisibility());
    btn.click();
  })()`)
  await until("Chat 2 switched to Automatic · Local only", () =>
    tab.evaluate(`document.body.innerText.includes('Automatic · Local only')`),
  )

  // Test stopped turn + Restore question behavior + conflict guard
  await tab.type('input[type="search"]', "Alpine")
  await tab.click("Search")
  await until("search checkbox in Chat 2", () =>
    tab.evaluate(`Boolean(document.querySelector('ul input[type="checkbox"]'))`),
  )
  await tab.evaluate(`document.querySelector('ul input[type="checkbox"]').click()`)
  holdNextAnswer = Promise.withResolvers<void>()
  await tab.type('[aria-label="Chat question"] textarea', "Stopped question to restore")
  await tab.click("Send")
  await until("Stop button visible", () =>
    tab.evaluate(`Boolean(Array.from(document.querySelectorAll('button')).find(b => b.textContent.trim() === 'Stop'))`),
  )
  await tab.click("Stop")
  holdNextAnswer.resolve()
  holdNextAnswer = null
  await tab.visible("Run stopped")
  await tab.visible("Restore question")

  // Restoring into empty composer sets question without errors
  await tab.click("Restore question")
  const restoredText = await tab.evaluate(`document.querySelector('[aria-label="Chat question"] textarea').value`)
  assert.equal(restoredText, "Stopped question to restore")

  // Restoring when draft is non-empty warns cleanly instead of clobbering
  await tab.type('[aria-label="Chat question"] textarea', "Newer draft text")
  await tab.click("Restore question")
  await tab.visible("Your current draft is still in the editor.")

  // Simulate concurrent revision conflict in modal -> preserves edits and offers Reload latest settings
  await tab.click("Configure Run")
  await until("dialog for conflict test", () => tab.evaluate(`Boolean(document.querySelector('[role="dialog"]'))`))
  await tab.evaluate(`(() => {
    const dlg = document.querySelector('[role="dialog"]');
    dlg.querySelector('input[value="manual"]').click();
    dlg.querySelector('input[type="checkbox"]').click();
  })()`)
  // Mutate chat preferences behind the scenes on server so expected_revision=0 becomes stale
  await tab.evaluate(`(async () => {
    const chatsRes = await fetch('/api/proxy/v1/workspace/notebooks/' +
      encodeURIComponent(location.hash) /* unused */);
  })()`).catch(() => {})
  // Use direct API call against apiOrigin to bump preferences_revision
  const notebooks = (await (await fetch(`${apiOrigin}/v1/workspace/notebooks`, {
    headers: { Authorization: `Bearer ${accessToken}` },
  })).json()).notebooks
  const chats = (await (await fetch(`${apiOrigin}/v1/workspace/notebooks/${notebooks[0].notebook_id}/chats`, {
    headers: { Authorization: `Bearer ${accessToken}` },
  })).json()).chats
  const chat2 = chats.find((c: { title: string; chat_id: string }) => c.chat_id !== undefined && c.title !== 'New chat') ?? chats[0]
  // Update all chats in notebook so whichever chat is open bumps revision 0 -> 1
  for (const c of chats) {
    await fetch(`${apiOrigin}/v1/workspace/notebooks/${notebooks[0].notebook_id}/chats/${c.chat_id}/preferences`, {
      method: "PUT",
      headers: { Authorization: `Bearer ${accessToken}`, "Content-Type": "application/json" },
      body: JSON.stringify({
        execution: { mode: "automatic", automatic_policy: "local_only", manual_target: null },
        expected_revision: 0,
      }),
    })
  }
  void chat2
  await tab.click("Apply")
  await tab.visible("Reload latest settings")
  const manualStillChecked = await tab.evaluate(`document.querySelector('[role="dialog"] input[value="manual"]').checked`)
  assert.equal(manualStillChecked, true, "Conflict wiped user's pending modal edit")
  await tab.click("Reload latest settings")
  await until("alert cleared after reload", () =>
    tab.evaluate(`!document.querySelector('[role="dialog"] [role="alert"]')`),
  )
  await tab.click("Apply")
  await until("dialog applied cleanly after reload", () =>
    tab.evaluate(`!document.querySelector('[role="dialog"]')`),
  )

  assert.equal(geminiCalls, 0, "Local execution path contacted Gemini unexpectedly")
  assert.ok(ollamaTagsRequests >= 1)
  assert.ok(ollamaChatRequests >= 1)
  console.log("PASS: #33 Configure Run local execution, modal accessibility/responsive 320-1440px, remember isolation, reload recovery, conflict preservation, restore guard, and zero cloud calls")
} finally {
  holdNextAnswer?.resolve()
  for (const socket of sockets) socket.close()
  chrome.kill()
  web.kill()
  api.kill()
  ollama.stop(true)
  authFixture.stop(true)
  await Promise.race([
    Promise.allSettled([chrome.exited, web.exited, api.exited]),
    Bun.sleep(3000),
  ])
  await rm(profile, { recursive: true, force: true })
}
