import os
import re
from datetime import datetime

from pages.base_page import BasePage
from utils.helpers import LocatorLoader
from utils.hq_app_copies import HqAppCopy, app_ref_from_url, copy_app_name, hq_target, is_automation_copy

locators = LocatorLoader()


class CCHQApplicationPage(BasePage):
    SIDEBAR_SETTINGS_ICON = locators.get("cchq_application_page", "sidebar_settings_icon")
    SETTINGS_TAB_BY_NAME = locators.get("cchq_application_page", "settings_tab_by_name")
    COPY_APP_TO_PROJECT_DROPDOWN = locators.get("cchq_application_page", "copy_app_to_project_dropdown")
    NAME_INPUT = locators.get("cchq_application_page", "name_input")
    COPY_BUTTON = locators.get("cchq_application_page", "copy_button")
    MAKE_NEW_VERSION_BUTTON = locators.get("cchq_application_page", "make_new_version_button")
    RELEASED_BUTTON = locators.get("cchq_application_page", "released_button")

    # Staging HQ can take over 30s (Playwright's request default) to answer.
    HQ_REQUEST_TIMEOUT_MS = 90000

    # Set by _create_copy to the HqAppCopy it just made.
    last_copy = None

    def click_sidebar_settings_icon(self):
        self.click(self.SIDEBAR_SETTINGS_ICON)
        self.page.wait_for_load_state("load")
        assert "/settings/" in self.page.url

    def click_tab_by_name_in_application_settings(self, tab_name):
        tab_selector = self.SETTINGS_TAB_BY_NAME.format(tab_name=tab_name)
        self.click(tab_selector)
        tab = self.page.locator(tab_selector).first
        assert "active" in (tab.get_attribute("class") or "")

    def select_copy_app_to_project_dropdown(self, value):
        self.select_by_visible_text(self.COPY_APP_TO_PROJECT_DROPDOWN, value)

    def _enter_app_name(self, prefix):
        full_name = copy_app_name(prefix, datetime.now(), protect=os.environ.get("PROTECT_APP_COPIES") == "1")
        self.page.locator(self.NAME_INPUT).first.fill(full_name)
        self.page.locator(self.NAME_INPUT).first.press("Tab")
        self.page.wait_for_timeout(5000)
        return full_name

    @staticmethod
    def _app_id_from_url(url):
        match = re.search(r"/apps/view/([^/]+)", url)
        return match.group(1) if match else None

    def click_copy_button(self):
        # The button's presence is guaranteed by _open_copy_form; still wait for it
        # to be actionable so a slow render surfaces here rather than as a bare click
        # timeout.
        button = self.page.locator(self.COPY_BUTTON).first
        button.wait_for(state="visible", timeout=60000)
        self.scroll_into_view(self.COPY_BUTTON)
        source_app_id = self._app_id_from_url(self.page.url)
        button.click(force=True)
        # The source app's own settings URL already matches /apps/view/, so confirm
        # the copy by navigation to a different app id; otherwise the next step runs
        # against the source app (which has no Make New Version button).
        self.page.wait_for_url(
            lambda url: self._app_id_from_url(url) not in (None, source_app_id),
            timeout=120000,
        )
        self.page.wait_for_load_state("load")

    BUILD_TIMEOUT_MS = 120_000

    def click_make_new_version_button(self):
        self.page.locator(self.MAKE_NEW_VERSION_BUTTON).first.wait_for(state="visible", timeout=60000)
        self.click(self.MAKE_NEW_VERSION_BUTTON)
        # HQ lists the version only once the build finishes, which can take over 30s on staging.
        self.page.locator(self.RELEASED_BUTTON).first.wait_for(state="visible", timeout=self.BUILD_TIMEOUT_MS)
        self.click(self.RELEASED_BUTTON)

    def _open_copy_form(self):
        """Open the app-settings Actions tab and wait until the copy form's Copy
        button is actually rendered.

        The Actions-tab content loads asynchronously and is slow on staging, so the
        Copy button can be absent for tens of seconds - the historical cause of the
        setup flow's intermittent 30s click timeout. Retrying the tab open (a
        read-only action - it copies nothing) until the button appears removes the
        flake without risking a duplicate copy.
        """
        last_error = None
        for attempt in range(3):
            try:
                self.click_sidebar_settings_icon()
                self.click_tab_by_name_in_application_settings("Actions")
                self.page.wait_for_load_state("networkidle")
                self.page.locator(self.COPY_BUTTON).first.wait_for(state="visible", timeout=30000)
                return
            except Exception as error:  # noqa: BLE001 - ret/reload on any readiness failure
                last_error = error
                self._step(f"Copy form not ready (attempt {attempt + 1}/3) - reloading")
                self.page.reload(wait_until="load")
                self.page.wait_for_timeout(2000)
        raise AssertionError(f"App copy form (Actions tab) never became ready: {last_error}")

    def _create_copy(self, prefix, config):
        _, project = hq_target(config.get("cchq_url"))
        self._open_copy_form()
        self.select_copy_app_to_project_dropdown(project)
        full_name = self._enter_app_name(prefix)
        self.click_copy_button()
        # click_copy_button has landed on the new app, so the URL names the copy.
        domain, app_id = app_ref_from_url(self.page.url)
        self.last_copy = HqAppCopy(domain, app_id, full_name)
        self.click_make_new_version_button()
        return full_name

    def delete_app_copy(self, copy, config):
        """Delete an app copy this run made, via HQ's own delete_app endpoint.

        Refuses anything is_automation_copy rejects, so masters, renamed fixture
        apps and other projects can never be deleted through here. HQ soft-deletes
        (the app stays restorable from the project's deleted-apps list).
        """
        # Host and project come from config, not from wherever the page happens to
        # be: teardown can run while this tab is on another site.
        base, project = hq_target(config.get("cchq_url"))
        assert is_automation_copy(copy, project), f"Refusing to delete a non-automation app: {copy}"
        csrf = next(
            (c["value"] for c in self.page.context.cookies(base) if c["name"] == "csrftoken"), None
        )
        assert csrf, "No HQ csrftoken cookie - is this page still logged in to HQ?"
        view_url = f"{base}/a/{copy.domain}/apps/view/{copy.app_id}/"
        statuses = []
        # A POST answered with a redirect does not always stick on staging (the
        # app can still open afterwards), so confirm with a 404 on
        # the app's own page and re-send the delete if it is not there yet.
        for attempt in range(1, 4):
            self._step(f"delete HQ app copy '{copy.name}' ({copy.app_id}) in {copy.domain}, attempt {attempt}")
            response = self.page.request.post(
                f"{base}/a/{copy.domain}/apps/delete_app/{copy.app_id}/",
                headers={"X-CSRFToken": csrf, "Referer": view_url},
                max_redirects=0,
                timeout=self.HQ_REQUEST_TIMEOUT_MS,
            )
            location = response.headers.get("location") or ""
            # HQ answers a successful delete with a redirect to the project dashboard.
            assert response.status == 302 and "login" not in location, (
                f"Deleting HQ app {copy.app_id} failed: HTTP {response.status} -> {location or 'no redirect'}"
            )
            for _ in range(5):
                check = self.page.request.get(view_url, max_redirects=0, timeout=self.HQ_REQUEST_TIMEOUT_MS)
                statuses.append(check.status)
                if check.status == 404:
                    return
                self.page.wait_for_timeout(2000)
        raise AssertionError(f"HQ app {copy.app_id} still opens after delete (HTTP {statuses})")

    def create_copy_of_learn_app(self, config):
        return self._create_copy("Learn App", config)

    def create_copy_of_delivery_app(self, config):
        return self._create_copy("Delivery App", config)
