"""Worker Visit Verification Page - the per-worker Visits page.

Test IDs follow the current committed MTP ("Visit verification page" sheet of
test_plans/CCC_Web_Platform_MTP.xlsx). Migrated from the Selenium web_tests
worker_visit_verification suite (whose older WVVP_1-7 numbering these replace).
Covers:
  VV_1  - landing on the Visits page from the worker list (bulk Approve All also
          partially exercises GAP-SRC-W-42, the in-UI bulk approve)
  VV_4  - suspending a worker and revoking the suspension (revoke = GAP-MISC-01,
          a behaviour not in the MTP)
  VV_5  - the Visits/Tasks tab pair renders; on manual-review opportunities the
          Pending NM Review / Approved / Rejected / All tab-set renders instead
          (GAP-SRC-W-40, the mode x role tab-set)
  VV_9  - clicking a visit opens the details panel
  VV_3  - selecting a visit image opens the carousel popup

VV_2 (to-date KPI header) is covered by test_worker_gaps.test_src_w_46_worker_profile_kpis.

Entry is the shared PM web account (PM_Automation_01) via flows.login_to_connect;
the module logs in once and each test opens its own opportunity/worker (from
WORKER_VISIT_VERIFICATION_PAGE_<VV#> test data, numbered by current MTP VV id).
"""

import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from flows.olp_setup import PM_ORG
from flows.seed_visits import seed_review_visits
from flows.tasking_static import env_value, login_to_connect
from flows.workers_setup import open_connect_workers, open_deliver_tab
from pages.connect_worker_visits_page import WorkerVisitsPage
from pages.connect_workers_page import ConnectWorkersPage
from utils.helpers import parse_org_and_opp
from utils.skips import skip_blocked, skip_needs_data, skip_not_applicable

REVIEW_DATA_KEY = "WORKER_VISIT_VERIFICATION_PAGE_31_32_33_34"


def _require_review_data(test_data, config):
    """Return the VV_31-35 review data for the current env, or skip.

    The manual-review opportunity is an Anshu-provided fixture that exists on PROD
    only (a separate PM/NM workspace: PM "PM Automation 2" + NM "Network Manager 2").
    Unsuffixed keys are prod, `_staging` keys staging (same convention as the rest of
    this file's data) - with no staging values the tests skip on stage rather than
    pointing a staging URL at a prod opportunity id."""
    data = test_data.get(REVIEW_DATA_KEY)
    resolved = {k: env_value(data, k, config) for k in data}
    if config.env == "stage" and not data.get("opportunity_id_staging"):
        skip_not_applicable(f"{REVIEW_DATA_KEY} has no staging manual-review opportunity - prod only.")
    missing = [k for k in ("opportunity_id", "nm_org_slug", "pm_org_slug", "worker_user_id") if not resolved.get(k)]
    if missing:
        skip_needs_data(f"{REVIEW_DATA_KEY} is missing {missing} for env '{config.env}'.")
    return resolved


def _open_review_visits(connect_page, config, data, role):
    """Open the seeded worker's Visits page as `role` ('nm' or 'pm') by direct URL.

    Role is derived from the org slug in the URL (the NM and PM orgs both see the
    same opportunity id under their own slug), so no org-switcher round-trip is
    needed - and the module's login session works for either. Lands on the 'All' tab
    when the verification tab-set is present."""
    slug = data["nm_org_slug"] if role == "nm" else data["pm_org_slug"]
    base = config.get("connect_url")
    # Newest first and a bigger page: the table is ascending by date at 20 rows/page, so
    # without this a freshly seeded visit sits on page 2 and the finder never sees it.
    connect_page.goto(
        f"{base}/a/{slug}/opportunity/{data['opportunity_id']}/user_visits/"
        f"?user={data['worker_user_id']}&sort=-date_time&page_size=50"
    )
    connect_page.wait_for_load_state("load")
    visits = WorkerVisitsPage(connect_page)
    visits.verify_worker_visits_table_headers_present()
    if visits.has_review_tabs():
        visits.click_tab_by_name("All")
    return visits


SEED_SETTLE_SECONDS = 240
APPROVE_STICK_SECONDS = 300


