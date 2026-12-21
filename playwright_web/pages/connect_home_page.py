from urllib.parse import urlsplit

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from pages.base_page import BasePage
from utils.helpers import LocatorLoader, SettingsLoader

locators = LocatorLoader()


def connect_admin_credentials(settings=None):
    """The Connect-native admin account the suite signs in to Connect with (dimagiqa1 - an admin of
    every automation organization on staging and prod). It signs in with email + password at
    /accounts/login/, not through CommCareHQ OAuth: the account has no HQ login.

    Read from env connect_username / connect_password (CI secrets CONNECT_USERNAME /
    CONNECT_PASSWORD), else settings.cfg [connect] username / password, else the existing
    [Automation User] section. HQ-only steps (copying master apps, HQ pages) still use [creds]."""
    settings = settings or SettingsLoader()
    username = (settings.get(section="connect", key="username", env_var="connect_username")
                or settings.get(section="Automation User", key="username"))
    password = (settings.get(section="connect", key="password", env_var="connect_password")
                or settings.get(section="Automation User", key="password"))
    if not username or not password:
        raise RuntimeError(
            "Connect admin credentials missing: set env connect_username / connect_password "
            "(CI secrets CONNECT_USERNAME / CONNECT_PASSWORD) or settings.cfg [connect] username / password"
        )
    return username.strip(), password.strip()


