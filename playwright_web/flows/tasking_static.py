"""Shared entry for journey tests that need the designated static tasking
opportunity (enrolled workers). They skip until TASKING.static_* is filled in."""

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from flows.olp_setup import open_connect_as_org
from pages.cchq_home_page import CCHQHomePage
from pages.cchq_login_page import LoginPage
from pages.connect_worker_visits_page import WorkerVisitsPage
from utils.skips import skip_needs_data, skip_not_applicable

REQUIRED_KEYS = ["static_opp", "static_opp_id", "static_org", "static_worker", "static_task_type"]

# Keys whose value can differ per environment. The rest are shared.
ENV_SPECIFIC_KEYS = REQUIRED_KEYS + ["static_nm_org", "static_nm_org_name", "switch_enabled"]


def env_value(data, key, config):
    """Resolve a key that may differ between environments.

    Follows the convention OLP_1 already uses for domains and api keys: the
    unsuffixed key holds the **prod** value and `<key>_staging` the staging one.
    Falling back to the unsuffixed key means anything identical on both
    environments only has to be written once.
    """
    if config.env == "stage":
        staged = data.get(f"{key}_staging")
        if staged not in (None, ""):
            return staged
    return data.get(key)


def require_static_opp(test_data, config):
    """The TASKING block with env-specific keys resolved for the current environment.

    Returns a copy, so callers read `tasking["static_opp_id"]` as before and get the
    value for the environment under test - pointing a prod run at staging's
    opportunity would otherwise fail in a thoroughly confusing way.
    """
    tasking = dict(test_data.get("TASKING"))
    for key in ENV_SPECIFIC_KEYS:
        tasking[key] = env_value(tasking, key, config)
    missing = [key for key in REQUIRED_KEYS if not tasking.get(key)]
    if missing:
        skip_needs_data(
            f"Static tasking opportunity not configured for env '{config.env}' (missing: "
            + ", ".join(missing)
            + ") - see Tasking_Workflow_Automation_Test_Plan.xlsx Prerequisites"
        )
    return tasking


HYBRID_REQUIRED_KEYS = ["org", "opp_id"]
# Only the opportunity and its task type differ between environments; anything
# identical on both is written once and env_value falls through to it. The mobile
# worker is deliberately absent - it lives in mobile_workers.yaml, resolved by the
# Maestro runner, so web and device cannot disagree about who signs in.
HYBRID_ENV_SPECIFIC_KEYS = ["org", "opp_id", "opportunity_name", "task_type"]


def require_hybrid_opp(test_data, config):
    """The TASKING_HYBRID block resolved for the current environment."""
    hybrid = dict(test_data.get("TASKING_HYBRID"))
    for key in HYBRID_ENV_SPECIFIC_KEYS:
        hybrid[key] = env_value(hybrid, key, config)
    missing = [key for key in HYBRID_REQUIRED_KEYS if not hybrid.get(key)]
    if missing:
        skip_needs_data(
            f"Hybrid tasking opportunity not configured for env '{config.env}' "
            f"(missing: {', '.join(missing)}). It needs an opportunity with the re-learn task "
            "type configured and the mobile worker already delivering."
        )
    return hybrid


def login_to_connect(page, config, settings, organization):
    """CCHQ login + Connect OAuth + org selection (no app copies)."""
    cchq_login_page = LoginPage(page)
    cchq_home_page = CCHQHomePage(page)
    cchq_login_page.valid_login_cchq(config, settings)
    cchq_home_page.verify_home_page_title("Welcome")
    cchq_login_page.dismiss_guide_popup()
    return open_connect_as_org(page, config, organization=organization)


def _switch_off_layout_present(visits):
    """Positively recognise the switch-off Visits page: either the NM review tab-set (a
    manual-review opportunity) or the legacy tab bar, whose only tab is "All (<count>)"
    (any other opportunity, e.g. the static tasking one)."""
    if visits.has_review_tabs():
        return True
    labels = visits.page.locator(visits.ALL_TABS).all_inner_texts()
    return any(label.strip().startswith("All") for label in labels)


def tasks_switch_is_on(connect_page, config, org, opp, worker_user_id):
    """Whether Connect's WORKER_VISITS_TASKS switch is on in this environment.

    The switch is global (waffle `switch_is_active`), not per org. On, Connect shows the
    Tasks dashboard tile and the Visits/Tasks sub-tabs; off, it shows the NM review tabs
    instead. Read it from the worker's Visits page, where exactly one of those two layouts
    renders: True when the Visits/Tasks bar is there, False only when the switch-off layout
    (the NM review tabs, or the legacy All-count tab bar) is positively there. If neither renders the page is broken, so this
    raises instead of guessing - a broken page must fail the test, not skip it.
    """
    base_url = config.get("connect_url")
    connect_page.goto(f"{base_url}/a/{org}/opportunity/{opp}/user_visits/?user={worker_user_id}")
    connect_page.wait_for_load_state("load")
    visits = WorkerVisitsPage(connect_page)
    try:
        if visits.has_visits_tasks_tabs():
            return True
        if _switch_off_layout_present(visits):
            return False
    except PlaywrightTimeoutError:
        pass
    try:
        shown = " | ".join(connect_page.locator(visits.TABS_CONTAINER).first.inner_text().split())
    except PlaywrightTimeoutError:
        shown = "<no tab bar>"
    raise AssertionError(
        f"Neither the Visits/Tasks tabs (switch on) nor the switch-off tabs (NM review or All) rendered "
        f"for {worker_user_id} on {connect_page.url}. Tab bar shows: {shown}"
    )


def skip_if_tasks_switch_off(connect_page, config, org, opp, worker_user_id):
    """Skip a Tasks-UI test when WORKER_VISITS_TASKS is off here.

    Staging keeps it off so the NM review tabs (VV_05, GAP_W_40/43) can be tested, and
    prod keeps it on, so Tasks-UI tests run there. Called only when a Tasks-UI
    expectation is already unmet, so a real regression with the switch on still fails,
    and a worker page that shows neither layout fails too (see tasks_switch_is_on).
    """
    if not tasks_switch_is_on(connect_page, config, org, opp, worker_user_id):
        skip_not_applicable(
            "Tasks UI is hidden because the WORKER_VISITS_TASKS switch is off on "
            f"'{config.env}' (it is global). This test runs where the switch is on."
        )


def verify_tasks_tile_matches_switch(connect_page, config, org, opp, worker_user_id, tile_visible):
    """The Tasks dashboard tile must be present exactly when the switch is on.

    Not a skip: the test has already done its real work by now, so it keeps reporting on
    staging. With the switch on, an absent tile is a regression and fails. With the switch
    off (the switch-off layout positively there) the tile is absent by design, so the
    absence is the correct result and the test carries on and passes.
    """
    if tile_visible:
        return
    if tasks_switch_is_on(connect_page, config, org, opp, worker_user_id):
        raise AssertionError("Tasks tile missing with an active task type")
    print(f"Tasks tile absent as expected: the WORKER_VISITS_TASKS switch is off on '{config.env}'")
