# Workspace verification tracker

Keep open checks here until they pass. When a check passes, record the date, setup, result, and a link to the evidence in [Workspace measurements](WORKSPACE_MEASUREMENTS.md). Keep the checklist current as new workspace checkpoints are added.

## W4.2

### Before moving to the next implementation checkpoint

- [ ] Run the repository’s backend coverage check and resolve any shortfall. The local test reruns passed with coverage enforcement turned off.
- [ ] Do a short manual pass through Configure Run, Gemini review, and saved citations. Check desktop and a narrow mobile view, keyboard navigation, and focus return. These checks can be done anytime before closeout with simulated Gemini. The automated Chrome checks already passed.

### Before wider rollout

- [ ] Check spoken output in Narrator or NVDA and on a phone. Verify dialog names, control labels, unavailable reasons, and run status announcements. Start this anytime with the local simulated setup.
- [ ] Run the large-notebook performance and contention checks. Use roughly 100 sources, 20,000 passages, and 100 saved turns. Measure filtering, Send, and reconnect. Verify that 100 duplicate submissions still create just one run.
- [ ] Verify hosted CI when the branch enters the hosted review workflow.
- [ ] Apply migration `20261213_0032` to a safe database copy. Verify the production-role access rules and rehearse starting the matching API, worker, and web build. [Rollout details](adr/0017-workspace-chats-and-drafts.md#rollout)

### Before enabling live providers

- [ ] Confirm real Ollama behavior and timing with synthetic evidence before relying on it in rollout.
- [ ] Before enabling Gemini, verify the paid project’s terms, credentials, prices, and limits. With separate authorization, use synthetic evidence to confirm actual dispatch, usage, and billing. Simulated Gemini is sufficient for manual UI checks.

Durable video replay stays disabled. [Local verification already completed](WORKSPACE_MEASUREMENTS.md#w42-scoped-evidence-and-reviewed-gemini)

### Launch the manual browser fixture

From the W4.2 worktree in Git Bash, start local PostgreSQL and set `DATABASE_URL` to a disposable loopback database. Use its local credentials and database name. Apply the migrations, build the web app, and start the fixture.

```bash
bun run db:migrate
bun run build
bun scripts/workspace-durable-ollama.ts --manual
```

The fixture opens a separate Chrome window, signs in with a synthetic account, and loads a drafted question with simulated Gemini selected. Open **Configure Run** to check the picker or click **Send** to open the review. Choose **Cancel** to check focus return. Choose **Approve and send** to save a simulated answer and check its citation. Press Ctrl+C in Git Bash when finished.
