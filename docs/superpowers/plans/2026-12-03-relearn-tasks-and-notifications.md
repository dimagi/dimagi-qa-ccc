# Re-learn Tasks and Notifications Screen Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Assert every Connect bell-list notification and the remaining re-learn task gaps on a real
device, inside device sessions that already exist.

**Architecture:**
- A reusable Maestro step (`shared_bell_check.yaml`) reads its parameters from Maestro `output`
  variables, so one session can call it several times.
- Real triggers stay in the workflows that produce them: the re-learn lifecycle, messaging, and LDVP.
- Notifications that no session can trigger are injected through connect-id's `/messaging/send_bulk/`
  by a small Python client, then checked in re-learn session 1.

**Tech Stack:** Python 3.10, pytest, Playwright, requests, Maestro 1.39.13 on BrowserStack App
Automate, connect-id REST API.

**Spec:** `docs/superpowers/specs/2026-12-03-relearn-tasks-and-notifications-design.md`

## Global Constraints

- **App versions:** flows must pass on app 2.65 and 2.66. Branch on what the screen shows (#131's
  convention), never on a version flag.
- **Never false-pass:** a bell check's final assertion is never `optional: true`, and the N6 check
  runs in S2 only (spec §7.1).
- **No new cold start:** no new device session anywhere.
- **Credentials:** connect-id auth is HTTP Basic with a dedicated **QA OAuth application's** client
  id and secret. Settings: `[connectid]` `url`, `qa_client_id`, `qa_client_secret`. Env vars:
  `CONNECTID_URL[_STAGING]`, `CONNECTID_QA_CLIENT_ID[_STAGING]`,
  `CONNECTID_QA_CLIENT_SECRET[_STAGING]`. Never Connect's own server secret.
- **Missing credentials:** injected checks call `skip_blocked(...)` with a reason naming the missing
  keys. Credentials that are present but rejected (any 4xx/5xx) **fail** the test.
- **Injected payloads:** `send_push: false` (stored for the list, no push to the shade). Body text is
  verbatim from spec §4, with `{opp}` filled from TASKING_HYBRID's opportunity name.
- **Polling:** staging lag is handled by polling `notification_cloud_sync`, never by a fixed sleep.
- **Process:** no `git push` and no PR without Nitin saying so at that moment. Device verification
  is judged from CI runs, prod first, then staging.
- **Tags:** ids and strings come from commcare-android tag `commcare_2.65.0` and `origin/master`
  (2.66).