class ConnectHomePage(BasePage):
    LOGIN_WITH_CC_HQ = locators.get("connect_home_page", "login_with_cc_hq")
    AUTHORIZE_BUTTON = locators.get("connect_home_page", "authorize_button")
    AUTHORIZE_SELECT_ALL = locators.get("connect_home_page", "authorize_select_all")
    OPPORTUNITIES_NAVBAR_LINK = locators.get("connect_home_page", "opportunities_navbar_item")
    PROGRAMS_NAVBAR_LINK = locators.get("connect_home_page", "programs_navbar_item")
    NATIVE_LOGIN_EMAIL = locators.get("connect_home_page", "native_login_email")
    NATIVE_LOGIN_PASSWORD = locators.get("connect_home_page", "native_login_password")
    NATIVE_LOGIN_SUBMIT = locators.get("connect_home_page", "native_login_submit")
    NATIVE_LOGIN_ERROR = locators.get("connect_home_page", "native_login_error")
    THIRD_PARTY_LOGIN_FAILURE = locators.get("connect_home_page", "third_party_login_failure")
    ORGANIZATION_CONTAINER = locators.get("connect_home_page", "organization_container")
    ORGANIZATION_DROPDOWN = locators.get("connect_home_page", "organization_dropdown")
    ORGANIZATION_NAME = locators.get("connect_home_page", "organization_name")
    # PR 1899: the post-login organization picker shown to members of several organizations.
    POST_LOGIN_ORG_SELECT = locators.get("connect_home_page", "post_login_org_select_pr1899")
    POST_LOGIN_ORG_CONTINUE = locators.get("connect_home_page", "post_login_org_continue_pr1899")
    POST_LOGIN_ORG_OPTIONS = locators.get("connect_home_page", "post_login_org_options_pr1899")

    NATIVE_LOGIN_TIMEOUT_MS = 60_000

    def sign_in_with_connect_account(self, base_url, username, password):
        """Sign in with a Connect-native account (email + password at /accounts/login/), as the
        viewer and org-member fixtures do, not through CommCareHQ. Raises with the login page's own
        error (wrong credentials, locked, unverified ...) if the sign-in does not complete."""
        self.page.goto(f"{base_url}/accounts/login/", timeout=self.NATIVE_LOGIN_TIMEOUT_MS)
        self.page.wait_for_load_state("load")
        self._submit_native_login(username, password)

    def _submit_native_login(self, username, password):
        """Fill and submit the Connect-native login form on the page already open at /accounts/login/."""
        self.page.locator(self.NATIVE_LOGIN_EMAIL).fill(username)
        self.page.locator(self.NATIVE_LOGIN_PASSWORD).fill(password)
        self.page.locator(self.NATIVE_LOGIN_SUBMIT).first.click()
        # Wait for the redirect itself: the login page is already loaded, so a plain load-state wait can
        # return before the POST has even been answered and the URL would still read as the login page.
        try:
            self.page.wait_for_url(lambda url: "/accounts/login" not in url, timeout=self.NATIVE_LOGIN_TIMEOUT_MS)
        except PlaywrightTimeoutError:
            shown = [t.strip() for t in self.page.locator(self.NATIVE_LOGIN_ERROR).all_inner_texts() if t.strip()]
            raise AssertionError(
                f"Connect login did not complete (still on {self.page.url}); page said: {shown or 'no visible error'}"
            ) from None
        self.page.wait_for_load_state("load")

    def signin_to_connect_as_admin(self, pick_organization=True, settings=None):
        """Sign in to Connect as the automation admin (connect_admin_credentials) with email +
        password, on the page navigate_to_connect_page left at /accounts/login/. Replaces the old
        CommCareHQ OAuth sign-in for everything that only needs Connect.

        PR 1899: a member of several organizations with no remembered one lands on a post-login
        picker. By default this picks an organization so the caller reaches the opportunity list;
        callers then switch with select_organization_from_list. pick_organization=False stops on
        the picker so a test can assert it."""
        if "/accounts/login" not in self.page.url:
            self.page.goto(f"{self._origin()}/accounts/login/", wait_until="domcontentloaded",
                           timeout=self.NATIVE_LOGIN_TIMEOUT_MS)
        username, password = connect_admin_credentials(settings)
        self._submit_native_login(username, password)
        self._wait_for_login_outcome()
        if not pick_organization:
            return
        self._select_organization_if_prompted()
        self.click_organizations_in_sidebar()

    def _origin(self):
        parts = urlsplit(self.page.url)
        return f"{parts.scheme}://{parts.netloc}"

    def _wait_for_login_outcome(self):
        """Wait for the Opportunities link or the PR 1899 picker, whichever shows first. A timeout
        is left for the caller's next step to report with the page it landed on."""
        try:
            (self.page.locator(self.OPPORTUNITIES_NAVBAR_LINK)
             .or_(self.page.locator(self.POST_LOGIN_ORG_SELECT))
             .first.wait_for(state="visible", timeout=self.LOGIN_OUTCOME_TIMEOUT_MS))
        except PlaywrightTimeoutError:
            pass

    def click_organizations_in_sidebar(self):
        try:
            self.click(self.OPPORTUNITIES_NAVBAR_LINK)
        except PlaywrightTimeoutError as exc:
            # Say where the sign-in actually ended up: a bare locator timeout hides whether this was
            # an unhandled post-login screen, an error page or a login that never completed.
            # Only a timeout means "no link"; any other error (page or browser closed ...) propagates as is.
            try:
                shown = " ".join(self.page.locator("body").inner_text(timeout=3000).split())[:400]
                title = self.page.title()
            except Exception:
                shown, title = "<page text unavailable>", "<unavailable>"
            raise AssertionError(
                f"No Opportunities link after Connect sign-in. URL: {self.page.url}; page title: "
                f"{title!r}; page text: {shown!r}"
            ) from exc
        self.page.wait_for_url("**/opportunity/**")

    def click_programs_in_sidebar(self):
        self.click(self.PROGRAMS_NAVBAR_LINK)
        self.page.wait_for_url("**/program/**")

    SIGNIN_ATTEMPTS = 3

    def signin_to_connect_page_using_cchq(self, pick_organization=True):
        """Log in to Connect through CommCare HQ. Connect staging sometimes ends the OAuth round
        trip on 'Third-Party Login Failure' (seen as 30s timeouts waiting for the Opportunities link
        in several tests of one run); the account is fine, so start the login again from Connect's
        root instead of failing the test.

        PR 1899 added a post-login picker: a member of several organizations with no remembered one
        (every fresh browser context) lands on it instead of an opportunity page. By default this
        picks an organization so the caller reaches the app exactly as before; callers then switch
        to the one they need with select_organization_from_list. Pass pick_organization=False to
        stop on the picker so a test can assert it. A no-op on builds without the picker."""
        for attempt in range(1, self.SIGNIN_ATTEMPTS + 1):
            try:
                self.click(self.LOGIN_WITH_CC_HQ)
            except Exception:
                print("Login with CommCareHQ button not shown - continuing")
            self._authorize_if_prompted()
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
        if not pick_organization:
            return
        self._select_organization_if_prompted()
        self.click_organizations_in_sidebar()

    LOGIN_OUTCOME_TIMEOUT_MS = 30_000

    def _third_party_login_failed(self):
        """Wait for whichever login outcome shows first - the Opportunities link (success), the
        post-login organization picker (PR 1899), or the failure page - so a good login adds no
        wait and a slow failure page is still caught."""
        outcome = (
            self.page.locator(self.OPPORTUNITIES_NAVBAR_LINK)
            .or_(self.page.locator(self.POST_LOGIN_ORG_SELECT))
            .or_(self.page.locator(self.THIRD_PARTY_LOGIN_FAILURE))
            .first
        )
        try:
            outcome.wait_for(state="visible", timeout=self.LOGIN_OUTCOME_TIMEOUT_MS)
        except PlaywrightTimeoutError:
            return False  # none appeared: let the caller's next step report the timeout
        return self.page.locator(self.THIRD_PARTY_LOGIN_FAILURE).first.is_visible()

    def _select_organization_if_prompted(self):
        """PR 1899: a member of several organizations lands on a post-login picker instead of an
        opportunity page. Pick the first offered organization to get into the app; callers switch
        to the one they need with select_organization_from_list. A no-op without the picker."""
        # No wait: the login has already waited for its outcome (Opportunities link or picker),
        # so a login that never shows the picker (prod) pays nothing here.
        if not self._locator(self.POST_LOGIN_ORG_SELECT).first.is_visible():
            return
        self._step("Post-login organization picker shown - selecting an organization to continue")
        # The first option that has a value, not a fixed index: don't rely on where the empty prompt sits.
        first_org = self.page.locator(self.POST_LOGIN_ORG_OPTIONS).first.get_attribute("value")
        self._locator(self.POST_LOGIN_ORG_SELECT).select_option(value=first_org)
        self.click(self.POST_LOGIN_ORG_CONTINUE)
        self.page.wait_for_url("**/opportunity/**")

    def is_post_login_org_picker_shown(self, timeout=5000):
        """True when the PR 1899 post-login organization picker is on screen."""
        return self.is_displayed(self.POST_LOGIN_ORG_SELECT, timeout=timeout)

    def post_login_picker_organizations(self):
        """The organization names the post-login picker offers, in listed order (minus the prompt)."""
        return [text.strip() for text in self.page.locator(self.POST_LOGIN_ORG_OPTIONS).all_inner_texts()]

    def choose_post_login_organization(self, organization_name):
        """Pick a named organization in the post-login picker and open it."""
        self.select_by_visible_text(self.POST_LOGIN_ORG_SELECT, organization_name)
        self.click(self.POST_LOGIN_ORG_CONTINUE)
        self.page.wait_for_url("**/opportunity/**")

    def continue_post_login_picker_without_choice(self):
        """Click Continue on the post-login picker with its empty prompt selected. The select is
        required, so the browser may block the submit itself instead of the server re-showing the form."""
        self._locator(self.POST_LOGIN_ORG_SELECT).select_option(index=0)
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