@pytest.fixture(scope="module")
def review_pool(connect, test_data, config, settings):
    """The review data with a topped-up pool of visits, for the tests whose actions are
    one-way. Seeds just the shortfall of pending visits via HQ Web Apps, waits for Connect
    to show them, then NM-approves a few so VV_33/34/35 have PM-review items.

    Only tests marked consumes_seed_data use this fixture (VV_31-35, GAP-42), so it never
    seeds or reviews on automatic PR / post-deploy runs: opt-in via include_seed_consuming."""
    data = _require_review_data(test_data, config)
    connect_page, _ = connect
    need_pending = int(data["seed_pending_target"]) + int(data["seed_pm_review_items"])

    visits = _open_review_visits(connect_page, config, data, "nm")
    shortfall = need_pending - visits.visit_status_counts().get("pending", 0)
    if shortfall > 0:
        names = seed_review_visits(connect_page.context, config, settings, data, shortfall)
        deadline = time.monotonic() + SEED_SETTLE_SECONDS
        while time.monotonic() < deadline:
            visits = _open_review_visits(connect_page, config, data, "nm")
            if visits.visit_status_counts().get("pending", 0) >= need_pending:
                break
            connect_page.wait_for_timeout(15000)
        else:
            pytest.fail(f"Seeded {len(names)} visits but Connect still shows fewer than {need_pending} pending")

    # Listed is not the same as settled: an NM approve made within seconds of a visit first
    # appearing did not stick (still pending later; approving a minute or more on worked). So
    # poll the approve itself - a visit whose approve does not stick is retried - until the
    # wanted number of approvals have stuck, or fail the fixture.
    wanted = int(data["seed_pm_review_items"])
    approved = attempts_logged = 0
    deadline = time.monotonic() + APPROVE_STICK_SECONDS
    while approved < wanted and time.monotonic() < deadline:
        visits = _open_review_visits(connect_page, config, data, "nm")
        try:
            if not visits.nm_approve_a_visit(data["approve_justification"], data["approved_status"], only_status="pending"):
                break
            approved += 1
        except (AssertionError, PlaywrightTimeoutError) as exc:
            # Not ready yet: the approve did not stick (AssertionError), or a freshly seeded
            # visit's details panel did not load while Connect is still processing it
            # (PlaywrightTimeoutError, seen on staging 2026-11-06 once the fixed settle sleep
            # was gone). Re-open and retry until the deadline.
            print(f"STEP [review_pool] approve attempt failed ({approved}/{wanted} stuck so far): "
                  f"{type(exc).__name__}: {str(exc)[:400]}")
            if attempts_logged < 3:
                # What the page looks like when the attempt fails, so a stuck fixture can be
                # told apart: panel never loaded, wrong visit shown, or a different view.
                attempts_logged += 1
                try:
                    panel = connect_page.evaluate(
                        "() => (document.getElementById('visit-details')?.innerText ?? '(no #visit-details)').slice(0, 300)"
                    )
                    print(f"STEP [review_pool] url={connect_page.url!r} panel={panel!r}")
                    shot = Path("test-results") / f"review_pool_attempt_{attempts_logged}.png"
                    shot.parent.mkdir(exist_ok=True)
                    connect_page.screenshot(path=str(shot))
                except Exception as diag_exc:  # diagnostics must never mask the real failure
                    print(f"STEP [review_pool] diagnostics failed: {diag_exc!r}")
            connect_page.wait_for_timeout(5000)
    if approved < wanted:
        pytest.fail(
            f"Only {approved} of {wanted} NM approvals stuck within {APPROVE_STICK_SECONDS}s, so "
            "VV_33/34/35 would have no PM-review items (not skipping silently)"
        )
    return data


@pytest.fixture(scope="module")
def connect(browser, config, settings):
    """One authenticated PM session for the whole module. Yields (connect_page,
    opps_url). Login is retried once to absorb the CCHQ login flake."""
    context = browser.new_context(ignore_https_errors=True)
    page = context.new_page()
    try:
        try:
            connect_page = login_to_connect(page, config, settings, PM_ORG)
        except Exception:
            page.close()
            page = context.new_page()
            connect_page = login_to_connect(page, config, settings, PM_ORG)
        connect_page.wait_for_load_state("load")
        yield connect_page, connect_page.url
    finally:
        context.close()


def _land_on_worker_visits(connect_page, opps_url, data):
    """VV_1 landing: Deliver tab -> the worker's Visits page, table and tabs rendered."""
    workers = ConnectWorkersPage(connect_page)
    visits = WorkerVisitsPage(connect_page)

    open_deliver_tab(connect_page, data["opportunity_name"], opps_url)
    workers.verify_deliver_table_headers_present()

    workers.navigate_to_worker_visits(data["worker_name"])
    visits.verify_worker_visits_table_headers_present()
    visits.verify_worker_visits_tabs_present()
    return visits


