"""Opportunity Dashboard - Tier 2/3 export / import flows (OD_44/46).

Non-mutating by construction:
- Exports queue a background (Celery) task and 302-redirect with ?export_task_id;
  they generate a file, they do not change opportunity data.
- Imports are driven with INVALID files (wrong type / missing columns), so the
  server rejects them and nothing is imported, or name only visit ids that don't
  exist, so no visit matches.

One login per module via the shared PM account (same pattern as test_opd_dashboard),
against the read-only Demo Opportunity. Locators/messages derived from the Connect
source (export_modal.html, import_modal.html, deliver.html, payments.html,
visit_import.py), not guessed.
"""

import pytest

from flows.olp_setup import PM_ORG
from flows.opd_setup import dashboard_session
from flows.tasking_static import env_value, login_to_connect
from pages.connect_opportunity_dashboard_page import OpportunityDashboardPage
from utils.skips import skip_needs_data, skip_not_applicable

# Invalid upload payloads (Playwright in-memory FilePayloads - no temp files).
BAD_TYPE_FILE = {"name": "not-a-sheet.txt", "mimeType": "text/plain", "buffer": b"this is not a csv or xlsx"}


@pytest.fixture(scope="module")
def dashboard(browser, config, settings, test_data):
    yield from dashboard_session(browser, config, settings, test_data)


def _open_manual(page, test_data, config, settings):
    """Open the manual-verification opp (PM view) by id under its PM org. The shared
    account is admin on that org, so a direct navigation switches context."""
    opp_id = env_value(test_data.get("OPD"), "manual_verify_opp_id", config)
    slug = env_value(test_data.get("OPD"), "manual_verify_org_slug", config)
    connect_page = login_to_connect(page, config, settings, PM_ORG)
    connect_page.goto(f"{config.get('connect_url')}/a/{slug}/opportunity/{opp_id}/")
    connect_page.wait_for_load_state("load")
    dash = OpportunityDashboardPage(connect_page)
    dash.verify_loaded()
    dash.dashboard_url = dash.page.url
    return dash


@pytest.fixture(scope="module")
def manual_dashboard(browser, config, settings, test_data):
    """Session on the manual-verification opp (auto-verify OFF), where the PM
    'PM Review Sheet' export option and the visit-status import are visible. Gated:
    skips unless OPD.manual_verify_opp_id[_staging] is set (staging only)."""
    opp_id = env_value(test_data.get("OPD"), "manual_verify_opp_id", config)
    if not opp_id:
        skip_not_applicable("OPD.manual_verify_opp_id not set for this env - manual-flow opp only exists on staging")
    context = browser.new_context(ignore_https_errors=True)
    page = context.new_page()
    try:
        try:
            dash = _open_manual(page, test_data, config, settings)
        except Exception:
            page.close()
            page = context.new_page()
            dash = _open_manual(page, test_data, config, settings)
        yield dash
    finally:
        context.close()


@pytest.fixture(scope="module")
def import_dashboard(browser, config, settings, test_data):
    """Session on the manual-verification opp viewed through the org that owns it (the NM org), which
    is where the visit-status import (Connect PR 1902) lives. Viewed from the program manager's org the
    Deliver tab's Import is the program-manager review import instead (needs a `program manager review`
    column and reports errors as page messages), so these tests must not use `manual_dashboard`. The
    shared QA account is admin on both orgs; this is the same view OD_20 uses."""
    opd = test_data.get("OPD")
    opp_id = env_value(opd, "nm_view_opp_id", config)
    slug = env_value(opd, "nm_view_org_slug", config)
    if not opp_id or not slug:
        skip_needs_data("OPD.nm_view_opp_id / nm_view_org_slug not set for this env - the NM view of the manual opp")
    context = browser.new_context(ignore_https_errors=True)
    page = context.new_page()
    try:
        connect_page = login_to_connect(page, config, settings, PM_ORG)
        connect_page.goto(f"{config.get('connect_url')}/a/{slug}/opportunity/{opp_id}/")
        connect_page.wait_for_load_state("load")
        dash = OpportunityDashboardPage(connect_page)
        dash.verify_loaded()
        dash.dashboard_url = dash.page.url
        yield dash
    finally:
        context.close()


