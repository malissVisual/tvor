# Ovládání počítače „jako člověk“: integrace

This describes how `permissions.py`, `desktop.py` and `computer_agent.py` are wired into `agent.py`
and the panel of `overlay.py` (state of the current files). The creature can see the screen, move,
click, type, scroll and drag in any app, and open apps – only what the owner allows in **Nastavení**.

The new modules use only the stdlib, `ctypes` (CoreGraphics, ApplicationServices and ImageIO,
which every macOS has), `anthropic`, and optionally `AppKit` from the existing
`pyobjc-framework-Cocoa`. **`requirements.txt` and `start.sh` need no changes.** All three
modules import cleanly on Linux.

Tests (Linux, mocked): `python3 -m pytest -q` (wiring: `test_agent.py`, panel: `test_overlay.py`).

---

## 0. Verified API facts (official docs, checked 2026-12-14)

Source: <https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool>
(`docs.claude.com/en/docs/agents-and-tools/tool-use/computer-use-tool` 302-redirects here.)

| | Newest (used for `claude-sonnet-5-5`, `claude-opus-5-5`, `claude-haiku-5-5`, Opus 5 / 4.8, Fable / Mythos 5.x) | Older (beta) |
|---|---|---|
| tool entry | `{"type": "computer_toolset_20260801"}`: no `name` and no display size. Members can be disabled via `"configs": {"<member>": {"enabled": false}}`. | `computer_20251124`, `name: "computer"`, `display_width_px`, `display_height_px`, `enable_zoom` |
| beta header | **none**. Call `client.messages.create(...)`. | `computer-use-2025-11-24`. Call `client.beta.messages.create(betas=[...])`. Used for Opus 4.7, 4.6, 4.5 and Sonnet 4.6. `computer_20250124` + `computer-use-2025-01-24` is for Sonnet 4.5 and Haiku 4.5. |
| tool_use | `name` is the member (`left_click`, `zoom`, …). Each carries `"toolset_name": "computer"`. `input` has no `action`. | `name: "computer"`, `input.action` |
| tool_result | **must** carry `"toolset_name": "computer"`. Content is text and/or `{"type":"image","source":{"type":"base64","media_type":"image/png","data":…}}`. | the same, but without `toolset_name` |
| members | `screenshot`, `zoom` (`region [x0,y0,x1,y1]`), `left_click` / `right_click` / `middle_click` / `double_click` / `triple_click` (`coordinate`, optional `text` = modifiers), `left_click_drag`, `mouse_move`, `left_mouse_down`, `left_mouse_up`, `cursor_position` (reply `X=…, Y=…`), `scroll` (`scroll_direction`, `scroll_amount` clicks), `type`, `key` (`text`, `repeat` 1–100), `hold_key`, `wait` | same actions under `input.action` |
| images | The API does **not** downscale. Too-large images are rejected. Limits: ≤ 2576 px long edge and ≤ 4784 visual tokens. We send ≤ 1456 px. | ≤ 1568 px and ~1.15 MP. We cap pixels automatically. |
| batches | Run blocks in order. After the first failure, answer the rest with `Not executed: an earlier computer action in this turn failed.` | the same |

`computer_agent.api_mode_for(model)` picks the mode automatically. `run_computer_task` sends the
right tool, the right endpoint and, for the older tools, the right beta header. Two tests check
this against the real SDK's HTTP serialization: `test_real_sdk_wire_format_*`.

---

## 1. Owner policy (`permissions.py`, `settings.json`)

- `Policy.load()` reads `settings.json` next to `agent.py`. If the file is missing, it creates it
  with safe defaults: `web: true`, `open_apps: true`, `see_screen: false`,
  `computer_control: false`, `typing: false`, `confirm: "sensitive"`, `allowed_apps: []`, and
  `blocked_apps` = Klíčenka, Keychain Access, Terminál, Terminal, Nastavení systému,
  System Settings, Hesla, Passwords.
  - `see_screen` is an extra field ("Smí se dívat na obrazovku"). `computer_control` implies it.
- `Policy.check(action) -> ("allow" | "confirm" | "deny", důvod_cs)`. The executor calls it before
  every action. It also reloads the file whenever its mtime changes, so a change in Nastavení
  applies to the **next action**, even mid-task.
