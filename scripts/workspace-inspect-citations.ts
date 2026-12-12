import assert from "node:assert/strict"
import { mkdtemp, rm } from "node:fs/promises"
import { tmpdir } from "node:os"
import { basename, dirname, join, resolve } from "node:path"

import { openWorkspaceTab, until } from "./workspace-browser-test"

if (!process.env.DATABASE_URL || !["localhost", "127.0.0.1", "[::1]"].includes(new URL(process.env.DATABASE_URL).hostname)) {
  throw new Error("Set DATABASE_URL to a migrated disposable loopback PostgreSQL database.")
}

const root = join(import.meta.dir, "..")
const account = crypto.randomUUID()
const encode = (value: unknown) => Buffer.from(JSON.stringify(value)).toString("base64url")
const token = `${encode({ alg: "HS256", typ: "JWT" })}.${encode({ sub: account, exp: Math.floor(Date.now() / 1_000) + 3600 })}.fixture`
const model = "fixture-local:4b"
const quote = "Ice flows downhill."
const exactExcerpt = `${quote} ${"a".repeat(1_200 - quote.length - 1)}`
const unusedTail = "This part is outside the sent excerpt."
const answerText = "Ice moves downhill under its own weight. " + "Detailed glacier notes. ".repeat(35)
let emptyAnswerMode = false

const provider = Bun.serve({
  hostname: "127.0.0.1",
  port: 0,
  async fetch(request) {
    const { pathname } = new URL(request.url)
    if (pathname === "/auth/v1/otp") return Response.json({})
    if (pathname === "/auth/v1/token") {
      const body = await request.json()
      assert.ok(body.code_verifier && body.auth_code === "inspect-citations")
      return Response.json({
        access_token: token,
        refresh_token: "fixture-refresh",
        token_type: "bearer",
        expires_in: 3600,
        expires_at: Math.floor(Date.now() / 1_000) + 3600,
        user: {
          id: account,
          email: "owner@example.com",
          role: "authenticated",
          aud: "authenticated",
          created_at: "2026-11-24T00:00:00Z",
          app_metadata: {},
          user_metadata: {},
        },
      })
    }
    if (pathname === "/api/tags") return Response.json({ models: [{ model, digest: "fixture-digest" }] })
    if (pathname === "/api/generate") {
      return Response.json({
        model,
        done: true,
        response: JSON.stringify({
          blocks: emptyAnswerMode ? [] : [{ text: answerText, citations: [{ reference: "E1", quote }] }],
        }),
      })
    }
    return new Response(null, { status: 404 })
  },
})

function reservePort() {
  const reservation = Bun.serve({ hostname: "127.0.0.1", port: 0, fetch: () => new Response(null) })
  const port = reservation.port
  reservation.stop(true)
  return port
}

const apiPort = reservePort()
const webPort = reservePort()
const apiOrigin = `http://127.0.0.1:${apiPort}`
const origin = `http://127.0.0.1:${webPort}`
const profile = await mkdtemp(join(tmpdir(), "galaxy-frog-inspect-test-"))
const browserBin = process.env.WORKSPACE_TEST_CHROME ?? Bun.which("google-chrome")
  ?? "C:/Program Files/Google/Chrome/Application/chrome.exe"
const python = process.platform === "win32"
  ? join(root, "backend", ".venv", "Scripts", "python.exe")
  : join(root, "backend", ".venv", "bin", "python")

const backend = Bun.spawn([
  python, "-m", "uvicorn", "tests.workspace_browser_app:app", "--port", String(apiPort), "--no-access-log",
], {
  cwd: join(root, "backend"),
  env: {
    ...process.env,
    WORKSPACE_BROWSER_ACCOUNT: account,
    WORKSPACE_BROWSER_TOKEN: token,
    WORKSPACE_BROWSER_OLLAMA: provider.url.origin,
  },
  stdout: "inherit",
  stderr: "inherit",
})