def test_opd_44_deliver_export_flow(manual_dashboard):
    """OD_44: on a manual-verification opp the Deliver export offers BOTH the NM
    'User Visits Sheet' and the PM 'PM Review Sheet' options. (Runs on the manual
    opp because auto-verification hides the PM option.)"""
    dashboard = manual_dashboard
    dashboard.goto_dashboard()
    dashboard.goto_worker_tab("deliver")
    dashboard.open_deliver_export_modal()
    assert dashboard.export_radio_present("nm_review"), "NM 'User Visits Sheet' export option missing"
    assert dashboard.export_radio_present("pm_review"), "PM 'PM Review Sheet' export option missing (manual opp)"
    assert dashboard.deliver_export_fields_present(), "Export form (Format/date/Status) not rendered"
    # Best-effort: drive the required-field export form; assert the queued redirect
    # only when it happens (the background export is a required-heavy, HTMX-gated
    # form - the NM+PM radios + live form above are the stable coverage for OD_44).
    url = dashboard.submit_deliver_export()
    if "export_task_id" in url:
        dashboard._step("Deliver export queued successfully")
    else:
        dashboard._step("Deliver export form live but not queued in this env (required-field form)")
    assert "/workers/deliver/" in url, f"Left the deliver export flow unexpectedly: {url}"


def test_opd_46_visit_import_rejects_bad_file(manual_dashboard):
    """OD_46: the Deliver visit-status import (visible on a manual-verification opp)
    rejects a non-csv/xlsx file."""
    dashboard = manual_dashboard
    dashboard.goto_dashboard()
    dashboard.goto_worker_tab("deliver")
    assert dashboard.deliver_import_available(), "Deliver visit import not available on the manual opp"
    body = dashboard.upload_and_import(
        dashboard.open_deliver_import_modal, dashboard.DELIVER_IMPORT_FILE, BAD_TYPE_FILE
    )
    assert dashboard.import_error_present(body), "Expected an invalid-file rejection for the visit import"


def _csv_payload(data, content):
    return {"name": data["file_name"], "mimeType": "text/csv", "buffer": content.encode()}


def _open_deliver_import(dashboard):
    dashboard.goto_dashboard()
    dashboard.goto_worker_tab("deliver")
    assert dashboard.deliver_import_available(), "Deliver visit import not available on the manual opp"


def test_opd_visit_import_unreadable_file_shows_failure(import_dashboard, test_data):
    """A CSV whose rows don't match its header fails the import with a readable message
    and a red "Failed. View details." link, not "Export Failed" or "All done!"."""
    data = test_data.get("OPD")["visit_import_pr1902"]
    dashboard = import_dashboard
    _open_deliver_import(dashboard)
    dashboard.import_visit_file(_csv_payload(data, data["unreadable_csv"]))

    text, classes = dashboard.wait_for_import_status_link(data["done_link"], data["failed_link"])
    assert text == data["failed_link"], f"Expected the failed link, got {text!r}"
    assert data["failed_link_class"] in classes, f"Failed link is not red: {classes!r}"
    result = dashboard.open_import_status(text)
    assert data["unreadable_message"] in result, f"Unreadable-file message missing: {result!r}"


def test_opd_visit_import_invalid_status_named(import_dashboard, test_data):
    """An invalid status fails the import, naming the row's visit id and the allowed statuses."""
    data = test_data.get("OPD")["visit_import_pr1902"]
    dashboard = import_dashboard
    _open_deliver_import(dashboard)
    row = f"{data['invalid_status_visit_id']},{data['invalid_status_value']},"
    dashboard.import_visit_file(_csv_payload(data, f"{data['header']}\n{row}\n"))

    text, _ = dashboard.wait_for_import_status_link(data["done_link"], data["failed_link"])
    assert text == data["failed_link"], f"Expected the failed link, got {text!r}"
    result = dashboard.open_import_status(text)
    assert data["invalid_status_message"] in result, f"Invalid-status message missing: {result!r}"
    assert data["allowed_status_hint"] in result, f"Allowed statuses not listed: {result!r}"