def test_vv_01_land_on_worker_visits(connect, test_data):
    """VV_1 (landing): selecting a worker on the Deliver tab lands on their Visits page
    and the table renders. Read-only, so it runs on every PR and post-deploy run; the
    bulk Approve All half is test_vv_01_bulk_approve (opt-in)."""
    connect_page, opps_url = connect
    data = test_data.get("WORKER_VISIT_VERIFICATION_PAGE_1")
    _land_on_worker_visits(connect_page, opps_url, data)


@pytest.mark.consumes_seed_data
def test_vv_01_bulk_approve(connect, test_data):
    """VV_1 (bulk approve): individual selection then bulk select-all, each followed by
    Approve All. This really approves the worker's pending visits (the modal needs a
    justification), so it is opt-in like the other tests that change a seeded fixture
    and also partially exercises GAP-SRC-W-42 (in-UI bulk approve).

    The approve steps are guarded: an opportunity whose visits are all already
    reviewed has no pending rows to approve, so the bulk controls are absent - that
    is not a failure of the landing/approve surface, so the test skips."""
    connect_page, opps_url = connect
    data = test_data.get("WORKER_VISIT_VERIFICATION_PAGE_1")
    visits = _land_on_worker_visits(connect_page, opps_url, data)

    if visits.has_visits_tasks_tabs():
        skip_needs_data(
            "WORKER_VISITS_TASKS switch is ON for this opportunity - the plain visit table has no "
            "bulk Approve All / Reject All controls (they belong to the tabbed verification table)."
        )
    if not visits.has_visit_rows():
        skip_needs_data(
            f"No visits to approve for '{data['worker_name']}' in "
            f"'{data['opportunity_name']}' - nothing to exercise the approve controls."
        )

    # Individual selection then Approve All.
    visits.select_first_row()
    visits.click_approve_all_btn(data["bulk_approve_justification"])

    # Bulk select-all then Approve All (only if rows remain).
    if visits.has_visit_rows():
        visits.set_select_all_checkbox(True)
        visits.click_approve_all_btn(data["bulk_approve_justification"])


def test_vv_04_suspend_and_revoke(connect, test_data):
    """VV_4: a worker can be suspended from their Visits page. Revoking the suspension
    (GAP-MISC-01, not an MTP case) is exercised too, to leave the worker as found."""
    connect_page, opps_url = connect
    data = test_data.get("WORKER_VISIT_VERIFICATION_PAGE_4")
    workers = ConnectWorkersPage(connect_page)
    visits = WorkerVisitsPage(connect_page)

    open_connect_workers(connect_page, data["opportunity_name"], opps_url)
    workers.navigate_to_worker_visits(data["worker_name"])
    visits.verify_worker_visits_table_headers_present()

    visits.suspend_user_in_worker_visits(data["reason"])
    visits.revoke_suspension_for_worker()


def test_vv_05_visit_tabs_render(connect, test_data, config):
    """VV_5: on a manual-review opportunity the worker Visits page exposes the
    Pending NM Review / Approved / Rejected / All tab-set (GAP-SRC-W-40, the mode x
    role tab-set), each rendering the visits table.

    Runs as the NM against the seeded manual-review opportunity (the VV_31-35 data;
    covid_opp_test has no NM review, so it can never show these tabs). Read-only: it
    only switches tabs."""
    connect_page, _ = connect
    data = _require_review_data(test_data, config)
    visits = _open_review_visits(connect_page, config, data, "nm")
    visits.verify_worker_visits_tabs_present()

    if not visits.has_review_tabs():
        skip_needs_data(
            f"Opportunity {data['opportunity_id']} shows no NM-review tabs "
            f"(Visits/Tasks tabs present: {visits.has_visits_tasks_tabs()}) - the "
            "WORKER_VISITS_TASKS switch is probably ON for it, which replaces the "
            "verification tab-set with the plain Visits/Tasks pair."
        )

    # Pending NM Review has no Last Activity column.
    visits.click_tab_by_name("Pending NM Review")
    visits.verify_worker_visits_table_headers_present(pending=True)
    # Approved / Rejected / All each render the table.
    for tab in ("Approved", "Rejected", "All"):
        visits.click_tab_by_name(tab)
        visits.verify_worker_visits_table_headers_present()


