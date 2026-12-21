# Changelog

All notable changes to this project are documented here.

## [Unreleased]

### Fixed

- `/run`'s "local session still running" guard now reads the live Claude
  registry instead of the in-memory hook map, which could hold a stale entry
  after a session exited without firing Stop (it contradicted `/say`).
- `/sessions` numbers each session and `/continue` accepts that number instead
  of a random short id.
- `/say` selection keys sessions by pid instead of sessionId. Two terminals can
  continue the same conversation (same sessionId); only the pid distinguishes
  the processes, so picking a card no longer delivers to the wrong one.
- UserPromptSubmit hooks were racing a 10s timeout: the control client routed
  loopback through the Windows system proxy (~10s fallback) and hooks imported
  the full SDK stack via `bridge.main` (~6s). Loopback now bypasses proxies,
  hooks run through `bridge.hook` (~0.4s), and the hook timeout is 30s.

### Changed

- Question-card context allows up to 3000 chars (was 1500) and the remote-mode
  hook instruction now demands the full plan/table in `context`, not a summary.
- Remote session UX: every group has a **current session**. `/continue <task>`
  resumes it without an id (`/c` alias), `/switch <n>` changes it, `/sessions`
  lists hosted sessions (numbered, ★ = current) plus local sessions, and
  `/stop` defaults to the current session.
- `/continue <short-id> <task>`: resumes a finished bridge-hosted session
  (same conversation) so a /takeover or /run session can keep going remotely.
  Refuses while the session is still running; same-group sessions only.
- `/takeover <task>`: stops the project's idle local Claude process and resumes
  the same conversation in a bridge-hosted session, so remote commands execute
  with full permission/plan cards. Confirmation card warns that the local window
  closes; `--pid` selects among multiple sessions. `/run --continue` was not used
  (the command name is `/takeover`).
- `/say` now tells you when the target session is not idle: the reply says the
  message is queued and will be handled after the current turn (previously it
  looked delivered with no response). The reply also points at Claude Code's
  `/btw` side question for an immediate local answer.
