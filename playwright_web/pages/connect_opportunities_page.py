import time
from datetime import datetime

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from pages.base_page import BasePage
from pages.connect_opportunity_list_page import ConnectOpportunityListPage
from utils.helpers import LocatorLoader
from utils.hq_app_copies import app_options_state

locators = LocatorLoader()


class OpportunityFormServerError(Exception):
    """The Create Opportunity form could not be (re)opened because Connect answered with an error
    page (e.g. 502 Bad Gateway) or the form never rendered."""


class ConnectOpportunitiesPage(BasePage):
    OPP_NAME_INPUT = locators.get("connect_opportunities_page", "name_input")
    CHECK_DUPLICATES_CHECKBOX = locators.get("connect_opportunities_page", "check_duplicates_checkbox")
    CHECK_GPS_CHECKBOX = locators.get("connect_opportunities_page", "check_gps_checkbox")
    LOCATION_DISTANCE_INPUT = locators.get("connect_opportunities_page", "location_distance_input")
    VERIFICATION_FLAGS_SAVE_BTN = locators.get("connect_opportunities_page", "verification_flags_save_btn")
    OPP_CURRENCY_INPUT = locators.get("connect_opportunities_page", "currency_input")
    OPP_COUNTRY_INPUT = locators.get("connect_opportunities_page", "country_input")
    OPP_SHORT_DESCRIPTION_INPUT = locators.get("connect_opportunities_page", "short_description_input")
    OPP_HQ_SERVER_DROPDOWN = locators.get("connect_opportunities_page", "hq_server_dropdown")
    OPP_DESCRIPTION_INPUT = locators.get("connect_opportunities_page", "description_input")
    OPP_API_KEY_DROPDOWN = locators.get("connect_opportunities_page", "api_key_dropdown")
    OPP_LEARN_APP_DOMAIN_DROPDOWN = locators.get("connect_opportunities_page", "learn_app_domain_dropdown")
    OPP_DELIVER_APP_DOMAIN_DROPDOWN = locators.get("connect_opportunities_page", "deliver_app_domain_dropdown")
    OPP_LEARN_APP_DROPDOWN = locators.get("connect_opportunities_page", "learn_app_dropdown")
    OPP_DELIVER_APP_DROPDOWN = locators.get("connect_opportunities_page", "deliver_app_dropdown")
    OPP_LEARN_APP_DESCRIPTION_INPUT = locators.get("connect_opportunities_page", "learn_app_description")
    OPP_LEARN_APP_PASSING_SCORE_INPUT = locators.get("connect_opportunities_page", "learn_app_passing_score_input")
    SUBMIT_BUTTON = locators.get("connect_opportunities_page", "submit_button")

    ADD_PAYMENT_UNIT_BUTTON = locators.get("connect_opportunities_page", "add_payment_btn")
    AMOUNT_INPUT = locators.get("connect_opportunities_page", "amount_input")
    MAX_TOTAL_INPUT = locators.get("connect_opportunities_page", "max_total_input")
    MAX_DAILY_INPUT = locators.get("connect_opportunities_page", "max_daily_input")
    START_DATE_INPUT = locators.get("connect_opportunities_page", "start_date_input")
    END_DATE_INPUT = locators.get("connect_opportunities_page", "end_date_input")
    REQUIRED_DELIVER_UNITS_SECTION = locators.get("connect_opportunities_page", "required_delivery_section")
    PAYMENT_UNITS_TABLE = locators.get("connect_opportunities_page", "payment_units_table")
    MAX_CONNECT_WORKERS_INPUT = locators.get("connect_opportunities_page", "max_connect_workers")
    SETUP_BUDGET_BUTTON = locators.get("connect_opportunities_page", "setup_budget_btn")
    TOTAL_BUDGET_INPUT = locators.get("connect_opportunities_page", "total_budget_input")
    PAGE_SIZE = locators.get("connect_opportunities_page", "page_size")
    FORM_FIELD_ERRORS = locators.get("connect_opportunities_page", "form_field_errors")
    ORGANIZATION_DROPDOWN = locators.get("connect_opportunities_page", "organization_dropdown")

    def __init__(self, page):
        super().__init__(page)
        self.opp_full_name = None

    def enter_name_in_opportunity(self, value):
        timestamp = datetime.now().strftime("%d-%b-%Y : %H:%M")
        self.opp_full_name = f"{value}_{timestamp}"
        self.page.locator(self.OPP_NAME_INPUT).first.fill(self.opp_full_name)
        return self.opp_full_name

    def select_currency_in_opportunity(self, value):
        self.select_by_visible_text(self.OPP_CURRENCY_INPUT, value)

    def select_country_in_opportunity(self, value):
        self.select_by_visible_text(self.OPP_COUNTRY_INPUT, value)

    def select_network_manager_organization(self, value):
        self.scroll_into_view(self.ORGANIZATION_DROPDOWN)
        self.select_by_visible_text(self.ORGANIZATION_DROPDOWN, value)

    def enter_short_description_in_opportunity(self, value):
        self.page.locator(self.OPP_SHORT_DESCRIPTION_INPUT).first.fill(value)

    def enter_description_in_opportunity(self, value):
        self.page.locator(self.OPP_DESCRIPTION_INPUT).first.fill(value)

    def select_hq_server_in_opportunity(self, value):
        self.select_by_visible_text(self.OPP_HQ_SERVER_DROPDOWN, value)
        self.page.wait_for_timeout(3000)

    def select_api_key_in_opportunity(self, value):
        self.wait_for_select_options_loaded(self.OPP_API_KEY_DROPDOWN)
        self.select_by_visible_text(self.OPP_API_KEY_DROPDOWN, value)

    def select_learn_app_domain_in_opportunity(self, value):
        self.scroll_into_view(self.OPP_LEARN_APP_DOMAIN_DROPDOWN)
        self.select_by_visible_text(self.OPP_LEARN_APP_DOMAIN_DROPDOWN, value)

    def select_deliver_app_domain_in_opportunity(self, value):
        self.scroll_into_view(self.OPP_DELIVER_APP_DOMAIN_DROPDOWN)
        self.select_by_visible_text(self.OPP_DELIVER_APP_DOMAIN_DROPDOWN, value)

    def _wait_for_hq_app_options(self, app_selector, domain_selector, timeout=90000, refetches=1):
        """Wait for an htmx-loaded learn/deliver app list, failing fast on Connect's HQ error.

        Connect fills the app <select> from CommCare HQ and gives up after 30s,
        leaving the single option "Couldn't load apps from CommCare HQ. Try
        again." - no real options ever follow, so a plain wait burns the whole
        timeout. On that message, re-fire the fetch (a change event on the domain
        select) up to `refetches` times, then fail naming the likely cause.
        """
        deadline = time.monotonic() + timeout / 1000
        attempts_left = refetches
        while True:
            texts = self.page.locator(f"{app_selector} option").all_inner_texts()
            state = app_options_state(texts)
            disabled = self.page.locator(app_selector).first.is_disabled()
            if state == "ready" and not disabled:
                return
            if state == "hq_error":
                if attempts_left <= 0:
                    raise AssertionError(
                        f"Connect could not load the app list from CommCare HQ for {app_selector} "
                        f"({texts[0].strip()!r}). Connect gives up on HQ after 30s; a usual cause is "
                        "too many apps in the HQ project (old 'Learn App [...]' / 'Delivery App [...]' "
                        "copies) - delete stale copies there."
                    )
                attempts_left -= 1
                self._step(f"HQ app list failed for {app_selector} - re-fetching via {domain_selector}")
                self._locator(domain_selector).dispatch_event("change")
                deadline = max(deadline, time.monotonic() + 45)
            if time.monotonic() > deadline:
                raise AssertionError(f"App options never loaded in {app_selector}; last options: {texts}")
            self.page.wait_for_timeout(1000)

    def select_learn_app_in_opportunity(self, value):
        self.scroll_into_view(self.OPP_LEARN_APP_DROPDOWN)
        self._wait_for_hq_app_options(self.OPP_LEARN_APP_DROPDOWN, self.OPP_LEARN_APP_DOMAIN_DROPDOWN)
        self.select_by_visible_text(self.OPP_LEARN_APP_DROPDOWN, value)

    def select_deliver_app_in_opportunity(self, value):
        self.scroll_into_view(self.OPP_DELIVER_APP_DROPDOWN)
        self._wait_for_hq_app_options(self.OPP_DELIVER_APP_DROPDOWN, self.OPP_DELIVER_APP_DOMAIN_DROPDOWN)
        self.select_by_visible_text(self.OPP_DELIVER_APP_DROPDOWN, value)

    def enter_learn_app_description_in_opportunity(self, value):
        self.scroll_into_view(self.OPP_LEARN_APP_DESCRIPTION_INPUT)
        self.page.locator(self.OPP_LEARN_APP_DESCRIPTION_INPUT).first.fill(value)

    def enter_passing_score_in_opportunity(self, value):
        self.scroll_into_view(self.OPP_LEARN_APP_PASSING_SCORE_INPUT)
        self.page.locator(self.OPP_LEARN_APP_PASSING_SCORE_INPUT).first.fill(value)

    def click_submit_btn(self):
        self.scroll_into_view(self.SUBMIT_BUTTON)
        self.click(self.SUBMIT_BUTTON, force=True)

    def click_add_payment_unit_button(self):
        self.click(self.ADD_PAYMENT_UNIT_BUTTON)
        self.page.wait_for_url("**/payment_units/create**")

    def enter_amount_in_payment_unit_of_opportunity(self, value):
        self.page.locator(self.AMOUNT_INPUT).first.fill(value)

    def enter_max_daily_in_payment_unit_of_opportunity(self, value):
        self.page.locator(self.MAX_DAILY_INPUT).first.fill(value)

    def enter_max_total_in_payment_unit_of_opportunity(self, value):
        self.page.locator(self.MAX_TOTAL_INPUT).first.fill(value)

    def enter_start_date_in_payment_unit_of_opportunity(self, value):
        self.scroll_into_view(self.START_DATE_INPUT)
        self.enter_date(self.START_DATE_INPUT, value)

    def enter_end_date_in_payment_unit_of_opportunity(self, value):
        self.scroll_into_view(self.END_DATE_INPUT)
        self.enter_date(self.END_DATE_INPUT, value)

    def select_required_deliver_units_checkbox(self, required_text):
        section = self.page.locator(self.REQUIRED_DELIVER_UNITS_SECTION).first
        label = section.locator(locators.get("connect_opportunities_page", "label_by_text").format(required_text=required_text))
        checkbox = label.locator("input")
        if not checkbox.is_checked():
            label.click()

    def verify_payment_unit_present(self, payment_unit_name):
        table = self.page.locator(self.PAYMENT_UNITS_TABLE).first
        rows = table.locator(locators.get("connect_opportunities_page", "data_rows_no_detail"))
        for i in range(rows.count()):
            unit_name_cell = rows.nth(i).locator(locators.get("connect_opportunities_page", "row_second_cell"))
            if unit_name_cell.inner_text().strip() == payment_unit_name:
                return
        raise AssertionError(f"Payment Unit '{payment_unit_name}' not found in UI table")

    def click_setup_budget_button(self):
        self.click(self.SETUP_BUDGET_BUTTON)
        self.page.wait_for_url("**/finalize/**")

    def enter_max_connect_workers_in_budget(self, value):
        self.page.locator(self.MAX_CONNECT_WORKERS_INPUT).first.fill(value)

    def verify_total_budget_value(self, value):
        self.page.wait_for_timeout(1000)
        actual_value = self.page.locator(self.TOTAL_BUDGET_INPUT).first.input_value()
        assert actual_value == value, f"Expected total budget value to be '{value}', but got '{actual_value}'"

    def fill_opportunity_form(self, data, learn_app, delivery_app, env, network_manager=None):
        env_suffix = f"_{env}" if env == "staging" else ""
        opp_name = self.enter_name_in_opportunity(data["opportunity_name"])
        if network_manager:
            # Currency/country are inherited (read-only) from the Program for managed opportunities.
            self.select_network_manager_organization(network_manager)
        else:
            self.select_currency_in_opportunity(data["currency"])
            self.select_country_in_opportunity(data["country"])
        self.enter_short_description_in_opportunity(data["short_description"])
        self.enter_description_in_opportunity(data["description"])
        self.select_hq_server_in_opportunity(data[f"hq_server{env_suffix}"])
        self.select_api_key_in_opportunity(data[f"api_key{env_suffix}"])
        self.select_learn_app_domain_in_opportunity(data[f"learn_app_domain{env_suffix}"])
        self.select_deliver_app_domain_in_opportunity(data[f"deliver_app_domain{env_suffix}"])
        self.select_learn_app_in_opportunity(learn_app)
        self.select_deliver_app_in_opportunity(delivery_app)
        self.enter_learn_app_description_in_opportunity(data["learn_app_description"])
        self.enter_passing_score_in_opportunity(data["passing_score"])
        return opp_name

    FORM_ATTEMPTS = 4
    # Connect staging sometimes answers the form URL with '502 Bad Gateway' for a few minutes
    # (seen on stage runs of test_olp_01_02_03); reloading straight away gets the same error
    # page. Before re-opening, poll the URL until it stops answering 5xx, within this bound.
    FORM_RECOVERY_WAIT_MS = 300_000
    FORM_RECOVERY_POLL_MS = 10_000

    def _wait_until_form_url_serves(self, url):
        """Poll `url` (same session cookies) until it stops answering 5xx, so the retry starts as
        soon as staging recovers. Raises OpportunityFormServerError naming the last status if it
        is still failing after FORM_RECOVERY_WAIT_MS."""
        deadline = time.monotonic() + self.FORM_RECOVERY_WAIT_MS / 1000
        while True:
            try:
                status = self.page.request.get(url, timeout=30000).status
            except PlaywrightError as error:  # connection reset / timeout counts as not recovered
                status = f"no response ({type(error).__name__})"
            if isinstance(status, int) and status < 500:
                return
            if time.monotonic() >= deadline:
                raise OpportunityFormServerError(
                    f"Connect still answered the form URL with HTTP {status} after "
                    f"{self.FORM_RECOVERY_WAIT_MS // 1000}s of polling"
                )
            self._step(f"Form URL answered HTTP {status}; polling again in {self.FORM_RECOVERY_POLL_MS // 1000}s")
            self.page.wait_for_timeout(self.FORM_RECOVERY_POLL_MS)

    def _form_page_state(self):
        """What the page shows right now (title and the start of its text), for failure messages."""
        try:
            title = self.page.title()
            body = " ".join(self.page.locator("body").inner_text(timeout=5000).split())[:150]
        except Exception as error:  # diagnostics must never mask the real failure
            return f"<page state unavailable: {type(error).__name__}>"
        return f"title={title!r} text={body!r}"

    def _reopen_opportunity_form(self):
        """Re-open the form by URL (not reload, so a half-loaded page cannot hang it) and
        wait until the form is really there before anyone fills it. The app dropdowns are
        fetched from CommCare HQ on load and can sit on 'Loading...' for minutes; a fresh
        load is the only thing that retries that fetch. The fill steps then wait for the
        learn/deliver app dropdowns to have options before selecting from them.

        A 5xx answer (Connect staging's '502 Bad Gateway') is reported with its status and
        retried once the URL stops answering 5xx, instead of waiting 60s for a field that cannot appear."""
        self._wait_until_form_url_serves(self.page.url)
        response = self.page.goto(self.page.url, wait_until="commit", timeout=120000)
        status = response.status if response else None
        if status is not None and status >= 500:
            raise OpportunityFormServerError(
                f"Connect answered the form URL with HTTP {status} {response.status_text}; {self._form_page_state()}"
            )
        self.page.wait_for_load_state("domcontentloaded", timeout=120000)
        try:
            self.page.locator(self.OPP_NAME_INPUT).first.wait_for(state="visible", timeout=60000)
        except PlaywrightTimeoutError as error:
            raise OpportunityFormServerError(
                f"The form's name field never appeared (HTTP {status}); {self._form_page_state()}"
            ) from error

    def create_opportunity_in_connect_page(self, data, learn_app, delivery_app, env, network_manager=None):
        self.page.wait_for_timeout(5000)
        last_error = None
        for attempt in range(1, self.FORM_ATTEMPTS + 1):
            try:
                if attempt > 1:
                    self._reopen_opportunity_form()
                opp_name = self.fill_opportunity_form(data, learn_app, delivery_app, env, network_manager)
                break
            except (PlaywrightTimeoutError, OpportunityFormServerError) as error:  # only load/server errors are retried
                # Log why each attempt failed: a retry used to hide it, leaving only the
                # last timeout in the report.
                last_error = error
                self._step(
                    f"Opportunity form attempt {attempt}/{self.FORM_ATTEMPTS} failed "
                    f"({type(error).__name__}: {str(error)[:300]})"
                )
        else:
            raise AssertionError(
                f"Opportunity form could not be filled after {self.FORM_ATTEMPTS} attempts; last error: {last_error}"
            ) from last_error
        # Submit once, outside the retry loop: a retry after a submit that went through
        # would re-open a page that is no longer the form and could create a second
        # opportunity (this also runs on prod).
        self.click_submit_btn()
        self.page.wait_for_timeout(3000)
        return opp_name

    def create_payment_unit_in_connect_page(self, data, days=7, start_offset_days=2):
        self.click_add_payment_unit_button()
        self.enter_name_in_opportunity(data["payment_unit_name"])
        self.enter_amount_in_payment_unit_of_opportunity(data["amount"])
        self.enter_description_in_opportunity(data["description"])
        self.enter_max_total_in_payment_unit_of_opportunity(data["max_total"])
        self.enter_max_daily_in_payment_unit_of_opportunity(data["max_daily"])
        start, end = self.generate_date_range(days, start_offset_days)
        self.enter_start_date_in_payment_unit_of_opportunity(start)
        self.enter_end_date_in_payment_unit_of_opportunity(end)
        self.select_required_deliver_units_checkbox(data["required_deliver_units"])
        self.click_submit_btn()
        self.page.wait_for_timeout(3000)
        self.verify_payment_unit_present(self.opp_full_name)

    def setup_budget_in_connect_page(self, data, days=7, start_offset_days=2):
        self.click_setup_budget_button()
        start, end = self.generate_date_range(days, start_offset_days)
        self.enter_start_date_in_payment_unit_of_opportunity(start)
        self.enter_end_date_in_payment_unit_of_opportunity(end)
        self.enter_max_connect_workers_in_budget(data["no_of_connect_workers"])
        self.verify_total_budget_value(data["total_budget_value"])
        self.click_submit_btn()
        self.page.wait_for_timeout(3000)
        # A rejected budget re-renders the form with field errors and leaves the
        # opportunity unfinished; without this check the run carried on and failed
        # minutes later as an invite that never appeared.
        errors = [t.strip() for t in self.page.locator(self.FORM_FIELD_ERRORS).all_inner_texts() if t.strip()]
        assert not errors, f"Budget was not saved: {errors}"

    def click_opportunity_in_opportunity(self, value, exact=True):
        """exact=False matches by substring, for data that names a family of rows
        (OLP_4: 'Demo Opportunity' for the dated 'Demo Opportunity_<date>' rows)."""
        self.page.wait_for_timeout(5000)
        try:
            self.select_by_visible_text(self.PAGE_SIZE, "100")
            self.page.wait_for_timeout(10000)
        except Exception:
            print("Dropdown not present")
        link = ConnectOpportunityListPage.ROW_LINK_BY_EXACT_NAME.format(name=value)
        if not exact:
            link = ConnectOpportunityListPage.ROW_LINK_BY_NAME.format(name=value)
        if self.page.locator(link).count() == 0:
            # The list opens on default filters (Active, non-test only - CCCT-2882)
            # and a freshly created opportunity is test/non-active, so it is hidden.
            ConnectOpportunityListPage(self.page).show_all_opportunities()
        self.click(link)
        self.page.wait_for_timeout(3000)

    def ensure_verification_flags(self, base_url, org_slug, opp_id, duplicate, gps, location_m):
        """Set the opportunity's Check Duplicates, Check GPS and Location Distance
        (metres, 0 = off) verification flags, saving only if something differs.
        A flagged visit is never auto-approved, so these hold visits for review.
        Only opportunities without automatic visit verification offer them."""
        url = f"{base_url}/a/{org_slug}/opportunity/{opp_id}/verification_flags_config/"

        def current():
            self.page.goto(url)
            self.page.wait_for_load_state("load")
            dup = self.page.locator(self.CHECK_DUPLICATES_CHECKBOX).first
            assert dup.count() > 0, (
                "No Check Duplicates option - the opportunity still verifies visits automatically")
            return (dup.is_checked(), self.page.locator(self.CHECK_GPS_CHECKBOX).first.is_checked(),
                    int(self.page.locator(self.LOCATION_DISTANCE_INPUT).first.input_value() or 0))

        wanted = (duplicate, gps, location_m)
        if current() == wanted:
            self._step(f"Verification flags already duplicate/gps/location = {wanted}")
            return
        self.page.locator(self.CHECK_DUPLICATES_CHECKBOX).first.set_checked(duplicate)
        self.page.locator(self.CHECK_GPS_CHECKBOX).first.set_checked(gps)
        self.page.locator(self.LOCATION_DISTANCE_INPUT).first.fill(str(location_m))
        self.click(self.VERIFICATION_FLAGS_SAVE_BTN)
        self.page.wait_for_load_state("load")
        saved = current()
        assert saved == wanted, f"Verification flags read {saved} after Save, expected {wanted}"
        self._step(f"Verification flags set: duplicate/gps/location = {wanted}")