def test_vv_09_visit_details_panel(connect, test_data):
    """VV_9 (MTP Worker Visit Verification Page_9): clicking a visit opens the details
    panel showing Information (Payment Unit / Entity Name / Entity ID), Verification
    Parameters and - when the visit carries a location - the Map. Each visit <tr>
    hx-gets user_visit_details into #visit-details, so a row click populates the panel.
    Skips when the worker has no visits to open."""
    connect_page, opps_url = connect
    data = test_data.get("WORKER_VISIT_VERIFICATION_PAGE_9")
    workers = ConnectWorkersPage(connect_page)
    visits = WorkerVisitsPage(connect_page)

    open_deliver_tab(connect_page, data["opportunity_name"], opps_url)
    workers.navigate_to_worker_visits(data["worker_name"])
    # Show every visit regardless of review status when the NM-review tabs exist.
    if visits.has_review_tabs():
        visits.click_tab_by_name("All")

    if not visits.open_first_visit_details():
        skip_blocked(
            f"Details panel did not open for '{data['worker_name']}' in "
            f"'{data['opportunity_name']}' - either no visits, or the user_visit_details "
            "endpoint is erroring for this opportunity (user_visit_details can 500 when the opp lacks a verification-flags row; "
            "point WORKER_VISIT_VERIFICATION_PAGE_9 at an opp whose details panel renders)."
        )
    visits.verify_visit_details_panel()


def test_vv_03_image_carousel(connect, test_data, config):
    """VV_3 (MTP Worker Visit Verification Page_3): selecting an image on a visit opens
    the carousel popup (.popup-content). Runs on staging and prod, where the manual-approval
    opp has seeded photo visits (test_photo_01-03 on staging, test_photo_1-3 on prod)."""
    connect_page, _ = connect
    data = test_data.get("WORKER_VISIT_VERIFICATION_PAGE_3")
    opp_id = env_value(data, "opportunity_id", config)
    if not opp_id:
        skip_needs_data(
            "No with-photo visit is configured for this environment "
            "(WORKER_VISIT_VERIFICATION_PAGE_3.opportunity_id / opportunity_id_staging)."
        )
    visits = _open_review_visits(connect_page, config, {
        "nm_org_slug": env_value(data, "org_slug", config),
        "opportunity_id": opp_id,
        "worker_user_id": env_value(data, "worker_user_id", config),
    }, "nm")
    # The photo visits are seeded on both environments, so not finding one is a failure
    # (the seeded visits were removed, or the Media section no longer renders).
    assert visits.open_first_visit_with_images(), (
        f"No image-bearing visit found for '{data['worker_name']}' in opportunity {opp_id}; "
        f"the seeded photo visits ({data['photo_visits_staging']} on staging, "
        f"{data['photo_visits']} on prod) were removed, or the Media section no longer renders."
    )
    visits.open_and_verify_image_carousel()


@pytest.mark.consumes_seed_data
def test_vv_31_nm_reject_visit(connect, test_data, config, review_pool):
    """VV_31: as the Network Manager, reject a pending visit via the Reason-for-
    Rejection modal; the visit becomes rejected. Opens the Visits page under the NM
    org's slug, so no org switch is needed."""
    connect_page, _ = connect
    data = review_pool
    visits = _open_review_visits(connect_page, config, data, "nm")
    if not visits.nm_reject_a_visit(data["reject_reason"], data["rejected_status"]):
        skip_needs_data(
            f"No rejectable visit for '{data['worker_name']}' - seed a pending "
            "visit to cover VV_31."
        )


@pytest.mark.consumes_seed_data
def test_vv_32_nm_approve_visit(connect, test_data, config, review_pool):
    """VV_32: as the Network Manager, approve a pending visit via the Justification-
    for-Approval modal; the visit becomes approved. Opens the Visits page under the NM
    org's slug."""
    connect_page, _ = connect
    data = review_pool
    visits = _open_review_visits(connect_page, config, data, "nm")
    if not visits.nm_approve_a_visit(data["approve_justification"], data["approved_status"]):
        skip_needs_data(
            f"No approvable visit for '{data['worker_name']}' - seed a pending "
            "visit to cover VV_32."
        )