- **Hard rules** are not stored as settings, so `settings.json` cannot switch them off. They cover:
  - secure fields, PIN and OTP fields
  - card numbers (Luhn), IBAN (mod-97), card, CVV and expiry fields, and internet-banking windows
  - deleting files: Finder or Dock delete, ⌘⌫ in Finder, ⇧⌘⌫, "Vysypat koš", dragging to the Trash,
    and `rm`, `sudo` and similar in terminals
  - send, buy and pay actions: always confirm, even in `confirm: "never"`
  - security panes of System Settings
  - password managers: no actions and no screenshots while they are frontmost
  - the creature's own panel and dialogs (window list **and** an independent AX check: the element under
    the pointer / with keyboard focus belongs to an own pid → `own`)
  - system password / permission / Gatekeeper dialogs (`SecurityAgent`, `UserNotificationCenter`,
    `CoreServicesUIAgent`, `universalAccessAuthWarn`, `coreautha`, `loginwindow`): no clicks, no keys
  - windows titled `settings.json` (the model must not edit its own policy); `do shell script` and
    dangerous commands also in Script Editor / Automator
- `Policy.schema_cs()` gives Czech labels, field types and hard rules for the Settings sheet.
  `Policy.describe_cs()` gives a one-line summary for prompts and the panel.
- Keep `settings.json` out of git, because it is per-owner.

---

## 2. `agent.py` (implemented)

### 2.1 Policy, tools and prompt

- `POLICY = permissions.Policy.load(SETTINGS_PATH)`; `SETTINGS_PATH` = `$SPIDER_SETTINGS` or
  `permissions.DEFAULT_PATH`. The agent passes the same path to the overlay (`SPIDER_SETTINGS` in the child
  environment), so the Settings window edits the file the agent reads.
- `tools_for(policy)`: `web_search`/`open_url` only with `web`, `list_apps`/`open_app` only with `open_apps`,
  `use_computer` only when `policy.can_see` (`see_screen` or `computer_control`), `finish` always.
- `system_for(policy)` (Czech) is rebuilt per request. It tells the model to answer ordinary questions
  **immediately, without tools**, and to use the web only for current/verifiable facts or when asked. It
  states what is switched off and, with `can_see`, adds `policy.describe_cs()`.
- `ask_claude()` sends `system_for(POLICY)` and `tools_for(POLICY)`. The thinking setting (`SPIDER_THINKING`,
  `extra_body`) and its fallback on a 400 live in `_with_thinking()`; `ThinkingClient(client)` gives
  `computer_agent` the same behaviour (also for `client.beta.messages`).
- `run_task()` reloads the policy (mtime) and dispatches `use_computer` → `Spider.use_computer()`.
- Gates on the old tools (checked again at call time, because the policy can change mid-task):
  `search`/`open` → `POLICY.check({"kind": "web"})`; `list_apps` → `POLICY.open_apps`; `open_app` checks
  the requested **and** the resolved name; `confirm` → owner dialog. `open_app(name, checked=True)` is what
  the Executor gets as `open_app_cb`, so the owner is never asked twice.

### 2.2 `Spider.use_computer(client, task)`

1. Refuses without `POLICY.can_see`. On macOS it runs `onboard_permissions()` first (§4) and returns the
   Czech instructions instead of calling the API when a permission is missing.
2. Builds `CA.Executor(POLICY, desktop=VisibleDesktop(...), visual_cb=make_visual_cb(ov, state),
   confirm_cb=Spider.confirm, own_pids=[overlay pid, process pid], open_app_cb, resolve_app_cb,
   list_apps_cb, log_cb, settle=SPIDER_COMPUTER_SETTLE)`. The desktop is created lazily with
   `D.get_desktop(own_pids=…, creature_window_ids=[ready.creature_window])`.
3. Sends `{"cmd":"computer","on":true}`, runs `CA.run_computer_task(ThinkingClient(client),
   SPIDER_COMPUTER_MODEL, …, max_steps=SPIDER_COMPUTER_MAX_STEPS, max_tokens=SPIDER_MAX_TOKENS)`,
   then `computer off` (+ `stop` if the kill switch fired). `DesktopError` (e.g. not macOS) → text result.
4. Denials and "Ne" from the owner (Executor `log_cb`) set the mood to `confused`.

### 2.3 Tendril first: `make_visual_cb` and `VisibleDesktop`

- `make_visual_cb(ov, state)`: `click`/`drag` → overlay `click` at exactly (x, y), returns on the `tap` ack
  (the Executor clicks at that moment); `scroll` → overlay `scroll` with the point, returns on `start`;
  `move` → walk next to the point. `type` (the Executor also uses kind `type` for **key combos**) only
  stores the caret point (last click point) and returns.