- Remote mode owns destructive-command confirmation: `remote on` / `mode remote`
  (and the binding card's one-tap enable) switch gstack's `destructive_guard`
  off, and local mode turns it back on. The bridge's PreToolUse hook matches
  `git push --force/--delete`, `git reset --hard`, `rm -rf`, `Remove-Item
  -Recurse -Force` and similar, and asks on Feishu even in auto mode.
- `/say` with two or more running local sessions now sends a selection card
  first: each session shows its Claude Code title, status and last activity,
  numbered to match the buttons; the chosen session receives the message.
  Single-session behaviour is unchanged.
- After a project is bound, the completion card offers **开启远程模式** when the
  project has no hooks yet. One tap installs hooks, switches the global mode to
  remote, ensures serve, and tells the user to restart that project's session.
- `ask_user` gains `option_descriptions`: one line per option rendered as a
  numbered "选项说明" block (60 chars each), with matching numbered buttons or
  select options, so each choice carries its trade-off. Multi-question cards
  accept per-question `descriptions`. The remote-mode hook instruction requires
  them, and the card budget reserves room for the extra lines.

## [0.4.4] — 2026-12-19

### Fixed

- `remote on` / `ensure_serve` spawned serve with `DETACHED_PROCESS`, which
  still produced a visible console window on Windows 11; closing that window
  killed the bridge. It now uses `CREATE_NO_WINDOW` and runs fully hidden.

### Added

- `ask_user` gains a `context` argument. Question cards render it as a
  "上下文" block above the question (up to 1500 chars), so a decision made on
  the phone has the same background as the local terminal. The remote-mode
  hook instruction now requires passing it.

## [0.4.3] — 2026-12-17

### Added

- `/say <text>`: inject a message into the project's running local Claude Code
  session so it continues executing. Discovers the session through Claude Code's
  internal registry (`~/.claude/sessions/<pid>.json`) and its authenticated
  peer pipe (`peerProtocol: 1`); failures are reported, never silently replaced
  by a new session. Experimental: the protocol is undocumented and may change.

## [0.4.2] — 2026-12-17

### Changed

- `/run` states that it creates a separate bridge-hosted session: when a local
  session for the project is still running, the command asks for confirmation
  and requires `/run --force <task>`; replies now say "新会话，独立于本地窗口".
  Help text documents the boundary (remote HITL answers pending prompts but
  cannot inject new turns into a running local session).
- Session-end replies are no longer truncated. The Stop hook forwards the full
  assistant message; replies over 1500 chars are split into plain text messages
  (~3500 chars each, split at newlines). Only secrets are redacted — code is
  sent as-is (CLAUDE.md constraint updated for this exception).
- Cards keep much more context: option labels up to 100 chars (was 40),
  questions up to 2000 (was 500), multi-question titles up to 2000 (was 300),
  select options up to 100 (was 60), plans up to 3000 (was 1200). Answers are
  still mapped by index, so this only affects what the user reads.
- Truncated text now says `…（已截断，完整内容见本地会话）` instead of a bare
  marker, so the reader knows information is missing and where to find it.
- Selection toasts keep option labels up to 80 chars (was 20).

## [0.4.1] — 2026-12-17

### Added

- `feishu-bridge doctor`: readiness self-check for remote HITL (credentials,
  whitelist, group binding, serve health, previous exit, mode, hooks, MCP,
  native AskUserQuestion deny, autostart, recent send failures). Exits 1 when
  any check fails; `--json` for machine-readable output.
- Serve lifecycle telemetry (`serve-status.json`): serve records start and every
  controlled exit; a later start and `doctor` report an unclean exit (force-kill
  or crash) instead of silently losing it.

### Changed

- `remote on` warns when autostart is off so users know serve will not recover
  by itself, and points at `feishu-bridge doctor`.
- `ensure_serve` waits up to 25s (was 10s) for a cold start and returns early
  when the child process exits, instead of reporting a misleading timeout.

## [0.4.0] — 2026-12-16

### Added

- Local Claude Code session adapter: install project hooks/MCP with
  `feishu-bridge hooks install --project ...`. In `remote` mode, permissions go
  to Feishu cards, questions use `mcp__bridge__ask_user`, and progress cards are
  adaptive; in `local` mode hooks pass through and native dialogs are used.
  `feishu-bridge mode local|remote|status` switches modes; strict remote denies
  native AskUserQuestion and requires restarting/continuing the local session.
- `hook_timeout_s` config (default 1800s) and `POST /hook` loopback endpoint.
- `feishu-bridge remote on|off|toggle|status`: one command to install hooks (if
  needed), ensure serve is running, and switch local/remote mode.
- One-command installer (`install.ps1`) and interactive `feishu-bridge init`:
  app setup hints, credential verification, `.env` write, serve/setup startup,
  group binding wait, and the usage guide.

### Known limitations

- Interactive native plan approval (ExitPlanMode) cannot be intercepted before
  the local plan UI; use the MCP “approve/revise” question or a `/run` hosted
  session for remote plan review.
- A local session cannot be stopped remotely.

## [0.3.1] — 2026-12-16

### Changed

- New-user onboarding: the README now walks through Feishu app creation,
  credentials, whitelist discovery, group initialization and commands.
- An empty operator whitelist no longer blocks `serve`; it warns and rejects all
  actions until an `open_id` is added. Unauthorized messages/actions now reveal
  the sender's `open_id` so the first user can bootstrap the whitelist.
- One-command setup: `feishu-bridge setup` (and a Claude Code `/feishu-setup`
  command) starts a 15-minute setup mode. The first @bot sender is added to the
  whitelist automatically, and the first project binding completes setup. The
  process keeps serving afterwards; `setup-status` reports progress.

## [0.3.0] — 2026-12-16

### Added

- Command discovery: rich help cards (`/help`, `/help <command>`), help aliases
  (`/?`, `/菜单`, `/指令`…), and automatic help when an @bot message is not a
  recognized command. `/run` without a task shows its usage.
- Welcome + help card when the bot is added to a group (`im.chat.member.bot.added_v1`);
  unconfigured groups get setup instructions.
- In-chat onboarding: an unconfigured group gets a setup card (Card 2.0 form) that
  binds an existing project directory immediately, with no config edit or restart.
  `/bind` and `/rebind` are available, and a periodic scan catches groups where
  Feishu does not deliver `bot_added` (e.g. bot selected while creating the group).
  Stale bindings from disbanded groups are released automatically when the same
  project is bound to a new group.
- Distributable builds: wheel and sdist, version read from `bridge.__version__`,
  a CI build job that installs the wheel in a clean venv, and autostart support
  for wheel installs (no repository `bridge/` directory required).

## [0.2.0] — 2026-12-15

### Added

- Multi-question cards: one `ask_user` can ask up to 5 questions (single or multi
  select) in a single card. Questions with free text use form selects plus an input
  (no intermediate buttons, so typed text is never cleared); text and options are
  mutually exclusive (text wins); one Submit returns every answer.
- Feishu message entry (`im.message.receive_v1`) for group @bot commands:
  `/run <task>` starts a session in the chat's project, `/sessions` lists sessions
  for that chat, `/help` shows usage.
  Whitelist, chat→project routing, `message_id` de-duplication, ignored bots /
  non-text / non-@ messages, and a 4000-character task limit.
- `BRIDGE_DEBUG_EVENTS=1` logs inbound message payloads locally for kill-gate
  verification (no content is sent to Feishu).
- Adaptive progress cards: started / milestone / finished cards, with `auto`
  mode driven by local keyboard/mouse idle time and a backoff that resets on
  phone interaction; `milestones`, `interval`, and `off` modes. Progress never
  includes code or diffs. `/progress` switches mode/style and persists the
  preference across restarts; `/progress reset` returns to config defaults.
- Stop a single session from the phone: `/stop <short id>` or the Stop button on
  started/progress cards. Stopping cancels the session task, marks the record
  `stopped`, and turns its open pending cards into “stopped”. Also available as
  `POST /stop` on the loopback control server and `feishu-bridge stop-session`.
- Cards migrated to the native Feishu Card 2.0 layout: header subtitles, field
  grids, full-width buttons, and native forms. Form submits are resolved by the
  card message id. Added one retry for transient Feishu REST connection resets.
- Fixed the `ask_user` tool schema so `questions[i].allow_free_text` is
  advertised to the model; free-text questions now reliably render a dropdown +
  input.

## [0.1.0] — 2026-12-14

First usable release: Claude Code HITL over Feishu cards.

### Added

- Feishu self-built app + long-connection transport (`card.action.trigger`).
- Claude Code host via `claude-agent-sdk`; no `--resume` takeover of running sessions.
- Permission cards (allow/deny) through `can_use_tool`.
- `ask_user` cards:
  - single select;
  - multi select (toggle + submit);
  - free text (form input + submit);
  - single + text (pick + text + submit);
  - multi + text (toggle + text + submit).
- Plan review cards through `ExitPlanMode` (approve / reject, revise on reject).
- Multi-session `serve` with loopback control API (`start` / `sessions` / `stop`).
- Per-project Feishu group routing (`project root -> chat_id`).
- Local progress views: `events` and `watch`.
- Optional Windows autostart: `autostart on|off|status` (default off).
- Editable install and `feishu-bridge` console script.

### Security

- `open_id` whitelist; state config wins over a stale project `.env`.
- Loopback-only bridge and control server; control token in the state directory.
- Outbound redaction: code fences, secrets, truncation; permission cards never show file contents.
- Single-instance lock created atomically.
- Pending records are claimed atomically; event-id dedupe; restart marks stale pending expired.

### Tests

- 51 pytest tests.
- C0 callback feasibility, C1 kill-gate, C2 kill-gate records.
- KILL line: 10/10 card round-trips < 15s (avg 4.01s).
- Full regression matrix: 5 ask_user modes, permission allow/deny, plan reject/revise/approve.
- Two-group routing, multi-session, timeout, double-click and restart behavior verified.

### Notes

- Personal tool; Windows is the primary target.
- One long-connection client per Feishu app — stop C0 spike/old listeners before `serve`.
- One question per `ask_user`; multi-question cards are not implemented.