@pytest.mark.consumes_seed_data
def test_vv_33_pm_agree_visit(connect, test_data, config, review_pool):
    """VV_33: as the Program Manager, agree an NM-reviewed visit (the Agree button
    posts directly); payment accrues on agree. Manual runs only (consumes_seed_data):
    each run accrues a payment for the seeded worker. Uses the module's PM session."""
    connect_page, _ = connect
    data = review_pool
    visits = _open_review_visits(connect_page, config, data, "pm")
    if not visits.pm_agree_a_visit():
        skip_needs_data(
            f"No NM-reviewed visit with an enabled Agree for '{data['worker_name']}' "
            "- seed an NM-approved / PM-review-pending visit to cover VV_33."
        )


@pytest.mark.consumes_seed_data
def test_vv_34_pm_disagree_visit(connect, test_data, config, review_pool):
    """VV_34: as the Program Manager, disagree an NM-reviewed visit pending PM review
    (the Disagree button posts directly); no payment accrues. Uses the PM session."""
    connect_page, _ = connect
    data = review_pool
    visits = _open_review_visits(connect_page, config, data, "pm")
    if not visits.pm_disagree_a_visit():
        skip_needs_data(
            f"No NM-reviewed visit with an enabled Disagree for '{data['worker_name']}' "
            "- seed an NM-approved / PM-review-pending visit to cover VV_34."
        )


def test_gap_w_44_visit_action_bar_gating(connect, test_data):
    """GAP-SRC-W-44: the individual visit-review action bar is gated to exactly one
    consistent set - empty under auto-verify, {Approve, Reject} for an NM on a manual
    opp, or Agree/Disagree for a PM - and never mixes NM and PM controls. Asserts that
    invariant on the opened visit (data-agnostic; works whatever the opp's mode)."""
    connect_page, opps_url = connect
    data = test_data.get("WORKER_VISIT_ACTION_GATING")
    workers = ConnectWorkersPage(connect_page)
    visits = WorkerVisitsPage(connect_page)

    open_deliver_tab(connect_page, data["opportunity_name"], opps_url)
    workers.navigate_to_worker_visits(data["worker_name"])
    if visits.has_review_tabs():
        visits.click_tab_by_name("All")

    if not visits.open_first_visit_details():
        skip_blocked(
            f"Details panel did not open for '{data['worker_name']}' in "
            f"'{data['opportunity_name']}' - no visits or the user_visit_details endpoint "
            "is erroring (user_visit_details can 500 when the opp lacks a verification-flags row); cannot inspect action-bar gating."
        )

    present = visits.action_bar_button_set()
    nm = {"Approve", "Reject"}
    pm = {"Agree", "Disagree"}
    valid = present == set() or present == nm or (present <= pm and present)
    assert valid, f"Action bar shows an inconsistent gated set: {sorted(present)}"
    assert not ((present & nm) and (present & pm)), (
        f"Action bar mixes NM and PM controls: {sorted(present)}"
    )


