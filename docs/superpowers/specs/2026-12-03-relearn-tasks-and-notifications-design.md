# Re-learn tasks and Notifications screen: mobile regression automation

Date: 2026-12-03 · Branch: `feature/relearn-tasks-notifications` (worktree `C:\dqccc-notifications`),
cut from PR #131's branch (`kb/connect-profile-prompt-266`). Rebase onto `main` once #131 merges.

## 1. Intent

Regression coverage for two Connect mobile areas, run against the shipped app (2.65 today, 2.66 once
#131 lands):

1. **Re-learn tasks.** A PM assigns a re-learn task on web. The worker is blocked from delivery until
   they complete it in the deliver app. Most of this is already automated (§3); this closes the gaps.
2. **The Notifications screen** (the bell, `PushNotificationActivity`). Every notification the
   servers can put on that list should be checked for its text and for where tapping it lands.

The purpose is regression: catch a release or deploy that breaks either area. That is why real
triggers are preferred wherever they are cheap. A notification can break on the server side
(no longer sent) or the app side (shown or routed wrongly), and only a real trigger catches both.

## 2. Goals, non-goals, anti-goals

**Goals**
- Every notification type listed in §4 is asserted on the bell list on a real device, with its tap
  destination checked for each distinct destination.
- The remaining re-learn task gaps (§5) are asserted.
- No new device session (cold start ~3-6 min). Every check runs inside a session that already exists.
- Runs on staging and prod, wherever the host workflow already runs.

**Non-goals**
- Learn-module (non-task) learning progress. It is a separate set of MTP gaps.
- Testing the server's scheduled jobs (07:00 inactivity reminders, 01:00 credential issuing). Those
  notifications are injected (§6), and the job logic is a recorded gap (§9).
- OCS conversation tasks. They need an OCS account for the automation user, already deferred.
- E2E-004 (an archived task type does not block). Still deferred: it needs its own device session.

**Anti-goals** (failures even if the tests "work")
- A notification check that can pass without the notification being there. That rules out
  `optional: true` on the final assertion and "any entry matches" when an older identical entry could
  satisfy it.
- Checks that consume notifications another suite's session depends on.
- Adding a cold start to any run.

## 3. What exists today (do not redo)

- **Re-learn lifecycle:** `playwright_web/tests/test_e2e_relearn_lifecycle.py`.
  - Web assigns the task, then device session 1 (`worker_blocked_visit.yaml`) submits a visit that
    gets blocked.
  - Device session 2 (`worker_relearn_task.yaml`) completes the re-learn form and checks the
    pending card/warning clears.
  - Web then verifies the task is Complete, re-assigns the same type, and deletes the leftover.
  - It runs in Connect's post-deploy CI on both environments. #131 made these flows work on 2.65 and
    2.66 (`shared_app_menu`, `shared_app_sync`, `shared_opportunity_sync`).
- **Pending-task screens:** `landing_task.yaml` (#82) asserts the Dashboard "Pending Task" card
  (chip, title, subtitle, no expiry), the More tab badge, and the More "Mandatory" list with expiry.
- **Bell-list checks:**
  - "Payment received": `ldvp_payment.yaml` (#80).
  - "Payment updated" (rollback): `ldvp_rollback.yaml` (#80), which polls `notification_cloud_sync`.
  - The bell opens and Back returns: `landing_list.yaml` TC-LND-008 (#82).
- **Shade-only checks:** "New Channel" (`messaging_channel_created.yaml`), "Task Completed"
  (`worker_relearn_task.yaml`, now `optional`), and chat messages (`messaging_push_deeplink.yaml`).
  Chat messages never appear on the bell list; that is by design.

## 4. Notification inventory (server source of truth)

Sources: commcare-connect `origin/main`, connect-id `origin/main`, commcare-android `origin/master`,
read 2026-12-03.
- Every notification is written by connect-id `utils/notification.py:send_bulk_notifications`, which
  stores a row per recipient. There is no push-only type.
- The bell list (`GET /messaging/retrieve_notifications/`) returns only rows with `received IS NULL`.
  The app then marks them received. **So each notification is handed to exactly one device sign-in,
  once.**
- The list shows `body`, not the title.

| # | Body text on the list (verbatim) | action / key | Real trigger | Tap lands on |
|---|---|---|---|---|
| N1 | "You have not completed your learning for {opp}. Please complete the learning modules to start delivering visits." | `ccc_learn_progress` | 07:00 job, learning inactive >3 days | Opp home, Dashboard |
| N2 | "You have completed your learning for {opp}. Please claim the opportunity to start delivering visits." | `ccc_learn_progress` | 07:00 job, learned but not claimed | Opp home, Dashboard |
| N3 | "You have not completed your delivery visits for {opp}. To maximise your payout complete all the required service delivery." | `ccc_delivery_progress` | 07:00 job, no visit >2 days | Opp home, Dashboard |
| N4 | "A payment is now available for {opp} Opportunity." | `ccc_payment` | payment upload | Payments tab |
| N5 | "There has been an adjustment to your earnings for {opp}." | `ccc_generic_opportunity` / `payment_rollback` | payment deleted | Payments tab |
| N6 | "A task has been assigned to you. You must complete it before continuing Delivery activities." | `ccc_generic_opportunity` / `task_assignment` | web assigns task | deliver app (`cc_app_home`) |
| N7 | "You have completed the task '{task type}'." | `ccc_generic_opportunity` / `task_completion` | task form processed (stored, **not pushed**) | deliver app |
| N8 | "Assessment for opportunity '{opp}' scored, check your status" | `ccc_generic_opportunity` / `scored_assessment` | assessment form scored | Opp home, Dashboard |
| N9 | "You have been assigned new work areas. Click here to begin." | `ccc_generic_opportunity` / `work_area_assignment` | microplanning assign | deliver app |
| N10 | "Your request to mark a work area inaccessible has been declined." | none | microplanning Deny | nothing happens |
| N11 | free text | none | Connect "Send Message" form | nothing happens |
| N12 | "A new messaging channel is available from {name}, press here to view" | `ccc_message` | channel created | messaging |
| N13a/b/c | payment phone approved / did not work / pending review (full strings in connect-id `payments/views.py`) | `ccc_payment_info_confirmation` | connect-id `validate_payment_phone_numbers` (called by payment ops) | jobs list |
| N14 | "You have been given credential '{title}'. Tap to accept it." | `ccc_credential_awarded` | 01:00 credential job | jobs list |
| N15 | "You are invited to join the CommCare project {domain}. Tap to join." | `ccc_hq_invite` | HQ `forward_hq_invite` | jobs list |

## 5. Re-learn task gaps to close

| Id | Check | Where |
|---|---|---|
| R1 | While a task is pending and the deliver app is installed, the bottom Start bar (`cta_button`) is **disabled** (`ConnectDeliveryHomeFragment.updateCtaBarEnabled`). | session 1, after the app is installed, before the task card is tapped |
| R2 | After completion: the More tab shows "No pending tasks available at the moment. We'll notify you when a new task is available.", the badge is gone, and Start is enabled again. | session 2, after the existing "card cleared" checks |
| R3 | Tapping "New Task Assigned" on the bell list opens the deliver app (MTP TC_47). | session 1 |
| R4 | Re-assigning the same task type sends a fresh N6 (MTP Notifications_15). | session 2, see §7 |

## 6. Approach

**Options considered**

- **A. Check each notification in the session right after its real trigger; inject only what no
  workflow can trigger, and check that batch in an existing session. (Chosen.)**
  Real triggers catch server and app breakage. Nothing adds a cold start. Injection is limited to
  what has no feasible real trigger in a run.
- **B. Real triggers for everything.** Rejected: the scheduled jobs and the connect-id-only paths
  have no workflow to live in, and would need extra sessions or next-day checks.
- **C. Inject everything into a dedicated notifications session.** Rejected: it never exercises a
  real trigger, so it misses server-side breakage, and it adds a cold start.

**Decided with Nitin**
- Real-trigger checks inside existing sessions for N4-N12 (the in-workflow principle).
- Injection for the leftovers: N1, N2, N3, N13a/c, N14, N15.
  - These go through connect-id `POST /messaging/send/` (bulk: `/messaging/send_bulk/`) with the
    exact production `data` payloads, authenticated with Connect's OAuth client credentials.
  - Inject them for the re-learn worker just before session 1, and check them all in that session's
    single bell visit.
- Cost estimate accepted: ~20-40 s per check, about +4-6 min across real-trigger checks and
  +2-3 min for the injected batch per run.

## 7. Design

### 7.1 Shared step: `maestro_mobile/flows/shared_bell_check.yaml`

- Opens `action_bell` and waits for the "Notifications" title.
- Taps `notification_cloud_sync` and waits for `${BELL_TEXT}`. It polls the way `ldvp_rollback.yaml`
  does, but the final assertion is never optional.
- If `${BELL_TAP}` is set, taps the entry and asserts `${BELL_LANDS_ON}`, then returns to the
  opportunity list. Otherwise it presses Back.
- Parameters arrive through the runner's env injection. Per-call `env:` on `runFlow` is unproven on
  Maestro 1.39.13 (see the tasking handoff blueprint), so flows that check several entries call it
  once per entry with the runner baking distinct keys, or inline the steps.
- **Freshness (no false passes from old copies)** *(revised after the builder check).* Every
  session is a clean install, so its list holds only the rows that were still unread when it signed
  in. Unread leftovers do exist, though: the lifecycle's closing re-assign, and J2-J4, each leave an
  unread N6. So:
  - N11 free text carries a run stamp in the body.
  - N6 (and R3's tap) is asserted in **S2**, not S1. S1 signs in first and consumes every leftover.
    The only assignment between S1 and S2 is this run's delete + re-assign (§7.2), so the N6 that S2
    sees can only be this run's.
  - S1 still drains leftovers but asserts nothing about N6.
  - N8 is checked by the dedicated LDVP worker. Each LDVP session consumes the previous scoring's
    row, so the next session sees only the new one. A leftover from an aborted earlier run could
    still satisfy it; accepted and noted.
  - Injected entries: the injection call's success response is asserted before the device session
    starts. So "never sent" fails on web, and a leftover cannot hide a missing injection.

### 7.2 Placement

| Session (env) | New web steps before it | Bell / screen checks added |
|---|---|---|
| Re-learn S1 `worker_blocked_visit.yaml` (stage + prod) | existing assign; send N11 with a run stamp; inject N1-N3, N9, N10, N13a, N13c, N14, N15 | N11 (tap → no navigation); each injected entry, plus taps for the distinct destinations: Dashboard (N1), jobs list (N14), no navigation (N10) - the deliver app destination is N6's tap in S2; R1. Drains leftover N6 rows without asserting them |
| Re-learn S2 `worker_relearn_task.yaml` (stage + prod) | **new:** between S1 and S2, delete the pending task and re-assign the same type (R4; the task stays pending, so S2's flow is unchanged) | N6 + tap → deliver app (R3, R4), before the task form; after the form is submitted, N7 replaces the optional shade wait (checked from the opportunity Dashboard: after a form, Back from 2.66's opportunity screen closes the app); R2 |
| LDVP `ldvp_assess_fail` / `ldvp_assess_pass` / `ldvp_deliver` (#80 follow-up) | none | N8 for the fail score and for the pass score. Check in the submitting session if the entry has already arrived, else in the next sign-in, mirroring `CHECK_PAYMENT_PUSH` in `ldvp_payment.yaml`. Tap → Dashboard |
| `messaging_channel_created.yaml` (prod only; messaging is off on stage) | none | N12 on the bell list + tap → messaging, in addition to the shade check. Checked after TC-CHN-002, with the list opened from the drawer's "Notifications" entry (the home screen has no bell) |
N4 and N5 are already covered in #80, so nothing changes for them.

**N9/N10 moved to injection** *(builder's call, after the builder check).* No existing device session
signs in as the work-area assignee:
- `map_10` / `map_11` run as the case-list-map worker on a different opportunity.
- A real N10 uses up hand-reseeded REQUEST_FOR_INACCESSIBLE work areas (`consumes_seed_data`), about
  three runs' worth.

So N9 and N10 fall under the agreed rule for notifications that don't fit an existing session: inject
them. Their real triggers are recorded in §9.

### 7.3 Injection client

- `playwright_web/utils/connectid_client.py`: calls `send_bulk` with HTTP Basic auth (client id and
  secret; connect-id's `ClientProtectedResourceAuth`, no token fetch).
- Payloads live in `test_data/notification_payloads.yaml`, one entry per N-id, copied verbatim from
  the server templates, with `{opp}` filled from TASKING_HYBRID.
- **Credentials (decided with Nitin 2026-12-03):**
  - A **dedicated QA OAuth application** in connect-id per environment, created by the connect-id
    owners. Never Connect's own server secret.
  - Injection runs on **staging and prod**. Prod injection goes only to our own QA worker
    (`+74263119728`) and needs the connect-id owners' OK.
  - Stored in new `settings.cfg` keys and GitHub secrets (`CONNECTID_QA_CLIENT_ID` / `_SECRET`,
    `_STAGING` suffix for staging).
- If the credentials are missing, the injected checks **skip with a labelled reason**
  (`utils.skips`) and do not fail. The real-trigger checks still run.

### 7.4 MTP and test plan

- Add the new cases to `Tasking_Workflow_Automation_Test_Plan.xlsx` (R1-R4) and to the mobile MTP's
  Connect Notifications tab. Mark Notifications_03-07 and _10-15 automated, citing this suite. Done
  through the update-master-plan skill once runs are green.

## 8. Constraints

- **One device per notification:** each notification is handed to exactly one device sign-in. Suites
  sharing the re-learn worker (tasking J2-J4, landing_task, messaging alerts) must keep running one
  after another, as CI does today. J2-J4 also assign the same task type, so they create extra N6
  rows, which is why "newest entry" matters.
- **Version:** flows must keep working on both 2.65 and 2.66 (#131's convention: branch on what the
  screen shows).
- **Staging lag:** staging takes minutes to process form submissions (N7, N8). Poll with
  `notification_cloud_sync`, never a fixed sleep.
- **Running the suite:** no push and no PR without Nitin saying so at that moment. Judge results from
  CI runs. Prod first, then staging.

## 9. Known gaps (recorded, not built)

- The server jobs behind N1-N3 and N14 (selection rules and schedule) are not exercised. They would
  belong in commcare-connect unit tests.
- N13 and N15 are injected rather than sent by their real endpoints. N13's real path is a connect-id
  API that could replace the injection later. N15's real path is an HQ project invite to a
  PersonalID user; it may be triggerable from HQ's web UI on `connectqa-automation` (unverified).
- N13b (rejected payment phone) is not checked: the app treats it exactly like N13a/N13c, and no
  UI can trigger it. Its payload carries `confirmation_status=approved` in connect-id's code, a
  server-side finding for connect-id to confirm, not something this suite can observe.
- N9/N10 real triggers (microplanning assign / Deny) are not exercised on a device. They could run
  on demand next to `test_microplanning.py`'s seed-consuming tests, in a session signed in as the
  work-area assignee.
- Notifications_18 (tapping a push mid-form shows the exit dialog) is not built. It needs a push
  timed to land during form entry; a follow-up could use the `mid_build_web` pattern.
- The unread indicator on the bell (Notifications_11) is not automated. `ConnectActivity` swaps
  `action_bell`'s icon drawable (`getNotificationIcon`) without changing its title or content
  description, so Maestro cannot observe it. It stays a manual check.
- E2E-004, OCS tasks, and multiple simultaneous tasks are unchanged from the tasking handoff
  blueprint.

## 10. Left to the builder

- Exact ids:
  - the entry text view (`tv_notification`);
  - the empty-state view;
  - the landing-screen anchor for each destination.
  Take them from the 2.65.0 tag and master.
- How `shared_bell_check` gets parameters, within the Maestro 1.39.13 limits above.
- Splitting the work into commits and PRs. The LDVP part follows #80; the rest goes on this branch.
