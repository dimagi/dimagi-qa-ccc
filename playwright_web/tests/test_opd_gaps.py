"""Opportunity Dashboard - gap coverage (OD_20-OD_47).

Source-derived cases beyond the documented OD_1-OD_19 (see the "Opportunity
dashboard" tab of test_plans/CCC_Web_Platform_MTP.xlsx).

Login happens ONCE per module: the `dashboard` fixture authenticates the shared PM
account, opens the Demo Opportunity dashboard, and yields the page object for
every implemented test; the context (and its session) is torn down at the end.
Each test calls `dashboard.goto_dashboard()` first to return to a known state
after the previous test navigated away - no re-login.

Read-only cases that run with the PM account + Demo Opportunity are implemented
directly. Cases needing a special fixture (viewer account, standalone/ended/test/
auto-verify opp, a feature flag, or 24h-fresh data) are data-guarded and skip
until the corresponding OPD.* key is set - mirroring the tasking_static require_* /
OLP_02 skip conventions. Mutating cases (OD_36/44/46) belong with the Tier 2/3
add-budget/send-message batch and are not here.
"""

import warnings
from datetime import datetime, timezone

import pytest

from flows.olp_setup import PM_ORG
from flows.opd_setup import dashboard_session
from flows.tasking_static import env_value, login_to_connect, require_static_opp
from pages.connect_opportunity_dashboard_page import OpportunityDashboardPage, ReactivationRefused
from pages.connect_opportunity_list_page import ConnectOpportunityListPage
from utils.skips import skip_needs_data, skip_not_applicable


@pytest.fixture(scope="module")
def dashboard(browser, config, settings, test_data):
    """One authenticated session for the whole module: log in, open the dashboard,
    yield it to every test, then close the context (logout) at the end. The login
    is retried once to absorb the occasional CommCareHQ login flake."""
    yield from dashboard_session(browser, config, settings, test_data)


@pytest.fixture(scope="module")
def session(browser, config, settings, test_data):
    """One login the shared account can use to reach opps in any org it belongs to
    (pm_automation_01 + nm_automation). Yields (dashboard_page, base_url); tests
    navigate to their fixture opp by id. Staging-only fixtures - skips on prod."""
    if config.env == "prod":
        skip_not_applicable("Gap-case fixtures exist on staging only")
    context = browser.new_context(ignore_https_errors=True)
    page = context.new_page()
    try:
        connect_page = login_to_connect(page, config, settings, PM_ORG)
        dash = OpportunityDashboardPage(connect_page)
        yield dash, config.get("connect_url")
    finally:
        context.close()


def _opd(test_data, key, config):
    return env_value(test_data.get("OPD") or {}, key, config)


# ============================ Implemented (PM + Demo Opp) =====================

def test_opd_24_status_badge(dashboard):
    """OD_24: the status badge reads one of Active / Ended / Inactive."""
    dashboard.goto_dashboard()
    dashboard.verify_status_badge()


def test_opd_25_empty_opportunity_renders(dashboard):
    """OD_25: an opportunity with no data still renders stat panels + graphs
    (zeros, not errors)."""
    dashboard.goto_dashboard()
    dashboard.wait_for_stats()
    dashboard.verify_stat_panels([("Services Delivered", "Total"), ("Payments", "Earned")])
    dashboard.verify_graphs_present()


def test_opd_27_currency_formatting(dashboard):
    """OD_27: Max Budget renders with a currency code/symbol + digits."""
    dashboard.goto_dashboard()
    max_budget = dashboard.summary_card_value("Max Budget")
    assert any(ch.isdigit() for ch in max_budget), f"Max Budget has no numeric value: {max_budget!r}"
    assert any(ch.isalpha() for ch in max_budget) or any(not ch.isalnum() and not ch.isspace() for ch in max_budget), (
        f"Max Budget not currency-formatted: {max_budget!r}"
    )