def test_gap_w_45_manual_endpoint_403_under_auto_verify(connect, test_data, config):
    """GAP-SRC-W-45: manual-verification endpoints (approve_visits) return HTTP 403 with
    an HX-Trigger: reload_table header on an auto-verify opportunity
    (@require_manual_visit_verification). Auto-verify is inferred from an empty action
    bar; skips on manual-review opps where the guard does not apply. The HX-Trigger
    assertion distinguishes the guard's 403 from a CSRF 403."""
    connect_page, opps_url = connect
    data = test_data.get("WORKER_VISIT_AUTO_VERIFY")
    opp_name = env_value(data, "opportunity_name", config)
    worker_name = env_value(data, "worker_name", config)
    workers = ConnectWorkersPage(connect_page)
    visits = WorkerVisitsPage(connect_page)

    open_deliver_tab(connect_page, opp_name, opps_url)
    workers.navigate_to_worker_visits(worker_name)
    if visits.has_review_tabs():
        visits.click_tab_by_name("All")

    if not visits.open_first_visit_details():
        skip_blocked(
            f"Details panel did not open for '{data['worker_name']}' - no visits or the "
            "user_visit_details endpoint is erroring (user_visit_details can 500 when the opp lacks a verification-flags row); "
            "cannot probe the guard."
        )
    if visits.action_bar_button_set():
        skip_needs_data(
            f"'{data['opportunity_name']}' is not auto-verify (action bar has controls) "
            "- the manual-verify guard does not apply; point WORKER_VISIT_AUTO_VERIFY "
            "at an auto-verify opportunity to cover GAP-SRC-W-45."
        )

    visit_id = visits.first_visit_id()
    org_slug, opp_id = parse_org_and_opp(connect_page.url)
    parts = urlsplit(connect_page.url)
    origin = f"{parts.scheme}://{parts.netloc}"
    endpoint = f"{origin}/a/{org_slug}/opportunity/{opp_id}/approve_visits"

    # Connect's own CSRF token is the one htmx sends on every request, in <body hx-headers>.
    # (There is no Connect csrftoken cookie in the shared context - the only one there is
    # CommCare HQ's - so a cookie lookup sends the wrong token and gets a CSRF 403 before
    # the guard under test is reached.)
    hx_headers = connect_page.evaluate("() => document.body.getAttribute('hx-headers') || ''")
    token_match = re.search(r'"X-CSRFToken":\s*"([^"]+)"', hx_headers)
    assert token_match, f"No X-CSRFToken in the page's hx-headers: {hx_headers!r}"
    csrftoken = token_match.group(1)
    # Valid CSRF (header + Referer) so the request reaches the decorator rather than
    # being turned back by CSRF - the shared context also sends the csrftoken cookie.
    response = connect_page.request.post(
        endpoint,
        headers={
            "X-CSRFToken": csrftoken,
            "Referer": connect_page.url,
            "HX-Request": "true",
        },
        form={"visit_ids[]": visit_id or ""},
    )
    assert response.status == 403, (
        f"Expected 403 from {endpoint} on an auto-verify opp, got {response.status}"
    )
    assert response.headers.get("hx-trigger") == "reload_table", (
        "Expected the guard's HX-Trigger: reload_table header (distinguishes it from a "
        f"CSRF 403); got headers {dict(response.headers)}"
    )


def test_gap_w_41_visit_table_waffle_mode_consistent(connect, test_data):
    """GAP-SRC-W-41: the WORKER_VISITS_TASKS switch swaps the whole visit table AND
    the Visits/Tasks sub-tab bar together - switch ON gives the plain WorkerVisitTable
    (a 'Status' column) with the Visits/Tasks bar; switch OFF gives the tabbed
    VisitVerificationTable (a 'Flags' column, no 'Status') with no Visits/Tasks bar.
    Asserts the table column and the sub-tab bar agree on the switch state (the switch
    is a server flag QA can't flip, so this guards the fork's consistency)."""
    connect_page, opps_url = connect
    data = test_data.get("WORKER_VISIT_ACTION_GATING")
    workers = ConnectWorkersPage(connect_page)
    visits = WorkerVisitsPage(connect_page)

    open_deliver_tab(connect_page, data["opportunity_name"], opps_url)
    workers.navigate_to_worker_visits(data["worker_name"])

    headers = visits.visit_table_headers()
    tasks_bar = visits.has_visits_tasks_tabs()
    if "status" in headers and "flags" not in headers:
        # Plain WorkerVisitTable => switch ON => Visits/Tasks bar must be present.
        assert tasks_bar, (
            "Plain visit table ('Status' column) but the Visits/Tasks sub-tab bar is "
            f"absent - WORKER_VISITS_TASKS effects disagree. Headers: {sorted(headers)}"
        )
    elif "flags" in headers and "status" not in headers:
        # Tabbed VisitVerificationTable => switch OFF => no Visits/Tasks bar.
        assert not tasks_bar, (
            "Tabbed visit table ('Flags' column) but the Visits/Tasks sub-tab bar is "
            f"present - WORKER_VISITS_TASKS effects disagree. Headers: {sorted(headers)}"
        )
    else:
        pytest.fail(f"Cannot tell the visit table type from its columns: {sorted(headers)}")


def test_gap_w_43_bulk_controls_hidden_for_pm(connect, test_data, config):
    """GAP-SRC-W-43: the bulk Approve All / Reject All controls and the select-all
    checkbox column are template-excluded for a PM (they exist only for a non-viewer
    NM on a manual-review opp). Opens the manual-review opp under the PM org's slug.
    (covid_opp_test is no longer used: its PM org is also its NM, so the controls are
    legitimately shown there.)"""
    connect_page, _ = connect
    data = _require_review_data(test_data, config)
    visits = _open_review_visits(connect_page, config, data, "pm")
    if visits.has_visits_tasks_tabs():
        skip_needs_data(
            "WORKER_VISITS_TASKS switch is ON for this opportunity - the plain visit table "
            "has no bulk controls to assert absent."
        )
    approve, reject, select = visits.bulk_controls_present()
    assert not (approve or reject or select), (
        "PM should not see any bulk controls, but found "
        f"approve_all={approve} reject_all={reject} select_all={select}"
    )