**Deviation from the spec (recorded here and in Task 8's spec edit):** spec §7.2's "unread red dot"
is dropped. `ConnectActivity` swaps `action_bell`'s icon drawable (`getNotificationIcon`) without
changing its title or content description, so Maestro cannot observe it. It moves to the known gaps.

## Review Focus

1. **Empty list on a fresh sign-in for minutes (staging).** Expected: the check polls
   `notification_cloud_sync` up to its timeout and passes once the entry arrives; it fails, not
   skips, if the entry never comes. Pinned in Task 3.
2. **Opportunity names with regex metacharacters** ("Demo Opportunity_31-Jul-2026 : 18:39", or a
   future name with `(` or `.`). Expected: injected-body matches still find the entry. Pinned by a
   unit test in Task 2.
3. **Eleven injected entries plus real ones overflow the screen.** Expected: every entry is found by
   scrolling `rvNotifications`, not only the visible ones. Pinned in Task 4's flow
   (`scrollUntilVisible` per entry).
4. **Credentials present but wrong (401) on prod.** Expected: the test fails with connect-id's
   response body in the message, not a silent skip. Pinned by a unit test in Task 1.
5. **The deliver app is not yet installed when the bell entry is tapped** (fresh BrowserStack
   install). Expected: S2 downloads the app before opening the bell, so tapping N6 lands in the app.
   Pinned by the step order in Task 5.

---

### Task 1: connect-id QA client

**Files:**
- Create: `playwright_web/utils/connectid_client.py`
- Modify: `settings-sample.cfg` (add a `[connectid]` section with comments)
- Test: `playwright_web/tests/unit/test_connectid_client.py`

**Interfaces:**
- Produces:
  - `ConnectIdCredentials` (dataclass: `url: str, client_id: str, client_secret: str`)
  - `load_connectid_credentials(settings, env: str) -> ConnectIdCredentials | None`. `env` is
    `"prod"` or `"staging"`. Returns `None` when any value is missing. Reads
    `settings.get("connectid", key, env_var=...)`, with env var names per Global Constraints.
  - `send_bulk(creds: ConnectIdCredentials, messages: list[dict], timeout: int = 30) -> dict`.
    POSTs `{"messages": messages}` to `{url}/messaging/send_bulk/` with
    `auth=(client_id, client_secret)`. Raises `ConnectIdError(status, body)` on non-2xx. Raises
    `ConnectIdError` when the response's `all_success` is false.

- [ ] **Step 1: Write the failing tests**, using `unittest.mock.patch("requests.post")`:
  - `test_missing_keys_returns_none`: settings with no client secret → `None`.
  - `test_staging_reads_staging_env_vars`: `CONNECTID_QA_CLIENT_ID_STAGING` is used for
    `env="staging"`.
  - `test_send_bulk_posts_basic_auth`: the request URL ends `/messaging/send_bulk/`,
    `auth == ("id", "secret")`, and the JSON has a `messages` key.
  - `test_401_raises_with_body`: a mocked status of 401 with body `"bad creds"` →
    `ConnectIdError` whose `str()` contains `401` and `bad creds`.
  - `test_partial_failure_raises`: 200 with `{"all_success": false, ...}` → `ConnectIdError`.
- [ ] **Step 2: Run** `pytest playwright_web/tests/unit/test_connectid_client.py -v`. Expected:
  FAIL (module missing).
- [ ] **Step 3: Implement** the three interfaces above. Use `requests`, which is already a
  dependency.
- [ ] **Step 4: Run** the same command. Expected: 5 passed.
- [ ] **Step 5: Commit**: "Add connect-id QA client for notification injection".

### Task 2: Injected notification payloads and their device env

**Files:**
- Create: `test_data/notification_payloads.yaml`
- Create: `playwright_web/flows/notification_injection.py`
- Modify: `test_data/web_test_data.yaml`: add `connectid_username` under TASKING_HYBRID. Read it
  once from the Connect Workers page (`ConnectWorkersPage.fetch_username_from_payments`) or ask
  Nitin. It is the same on prod and staging if the worker is the same PersonalID.
- Test: `playwright_web/tests/unit/test_notification_injection.py`

**Interfaces:**
- Consumes: Task 1 `send_bulk`, `load_connectid_credentials`.
- Produces:
  - The YAML is keyed by N-id: `N1, N2, N3, N9, N10, N13a, N13b, N13c, N14, N15`. Each entry has
    `title`, `body` (may contain `{opp}`), `data` (dict), and `lands_on` (one of `dashboard`,
    `deliver_app`, `jobs_list`, `none`).
    - Titles, bodies and `data` keys are verbatim from spec §4.
    - N13 strings come from connect-id `payments/views.py`. Copy N13b's `confirmation_status` as
      the server sends it (`approved`, the suspected bug), so the injected row matches production.
    - N14 uses title "New credential", with a credential title of `"QA Automation Credential"`.
    - N15 uses domain `connectqa-automation`.
  - `build_messages(payloads: dict, username: str, opp_name: str, opp_uuid: str) -> list[dict]`:
    one message per payload, with `usernames=[username]`, `send_push=False`, and
    `data["opportunity_uuid"]=opp_uuid` where the payload's action is a `ccc_` opportunity action.
  - `maestro_regex(text: str) -> str`: a Java-regex-safe pattern matching the literal text anywhere
    in the element (`".*" + escaped + ".*"`).
  - `injected_bell_env(payloads: dict, opp_name: str) -> dict[str, str]`: keys
    `INJ_<ID>_TEXT` (from `maestro_regex(body)`) for every id, for the device flow.
  - `inject_for_relearn_worker(settings, env: str, hybrid: dict) -> dict[str, str]`:
    - Loads the credentials. If they are `None`, calls `skip_blocked("connect-id QA credentials
      not configured: …")`.
    - Otherwise sends the messages and returns `injected_bell_env(...)`.

- [ ] **Step 1: Write the failing tests:**
  - `test_build_messages_fills_opp_and_disables_push`: N1's body contains the given opp name, and
    every message has `send_push is False`.
  - `test_every_spec_id_present`: the YAML keys equal the ten ids listed above.
  - `test_maestro_regex_matches_metacharacters`: for `"Demo Opportunity_31-Jul-2026 : 18:39 (v2.1)"`,
    `re.fullmatch(maestro_regex(s), "prefix " + s + " suffix")` is truthy, and the pattern does not
    match the text with `.` replaced by `x`.
  - `test_injected_env_keys`: `injected_bell_env` returns exactly `INJ_N1_TEXT … INJ_N15_TEXT`
    (10 keys).
  - `test_missing_creds_skips`: patched loader returns `None` → `pytest.skip.Exception`, with
    `[BLOCKED]` in the message.
- [ ] **Step 2: Run** `pytest playwright_web/tests/unit/test_notification_injection.py -v`.
  Expected: FAIL.
- [ ] **Step 3: Write the YAML and implement the functions.**
- [ ] **Step 4: Run** the same command. Expected: 5 passed.
- [ ] **Step 5: Commit**: "Add injected notification payloads and device env builder".

### Task 3: Shared bell check, plus a flow-file guard

**Files:**
- Create: `maestro_mobile/flows/shared_bell_check.yaml`
- Create: `playwright_web/tests/unit/test_flow_files.py`

**Interfaces:**
- Produces: `shared_bell_check.yaml`, a reusable step that reads Maestro outputs set by the caller
  with `evalScript` just before `runFlow`:
  - `output.bellText`: regex for the entry's body.
  - `output.bellLandsOn`: one of `dashboard`, `deliver_app`, `jobs_list`, `messaging`, `none`,
    `stay`. `stay` means don't tap.
  - **Precondition:** a Connect screen showing `action_bell` (the opportunity list or opportunity
    home).
  - **Postcondition:**
    - for `stay` and `none`: back on the screen it started from;
    - otherwise: on the landing screen.
- Landing anchors:
  - `dashboard`: `id: connect_delivery_home_tabs`
  - `deliver_app`: text `Sync with Server` (2.65) **or** the deliver app's first module text,
    `${VISIT_MODULE}` (2.66)
  - `jobs_list`: `id: rvJobList`
  - `messaging`: take the channel-list anchor from `shared_back_to_channels.yaml`
  - `none`: `id: rvNotifications` still visible 5 s after the tap
- Steps:
  1. Tap `action_bell`, then wait for the text "Notifications".
  2. Poll the way `ldvp_rollback.yaml` does: `repeat` with `while: notVisible`, `times: 15`. Each
     round taps `notification_cloud_sync` (optional) and waits 20 s (optional).
  3. `scrollUntilVisible` the entry inside `rvNotifications`, then a hard `assertVisible` on it.
  4. Branch on the landing value using `runFlow: when: true: ${output.bellLandsOn == '...'}`.

- [ ] **Step 1: Write the failing guard test** `test_flow_files.py::test_flows_parse_and_subflows_exist`:
  - every `maestro_mobile/flows/*.yaml` parses as two YAML documents;
  - every `runFlow` file target (including nested `commands`) exists in `flows/`;
  - `shared_bell_check.yaml` exists.
- [ ] **Step 2: Run** `pytest playwright_web/tests/unit/test_flow_files.py -v`. Expected: FAIL
  (`shared_bell_check.yaml` missing).
- [ ] **Step 3: Write `shared_bell_check.yaml`** per the interface above. Add a header comment
  citing the ids (`action_bell` menu_connect.xml, `notification_cloud_sync` menu_notification.xml,
  `rvNotifications` / `tvNotification` activity and item layouts).
- [ ] **Step 4: Run** the same command. Expected: PASS. Also run the existing unit suite:
  `pytest playwright_web/tests/unit -q`. Expected: all pass.
- [ ] **Step 5: Commit**: "Add shared bell-list check step".

### Task 4: Session 1 – Send Message, injected batch, Start disabled (R1)

**Files:**
- Modify: `maestro_mobile/flows/worker_blocked_visit.yaml`
- Create: `maestro_mobile/flows/shared_bell_injected_batch.yaml`
- Modify: `playwright_web/pages/connect_opportunity_dashboard_page.py`: add
  `send_message(worker_name: str, body: str) -> None` if no existing method fills and confirms the
  Send Message form. Reuse `open_send_message`, `SEND_MESSAGE_CONFIRM_BTN`, and the OD_8 locators.
- Modify: `playwright_web/tests/test_e2e_relearn_lifecycle.py`

**Interfaces:**
- Consumes: Task 2 `inject_for_relearn_worker`; Task 3 `shared_bell_check.yaml`.
- Produces: device env keys `N11_TEXT` (the run-stamped body), `INJ_*_TEXT`, and `INJECTED`
  (`"true"` / `"false"`).

- [ ] **Step 1: Web.** In the lifecycle test, after `create_task(...)` and before session 1:
  - Send N11 with body `f"QA notification check {stamp}"` to the worker. Reuse the existing
    `blocked_visit_name` stamp.
  - Then call `inject_for_relearn_worker(settings, config.env, hybrid)`. Wrap the call so that a
    skip is caught: catch `pytest.skip.Exception`, log the `[BLOCKED]` reason, set
    `INJECTED="false"`, and carry on. This way the real-trigger checks still run. At the end of the
    test, if the injection was skipped, call `skip_blocked` with the same reason, so the report shows
    it.
  - Merge `N11_TEXT=maestro_regex(body)`, the `INJ_*` keys and `INJECTED` into `device_env`.
- [ ] **Step 2: `shared_bell_injected_batch.yaml`.**
  - Open the bell once and poll until `${INJ_N1_TEXT}` shows.
  - Then `scrollUntilVisible` + `assertVisible` for each `INJ_*_TEXT`.
  - Then tap-checks, re-opening the bell for each (via `shared_bell_check` with `evalScript`):
    - N1 → `dashboard`
    - N9 → `deliver_app`
    - N14 → `jobs_list`
    - N10 → `none`
- [ ] **Step 3: `worker_blocked_visit.yaml`.** After `shared_open_deliver_app.yaml` (the app is
  installed by then) and **before** `shared_app_menu.yaml`:
  - **R1:** when `delivery_task_card` is visible, `assertVisible: {id: cta_button, enabled: false}`.
  - Back to the opportunity list.
  - `shared_bell_check` for N11 (`bellText=${N11_TEXT}`, `bellLandsOn=none`).
  - `runFlow: when: true: ${INJECTED == 'true'}` → `shared_bell_injected_batch.yaml`.
  - Return to the opportunity; the existing steps continue unchanged.
  - This session asserts nothing about N6.
- [ ] **Step 4: Run** `pytest playwright_web/tests/unit -q`. Expected: all pass, including the flow
  guard.
- [ ] **Step 5: Commit**: "Relearn S1: check Send Message and injected notifications, Start disabled".

### Task 5: Session 2 – re-assign (R4), New Task Assigned and tap (R3), Task Completed (N7), More after completion (R2)

**Files:**
- Modify: `playwright_web/tests/test_e2e_relearn_lifecycle.py`
- Modify: `maestro_mobile/flows/worker_relearn_task.yaml`

**Interfaces:**
- Consumes: Task 3 `shared_bell_check.yaml`.
- Produces: device env keys `N6_TEXT` and `N7_TEXT`
  (`maestro_regex("You have completed the task '{task_type}'.")`).

- [ ] **Step 1: Web.** Between the blocked-visit gate assertion and session 2:
  - `tasks.goto_task_list(...)`, then `tasks.delete_tasks_for_workers([worker_name])`.
  - `tasks.create_task(task_type, worker_name, due_in_days=7)`, then
    `verify_task_row(..., status="To Do")`.
  - Add `N6_TEXT=maestro_regex("A task has been assigned to you. You must complete it before
    continuing Delivery activities.")` and `N7_TEXT` to `device_env`.
  - Remove the now-unused `COMPLETION_NOTIFICATION_BODY` env only if no flow still reads it.
- [ ] **Step 2: `worker_relearn_task.yaml`.** After `shared_open_deliver_app.yaml`:
  - **R3/R4:** go back to the opportunity list, then `shared_bell_check` with
    `bellText=${N6_TEXT}`, `bellLandsOn=deliver_app`.
  - Continue into the task module from where the tap landed. Keep `shared_app_menu.yaml` as the
    fallback when the landing is not the app menu.
- [ ] **Step 3:** Replace the optional shade wait (the swipe, the optional `extendedWaitUntil`, the
  optional `assertVisible` and the `back`) with:
  - go back to the opportunity list;
  - `shared_bell_check` with `bellText=${N7_TEXT}`, `bellLandsOn=stay`;
  - re-open the opportunity.
  - N7 is stored-only, so the bell, not the shade, is the right place.
- [ ] **Step 4: R2.** After the existing `notVisible delivery_task_card` / pending-warning checks:
  - Tap the "More" tab (`childOf: id: connect_delivery_home_tabs`).
  - Assert `id: delivery_tasks_empty` is visible, with text
    `"No pending tasks available at the moment.*"`.
  - `assertNotVisible: {id: tab_badge}`.
  - Tap "Dashboard", then `assertVisible: {id: cta_button, enabled: true}`.
  - Then the existing visit #2 steps.
- [ ] **Step 5: Run** `pytest playwright_web/tests/unit -q`. Expected: all pass.
- [ ] **Step 6: Commit**: "Relearn S2: re-assign notice, Task Completed on the bell, More empty after completion".

### Task 6: New Channel on the bell (N12, prod only)

**Files:**
- Modify: `maestro_mobile/flows/messaging_channel_created.yaml`

- [ ] **Step 1:** After the existing shade assertions and `back`:
  - Go to the opportunity list (`rvJobList`).
  - `shared_bell_check` with `bellText=".*A new messaging channel is available from.*"` and
    `bellLandsOn=messaging`.
  - Keep the existing shade check.
- [ ] **Step 2: Run** `pytest playwright_web/tests/unit -q`. Expected: all pass.
- [ ] **Step 3: Commit**: "Messaging: check New Channel on the bell list".

### Task 7: CI wiring

**Files:**
- Modify: the `.github/workflows/*.yml` jobs that run `test_e2e_relearn_lifecycle`. Find them with
  `grep -l relearn .github/workflows/*.yml`.

- [ ] **Step 1:** Pass `CONNECTID_URL`, `CONNECTID_QA_CLIENT_ID`, `CONNECTID_QA_CLIENT_SECRET` and
  their `_STAGING` variants from secrets into the env of those jobs, in the same block as the
  existing secrets.
- [ ] **Step 2:** Verify with
  `python -c "import yaml,glob;[yaml.safe_load(open(f)) for f in glob.glob('.github/workflows/*.yml')]"`.
  Expected: no error.
- [ ] **Step 3: Commit**: "CI: pass connect-id QA credentials to the relearn jobs".

### Task 8: Spec and plan bookkeeping, then device verification

**Files:**
- Modify: the spec's §2 and §7.2 (drop the red dot) and §9 (add it as a gap, with the reason from
  Global Constraints).

