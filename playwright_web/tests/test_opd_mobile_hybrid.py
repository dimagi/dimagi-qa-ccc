"""Opportunity Dashboard OD_8 / OD_15 - the mobile halves (CCCT-2797).

test_opd_budget.py and test_opd_budget_mutations.py cover what the PM sees on
web. What the worker sees needs a device, so this is a web -> mobile hybrid in
the shape of test_e2e_relearn_lifecycle: web acts, then a BrowserStack Maestro
session signs in as the worker and asserts the outcome.

Both cases share one device session (two flows in one build) - a second build
would cost a second cold start for no extra coverage. Web does both actions
first, because a Maestro build cannot pause for web midway.

Staging only, and on demand: it sends a real push and changes a real claim
limit (reverted in `finally`, so the run is net-zero).
"""

import time

import pytest

from flows.olp_setup import PM_ORG
from flows.tasking_static import env_value, login_to_connect
from pages.connect_opportunity_dashboard_page import OpportunityDashboardPage
from utils.skips import skip_needs_data, skip_not_applicable


def _hybrid_block(test_data, config):
    block = dict(test_data.get("OPD_HYBRID") or {})
    for key in ("org", "opp_id", "opportunity_name"):
        block[key] = env_value(block, key, config)
    missing = [k for k in ("org", "opp_id", "opportunity_name") if not block.get(k)]
    if missing:
        skip_needs_data(
            f"OPD_HYBRID not configured for env '{config.env}' (missing: {', '.join(missing)}). It needs an "
            "opportunity whose mobile worker has accepted the invite and claimed (is delivering)."
        )
    return block


@pytest.mark.on_demand
def test_opd_mobile_message_and_budget(page, test_data, config, settings, record_property):
    """OD_8 + OD_15 (device halves).

    OD_8: a message sent from the dashboard's Send Message page is listed in the
    worker's notification history on the app (od_message_history.yaml). The body
    carries a per-run stamp so an older run's row cannot satisfy it. The live
    notification shade cannot be checked: the push goes out before the device
    session has signed in (see the flow's header).

    OD_15: raising the worker's visits on the Add Budget page changes the visit
    total the app shows - the "N of <max>" Visit Progress denominator equals the
    worker's new "Max Visits" (od_visit_count.yaml). Reverted afterwards.
    """
    if config.env == "prod":
        skip_not_applicable("OD_8/OD_15 mobile hybrid runs on staging only (assert-and-skip on prod).")

    hybrid = _hybrid_block(test_data, config)
    flow_message, flow_visits = hybrid["flow_message"], hybrid["flow_visits"]
    increase = int(hybrid.get("budget_increase", 1))

    # The worker is resolved from mobile_workers.yaml, the source the device signs in
    # from, so the name web selects and the account the device uses are the same.
    from flows.mobile_runner import env_by_flow, run_flows

    worker = env_by_flow([flow_message], config.env)[flow_message]
    worker_name = worker["USERNAME"]

    connect_page = login_to_connect(page, config, settings, PM_ORG)
    dashboard = OpportunityDashboardPage(connect_page)
    connect_page.goto(f"{config.get('connect_url')}/a/{hybrid['org']}/opportunity/{hybrid['opp_id']}/")
    connect_page.wait_for_load_state("load")
    dashboard.verify_loaded()
    dashboard.dashboard_url = connect_page.url

    # --- WEB, OD_8: send the message ---
    stamp = str(int(time.time()))[-6:]
    message_body = f"{hybrid.get('message_title', 'OD8 automation')} {stamp}"
    dashboard.open_send_message()
    if not dashboard.send_message_worker_present(worker_name):
        skip_needs_data(
            f"Worker {worker_name!r} is not offered on Send Message - only workers who accepted "
            "the invite on their device are listed."
        )
    assert dashboard.send_message(worker_name, hybrid.get("message_title", "OD8 automation"), message_body), (
        "Send Message did not submit - the page was not left for the opportunity"
    )
    print(f"STEP [OD_8] Message sent to {worker_name!r}: {message_body!r}")

    # --- WEB, OD_15: raise the worker's visits ---
    dashboard.goto_add_budget()
    if not dashboard.add_budget_has_worker(worker_name):
        skip_needs_data(f"Worker {worker_name!r} has no claim on the Add Budget page - nothing to raise")
    before = dashboard.add_budget_max_visits_for(worker_name)

    increased = False
    try:
        assert dashboard.apply_budget_change(increase, "increase_visits", worker_name), (
            f"Raising {worker_name!r}'s visits by {increase} did not show the success message"
        )
        increased = True
        dashboard.goto_add_budget()
        after = dashboard.add_budget_max_visits_for(worker_name)
        # By N per payment unit (OD_11), so a positive multiple of N.
        assert after > before and (after - before) % increase == 0, (
            f"Max Visits did not rise by a multiple of {increase} (before={before}, after={after})"
        )
        print(f"STEP [OD_15] Max Visits for {worker_name!r}: {before} -> {after}")

        # --- DEVICE: one session, both checks ---
        device_env = {
            **worker,
            "OPPORTUNITY": hybrid["opportunity_name"],
            "MESSAGE_BODY": message_body,
            "MAX_VISITS": str(after),
        }
        summary = run_flows(
            flows=[flow_message, flow_visits], env=device_env, reports=False, app_env=config.env
        )
        record_property("browserstack_build", summary.get("build_url"))
        print(f"STEP [Hybrid] {flow_message} + {flow_visits} -> {summary['status']} ({summary['build_url']})")
        assert summary["status"] == "SUCCESS", (
            f"Device flows did not pass: {summary['passed']} passed / {summary['failed']} failed - "
            f"see {summary['build_url']}"
        )
    finally:
        if increased:
            # The device session can outlast the web session's idle timeout, so
            # apply_budget_change reopens the page itself.
            dashboard.apply_budget_change(increase, "decrease_visits", worker_name)
            dashboard.goto_add_budget()
            restored = dashboard.add_budget_max_visits_for(worker_name)
            assert restored == before, f"REVERT FAILED for {worker_name!r}: before={before}, restored={restored}"
            print(f"STEP [OD_15] Reverted Max Visits for {worker_name!r} to {restored}")