def test_opd_29_map_audit_tasks_panels_present(dashboard):
    """OD_29: the View Progress Map / Audit Opportunity / Tasks Assigned panels
    render when enabled. Product-risk: the microplanning/audit links carry no
    MICROPLANNING guard, so click-through access control is verified on a
    microplanning opp - here we assert render + link integrity only."""
    dashboard.goto_dashboard()
    dashboard.wait_for_stats()
    titles = ["View Progress Map", "Audit Opportunity", "Tasks Assigned to Connect Workers"]
    present = []
    for title in titles:
        if dashboard.stat_panel_present(title):
            present.append(title)
            href = dashboard.stat_panel_href(title)
            if href is not None:
                assert href.strip(), f"Panel {title!r} is a link with an empty href"
            dashboard._step(f"Panel {title!r} href: {href}")
    if not present:
        skip_needs_data(f"Map/audit/tasks panels are not enabled for this opportunity on this env: {titles}")
    dashboard._step(f"Panels present: {present}")


def test_opd_31_worker_progress_funnel(dashboard):
    """OD_31: the funnel shows all 7 stages with non-empty counts."""
    dashboard.goto_dashboard()
    labels = dashboard.funnel_stage_labels()
    joined = " | ".join(labels)
    missing = [s for s in dashboard.FUNNEL_STAGES if s not in joined]
    assert not missing, f"Missing funnel stages {missing}. Present: {labels}"
    assert dashboard.funnel_counts_nonempty(), "Funnel stage counts not all populated"


def test_opd_32_worker_progress_bars(dashboard, test_data, config):
    """OD_32: the worker-progress section shows the Approved/Rejected/Earned/Paid
    figures with their bars. They are data-gated (an opportunity with no deliveries or
    payments renders none), so this opens the long-lived tasking opportunity, which has
    both, instead of the module's dashboard opportunity."""
    tasking = require_static_opp(test_data, config)
    saved_url = dashboard.dashboard_url  # goto_opp repoints it; later tests must keep their own opportunity
    try:
        dashboard.goto_opp(config.get("connect_url"), tasking["static_org"], tasking["static_opp_id"])
        labels = dashboard.worker_progress_labels()
        # The tasking opportunity has deliveries and payments, so no stats here is a regression,
        # not missing data.
        assert labels, "No worker-progress stats on the tasking opportunity, which has deliveries and payments"
        joined = " | ".join(labels)
        missing = [t for t in test_data.get("OPD")["worker_progress_titles"] if t not in joined]
        assert not missing, f"Missing worker-progress figures {missing}. Present: {labels}"
        assert dashboard.worker_progress_bar_count() >= 4, "Fewer than 4 progress bars rendered"
    finally:
        dashboard.dashboard_url = saved_url


def test_opd_33_resource_card_counts_and_modal_tab(dashboard):
    """OD_33: resource cards show live counts and open the modal on the matching
    tab."""
    dashboard.goto_dashboard()
    for card, tab in [("Learn App", "Learn App"), ("Deliver App", "Deliver App")]:
        count = dashboard.resource_card_count(card)
        assert count != "", f"{card} card count empty"
        dashboard.open_resource_card(card)
        active = dashboard.active_resource_tab()
        assert tab in active, f"{card} opened modal on {active!r}, expected {tab!r}"
        dashboard.close_resource_modal()


def test_opd_34_35_hamburger_action_navigation(dashboard):
    """OD_34: Edit Opportunity / Add Payment Unit / Configure Task Types open (PM).
    OD_35: View Invoices opens the invoice list. Navigation only."""
    dashboard.goto_dashboard()
    for text, frag in [
        ("Edit Opportunity", "/edit"),
        ("Add Payment Unit", "/payment_unit/create"),
        ("Configure Task Types", "/task_types/"),
        ("View Invoices", "/invoice/"),
    ]:
        dashboard.click_hamburger_item(text)
        assert frag in dashboard.page.url, f"{text!r} did not open {frag} (url={dashboard.page.url})"
        dashboard.goto_dashboard()


def test_opd_38_learn_tab_columns(dashboard):
    """OD_38: the Learn tab shows the learn columns (skips when the tab is empty,
    like OD_4/OD_5)."""
    dashboard.goto_dashboard()
    dashboard.goto_worker_tab("learn")
    dashboard.verify_worker_columns(["Started Learning", "Completed Learning"])