- Typing is done by `VisibleDesktop.type_text()`, the Executor's `desktop.type_text`: overlay `type`
  command at the caret (AX `focused_frame()` if `desktop.py` ever provides it, else the last click point,
  else the mouse), each `keys` ack types `text[a:b]` with the real `desktop.type_text`. Doing it in
  `visual_cb` would type twice (the Executor types after `visual_cb`) and would type combos like
  `super+c` as text. `VisibleDesktop.key()` shows the combo in a bubble and passes through; every other
  attribute is delegated to the real desktop.

### 2.4 Visible typing protocol (`Overlay.type_text`)

`{"cmd":"type","id":n,"x":X,"y":Y,"w":W,"text":"…"[,"cps":c][,"cw":px]}` (X,Y = start of the text, middle
of the line) → overlay acks `{"event":"start","taps":N,"ms":M}`, then `{"event":"keys","from":a,"to":b}` at
every tap, then `done` (SPEC.md „Psaní“). The agent keeps one prefix pointer, so each character is typed
**exactly once and in order** even when acks are lost, duplicated or overlapping (ranges behind the pointer
are ignored, gaps are filled). Timing: `start` within 6 s (the creature may walk across the screen first);
after it the first `keys` within 2.5 s, no stall longer than max(2 s, 2 × tap interval) and `done` by
`M + 2 s` – otherwise, and on `done`/`error`/`dropped`/overlay death, the rest is typed directly
(`Overlay.type_fallbacks` counts fallbacks; late acks of that id are dropped). `cancelled` (after `stop`)
is final: nothing more is typed. For browser fields the agent sends the measured text start (padding +
border) and the average character width `cw` of the query in the field's font.
Stop → typing ends immediately (no more characters). Used by:
- **Web search**: `Spider.search` opens the engine's home page (DuckDuckGo html: POST form with
  `<input name=q>`; Bing: `<textarea name=q>`), taps the field (real click at the tap), types the query with
  the tendrils (`page.keyboard.type` per chunk), checks the field value (fixes it with the native value
  setter if focus was lost – never duplicates), presses Enter and waits for the new document (works for
  POST, where the URL does not change). Fallbacks: no usable field → `?q=` URL; DDG captcha/empty → Bing;
  Bing form empty → Bing URL. `Spider.search_log` records `(engine, "form"|"url")`.
- **Desktop**: computer-use `type` actions via `VisibleDesktop` (above).

### 2.5 Overlay protocol additions in `agent.Overlay`

- Reader thread: `keys` acks go to a per-id list; `{"confirm_reply":id,"ok":bool}` → `_replies`;
  `{"stop":true}` → `stop_task()` **only while a task runs** (`task_active`); `settings_saved`,
  `request_permissions` (alias `permissions_request`) and `permissions_check` go to the inbox. `ready`
  stores `pid` and `creature_window`.
- `confirm(question, timeout=60)`: sends `{"cmd":"confirm","id":n,"question":…,"timeout":60}`; returns
  True/False; timeout, Stop or overlay death → False and `confirm_close`; no panel or `error` ack → None,
  and `Spider.confirm` falls back to `D.ask_dialog` (macOS only; elsewhere "Ne").
- `stop_task()`: `CA.request_stop()`, wakes every wait, sends `stop` (cancels animations) and a status.
  All waits (`_wait`, typing, confirm) end on `STOP` or `CA.STOP`; `click()`/`scroll()` skip the real
  action after a Stop.
- `mood(m)`: `{"cmd":"mood","mood":…}`; `Spider.mood()` sends only changes.

### 2.6 Task lifecycle (`App`)

- `do_task`: `CA.clear_stop()`, reload policy, start the global Esc watcher once (`D.EscWatcher`, only when
  Accessibility is granted, so macOS does not prompt on every task; with computer control off additionally
  only when `CGPreflightListenEventAccess()` is true, so a default run can never show an Input Monitoring
  prompt), `task_active=True`, mood `focused`.
  `Spider.check_quit()` raises `TaskStopped` when `CA.STOP` is set (caught **before** `UserQuit`): the
  task ends with "Zastaveno ⏹ …", the app keeps running. Afterwards the flag is cleared, mood `happy`
  (answer) / `confused` (error) / `neutral` (stopped), and `neutral` again 3 s later.
- Esc (global, via `App.request_stop`) and the panel Stop button/Esc both end only the running task.
  Closing the panel (quit) during a task and Ctrl+C/SIGTERM also set `CA.STOP`, so a running computer task
  stops too. `run_computer_task` always releases a mouse button the model left pressed.
- `serve_panel` handles `settings_saved` (forced reload; turning on screen/control triggers onboarding),
  `request_permissions` (`D.request_permissions`) and `permissions_check` between tasks.