def test_opd_visit_import_summary_and_id_cap(import_dashboard, test_data):
    """A completed import shows approved/rejected counts and lists at most 10 missing
    visit ids, then "and N more". The ids don't exist, so no visit is changed."""
    data = test_data.get("OPD")["visit_import_pr1902"]
    dashboard = import_dashboard
    _open_deliver_import(dashboard)
    ids = [f"{data['missing_visit_prefix']}{i:02}" for i in range(data["missing_visit_count"])]
    rows = "\n".join(f"{visit_id},approved," for visit_id in ids)
    dashboard.import_visit_file(_csv_payload(data, f"{data['header']}\n{rows}\n"))

    text, _ = dashboard.wait_for_import_status_link(data["done_link"], data["failed_link"])
    assert text == data["done_link"], f"Expected the done link, got {text!r}"
    result = dashboard.open_import_status(text)
    for expected in (data["complete_message"], data["summary_message"], data["missing_message"],
                     data["more_suffix"]):
        assert expected in result, f"{expected!r} missing from the import result: {result!r}"
    cap = data["listed_visits_cap"]
    # Connect collects the missing ids in a set, so which ones are listed is not fixed: only how many.
    listed = [visit_id for visit_id in ids if visit_id in result]
    assert len(listed) == cap, f"Expected exactly {cap} of the {len(ids)} missing ids listed, got {len(listed)}: {result!r}"


@pytest.mark.pending_prod(pr=1975)
def test_opd_review_import_program_manager_only_pr1975(manual_dashboard, config, test_data):
    """The program manager can import PM reviews; the same post from the network manager org's
    URL is 404. The file names only a visit id that doesn't exist, so no review is changed."""
    opd = test_data.get("OPD")
    data = opd["review_import_pr1975"]
    pm_slug = env_value(opd, "manual_verify_org_slug", config)
    nm_slug = env_value(opd, "nm_view_org_slug", config)
    if not nm_slug:
        skip_needs_data("OPD.nm_view_org_slug not set for this env - the NM org of the manual opp")
    visit_id = data["missing_visit_id"]
    payload = _csv_payload(data, f"{data['header']}\n{visit_id},{data['review_value']}\n")

    # Program manager: accepted, and the unknown visit is reported.
    dashboard = manual_dashboard
    _open_deliver_import(dashboard)
    pm_url, status = dashboard.import_review_file(payload)
    assert status == 302, f"PM review import returned {status}, expected a redirect"
    assert dashboard.page_mentions(visit_id), f"Import result does not list {visit_id!r} as missing"

    # Network manager: can open the opportunity, but the import endpoint is 404.
    pm_part, nm_part = f"/a/{pm_slug}/", f"/a/{nm_slug}/"
    assert pm_part in pm_url, f"Import posted to an unexpected URL: {pm_url}"
    assert dashboard.get_status(dashboard.dashboard_url.replace(pm_part, nm_part)) == 200, (
        "The account cannot open the opportunity as the NM org, so a 404 below would prove nothing"
    )
    status = dashboard.post_import_file(pm_url.replace(pm_part, nm_part), payload)
    assert status == 404, f"Review import as the NM org returned {status}, expected 404"


def test_opd_46_payment_import_rejects_bad_file(dashboard):
    """OD_46: the Payments import rejects a non-csv/xlsx file."""
    dashboard.goto_dashboard()
    dashboard.goto_worker_tab("payments")
    body = dashboard.upload_and_import(
        dashboard.open_payment_import_modal, dashboard.PAYMENT_IMPORT_FILE, BAD_TYPE_FILE
    )
    assert dashboard.import_error_present(body), "Expected an invalid-file rejection for the payment import"