const web = Bun.spawn([
  process.execPath,
  "--preload",
  join(import.meta.dir, "workspace-auth-fixture.ts"),
  "node_modules/next/dist/bin/next",
  "start",
  "-p",
  String(webPort),
  "-H",
  "127.0.0.1",
], {
  cwd: join(root, "apps", "web"),
  env: {
    ...process.env,
    FASTAPI_BASE_URL: apiOrigin,
    WORKSPACE_TEST_AUTH_UPSTREAM: provider.url.origin,
    WORKSPACE_WEB_ORIGIN: origin,
    SUPABASE_URL: "https://workspace-fixture.test",
    SUPABASE_PUBLISHABLE_KEY: "sb_publishable_workspace_fixture",
  },
  stdout: "inherit",
  stderr: "inherit",
})

const chrome = Bun.spawn([
  browserBin,
  "--headless=new",
  "--remote-debugging-port=0",
  `--user-data-dir=${profile}`,
  "--window-size=1440,960",
  "--no-first-run",
  "--disable-background-networking",
  "about:blank",
], { stderr: "inherit" })

const sockets: WebSocket[] = []

async function api(path: string, body?: object, method?: string) {
  const response = await fetch(`${apiOrigin}/v1/workspace/notebooks${path}`, {
    method: method ?? (body ? "POST" : "GET"),
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  })
  assert.ok(response.ok, `${path} returned ${response.status}`)
  const text = await response.text()
  return text ? JSON.parse(text) : null
}

async function pressKey(tab: Awaited<ReturnType<typeof openWorkspaceTab>>, key: string, code: string, windowsVirtualKeyCode: number) {
  await tab.command("Input.dispatchKeyEvent", {
    type: "rawKeyDown",
    key,
    code,
    windowsVirtualKeyCode,
    nativeVirtualKeyCode: windowsVirtualKeyCode,
  })
  if (key === "Enter" || key === " ") {
    await tab.command("Input.dispatchKeyEvent", {
      type: "char",
      key,
      code,
      text: key === "Enter" ? "\r" : " ",
      unmodifiedText: key === "Enter" ? "\r" : " ",
      windowsVirtualKeyCode,
      nativeVirtualKeyCode: windowsVirtualKeyCode,
    })
  }
  await tab.command("Input.dispatchKeyEvent", {
    type: "keyUp",
    key,
    code,
    windowsVirtualKeyCode,
    nativeVirtualKeyCode: windowsVirtualKeyCode,
  })
}

async function assertVisibleFocus(tab: Awaited<ReturnType<typeof openWorkspaceTab>>, description: string) {
  const style = await tab.evaluate(`(() => {
    const el = document.activeElement;
    if (!el || el === document.body) return null;
    const cs = getComputedStyle(el);
    return {
      tag: el.tagName,
      id: el.id,
      focusVisible: el.matches(':focus-visible'),
      outlineStyle: cs.outlineStyle,
      outlineWidth: cs.outlineWidth,
      boxShadow: cs.boxShadow,
    };
  })()`)
  assert.ok(style, `${description}: missing activeElement`)
  assert.equal(style.focusVisible, true, `${description}: expected :focus-visible on ${style.tag}#${style.id}`)
  const hasOutline = style.outlineStyle !== "none" && style.outlineWidth !== "0px"
  const hasRing = Boolean(style.boxShadow && style.boxShadow !== "none")
  assert.ok(hasOutline || hasRing, `${description}: no visible outline or focus ring on ${style.tag}#${style.id} (${JSON.stringify(style)})`)
}