- [ ] **Step 1:** Edit the spec, then commit: "Spec: unread dot is not observable, move to gaps".
- [ ] **Step 2:** Ask Nitin for permission to push the branch and open a draft PR (base: #131's
  branch until it merges, then `main`). **Do not push without an explicit yes.**
- [ ] **Step 3:** On his yes, dispatch the relearn lifecycle job on the branch for **prod**, then
  **staging**. Expected:
  - `test_e2e_relearn_lifecycle` passes on both.
  - If the credentials are not configured yet, it reports the `[BLOCKED]` reason, and every
    real-trigger check (N6, N7, N11, R1-R4) has still passed.
- [ ] **Step 4:** On any failure, send the BrowserStack screenshot with a one-line statement of the
  failed step, fix, and re-dispatch.

### Task 9: LDVP assessment notices (N8) – follow-up on #80's branch

**Files (in worktree `C:\dqccc-2670`, branch `feature/ccct-2670`):**
- Modify: `maestro_mobile/flows/ldvp_assess_fail.yaml`, `ldvp_assess_pass.yaml`,
  `ldvp_deliver.yaml`
- Modify: `playwright_web/tests/test_e2e_ldvp.py` (env only)

- [ ] **Step 1:**
  - Copy `shared_bell_check.yaml` onto this branch, or cherry-pick Task 3's commit.
  - Add env `N8_TEXT=maestro_regex("Assessment for opportunity '{opp}' scored, check your status")`.
    Inline the escape here if Task 2's helper isn't on this branch.
