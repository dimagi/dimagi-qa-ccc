from urllib.parse import urlsplit

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from pages.base_page import BasePage
from utils.helpers import LocatorLoader

locators = LocatorLoader()


class ConnectHomePage(BasePage):
    LOGIN_WITH_CC_HQ = locators.get("connect_home_page", "login_with_cc_hq")
    AUTHORIZE_BUTTON = locators.get("connect_home_page", "authorize_button")
    AUTHORIZE_SELECT_ALL = locators.get("connect_home_page", "authorize_select_all")
    OPPORTUNITIES_NAVBAR_LINK = locators.get("connect_home_page", "opportunities_navbar_item")
    PROGRAMS_NAVBAR_LINK = locators.get("connect_home_page", "programs_navbar_item")
    THIRD_PARTY_LOGIN_FAILURE = locators.get("connect_home_page", "third_party_login_failure")
    ORGANIZATION_CONTAINER = locators.get("connect_home_page", "organization_container")
    ORGANIZATION_DROPDOWN = locators.get("connect_home_page", "organization_dropdown")
    ORGANIZATION_NAME = locators.get("connect_home_page", "organization_name")
    POST_LOGIN_ORG_SELECT = locators.get("connect_home_page", "post_login_org_select_pr1882")
    POST_LOGIN_ORG_CONTINUE = locators.get("connect_home_page", "post_login_org_continue_pr1882")

    def click_organizations_in_sidebar(self):
        self.click(self.OPPORTUNITIES_NAVBAR_LINK)
        self.page.wait_for_url("**/opportunity/**")

    def click_programs_in_sidebar(self):
        self.click(self.PROGRAMS_NAVBAR_LINK)
        self.page.wait_for_url("**/program/**")

    SIGNIN_ATTEMPTS = 3

    def signin_to_connect_page_using_cchq(self):
        """Log in to Connect through CommCare HQ. Connect staging sometimes ends the OAuth round
        trip on 'Third-Party Login Failure' (seen as 30s timeouts waiting for the Opportunities link
        in several tests of one run); the account is fine, so start the login again from Connect's
        root instead of failing the test."""
        for attempt in range(1, self.SIGNIN_ATTEMPTS + 1):
            try:
                self.click(self.LOGIN_WITH_CC_HQ)
            except Exception:
                print("Login with CommCareHQ button not shown - continuing")
            self._authorize_if_prompted()
            self._clear_post_login_org_picker()
            if not self._third_party_login_failed():
                break
            self._step(f"Connect login attempt {attempt}/{self.SIGNIN_ATTEMPTS} ended on 'Third-Party Login Failure'")
            if attempt == self.SIGNIN_ATTEMPTS:
                raise AssertionError(
                    f"Connect login via CommCare HQ ended on 'Third-Party Login Failure' {self.SIGNIN_ATTEMPTS} times"
                )
            parts = urlsplit(self.page.url)
            self.page.wait_for_timeout(5000 * attempt)
            self.page.goto(f"{parts.scheme}://{parts.netloc}/", wait_until="domcontentloaded", timeout=90000)
        self.click_organizations_in_sidebar()

    LOGIN_OUTCOME_TIMEOUT_MS = 30_000

    def _third_party_login_failed(self):
        """Wait for whichever login outcome shows first - the Opportunities link (success) or the
        failure page - so a good login adds no wait and a slow failure page is still caught."""
        outcome = self.page.locator(self.OPPORTUNITIES_NAVBAR_LINK).or_(self.page.locator(self.THIRD_PARTY_LOGIN_FAILURE)).first
        try:
            outcome.wait_for(state="visible", timeout=self.LOGIN_OUTCOME_TIMEOUT_MS)
        except PlaywrightTimeoutError:
            return False  # neither appeared: let click_organizations_in_sidebar report the timeout
        return self.page.locator(self.THIRD_PARTY_LOGIN_FAILURE).first.is_visible()

    def _clear_post_login_org_picker(self):
        """Pass the post-login organization picker added by Connect PR #1882.

        A user in several organizations with no remembered one lands on this picker right
        after login, before any page with the app sidebar, so click_organizations_in_sidebar
        would find no Opportunities link. Picking any organization enters the app; the caller's
        select_organization_from_list then switches to the one it wants. A no-op where the PR
        is not deployed, or the account has one organization or a remembered one, so the login
        on those builds is unchanged. Waits on the picker, the Opportunities link and the
        failure page together, so a normal login adds no wait."""
        picker = self.page.locator(self.POST_LOGIN_ORG_SELECT)
        settled = picker.or_(self.page.locator(self.OPPORTUNITIES_NAVBAR_LINK)).or_(
            self.page.locator(self.THIRD_PARTY_LOGIN_FAILURE)
        ).first
        try:
            settled.wait_for(state="visible", timeout=self.LOGIN_OUTCOME_TIMEOUT_MS)
        except PlaywrightTimeoutError:
            return  # neither appeared: _third_party_login_failed / the sidebar click reports it
        if not picker.first.is_visible():
            return
        slug = picker.first.evaluate("el => (Array.from(el.options).find(o => o.value) || {}).value || ''")
        assert slug, "Post-login organization picker offered no organization"
        self._step(f"post-login organization picker shown - entering the app as '{slug}'")
        picker.first.select_option(value=slug)
        self.click(self.POST_LOGIN_ORG_CONTINUE)
        self.page.wait_for_load_state("load")

    def _authorize_if_prompted(self):
        """Clear CommCare HQ's OAuth consent screen if it appears.

        First-time authorization (and every run under a fresh Playwright context,
        which carries no prior grant) shows an "Authorize commcare_connect?" screen.
        Its Authorize button stays disabled until at least one project space is
        granted, so select all first, then authorize. When the screen is absent
        (already authorized in this context) both steps no-op.
        """
        try:
            self.page.locator(self.AUTHORIZE_BUTTON).first.wait_for(state="visible", timeout=10000)
        except Exception:
            print("No OAuth consent screen - already authorized")
            return
        try:
            self.click(self.AUTHORIZE_SELECT_ALL)
        except Exception:
            print("No project-space selector on consent screen")
        self.click(self.AUTHORIZE_BUTTON)
        self.page.wait_for_load_state("load")

    def is_org_selected(self, organization_name):
        self.page.wait_for_timeout(1000)
        return organization_name in self.get_text(self.ORGANIZATION_NAME)

    def select_organization_from_list(self, organization_name):
        if self.is_org_selected(organization_name):
            print(f"{organization_name} organization is already selected")
            return
        self.click(self.ORGANIZATION_DROPDOWN)
        container = self.page.locator(self.ORGANIZATION_CONTAINER).first
        # Match the row's FIRST paragraph, which is the organisation's name. Matching
        # any paragraph also matches the role line underneath it, and on prod three
        # organisations hold the role "Network Manager" while one is *named* "Network
        # Manager" - so the looser form is ambiguous and fails strict mode.
        item = container.locator(locators.get("connect_home_page", "org_list_item_by_name").format(organization_name=organization_name))
        try:
            item.wait_for(state="visible", timeout=15000)
        except Exception:
            offered = [t.replace("\n", " / ").strip() for t in container.locator(locators.get("connect_home_page", "org_list_items")).all_inner_texts()]
            raise AssertionError(
                f"Organisation '{organization_name}' is not in the switcher. Offered: {offered or 'none'}"
            ) from None
        item.click()
        # The new switcher (stage) only marks the choice; the org changes on Apply. The
        # old one (prod) switches on the click itself and has no Apply button.
        apply_selector = locators.get("connect_home_page", "organization_apply_button")
        try:
            self.page.locator(apply_selector).first.wait_for(state="visible", timeout=5000)
            has_apply = True
        except PlaywrightTimeoutError:
            has_apply = False
            print("No Apply button - switcher applied the organization on click")
        if has_apply:
            # Outside the try: a failed Apply click must fail here, not be swallowed.
            self.click(apply_selector)
        self.page.wait_for_load_state("load")
        assert self.is_org_selected(organization_name), (
            f"Switching to organisation '{organization_name}' did not take effect"
        )
        # Apply now lands on the organization settings page; callers expect the
        # opportunity list, which is where picking an org used to land.
        self.click_organizations_in_sidebar()