def test_opd_40_workers_tab_count_and_search(dashboard):
    """OD_40: the Connect Workers tab label shows a "(N)" count and the search box
    filters with a 'Displaying X of Y' line."""
    dashboard.goto_dashboard()
    dashboard.goto_worker_tab("workers")
    label = dashboard.workers_tab_label_text()
    assert "(" in label and ")" in label, f"Workers tab label has no count: {label!r}"
    assert "(0)" not in label, (
        f"Workers tab count is still 0 after waiting ({label!r}); the fixture opportunity has no workers "
        "or the count did not populate"
    )
    dashboard.search_workers("zzz-no-such-worker")
    line = dashboard.displaying_count_text()
    assert "Displaying" in line, (
        f"Search did not produce a 'Displaying X of Y' line (got {line!r}); "
        f"{dashboard.workers_search_diagnostics()}"
    )


def test_opd_42_deliver_filters_present_and_apply(dashboard):
    """OD_42: the Deliver tab exposes the delivery filters and applying one
    reloads the tab."""
    dashboard.goto_dashboard()
    dashboard.goto_worker_tab("deliver")
    dashboard.open_deliver_filter_modal()
    for name in ["last_active", "has_flags", "has_overlimit"]:
        assert dashboard.filter_present(name), f"Deliver filter {name!r} not present"
    dashboard.apply_deliver_filter("last_active", "3 days ago")
    assert dashboard.query_param("last_active") == "3", (
        f"last_active filter not applied: {dashboard.page.url}"
    )


def test_opd_45_export_ownership_probe(dashboard):
    """OD_45 (security): requesting an export DOWNLOAD with an unknown / foreign
    task id is rejected (404). (export_status returns a generic 200 and is only
    observed.)"""
    dashboard.goto_dashboard()
    bogus = "00000000-0000-0000-0000-000000000000"
    status = dashboard.get_status(dashboard.export_probe_url("download_export", bogus))
    assert status == 404, f"download_export with a foreign task id returned {status}, expected 404"
    status_probe = dashboard.get_status(dashboard.export_probe_url("export_status", bogus))
    dashboard._step(f"export_status for a foreign task id -> {status_probe} (observed, not asserted)")


def test_opd_47_stat_htmx_endpoints_load(dashboard):
    """OD_47: each dashboard stat HTMX endpoint responds 200 to a direct GET."""
    dashboard.goto_dashboard()
    for name in ["delivery", "worker_progress", "funnel"]:
        status = dashboard.get_status(dashboard.stat_endpoint_url(name))
        assert status == 200, f"stat endpoint {name} returned {status}"


# ============================ Fixture-guarded (skip until configured) =========
# These take only (test_data, config) so a skip spins up no browser. OD_20 needs a
# separate NM login, so it resolves `page` lazily only when actually enabled.

def test_opd_20_pm_vs_nm_hamburger_menu(session, test_data, config):
    """OD_20: a Network Manager sees the reduced hamburger set - the PM-only items
    (Edit Opportunity, Add Payment Unit, Verification Rules, Configure Task Types)
    are absent. Runs on the manual opp viewed via the NM org."""
    dash, base = session
    opp_id = _opd(test_data, "nm_view_opp_id", config)
    slug = _opd(test_data, "nm_view_org_slug", config)
    if not opp_id:
        skip_needs_data("OPD.nm_view_opp_id not configured")
    dash.goto_opp(base, slug, opp_id)
    joined = " | ".join(dash.hamburger_options())
    for pm_only in ["Edit Opportunity", "Add Payment Unit", "Verification Rules", "Configure Task Types"]:
        assert pm_only not in joined, f"NM unexpectedly sees PM-only item {pm_only!r}. Menu: {joined}"