def test_gap_w_43_bulk_controls_visible_for_nm(connect, test_data, config):
    """GAP-SRC-W-43 (positive control): a non-viewer NM on a manual-review opportunity
    DOES see the bulk Approve All / Reject All buttons and the select-all column.
    Runs in the NM org against the seeded manual-review opp; skips until that data
    exists. Opens the Visits page under the NM org's slug."""
    connect_page, _ = connect
    data = _require_review_data(test_data, config)
    visits = _open_review_visits(connect_page, config, data, "nm")
    if visits.has_visits_tasks_tabs():
        skip_needs_data(
            "WORKER_VISITS_TASKS switch is ON for this opportunity - the plain visit table "
            "has no bulk controls (they belong to the tabbed verification table)."
        )
    approve, reject, select = visits.bulk_controls_present()
    assert approve and reject and select, (
        "A non-viewer NM on a manual-review opp should see the bulk controls, but found "
        f"approve_all={approve} reject_all={reject} select_all={select}"
    )


def test_gap_w_40_verification_tab_set_by_mode_and_role(connect, test_data, config):
    """GAP-SRC-W-40: the verification tab-set is a function of mode x role. On a
    manual-review opportunity, the PM sees its own pending queue (Pending PM Review)
    but not the NM's, while the NM sees both pending queues; every role's set ends
    with 'All'. Asserts those mode/role invariants for PM (module session) then NM,
    rather than the exact role-sensitive labels (agree/disagree render as
    Agree/Approved and Disagree/Revalidate depending on role).

    Skips until the manual-review opportunity is seeded, and when the WORKER_VISITS_TASKS
    switch is ON (the plain table shows Visits/Tasks, not the verification tab-set)."""
    connect_page, _ = connect
    data = _require_review_data(test_data, config)

    # PM (the module's session): manual+PM tab-set.
    visits = _open_review_visits(connect_page, config, data, "pm")
    if visits.has_visits_tasks_tabs() or not visits.review_tab_labels():
        skip_needs_data(
            f"Opportunity {data['opportunity_id']} does not render the verification tab-set "
            "(WORKER_VISITS_TASKS switch ON or no NM-review tabs) - GAP-SRC-W-40 needs "
            "the tabbed verification table."
        )
    pm_labels = visits.review_tab_labels()
    assert pm_labels and pm_labels[-1] == "All", f"PM tab-set should end with 'All': {pm_labels}"
    assert "Pending PM Review" in pm_labels, f"PM should see 'Pending PM Review': {pm_labels}"
    assert "Pending NM Review" not in pm_labels, (
        f"PM should NOT see the NM queue 'Pending NM Review': {pm_labels}"
    )

    # NM: manual+NM tab-set exposes BOTH pending queues.
    visits = _open_review_visits(connect_page, config, data, "nm")
    nm_labels = visits.review_tab_labels()
    assert nm_labels and nm_labels[-1] == "All", f"NM tab-set should end with 'All': {nm_labels}"
    assert "Pending NM Review" in nm_labels, f"NM should see 'Pending NM Review': {nm_labels}"
    assert "Pending PM Review" in nm_labels, f"NM should see 'Pending PM Review': {nm_labels}"


@pytest.mark.consumes_seed_data
@pytest.mark.replaced_by_pr(1896)
@pytest.mark.xfail(
    reason="Single-visit Reject accepts an empty reason (Reject All doesn't). CI-1070: https://dimagi.atlassian.net/browse/CI-1070",
    strict=False,
)
def test_gap_w_42_reject_requires_reason(connect, test_data, config, review_pool):
    """GAP-SRC-W-42 (partial): the in-UI Reject action requires a reason - submitting
    the Reject modal with an empty reason is blocked and the visit stays unreviewed.
    Runs as the NM on the manual-review opp; skips until seeded or when no rejectable
    visit is present. (The 100-visit bulk cap needs >100 seeded visits and is not
    covered here.)"""
    connect_page, _ = connect
    data = review_pool
    visits = _open_review_visits(connect_page, config, data, "nm")
    blocked = visits.nm_reject_blocked_without_reason(data["rejected_status"])
    if blocked is None:
        skip_needs_data(
            f"No rejectable visit for '{data['worker_name']}' - seed a pending visit "
            "to cover the reject-requires-reason rule (GAP-SRC-W-42)."
        )
    assert blocked, "Reject was accepted with an empty reason - the reason should be mandatory"