function interceptStatus(
  socket: WebSocket,
  tab: Awaited<ReturnType<typeof openWorkspaceTab>>,
  urlPattern: string,
  status: number,
  body: object,
) {
  const encoded = Buffer.from(JSON.stringify(body)).toString("base64")
  const listener = (message: MessageEvent) => {
    const payload = JSON.parse(String(message.data))
    if (payload.method !== "Fetch.requestPaused") return
    const { requestId, request } = payload.params
    if (request.url.includes(urlPattern)) {
      void tab.command("Fetch.fulfillRequest", {
        requestId,
        responseCode: status,
        responseHeaders: [{ name: "content-type", value: "application/json" }],
        body: encoded,
      })
    } else {
      void tab.command("Fetch.continueRequest", { requestId })
    }
  }
  socket.addEventListener("message", listener)
  return {
    enable: () => tab.command("Fetch.enable", { patterns: [{ urlPattern: `*${urlPattern}*` }] }),
    dispose: async () => {
      socket.removeEventListener("message", listener)
      await tab.command("Fetch.disable")
    },
  }
}

try {
  await until("FastAPI", async () => (await fetch(`${apiOrigin}/v1/workspace/status`)).ok)
  await until("Next.js", async () => (await fetch(`${origin}/api/proxy/v1/workspace/status`)).ok)
  const port = await until("Chrome DevTools", async () => (await Bun.file(join(profile, "DevToolsActivePort")).text()).split(/\r?\n/)[0])
  const tab = await openWorkspaceTab(`http://127.0.0.1:${port}`, origin, sockets)

  const notebook = await api("", { title: "Inspect citations notebook" })
  const base = `/${notebook.notebook_id}`
  const source = await api(`${base}/text-sources`, {
    title: "Original field notes",
    format: "plain",
    text: `${exactExcerpt} ${unusedTail}`,
  })
  const chat = await api(`${base}/chats`, { chat_id: crypto.randomUUID(), title: "Citation review" })
  const otherChat = await api(`${base}/chats`, { chat_id: crypto.randomUUID(), title: "Other chat" })
  const turnPath = `${base}/chats/${chat.chat_id}/turns`
  const passage = { source_id: source.source_id, version_id: source.version_id, block_id: source.blocks[0].block_id }

  // Save draft first, burn the fixture's dropped first turn acknowledgement, then replay same submission_key.
  const firstKey = crypto.randomUUID()
  await api(`${base}/chats/${chat.chat_id}/draft`, { text: "First answer", revision: 0 }, "PUT")
  await api(turnPath, { submission_key: firstKey, question: "First answer", draft_revision: 1, passage })
  await api(turnPath, { submission_key: firstKey, question: "First answer", draft_revision: 1, passage })
  await until("first turn completes", async () => (await api(turnPath)).turns[0]?.run.status === "completed")

  // Submit 6 more tall completed turns + 1 uncited empty turn so the thread scrolls well past the viewport.
  for (let i = 2; i <= 7; i++) {
    const key = crypto.randomUUID()
    const currentChat = await api(`${base}/chats/${chat.chat_id}`)
    const draftRev = currentChat.draft.revision
    await api(`${base}/chats/${chat.chat_id}/draft`, { text: `Question ${i}`, revision: draftRev }, "PUT")
    await api(turnPath, { submission_key: key, question: `Question ${i}`, draft_revision: draftRev + 1, passage })
    await until(`turn ${i} completes`, async () => (await api(turnPath)).turns.length === i && (await api(turnPath)).turns.every((t: any) => t.run.status === "completed"))
  }

  emptyAnswerMode = true
  const uncitedKey = crypto.randomUUID()
  const preUncitedChat = await api(`${base}/chats/${chat.chat_id}`)
  await api(`${base}/chats/${chat.chat_id}/draft`, { text: "Uncited check", revision: preUncitedChat.draft.revision }, "PUT")
  await api(turnPath, { submission_key: uncitedKey, question: "Uncited check", draft_revision: preUncitedChat.draft.revision + 1, passage })
  await until("uncited turn completes", async () => (await api(turnPath)).turns[7]?.run.status === "completed")
  emptyAnswerMode = false

  // Add a replacement source with the exact same title to prove citations still inspect the pinned original version.
  const replacementText = "Replacement field notes that must never appear in the earlier citation."
  const replacement = await api(`${base}/text-sources`, {
    title: "Original field notes",
    format: "plain",
    text: replacementText,
  })
  assert.notEqual(replacement.version_id, source.version_id)

  const turns = (await api(turnPath)).turns
  const prunedTestTurn = turns[2]
  const targetTurn = turns[5] // 6th cited turn well below the fold on both desktop and mobile.
  const emptyTurn = turns[7]

  // Authenticate browser session.
  await tab.go("/")
  await tab.visible("Sign in to your workspace")
  assert.equal(await tab.evaluate(`(async () => (await fetch('/api/auth', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action: 'email-link', email: 'owner@example.com' }),
  })).status)()`), 200)
  await tab.go("/auth/callback?code=inspect-citations")
  await tab.visible("Inspect citations notebook")
  await tab.go(`/?notebook=${notebook.notebook_id}&chat=${chat.chat_id}`)
  await tab.visible("Citation review")
  await tab.visible(answerText.slice(0, 40))
  // Ensure explicit light mode before running light-mode checks (headless Chrome may inherit OS dark preference).
  if (await tab.evaluate("document.documentElement.classList.contains('dark')")) {
    await tab.evaluate(`document.querySelector('button[aria-label="Toggle color theme"]')?.click()`)
    await until("light theme active", () => tab.evaluate("!document.documentElement.classList.contains('dark')"))
  }

  // Verify keyboard-only toggle (collapsed -> Enter -> Space -> Enter), reading position, visible focus, and Focus/Escape return on desktop (Notebook layout).
  const sourcesButtonSelector = `#sources-btn-${targetTurn.turn_id}`
  const sourcesCiteSelector = `#sources-${targetTurn.turn_id}-cite-0`
  await tab.command("Page.bringToFront")
  await tab.visible(targetTurn.question)
  await tab.evaluate(`(() => {
    const button = document.querySelector(${JSON.stringify(sourcesButtonSelector)});
    button.scrollIntoView({ block: 'center' });
    button.focus({ preventScroll: true });
  })()`)
  await until("desktop scroll offset before open", () => tab.evaluate("window.scrollY > 150"))
  const desktopScrollBefore = await tab.evaluate("window.scrollY")
  assert.equal(await tab.evaluate(`document.activeElement?.id`), `sources-btn-${targetTurn.turn_id}`)
  assert.equal(await tab.evaluate(`document.querySelector(${JSON.stringify(sourcesButtonSelector)})?.getAttribute('aria-expanded')`), "false")
  assert.equal(await tab.evaluate(`document.querySelector(${JSON.stringify(sourcesButtonSelector)})?.hasAttribute('aria-controls')`), false)
  // Trigger keyboard modality check on Sources button in light mode, open with Enter, close with Space, and re-open with Enter.
  await pressKey(tab, "Shift", "ShiftLeft", 16)
  await assertVisibleFocus(tab, "light-mode Sources button")
  await pressKey(tab, "Enter", "Enter", 13)
  await until("Sources disclosure opens", () => tab.evaluate(`
    (() => {
      const btn = document.querySelector(${JSON.stringify(sourcesButtonSelector)});
      return btn?.getAttribute('aria-expanded') === 'true' && btn?.getAttribute('aria-controls') === ${JSON.stringify(`sources-panel-${targetTurn.turn_id}`)};
    })()
  `))
  await pressKey(tab, " ", "Space", 32)
  await until("Sources disclosure collapses on Space", () => tab.evaluate(`
    (() => {
      const btn = document.querySelector(${JSON.stringify(sourcesButtonSelector)});
      return btn?.getAttribute('aria-expanded') === 'false' && !btn?.hasAttribute('aria-controls');
    })()
  `))
  await pressKey(tab, "Enter", "Enter", 13)
  await until("Cited sources list renders", () =>
    tab.evaluate(`Boolean(document.querySelector('#sources-panel-${targetTurn.turn_id} [aria-label="Cited sources"]'))`))
  await tab.evaluate(`document.querySelector(${JSON.stringify(sourcesCiteSelector)}).focus({ preventScroll: true })`)
  await assertVisibleFocus(tab, "light-mode cited source item")
  await pressKey(tab, "Enter", "Enter", 13)
  await until("pinned original version excerpt renders in inspector", () =>
    tab.evaluate(`document.querySelector('mark')?.textContent === ${JSON.stringify(exactExcerpt)} && !document.body.innerText.includes(${JSON.stringify(replacementText)}) && document.body.innerText.includes('Inspecting · Original field notes') && document.body.innerText.includes('Characters 0–1200')`))
  await until("focus moves inside inspector heading", () =>
    tab.evaluate(`document.activeElement?.tagName === 'H2' && Boolean(document.activeElement.closest('#workspace-sources'))`))
  await assertVisibleFocus(tab, "light-mode inspector heading")
  await tab.visible("Return to answer")
  await pressKey(tab, "Escape", "Escape", 27)
  await until("Escape restores desktop reading position and invoking focus", () =>
    tab.evaluate(`document.activeElement?.id === ${JSON.stringify(`sources-${targetTurn.turn_id}-cite-0`)} && Math.abs(window.scrollY - ${desktopScrollBefore}) < 4`))

  // Also verify direct inline citation activation and keyboard/click focus return cleanly.
  const inlineCiteSelector = `#turn-${targetTurn.turn_id}-block-0-cite-0`
  await tab.evaluate(`(() => {
    const inlineBtn = document.querySelector(${JSON.stringify(inlineCiteSelector)});
    inlineBtn.scrollIntoView({ block: 'center' });
    inlineBtn.focus({ preventScroll: true });
  })()`)
  const inlineScrollBefore = await tab.evaluate("window.scrollY")
  await pressKey(tab, "Enter", "Enter", 13)
  await until("inline citation focuses inspector", () =>
    tab.evaluate(`document.activeElement?.tagName === 'H2' && Boolean(document.activeElement.closest('#workspace-sources'))`))
  await pressKey(tab, "Shift", "ShiftLeft", 16)
  await tab.evaluate(`Array.from(document.querySelectorAll('button')).find(b => b.textContent?.trim() === 'Return to answer')?.focus({ preventScroll: true })`)
  await assertVisibleFocus(tab, "light-mode Return to answer button")
  await pressKey(tab, "Enter", "Enter", 13)
  await until("Return to answer focuses invoking inline citation", () =>
    tab.evaluate(`document.activeElement?.id === ${JSON.stringify(`turn-${targetTurn.turn_id}-block-0-cite-0`)} && Math.abs(window.scrollY - ${inlineScrollBefore}) < 4`))

  // Toggle real dark theme and verify inspector remains usable and focus-visible in dark mode.
  await tab.evaluate(`document.querySelector('button[aria-label="Toggle color theme"]')?.click()`)
  await until("dark theme active", () => tab.evaluate("document.documentElement.classList.contains('dark')"))

  // Verify Focus layout, dark-mode focus visibility, scroll preservation, and empty uncited turn inspection + Escape/Return.
  await tab.click("Focus")
  const emptySourcesId = `sources-btn-${emptyTurn.turn_id}`
  const emptyExaminedId = `sources-${emptyTurn.turn_id}-examined`
  await tab.evaluate(`document.querySelector(${JSON.stringify(`#${emptySourcesId}`)}).click()`)
  await tab.visible("No citations in this answer.")
  await tab.evaluate(`(() => {
    const examined = document.querySelector(${JSON.stringify(`#${emptyExaminedId}`)});
    examined.scrollIntoView({ block: 'center' });
    examined.focus({ preventScroll: true });
  })()`)
  const focusScrollBefore = await tab.evaluate("window.scrollY")
  await pressKey(tab, "Shift", "ShiftLeft", 16)
  await assertVisibleFocus(tab, "dark-mode Focus uncited action")
  await pressKey(tab, "Enter", "Enter", 13)
  await until("Focus layout opens Sources pane with Return to answer", () =>
    tab.evaluate(`document.querySelector('#workspace-sources')?.getClientRects().length > 0 && document.querySelector('mark')?.textContent === ${JSON.stringify(exactExcerpt)}`))
  await until("dark-mode inspector heading holds focus", () =>
    tab.evaluate(`document.activeElement?.tagName === 'H2' && Boolean(document.activeElement.closest('#workspace-sources'))`))
  await assertVisibleFocus(tab, "dark-mode inspector heading")
  await pressKey(tab, "Escape", "Escape", 27)
  await until("Focus layout Escape restores scroll and focus", () =>
    tab.evaluate(`document.activeElement?.id === ${JSON.stringify(emptyExaminedId)} && Math.abs(window.scrollY - ${focusScrollBefore}) < 4`))
  await pressKey(tab, "Enter", "Enter", 13)
  await until("Focus layout re-opens inspector for Return button", () =>
    tab.evaluate(`document.querySelector('#workspace-sources')?.getClientRects().length > 0 && document.querySelector('mark')?.textContent === ${JSON.stringify(exactExcerpt)}`))
  await tab.click("Return to answer")
  await until("Focus layout returns to answer action", () =>
    tab.evaluate(`document.activeElement?.id === ${JSON.stringify(emptyExaminedId)} && Math.abs(window.scrollY - ${focusScrollBefore}) < 4`))
  await tab.click("Notebook")

  // Verify mobile (390px and 320px) keyboard open/Escape/Return, reading position, focus return, and no horizontal overflow.
  for (const width of [390, 320]) {
    await tab.command("Emulation.setDeviceMetricsOverride", { width, height: 844, deviceScaleFactor: 1, mobile: true })
    await tab.evaluate(`(() => {
      const btn = document.querySelector(${JSON.stringify(sourcesCiteSelector)});
      btn.scrollIntoView({ block: 'center' });
      btn.focus({ preventScroll: true });
    })()`)
    const mobileScrollBefore = await tab.evaluate("window.scrollY")
    assert.ok(mobileScrollBefore > 50)
    await pressKey(tab, "Enter", "Enter", 13)
    await until(`mobile ${width}px opens Sources inspector without overflow`, () =>
      tab.evaluate(`document.querySelector('#workspace-sources')?.getClientRects().length > 0 && document.querySelector('mark')?.textContent === ${JSON.stringify(exactExcerpt)} && document.documentElement.scrollWidth <= ${width}`))
    await until(`mobile ${width}px moves focus into inspector`, () =>
      tab.evaluate(`Boolean(document.activeElement?.closest('#workspace-sources'))`))
    await pressKey(tab, "Escape", "Escape", 27)
    await until(`mobile ${width}px Escape restores reading position and focus`, () =>
      tab.evaluate(`document.querySelector('#workspace-content')?.getClientRects().length > 0 && document.activeElement?.id === ${JSON.stringify(`sources-${targetTurn.turn_id}-cite-0`)} && Math.abs(window.scrollY - ${mobileScrollBefore}) < 4`))
    await assertVisibleFocus(tab, `mobile ${width}px Escape restored focus`)
    await pressKey(tab, "Enter", "Enter", 13)
    await until(`mobile ${width}px re-opens Sources inspector`, () =>
      tab.evaluate(`document.querySelector('#workspace-sources')?.getClientRects().length > 0 && document.querySelector('mark')?.textContent === ${JSON.stringify(exactExcerpt)}`))
    await tab.click("Return to answer")
    await until(`mobile ${width}px Return to answer restores reading position and focus`, () =>
      tab.evaluate(`document.querySelector('#workspace-content')?.getClientRects().length > 0 && document.activeElement?.id === ${JSON.stringify(`sources-${targetTurn.turn_id}-cite-0`)} && Math.abs(window.scrollY - ${mobileScrollBefore}) < 4`))
  }
  await tab.command("Emulation.clearDeviceMetricsOverride")

  // Verify HTTP 403 on version readback (/versions/) renders "Source unavailable" with zero excerpt in DOM.
  const version403 = interceptStatus(sockets[0]!, tab, `/versions/${source.version_id}`, 403, { detail: "Forbidden" })
  await version403.enable()
  try {
    await tab.evaluate(`document.querySelector(${JSON.stringify(sourcesCiteSelector)}).focus({ preventScroll: true })`)
    await pressKey(tab, "Enter", "Enter", 13)
    await until("403 version readback renders Source unavailable with zero excerpt", () =>
      tab.evaluate(`document.querySelector('#workspace-sources')?.innerText.includes('Source unavailable') && document.querySelector('mark') === null && !document.body.innerText.includes(${JSON.stringify(exactExcerpt)})`))
    await pressKey(tab, "Escape", "Escape", 27)
    await until("Escape restores focus after 403 preview", () =>
      tab.evaluate(`document.activeElement?.id === ${JSON.stringify(`sources-${targetTurn.turn_id}-cite-0`)}`))
  } finally {
    await version403.dispose()
  }

  // Verify HTTP 403 on run inspection (/runs/) shows "Could not open the saved evidence.", clears preview/excerpt, prunes turn, and keeps focus off body.
  const run403 = interceptStatus(sockets[0]!, tab, `/runs/${prunedTestTurn.run.run_id}`, 403, { detail: "Forbidden" })
  await run403.enable()
  try {
    const prunedCite = `#turn-${prunedTestTurn.turn_id}-block-0-cite-0`
    await tab.evaluate(`(() => {
      const el = document.querySelector(${JSON.stringify(prunedCite)});
      el.scrollIntoView({ block: 'center' });
      el.focus({ preventScroll: true });
    })()`)
    await pressKey(tab, "Enter", "Enter", 13)
    await until("403 run inspection shows alert, clears preview, prunes turn, and keeps focus off body", () =>
      tab.evaluate(`document.body.innerText.includes('Could not open the saved evidence.') && document.querySelector(${JSON.stringify(`[data-turn-id="${prunedTestTurn.turn_id}"]`)}) === null && document.querySelector('mark') === null && !document.body.innerText.includes(${JSON.stringify(exactExcerpt)}) && document.activeElement !== document.body`))
    await assertVisibleFocus(tab, "403 run fallback focus")
  } finally {
    await run403.dispose()
  }

  // Verify in-place chat switch clears Return to answer banner without page reload, then switch back cleanly.
  await tab.evaluate(`(() => {
    const el = document.querySelector(${JSON.stringify(sourcesCiteSelector)});
    el.scrollIntoView({ block: 'center' });
    el.focus({ preventScroll: true });
  })()`)
  await pressKey(tab, "Enter", "Enter", 13)
  await until("preview opens before in-place chat switch", () =>
    tab.evaluate(`document.body.innerText.includes('Return to answer') && document.querySelector('mark')?.textContent === ${JSON.stringify(exactExcerpt)}`))
  await tab.evaluate(`document.querySelector('button[aria-label="Open chat"]')?.click()`)
  await until("Other chat option renders in chat picker", () =>
    tab.evaluate(`Boolean(Array.from(document.querySelectorAll('[role="option"]')).find(el => el.textContent?.includes('Other chat')))`))
  await tab.evaluate(`Array.from(document.querySelectorAll('[role="option"]')).find(el => el.textContent?.includes('Other chat')).click()`)
  await until("in-place chat switch clears Return to answer origin banner", () =>
    tab.evaluate(`document.querySelector('button[aria-label="Open chat"]')?.textContent?.includes('Other chat') && !document.body.innerText.includes('Return to answer')`))
  await tab.evaluate(`document.querySelector('button[aria-label="Open chat"]')?.click()`)
  await until("Citation review option renders in chat picker", () =>
    tab.evaluate(`Boolean(Array.from(document.querySelectorAll('[role="option"]')).find(el => el.textContent?.includes('Citation review')))`))
  await tab.evaluate(`Array.from(document.querySelectorAll('[role="option"]')).find(el => el.textContent?.includes('Citation review')).click()`)
  await until("switched back to Citation review chat cleanly", () =>
    tab.evaluate(`document.querySelector('button[aria-label="Open chat"]')?.textContent?.includes('Citation review') && Boolean(document.querySelector(${JSON.stringify(sourcesButtonSelector)}))`))
  await tab.evaluate(`document.querySelector(${JSON.stringify(sourcesButtonSelector)}).click()`)
  await until("Sources list re-expanded after chat switch", () =>
    tab.evaluate(`Boolean(document.querySelector(${JSON.stringify(sourcesCiteSelector)}))`))

  // Verify in-place mounted withdrawal without page reload: preview already open with <mark>, withdraw in DB, trigger inspect -> clears preview, shows Sources (unavailable), moves focus to live fallback.
  await tab.evaluate(`(() => {
    const el = document.querySelector(${JSON.stringify(sourcesCiteSelector)});
    el.scrollIntoView({ block: 'center' });
    el.focus({ preventScroll: true });
  })()`)
  await pressKey(tab, "Enter", "Enter", 13)
  await until("preview re-opens with Return to answer and inspector focus before in-place withdrawal", () =>
    tab.evaluate(`document.body.innerText.includes('Return to answer') && document.querySelector('mark')?.textContent === ${JSON.stringify(exactExcerpt)} && document.activeElement?.tagName === 'H2' && Boolean(document.activeElement.closest('#workspace-sources'))`))
  await tab.evaluate(`document.querySelector(${JSON.stringify(sourcesCiteSelector)}).focus({ preventScroll: true })`)
  await until("citation button holds focus before withdrawing source", () =>
    tab.evaluate(`document.activeElement?.id === ${JSON.stringify(`sources-${targetTurn.turn_id}-cite-0`)}`))
  const erased = await fetch(`${apiOrigin}/_fixture/text${base}/${source.source_id}/${source.version_id}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  })
  assert.equal(erased.status, 204)
  await pressKey(tab, "Enter", "Enter", 13)
  await until("in-place withdrawal clears excerpt and shows Sources (unavailable) with focus on live fallback", () =>
    tab.evaluate(`
      document.querySelector('mark') === null &&
      !document.querySelector(${JSON.stringify(`[data-turn-id="${targetTurn.turn_id}"]`)})?.innerText.includes(${JSON.stringify(answerText.slice(0, 30))}) &&
      !document.body.innerText.includes(${JSON.stringify(exactExcerpt)}) &&
      document.querySelector(${JSON.stringify(sourcesButtonSelector)})?.textContent?.includes('Sources (unavailable)') &&
      document.body.innerText.includes('Cited evidence is unavailable for this answer.') &&
      document.activeElement?.id === ${JSON.stringify(`sources-btn-${targetTurn.turn_id}`)}
    `))

  // Verify withdrawn state also persists across chat navigation back/forward.
  await tab.go(`/?notebook=${notebook.notebook_id}&chat=${otherChat.chat_id}`)
  await tab.visible("Other chat")
  await tab.evaluate("history.back()")
  await tab.visible("Citation review")
  await until("withdrawn state hides old excerpt after history back", () =>
    tab.evaluate(`document.querySelector('mark') === null && !document.body.innerText.includes(${JSON.stringify(answerText.slice(0, 30))})`))
  await tab.click("Sources", true)
  await tab.visible("Cited evidence is unavailable for this answer.")

  console.log("PASS: desktop Notebook/Focus (light+dark, focus-visible) and mobile 390/320 citation Sources inspection, pinned version isolation, reading position, keyboard focus return, empty state, 403 fail-closed, and in-place withdrawal recovery")
} finally {
  for (const socket of sockets) socket.close()
  for (const child of [web, chrome, backend]) child.kill()
  await Promise.all([web.exited, chrome.exited, backend.exited])
  provider.stop(true)
  const target = resolve(profile)
  assert.equal(dirname(target), resolve(tmpdir()))
  assert.ok(basename(target).startsWith("galaxy-frog-inspect-test-"))
  await rm(target, { recursive: true, force: true, maxRetries: 5 })
}