def test_opd_21_viewer_read_only(browser, config, settings):
    """OD_21: a VIEWER can load an opportunity dashboard but cannot open the
    hamburger menu (dashboard.html renders the bars icon non-interactive for
    viewers). The viewer is a Connect-native account (direct email/password
    sign-in, no CommCareHQ/OAuth) per Anshu 2026-09-04."""
    if config.env == "prod":
        skip_not_applicable("Viewer fixture exists on staging only")
    vu = settings.get(section="viewer", key="hq_username", env_var="viewer_username")
    vp = settings.get(section="viewer", key="hq_password", env_var="viewer_password")
    if not vu or not vp:
        skip_needs_data("Viewer creds not configured (settings.cfg [viewer])")

    context = browser.new_context(ignore_https_errors=True)
    page = context.new_page()
    try:
        base = config.get("connect_url")
        page.goto(f"{base}/accounts/login/")
        page.wait_for_load_state("load")
        page.locator("#id_login").fill(vu)
        page.locator("#id_password").fill(vp)
        # The direct-login submit reads "Login" (the OAuth button is "Login with CommCareHQ").
        page.locator("xpath=//button[@type='submit'][.//span[normalize-space()='Login']]").first.click()
        page.wait_for_load_state("load")

        dash = OpportunityDashboardPage(page)
        # Reach a dashboard. Prefer the first opportunity the viewer can see.
        olp = ConnectOpportunityListPage(page)
        olp.verify_loaded()
        olp.open_opportunity(olp.first_row_name())
        # Viewer-safe load check: the delivery-stats container renders for all roles
        # (don't require the hamburger toggle, which viewers may not get).
        page.locator(dash.STATS_CONTAINER).first.wait_for(state="attached", timeout=30000)
        assert "/opportunity/" in page.url, f"Viewer did not reach a dashboard: {page.url}"

        # The menu must not be openable for a viewer.
        if page.locator(dash.HAMBURGER_TOGGLE).count():
            page.locator(dash.HAMBURGER_TOGGLE).first.click()
        assert not dash.is_displayed(dash.HAMBURGER_MENU, timeout=3000), (
            "Viewer should not be able to open the hamburger menu"
        )
    finally:
        context.close()


def test_opd_23_setup_incomplete_redirect(session, test_data, config):
    """OD_23: opening a setup-incomplete opportunity (no payment units) redirects to
    the Add Payment Units page."""
    dash, base = session
    opp_id = _opd(test_data, "incomplete_opp_id", config)
    slug = _opd(test_data, "org_slug", config)
    if not opp_id:
        skip_needs_data("OPD.incomplete_opp_id not configured")
    dash.page.goto(f"{base}/a/{slug}/opportunity/{opp_id}/")
    dash.page.wait_for_load_state("load")
    assert "payment_unit" in dash.page.url, (
        f"Setup-incomplete opp should redirect to Add Payment Units, landed: {dash.page.url}"
    )


def test_opd_26_test_opportunity_badge(session, test_data, config):
    """OD_26: a test opportunity (is_test) shows the 'Test' badge in the header."""
    dash, base = session
    opp_id = _opd(test_data, "test_opp_id", config)
    slug = _opd(test_data, "org_slug", config)
    if not opp_id:
        skip_needs_data("OPD.test_opp_id not configured")
    dash.goto_opp(base, slug, opp_id)
    assert dash.test_badge_present(), "'Test' badge not shown on the is_test opportunity"


def test_opd_28_microplanning_work_areas_tab(session, test_data, config):
    """OD_28: with the MICROPLANNING flag on, the worker 'Work Area Assignments' tab
    is present and its URL is reachable (200)."""
    dash, base = session
    opp_id = _opd(test_data, "microplanning_opp_id", config)
    slug = _opd(test_data, "org_slug", config)
    if not opp_id:
        skip_needs_data("OPD.microplanning_opp_id not configured")
    dash.goto_opp(base, slug, opp_id)
    # The Work Areas tab lives on the worker sub-page tab bar, not the dashboard.
    dash.goto_worker_tab("workers")
    assert dash.work_areas_tab_present(), "Work Area Assignments tab missing on the MICROPLANNING opp"
    status = dash.get_status(f"{base}/a/{slug}/opportunity/{opp_id}/workers/work-areas/")
    assert status == 200, f"work-areas URL returned {status} on the MICROPLANNING opp"


# OD_30 (24h increment badges) was removed here: it needs deliveries/payments in the
# last 24h, which no standalone web test can keep fresh. Its coverage belongs inside
# the delivery-submitting E2E flow (test_e2e_relearn_lifecycle) - assert the increment
# badge right after that test submits a visit. Tracked in the MTP, not left as a
# permanent skip.


