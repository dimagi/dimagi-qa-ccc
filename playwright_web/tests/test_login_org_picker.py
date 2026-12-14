import pytest

from pages.cchq_home_page import CCHQHomePage
from pages.cchq_login_page import LoginPage
from pages.connect_home_page import ConnectHomePage


def _login_and_stop_on_picker(page, config, settings):
    cchq_login_page = LoginPage(page)
    cchq_home_page = CCHQHomePage(page)

    cchq_login_page.valid_login_cchq(config, settings)
    cchq_home_page.verify_home_page_title("Welcome")

    connect_page = cchq_login_page.navigate_to_connect_page(config)
    connect_home_page = ConnectHomePage(connect_page)

    # Stop on the picker instead of letting the login helper pick an organization for us.
    connect_home_page.signin_to_connect_page_using_cchq(pick_organization=False)

    assert connect_home_page.is_post_login_org_picker_shown(), (
        "Expected the post-login organization picker for a member of several organizations"
    )
    return connect_home_page


@pytest.mark.replaced_by_pr(1918)
def test_multi_org_user_picks_organization_after_login(page, test_data, config, settings):
    """PR 1899: a member of several organizations is asked to pick one right after logging in
    (a fresh browser context remembers none), sees their organizations in alphabetical order,
    and picking one opens that organization.

    Reads only - no shared data changes. pending_prod: the picker exists only once PR 1899 is
    deployed; on prod a multi-org login still lands straight on an opportunity list.
    """
    picker = test_data.get("ORG_PICKER_PR1899")
    connect_home_page = _login_and_stop_on_picker(page, config, settings)

    offered = connect_home_page.post_login_picker_organizations()
    missing = [org for org in picker["expected_orgs"] if org not in offered]
    assert not missing, f"Picker is missing organizations {missing}; it offered {offered}"
    # Compares only the known orgs' relative order, so the DB's collation of other names can't matter.
    listed_order = [org for org in offered if org in picker["expected_orgs"]]
    assert listed_order == sorted(listed_order, key=str.casefold), (
        f"Picker organizations are not in alphabetical order: {offered}"
    )

    connect_home_page.choose_post_login_organization(picker["org_to_pick"])
    assert connect_home_page.is_org_selected(picker["org_to_pick_display_name"]), (
        f"Picking '{picker['org_to_pick']}' did not open its opportunity list"
    )


@pytest.mark.pending_prod(pr=1918)
def test_multi_org_user_picks_organization_after_login_pr1918(page, test_data, config, settings):
    """PR 1899 + PR 1918: as test_multi_org_user_picks_organization_after_login, but the picker now
    lists organization names instead of slugs (SelectOrganizationForm labels, Connect PR 1918).

    Reads only - no shared data changes. Needs both PRs deployed.
    """
    picker = test_data.get("ORG_PICKER_PR1899")
    expected_orgs = picker["expected_orgs_pr1918"]
    connect_home_page = _login_and_stop_on_picker(page, config, settings)

    offered = connect_home_page.post_login_picker_organizations()
    missing = [org for org in expected_orgs if org not in offered]
    assert not missing, f"Picker is missing organizations {missing}; it offered {offered}"
    # Compares only the known orgs' relative order, so the DB's collation of other names can't matter.
    listed_order = [org for org in offered if org in expected_orgs]
    assert listed_order == sorted(listed_order, key=str.casefold), (
        f"Picker organizations are not in alphabetical order: {offered}"
    )

    connect_home_page.choose_post_login_organization(picker["org_to_pick_pr1918"])
    assert connect_home_page.is_org_selected(picker["org_to_pick_display_name"]), (
        f"Picking '{picker['org_to_pick_pr1918']}' did not open its opportunity list"
    )


def test_org_picker_blocks_continue_without_choice(page, config, settings):
    """PR 1899: Continue on the post-login picker with no organization chosen does not open one;
    the user stays on the picker.

    Reads only - no shared data changes.
    """
    connect_home_page = _login_and_stop_on_picker(page, config, settings)

    connect_home_page.continue_post_login_picker_without_choice()

    assert connect_home_page.is_post_login_org_picker_shown(), (
        "Expected to stay on the organization picker after continuing without a choice"
    )
    assert "/opportunity/" not in connect_home_page.page.url, (
        f"Continuing without a choice opened an organization: {connect_home_page.page.url}"
    )