@pytest.mark.consumes_seed_data
@pytest.mark.pending_prod(pr=1896)
def test_gap_w_42_reject_requires_reason_pr1896(connect, test_data, config, review_pool):
    """GAP-SRC-W-42 (partial), after Connect PR #1896 (CI-1070): the single-visit Reject
    now requires a reason, so submitting the Reject modal with an empty reason is blocked
    (client-side `required` on the textarea, and the server returns 400) and the visit
    stays unreviewed. Copy of test_gap_w_42_reject_requires_reason without the pre-fix
    xfail; runs only where PR #1896 is deployed. Runs as the NM on the manual-review opp;
    skips until seeded or when no rejectable visit is present."""
    connect_page, _ = connect
    data = review_pool
    visits = _open_review_visits(connect_page, config, data, "nm")
    blocked = visits.nm_reject_blocked_without_reason(data["rejected_status"])
    if blocked is None:
        skip_needs_data(
            f"No rejectable visit for '{data['worker_name']}' - seed a pending visit "
            "to cover the reject-requires-reason rule (GAP-SRC-W-42)."
        )
    assert blocked, "Reject was accepted with an empty reason - the reason should be mandatory"


@pytest.mark.consumes_seed_data
def test_gap_w_42_approve_requires_justification(connect, test_data, config, review_pool):
    """GAP-SRC-W-42 (partial): the in-UI Approve action requires a justification -
    submitting the Approve modal with an empty justification is blocked and the visit
    stays unreviewed. Runs as the NM on the manual-review opp; skips until seeded or
    when no approvable visit is present."""
    connect_page, _ = connect
    data = review_pool
    visits = _open_review_visits(connect_page, config, data, "nm")
    blocked = visits.nm_approve_blocked_without_justification(data["approved_status"])
    if blocked is None:
        skip_needs_data(
            f"No approvable visit for '{data['worker_name']}' - seed a pending visit "
            "to cover the approve-requires-justification rule (GAP-SRC-W-42)."
        )
    assert blocked, (
        "Approve was accepted with an empty justification - the justification should be mandatory"
    )


@pytest.mark.consumes_seed_data
def test_vv_35_agree_then_cannot_disagree(connect, test_data, config, review_pool):
    """VV_35 (Worker Visit Verification Page_35), agree-first direction: once the PM has
    agreed a visit, Disagree is no longer actionable. Holds on prod."""
    connect_page, _ = connect
    data = review_pool
    visits = _open_review_visits(connect_page, config, data, "pm")

    cannot_disagree = visits.pm_agree_then_cannot_disagree()
    if cannot_disagree is None:
        skip_needs_data(
            f"No PM-reviewable visit with an enabled Agree for '{data['worker_name']}' "
            "- needs an NM-approved / PM-review-pending visit to cover VV_35."
        )
    assert cannot_disagree, "An agreed visit could still be disagreed - agree/disagree must be exclusive"


@pytest.mark.consumes_seed_data
@pytest.mark.xfail(
    reason=(
        "MTP VV_35 says a disagreed visit cannot then be agreed, but the product leaves Agree "
        "enabled after Disagree (user_visit_details.html: Agree is only disabled when "
        "review_status == 'agree'; Disagree only enabled while 'pending'), so a PM can flip "
        "disagree -> agree. Seen live on prod 2026-10-16. Product bug or plan inaccuracy - "
        "awaiting a decision; XPASSes if the product changes."
    ),
    strict=False,
)
def test_vv_35_disagree_then_cannot_agree(connect, test_data, config, review_pool):
    """VV_35, disagree-first direction: a visit the PM has disagreed cannot then be agreed."""
    connect_page, _ = connect
    data = review_pool
    visits = _open_review_visits(connect_page, config, data, "pm")

    cannot_agree = visits.pm_disagree_then_cannot_agree()
    if cannot_agree is None:
        skip_needs_data(
            f"No PM-reviewable visit with an enabled Disagree for '{data['worker_name']}' "
            "- needs an NM-approved / PM-review-pending visit to cover VV_35."
        )
    assert cannot_agree, "A disagreed visit could still be agreed - agree/disagree must be exclusive"
