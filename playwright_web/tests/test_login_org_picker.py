import pytest

from pages.cchq_home_page import CCHQHomePage
from pages.cchq_login_page import LoginPage
from pages.connect_home_page import ConnectHomePage


@pytest.mark.pending_prod(pr=1899)
def test_multi_org_user_picks_organization_after_login(page, test_data, config, settings):
    """PR 1899: a member of several organizations is asked to pick one right after logging in
    (a fresh browser context remembers none), and picking it opens that organization.

    Reads only - no shared data changes. pending_prod: the picker exists only once PR 1899 is
    deployed; on prod a multi-org login still lands straight on an opportunity list.
    """
    picker = test_data.get("ORG_PICKER_PR1899")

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
    offered = connect_home_page.post_login_picker_organizations()
    missing = [org for org in picker["expected_orgs"] if org not in offered]
    assert not missing, f"Picker is missing organizations {missing}; it offered {offered}"

    connect_home_page.choose_post_login_organization(picker["org_to_pick"])
    assert connect_home_page.is_org_selected(picker["org_to_pick"]), (
        f"Picking '{picker['org_to_pick']}' did not open its opportunity list"
    )