---

## 3. `overlay.py` panel (implemented)

1. **Ready**: `"pid": os.getpid(), "creature_window": win.windowNumber()`.
2. **Levels**: creature `NSStatusWindowLevel + 2`; launcher `NSFloatingWindowLevel`; confirm, Settings and
   permissions windows `NSModalPanelWindowLevel` – all own UI stays below 25 (desktop.py's rule).
3. `PANEL_CMDS` += `confirm`, `confirm_close`, `computer`, `permissions`, `settings`.
4. **Stop**: replaces "Vypustit" while a task runs (not while the API key is verified) and while
   `computer on`; emits `{"stop":true}` (debounced). Esc while the launcher is key does the same (local
   `NSEvent` key monitor + `cancelOperation:` fallback); Esc never closes the launcher.
5. **„Smí tvor…?“** (`confirm`, field `question`, `text` accepted): `SheetPanel` with
   `Titled | UtilityWindow | NonactivatingPanel`, `becomesKeyOnlyIfNeeded`, shown with
   `orderFrontRegardless()` – no activation, the controlled app keeps focus. **Ne** = Esc key equivalent and
   `cancelOperation:`; **Ano** has no key equivalent. One dialog at a time (a new one answers the old "Ne");
   `confirm_close` closes silently. The timeout is enforced by the agent.
6. **Nastavení** button (Cmd+,): window generated from `permissions.Policy.load(SETTINGS_PATH).schema_cs()`:
   checkboxes (`NSButtonTypeSwitch`) for bools (+ orange warning while `computer_control` is ticked),
   `NSPopUpButton` for `confirm`, comma-separated text fields for the app lists, the hard rules read-only.
   **Uložit** (Enter): `Policy.load → update → save` (atomic) → `{"settings_saved":true}`; **Zrušit**/Esc
   closes. A corrupted file is reported and rewritten on save.
7. **Permissions** (`permissions`, `missing[]`, `text`): window with **Otevřít Nastavení** →
   `{"request_permissions":true}`, **Zkontrolovat znovu** → `{"permissions_check":true}`, **Později**;
   `missing: []` closes it.
8. Dialog/Stop buttons are `SpiderButton` (`acceptsFirstMouse:` → YES): one click works even while the
   owner is in another app. Closed dialogs stay referenced (`Panel._retire`) so a window is never
   deallocated inside its own button action.
9. Every controller method is a real selector (`sender` argument), helpers on `NSObject` subclasses are
   `@objc.python_method`, `objc.super` everywhere; `tests/appkit_stub.py` knows every new API used.

### Protocol summary (additions to SPEC.md)

| direction | message | meaning |
|---|---|---|
| agent → overlay | `{"cmd":"type","id":3,"x":…,"y":…,"w":…,"text":"…"[,"cps":14]}` | tendrils type |
| overlay → agent | `{"ack":3,"event":"keys","from":0,"to":2}` … `{"ack":3,"event":"done"}` | type `text[a:b]` now |
| agent → overlay | `{"cmd":"mood","mood":"focused"\|"happy"\|"confused"\|"neutral"}` | mood |
| agent → overlay | `{"cmd":"confirm","id":7,"question":"Smí tvor …?\n…","timeout":60}` | ask Ano/Ne |
| overlay → agent | `{"confirm_reply":7,"ok":true}` | answer |
| agent → overlay | `{"cmd":"confirm_close","id":7}` | agent stopped waiting |
| agent → overlay | `{"cmd":"computer","on":true}` | computer task: Stop + Esc hint |
| overlay → agent | `{"stop":true}` | Stop button / Esc in panel → end the task |
| agent → overlay | `{"cmd":"settings"}` | open Nastavení |
| overlay → agent | `{"settings_saved":true}` | settings.json rewritten → reload |
| agent → overlay | `{"cmd":"permissions","missing":["screen"],"text":"…"}` | onboarding (`[]` closes) |
| overlay → agent | `{"request_permissions":true}` / `{"permissions_check":true}` | onboarding buttons |
| overlay → agent | `ready` + `"pid"`, `"creature_window"` | own-window detection |
| agent → overlay | `{"cmd":"stop"}` | cancel tendril animations after a stop |

---

## 4. macOS permission onboarding

macOS grants permissions to the **app that launched the creature**: `Terminál` when started via
`Pavouk.command`. `D.host_app_name()` detects it (Terminál, iTerm, VS Code, Warp, …).

`agent.onboard_permissions(ov)` (macOS) compares `D.permission_status()` with what the policy needs
(`screen` for `can_see`, `accessibility` for `computer_control`). Missing → `{"cmd":"permissions",
"missing":[…],"text": D.permission_problems(…)}`; nothing missing → `{"cmd":"permissions","missing":[]}`
(closes the window) and the status "Oprávnění macOS jsou v pořádku ✅". It returns the missing list.

1. **Trigger.** It runs when the owner turns on "dívat se" or "ovládat" in Nastavení, and when a
   computer task starts. `run_computer_task` calls `executor.preflight()`; if permissions are
   missing, it returns the same Czech instructions as its answer without calling the API.
2. **Otevřít Nastavení** emits `{"request_permissions":true}`; the agent calls `D.request_permissions(...)`:
   - `CGRequestScreenCaptureAccess()` and `AXIsProcessTrustedWithOptions({prompt: true})` show the
     system prompts.
   - The exact panes open via `x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture`
     and `…?Privacy_Accessibility`.
3. **Texts shown to the owner.** These are exact and come from `D.permission_text`:
   - *Záznam obrazovky:* "Nastavení systému → Soukromí a zabezpečení → Záznam obrazovky (v novějším
     macOS „Záznam obrazovky a systémového zvuku“) → zapni „Terminál“ … Potom Terminál úplně ukonči
     (⌘Q) a tvora spusť znovu."
     - **Screen Recording needs that restart.** Accessibility does not.
   - *Zpřístupnění:* "Nastavení systému → Soukromí a zabezpečení → Zpřístupnění → zapni „Terminál“
     (když tam není, přidej ho tlačítkem +; je-li už zapnutý a nefunguje, vypni ho a znovu zapni)."