def test_opd_37_add_workers_hidden_when_ended(session, test_data, config, record_property):
    """OD_37: 'Add Connect Workers' is hidden once the opportunity has ended. The menu
    checks has_ended (end date in the past, compared in UTC by the server), so the guard
    is the End Date, not the badge: 'Inactive' means the opp is deactivated or archived,
    not ended, and 'Ended' shows only for an active opp past its end date. The fixture is
    active and past its end date, so this also asserts the 'Ended' badge. Skips until the
    fixture's end date has passed.

    The menu check is the case itself and needs only the end date, so it runs whether or not
    the fixture is active. The badge check needs it active: when Connect refuses to reactivate
    it (another active opportunity reuses its app), only the badge check is left out, with a
    warning naming the reason."""
    dash, base = session
    opp_id = _opd(test_data, "ended_opp_id", config)
    slug = _opd(test_data, "org_slug", config)
    if not opp_id:
        skip_needs_data("OPD.ended_opp_id not configured")
    badge_skipped = None
    if config.env == "stage":
        # Self-seeding, staging only. Connect's nightly auto_deactivate_ended_opportunities
        # (opportunity/tasks.py, 00:00, migration 0118) deactivates every opportunity whose end
        # date is 30 or more days in the past, so this fixture (ended 2026-09-05) is Inactive
        # by design most mornings and is reactivated here on nearly every staging run.
        # Never on prod: adding a prod fixture later must not make every run edit a prod opportunity.
        try:
            if dash.ensure_active(base, slug, opp_id, test_data.get("OPD")["inactive_status_label"]):
                dash._step(f"OD_37 fixture {opp_id} was Inactive (nightly auto-deactivation) and was reactivated")
                record_property("fixture_reactivated", opp_id)
        except ReactivationRefused as refused:
            badge_skipped = refused.reason
    dash.goto_opp(base, slug, opp_id)
    end_text = dash.end_date_text()
    assert end_text, "The fixture opp page shows no End Date, so it cannot be told whether it has ended"
    date_format = test_data.get("OPD")["end_date_format"]
    try:
        end = datetime.strptime(end_text, date_format).date()
    except ValueError:
        raise AssertionError(f"End Date {end_text!r} does not match the configured format {date_format!r}") from None
    if end >= datetime.now(timezone.utc).date():
        skip_needs_data(f"Fixture opp's end date {end} has not passed yet (UTC) - re-runs green once it does")
    assert "Add Connect Workers" not in " | ".join(dash.hamburger_options()), (
        "'Add Connect Workers' should be hidden for an ended opportunity"
    )
    if badge_skipped:
        message = (f"OD_37: 'Ended' badge not checked - fixture {opp_id} stays Inactive because "
                   f"Connect refused to reactivate it ({badge_skipped}). The menu check above passed.")
        dash._step(message)
        record_property("badge_check_skipped", badge_skipped)
        warnings.warn(message)
        return
    ended_label = test_data.get("OPD")["ended_status_label"]
    assert dash.status_badge_text() == ended_label, (
        f"An active opportunity past its end date should show '{ended_label}', "
        f"got '{dash.status_badge_text()}' - the fixture may have been deactivated again"
    )


def test_opd_43_auto_verify_filters_and_columns(dashboard):
    """OD_43: on an automatic-verification opp the Deliver filter modal drops the
    review_pending + has_duplicates filters (and the 'Pending' column). Demo
    Opportunity is auto-verify, so this runs on the shared session."""
    dashboard.goto_dashboard()
    dashboard.goto_worker_tab("deliver")
    dashboard.open_deliver_filter_modal()
    # Auto-verify removes these two filters...
    assert not dashboard.filter_present("review_pending"), "review_pending filter should be absent under auto-verify"
    assert not dashboard.filter_present("has_duplicates"), "has_duplicates filter should be absent under auto-verify"
    # ...while the flag/limit/last_active filters remain.
    assert dashboard.filter_present("has_flags"), "has_flags filter should remain"
    assert dashboard.filter_present("has_overlimit"), "has_overlimit filter should remain"
    # The 'Pending' column is also dropped (best-effort: empty deliver tab renders
    # no columns, so this only asserts absence, never presence).
    assert "Pending" not in " | ".join(dashboard.worker_table_columns()), "'Pending' column should be absent under auto-verify"