- [ ] **Step 2:** Fail score:
  - At the end of `ldvp_assess_fail.yaml`, mirror `CHECK_PAYMENT_PUSH`: if the entry is already on
    the bell, check it here (`bellLandsOn=dashboard`) and set `output.n8FailSeen`.
  - Otherwise `ldvp_assess_pass.yaml` checks it first thing after sign-in.
  - Do the same for the pass score, with `ldvp_deliver.yaml` as the fallback session.
  - **Whichever session checks, the assertion is hard.** The test passes a flag telling the next
    flow whether the previous session saw it.
- [ ] **Step 3:** `pytest playwright_web/tests/unit -q`. Expected: pass.
- [ ] **Step 4: Commit:** "LDVP: assessment-scored notice on the bell list". Verification follows
  #80's own CI dispatch (include_ldvp), on Nitin's say-so.

### Task 10: Test plans and master plan

- [ ] **Step 1:** Add R1-R4 to `Tasking_Workflow_Automation_Test_Plan.xlsx`, with the
  `Automation Target` pointing at `test_e2e_relearn_lifecycle`.
- [ ] **Step 2:** Once Task 8 is green, run the `update-master-plan` skill for the Connect mobile
  MTP:
  - Notifications_03, 06, 07, 10, 12, 13, 14, 15 and TC_47: automated.
  - Notifications_11 (red dot) and _18: stay manual, with the reasons.