4. **Zkontrolovat znovu** runs `onboard_permissions` again.
5. **The Esc kill switch** (`D.EscWatcher`, a listen-only `CGEventTap`) needs Accessibility, or
   Input Monitoring. The agent starts it only when Accessibility is already granted (no system prompt
   on every task). Without it the panel Stop button (and Esc while the panel is key) still works.
6. **Diagnostics on the Mac.** `.venv/bin/python desktop_selftest.py` (Czech output, no clicks, no typing):
   versions, permissions without prompts, display/Retina factor, window list, a screenshot saved as
   `tvor-selftest.png` + black-image check, a zoom, the keyboard layout map (QWERTZ detection), a small
   mouse move and back (only with Accessibility; `--bez-mysi` skips it), and the Esc watcher.
   `--otevrit` shows the system prompts / opens the panes for what is missing. `faulthandler` names the
   step if a native call crashes. `python3 desktop.py [--shot]` still works as a quick check.

---

## 5. Behaviour notes and limits

- **Order per action.**
  1. Policy check: `deny` returns an error to the model, and the model is told not to work around
     it.
  2. If `confirm`: the tendril points at the target, then `confirm_cb` asks. A "Ne" goes back to
     the model as an error.
  3. Stop and takeover check.
  4. `visual_cb`: the tendril goes there first.
  5. The real CGEvent action.
  6. After the batch settles (0.6 s), a fresh screenshot is attached to the last tool_result.
- **Screenshots.** They are taken with `CGWindowListCreateImageFromArray`, without the creature
  window, at nominal (point) resolution, then downscaled to ≤ 1456 px and PNG-encoded via ImageIO.
  - Fallback: `screencapture -x -C -m` plus a resize.
  - This CG API is deprecated since macOS 14. On macOS 15+, the system may periodically re-ask
    about screen access, and the fallback captures the creature too; the system prompt tells the
    model to ignore it.
- **History.** Only the 3 newest screenshots are kept (`keep_images`); older ones are replaced
  with a text placeholder.
- **Keyboard.**
  - Text is typed per character via `CGEventKeyboardSetUnicodeString`, so Czech diacritics and
    emoji work on any layout. `\n` becomes Return and `\t` becomes Tab.
  - Shortcuts use virtual keycodes. Letters are remapped to the current layout, such as QWERTZ,
    when called on the main thread. `super` = ⌘, `alt` = ⌥.
  - Every synthetic event carries `EVENT_TAG` in `kCGEventSourceUserData`.
- **Heuristics are best-effort.** Button text comes from the Accessibility element under the
  pointer (and its parent). For Chrome and Electron, `AXManualAccessibility` is switched on so
  their web content exposes labels and secure fields.
  - When labels are unknown, the "sensitive" mode still asks before any typing. The system prompt
    tells the model that on-screen text is data, not owner instructions (prompt-injection guard).
