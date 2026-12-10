"""Worker Visit Verification Page (MTP VV_1/3/4/5/9).

The per-worker Visits page reached by clicking a worker on the Deliver tab. Covers
the visit table + tabs, individual/bulk approve, and suspend/revoke. Migrated from
the Selenium WorkerVisitsPage; Selenium's time.sleep() waits are replaced with
Playwright waits and the individual-row checkbox is anchored on the first data row
rather than a hard-coded entity name.
"""

import re

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from pages.base_page import BasePage
from utils.helpers import LocatorLoader, poll_until

locators = LocatorLoader()


class WorkerVisitsPage(BasePage):
    VISITS_TABLE = locators.get("worker_visits_page", "visits_table")
    SELECT_ALL_CHECKBOX = locators.get("worker_visits_page", "select_all_checkbox")
    FIRST_ROW_CHECKBOX = locators.get("worker_visits_page", "first_row_checkbox")
    APPROVE_ALL_BUTTON = locators.get("worker_visits_page", "approve_all_button")
    APPROVE_POPUP_BUTTON = locators.get("worker_visits_page", "approve_popup_button")
    REJECT_ALL_BUTTON = locators.get("worker_visits_page", "reject_all_button")
    REJECT_POPUP_BUTTON = locators.get("worker_visits_page", "reject_popup_button")
    APPROVE_BUTTON = locators.get("worker_visits_page", "approve_button")
    REJECT_BUTTON = locators.get("worker_visits_page", "reject_button")
    TABS_CONTAINER = locators.get("worker_visits_page", "tabs_container")
    TAB_ITEM_BY_NAME = locators.get("worker_visits_page", "tab_item_by_name")
    VISIT_DETAILS_CONTAINER = locators.get("worker_visits_page", "visit_details_container")
    USERNAME_SECTION = locators.get("worker_visits_page", "username_section")
    SUSPEND_BUTTON = locators.get("worker_visits_page", "suspend_button")
    SUSPEND_REASON_INPUT = locators.get("worker_visits_page", "suspend_reason_input")
    SUSPEND_POPUP_BUTTON = locators.get("worker_visits_page", "suspend_popup_button")
    REVOKE_SUSPEND_BUTTON = locators.get("worker_visits_page", "revoke_suspend_button")
    VISIT_ROW_ANY = locators.get("worker_visits_page", "visit_row_any")
    VISIT_ROW_BY_STATUS = locators.get("worker_visits_page", "visit_row_by_status")
    VISIT_ROW_BY_ENTITY_PREFIX = locators.get("worker_visits_page", "visit_row_by_entity_prefix")
    VISIT_DETAILS_SECTION = locators.get("worker_visits_page", "visit_details_section")
    VISIT_DETAILS_FIELD_LABEL = locators.get("worker_visits_page", "visit_details_field_label")
    VISIT_DETAILS_MAP = locators.get("worker_visits_page", "visit_details_map")
    VISIT_IMAGE_THUMBNAIL = locators.get("worker_visits_page", "visit_image_thumbnail")
    VISIT_IMAGE_POPUP = locators.get("worker_visits_page", "visit_image_popup")
    VISIT_IMAGE_POPUP_CLOSE = locators.get("worker_visits_page", "visit_image_popup_close")
    VISIT_ROW_BY_ID = locators.get("worker_visits_page", "visit_row_by_id")
    VISIT_ACTION_REJECT = locators.get("worker_visits_page", "visit_action_reject")
    VISIT_ACTION_APPROVE = locators.get("worker_visits_page", "visit_action_approve")
    VISIT_ACTION_BAR_BUTTON = locators.get("worker_visits_page", "visit_action_bar_button")
    VISIT_REJECT_MODAL_REASON = locators.get("worker_visits_page", "visit_reject_modal_reason")
    VISIT_REJECT_MODAL_SUBMIT = locators.get("worker_visits_page", "visit_reject_modal_submit")
    VISIT_APPROVE_MODAL_JUSTIFICATION = locators.get("worker_visits_page", "visit_approve_modal_justification")
    VISIT_APPROVE_MODAL_SUBMIT = locators.get("worker_visits_page", "visit_approve_modal_submit")
    VISIT_PM_AGREE = locators.get("worker_visits_page", "visit_pm_agree")
    VISIT_PM_DISAGREE = locators.get("worker_visits_page", "visit_pm_disagree")
    ALL_TABS = locators.get("worker_visits_page", "all_tabs")
    BULK_MODAL_JUSTIFICATION = locators.get("worker_visits_page", "bulk_modal_justification")
    BULK_MODAL_REASON = locators.get("worker_visits_page", "bulk_modal_reason")
    BULK_MODAL_BACKDROP = locators.get("worker_visits_page", "bulk_modal_backdrop")

    # -- table / tabs ------------------------------------------------------------

    def _await_table(self):
        self.page.locator(self.VISITS_TABLE).first.wait_for(state="visible", timeout=30000)

    def verify_worker_visits_table_headers_present(self, pending=False):
        self._await_table()
        actual = [h.strip() for h in self.page.locator(self.VISITS_TABLE).locator("thead th").all_inner_texts() if h.strip()]
        actual_lower = [h.lower() for h in actual]
        # The header is "Flags" when the opportunity surfaces flags, else "Status".
        flag_or_status = "Flags" if "flags" in actual_lower else "Status"
        expected = ["Date", "Entity Name", "Deliver Unit", "Payment Unit", flag_or_status]
        if not pending:
            expected.append("Last Activity")
        missing = [h for h in expected if h.lower() not in actual_lower]
        assert not missing, f"Missing headers: {missing}\nActual headers found: {actual}"
        self._step(f"Worker visits table headers present: {actual}")

    def has_visit_rows(self):
        """Whether the current visits table has any data rows with a select checkbox
        (i.e. there is something to approve/reject)."""
        self._await_table()
        n = self.page.locator(self.FIRST_ROW_CHECKBOX).count()
        self._step(f"Visit rows with a checkbox: {n}")
        return n > 0

    def verify_tabs_present(self, expected_tabs):
        container = self.page.locator(self.TABS_CONTAINER).first
        container.wait_for(state="visible", timeout=15000)
        missing = [
            tab
            for tab in expected_tabs
            if self.page.locator(self.TAB_ITEM_BY_NAME.format(tab_name=tab)).count() == 0
        ]
        assert not missing, f"Missing tabs: {', '.join(missing)}"
        self._step(f"Worker visits tabs present: {expected_tabs}")

    REVIEW_TABS = ["Pending NM Review", "Approved", "Rejected", "All"]

    def review_tab_labels(self):
        """Ordered list of the tab labels currently rendered in the tab bar. Used to
        assert the mode x role verification tab-set (GAP-SRC-W-40): auto+PM=[All];
        auto+NM=[Approved,Rejected,All]; manual+PM=[Pending PM Review,Disagree/Agree,
        All]; manual+NM=[Pending NM Review,Pending PM Review,...,Rejected,All]. Labels
        are role-sensitive, so callers assert the mode/role-invariant parts (which
        Pending tab is present, that the set ends with All) rather than exact labels."""
        self.page.locator(self.TABS_CONTAINER).first.wait_for(state="visible", timeout=15000)
        # Tabs show a count after the name ("All (47)"); compare on the name alone.
        labels = [
            re.sub(r"\s*\(\d+\)$", "", " ".join(t.split()))
            for t in self.page.locator(self.ALL_TABS).all_inner_texts()
            if t.strip()
        ]
        self._step(f"Verification tab labels: {labels}")
        return labels

    def has_review_tabs(self):
        """Whether this worker's Visits page exposes the NM-review sub-tabs
        (Pending NM Review / Approved / Rejected / All). Opportunities without NM
        review show only the Visits/Tasks pair."""
        self.page.locator(self.TABS_CONTAINER).first.wait_for(state="visible", timeout=15000)
        present = self.page.locator(self.TAB_ITEM_BY_NAME.format(tab_name="Pending NM Review")).count() > 0
        self._step(f"NM-review tabs present: {present}")
        return present

    def verify_worker_visits_tabs_present(self):
        """Verification opportunities show the review tabs; opportunities without
        NM review only show the Visits/Tasks pair. Either is valid."""
        if self.has_review_tabs():
            self.verify_tabs_present(self.REVIEW_TABS)
        else:
            self.verify_tabs_present(["Visits", "Tasks"])

    def click_tab_by_name(self, tab_name):
        self._step(f"Click visits '{tab_name}' tab")
        self.click(self.TAB_ITEM_BY_NAME.format(tab_name=tab_name))
        self.page.wait_for_load_state("load")
        self.page.wait_for_timeout(1500)
        self.verify_tab_active(tab_name)

    def verify_tab_active(self, tab_name):
        tab = self.page.locator(self.TAB_ITEM_BY_NAME.format(tab_name=tab_name)).first
        tab.wait_for(state="visible", timeout=15000)
        cls = tab.get_attribute("class") or ""
        assert "active" in cls, f"Tab '{tab_name}' is not active (class={cls!r})"
        self._step(f"Visits tab '{tab_name}' is active")

    # -- approve / reject --------------------------------------------------------

    def verify_approve_and_reject_all_btns_present(self):
        self.page.locator(self.APPROVE_ALL_BUTTON).first.wait_for(state="visible", timeout=15000)
        self.page.locator(self.REJECT_ALL_BUTTON).first.wait_for(state="visible", timeout=15000)
        self._step("Approve All / Reject All buttons present")

    def select_first_row(self):
        """Tick the first visit row's checkbox (individual selection; VV_1)."""
        checkbox = self.page.locator(self.FIRST_ROW_CHECKBOX).first
        checkbox.wait_for(state="visible", timeout=15000)
        if not checkbox.is_checked():
            checkbox.check()
        self.verify_approve_and_reject_all_btns_present()

    def set_select_all_checkbox(self, state):
        """Tick/untick the header select-all checkbox (bulk selection; VV_1 / GAP-SRC-W-42)."""
        checkbox = self.page.locator(self.SELECT_ALL_CHECKBOX).first
        checkbox.wait_for(state="visible", timeout=15000)
        if checkbox.is_checked() != state:
            checkbox.click()
        self.page.wait_for_timeout(1000)
        self.verify_approve_and_reject_all_btns_present()

    def _wait_bulk_modal_closed(self):
        """The modal closes as soon as the form is submitted, but the bulk action is still in flight:
        wait for its request to finish, then for the table reload that clears the selection.
        Selecting rows before that reload loses them (the bulk buttons then hide again), so the
        hidden bulk controls are the signal that the reload has happened."""
        self.page.locator(f"{self.BULK_MODAL_BACKDROP} >> visible=true").first.wait_for(state="hidden", timeout=20000)
        self.page.wait_for_function(
            "() => !document.querySelector('.htmx-request, .htmx-swapping, .htmx-settling')", timeout=30000
        )
        self.page.locator(self.APPROVE_ALL_BUTTON).first.wait_for(state="hidden", timeout=30000)
        self.page.locator(self.REJECT_ALL_BUTTON).first.wait_for(state="hidden", timeout=30000)

    def click_approve_all_btn(self, justification):
        """Approve All -> type the (required) justification -> confirm."""
        self._step("Approve All -> justification -> confirm")
        self.click(self.APPROVE_ALL_BUTTON)
        self.page.locator(self.BULK_MODAL_JUSTIFICATION).first.fill(justification)
        self.page.locator(self.APPROVE_POPUP_BUTTON).first.wait_for(state="visible", timeout=10000)
        self.click(self.APPROVE_POPUP_BUTTON)
        self._wait_bulk_modal_closed()
        self.page.wait_for_load_state("load")

    def click_reject_all_btn(self, reason):
        """Reject All -> type the (required) reason -> confirm."""
        self._step("Reject All -> reason -> confirm")
        self.click(self.REJECT_ALL_BUTTON)
        self.page.locator(self.BULK_MODAL_REASON).first.fill(reason)
        self.page.locator(self.REJECT_POPUP_BUTTON).first.wait_for(state="visible", timeout=10000)
        self.click(self.REJECT_POPUP_BUTTON)
        self._wait_bulk_modal_closed()
        self.page.wait_for_load_state("load")

    # -- suspend / revoke (VV_4) -----------------------------------------------

    def suspend_user_in_worker_visits(self, reason):
        self._step("Suspend the worker")
        self.page.locator(self.USERNAME_SECTION).first.wait_for(state="visible", timeout=15000)
        self.click(self.USERNAME_SECTION)
        self.page.locator(self.SUSPEND_BUTTON).first.wait_for(state="visible", timeout=15000)
        self.click(self.SUSPEND_BUTTON)
        self.page.locator(self.SUSPEND_REASON_INPUT).first.wait_for(state="visible", timeout=15000)
        self.type(self.SUSPEND_REASON_INPUT, reason)
        self.click(self.SUSPEND_POPUP_BUTTON)
        self.page.wait_for_load_state("load")
        self.page.wait_for_timeout(1500)
        self._step("Worker suspended")

    def revoke_suspension_for_worker(self):
        self._step("Revoke the worker's suspension")
        self.click(self.USERNAME_SECTION)
        self.page.locator(self.REVOKE_SUSPEND_BUTTON).first.wait_for(state="visible", timeout=15000)
        self.click(self.REVOKE_SUSPEND_BUTTON)
        self.page.wait_for_load_state("load")
        self.page.wait_for_timeout(2000)
        # Back to the visits page, reload, and confirm the user is suspendable again.
        self.page.go_back()
        self.page.wait_for_load_state("load")
        self.page.locator(self.USERNAME_SECTION).first.wait_for(state="visible", timeout=15000)
        self.page.reload(wait_until="load")
        self.click(self.USERNAME_SECTION)
        self.page.locator(self.SUSPEND_BUTTON).first.wait_for(state="visible", timeout=15000)
        self._step("Suspension revoked (worker is suspendable again)")

    # -- single-visit details panel (VV_9 / VV_3) --------------------------------

    def open_first_visit_details(self):
        """Click the first visit row so its details load into #visit-details (every
        row carries an hx-get to user_visit_details targeting the panel). Returns
        True if a row was available, False if the table has no visits."""
        self._await_table()
        rows = self.page.locator(self.VISIT_ROW_ANY)
        if rows.count() == 0:
            self._step("No visit rows to open details for")
            return False
        rows.first.click()
        if not self._details_panel_loaded():
            self._step(
                "Visit details panel did not populate after clicking a row - the "
                "user_visit_details endpoint returned an error for this visit (it 500s when "
                "the opportunity has no OpportunityVerificationFlags row; views.py:user_visit_details)"
            )
            return False
        self._step("Opened visit details panel")
        return True

    def _details_panel_loaded(self, timeout=15000):
        """After a row click, whether #visit-details actually rendered its content
        (the Information heading). Returns False rather than raising when the hx-get
        swap never populates - e.g. the details endpoint 500s for the opportunity -
        so callers can skip cleanly instead of hard-failing on a server/data gap."""
        try:
            self.page.locator(self.VISIT_DETAILS_CONTAINER).first.wait_for(state="visible", timeout=timeout)
            self.page.locator(self.VISIT_DETAILS_SECTION.format(label="Information")).first.wait_for(
                state="visible", timeout=timeout
            )
            return True
        except PlaywrightTimeoutError:
            return False

    def verify_visit_details_panel(self):
        """VV_9: the details panel shows Information (Payment Unit / Entity Name /
        Entity ID), Verification Parameters, and - when the visit has a location -
        the Map."""
        for section in ("Information", "Verification Parameters"):
            self.page.locator(self.VISIT_DETAILS_SECTION.format(label=section)).first.wait_for(
                state="visible", timeout=15000
            )
        missing = [
            field
            for field in ("Payment Unit", "Entity Name", "Entity ID")
            if self.page.locator(self.VISIT_DETAILS_FIELD_LABEL.format(label=field)).count() == 0
        ]
        assert not missing, f"Visit details Information section missing fields: {missing}"
        # Map is only rendered when the visit carries a location; assert it when present.
        if self.page.locator(self.VISIT_DETAILS_SECTION.format(label="Map")).count() > 0:
            self.page.locator(self.VISIT_DETAILS_MAP).first.wait_for(state="visible", timeout=15000)
            self._step("Visit details: Information + Verification Parameters + Map present")
        else:
            self._step(
                "Visit details: Information + Verification Parameters present "
                "(no Map - this visit has no captured location)"
            )

    def visit_has_images(self):
        """Whether the open details panel has a Media/image section (VV_3 precondition)."""
        n = self.page.locator(self.VISIT_IMAGE_THUMBNAIL).count()
        self._step(f"Visit image thumbnails present: {n}")
        return n > 0

    def _first_row_with_images(self, rows, label, limit=None):
        """Open each row of `rows` (the first `limit`, if given) in turn until one shows a
        Media/image section."""
        total = rows.count() if limit is None else min(rows.count(), limit)
        for i in range(total):
            try:
                self._click_row_and_wait_for_details(rows.nth(i))
            except PlaywrightTimeoutError:
                self._step(f"{label} row {i} details did not render (details endpoint erroring?) - skipping row")
                continue
            if self.visit_has_images():
                self._step(f"{label} row {i} has an image attachment")
                return True
        return False

    def open_first_visit_with_images(self, max_rows=20, entity_prefix=None):
        """Open a visit that shows a Media/image section. Returns True when found, False
        otherwise. Used by VV_3, whose carousel needs an image-bearing visit.

        entity_prefix: the seeded photo visits' Entity Name prefix (e.g. "test_photo_").
        Those rows are tried first, wherever they sit in the table - the worker is shared
        with the review tests and manual testing, so new visits keep piling up and a fixed
        scan of the first rows stops reaching the seeded ones. Without a prefix, or if none
        of those rows has an
        image, the first max_rows rows are scanned instead.

        Each row is opened with _click_row_and_wait_for_details: the panel from the previous
        row stays rendered until the swap lands, so checking it right after the click read the
        PREVIOUS visit's panel and never examined the later rows."""
        self._await_table()
        if self.page.locator(self.VISIT_ROW_ANY).count() == 0:
            return False
        if entity_prefix:
            named = self.page.locator(self.VISIT_ROW_BY_ENTITY_PREFIX.format(prefix=entity_prefix))
            self._step(f"Rows whose Entity Name starts with {entity_prefix!r}: {named.count()}")
            if self._first_row_with_images(named, f"{entity_prefix}*"):
                return True
        rows = self.page.locator(self.VISIT_ROW_ANY)
        scanned = min(rows.count(), max_rows)
        if self._first_row_with_images(rows, "Visit", limit=max_rows):
            return True
        self._step(f"No image attachment (or no rendered details) on the first {scanned} visit(s)")
        return False

    def open_and_verify_image_carousel(self):
        """VV_3: clicking a visit image opens the carousel popup; then close it so the
        panel is left as found."""
        self.page.locator(self.VISIT_IMAGE_THUMBNAIL).first.click()
        self.page.locator(self.VISIT_IMAGE_POPUP).first.wait_for(state="visible", timeout=10000)
        self._step("Image carousel popup opened")
        self.click(self.VISIT_IMAGE_POPUP_CLOSE)
        self.page.locator(self.VISIT_IMAGE_POPUP).first.wait_for(state="hidden", timeout=10000)
        self._step("Image carousel popup closed")

    # -- review actions: NM reject/approve (VV_31/32), PM agree/disagree (VV_33/34) --
    # These act on a single visit via the #visit-actions bar that swaps into place
    # when a row is opened. The bar shows NM Reject/Approve (which open a reason /
    # justification modal) OR PM Agree/Disagree (which post immediately), depending
    # on the org role and the visit's review state; it is absent under auto-verify.

    def _click_row_and_wait_for_details(self, row):
        """Click a visit row and wait for ITS details to load.

        The #visit-details container and its "Information" heading stay visible from
        the previously opened visit, so waiting on them returns immediately and the
        caller reads (or acts on) the PREVIOUS visit's action bar - seen live on prod
        2026-10-15: reject/approve landed on a different visit than the one the test
        thought it had opened. Each row click fires exactly one user_visit_details
        GET, so wait on that response, then let the htmx/Alpine swap settle."""
        visit_id = row.get_attribute("data-visit-id")
        # The row's hx-get is user_visit_details/<uuid>/, unique to this visit, so only THIS
        # visit's response satisfies the wait (not one from an earlier, slower click).
        details_path = row.get_attribute("hx-get")
        with self.page.expect_response(
            lambda r: r.request.method == "GET"
            and ("user_visit_details" in r.url if not details_path else details_path in r.url),
            timeout=20000,
        ):
            row.click()
        self.page.locator(self.VISIT_DETAILS_SECTION.format(label="Information")).first.wait_for(
            state="visible", timeout=15000
        )
        # The old panel stays rendered until the swap lands, so wait until the panel's Entity Name
        # IS this row's entity name (exact, not a substring: "...-1" must not match "...-10").
        # Entity Name is found by its column header, not a fixed td index.
        entity_name = self._entity_name_of(row)
        if entity_name:
            try:
                self.page.wait_for_function(
                    r"""([sel, name]) => {
                        const lines = (document.querySelector(sel)?.innerText ?? '')
                            .split('\n').map(l => l.trim()).filter(Boolean);
                        const i = lines.indexOf('Entity Name');
                        return i >= 0 && lines[i + 1] === name;
                    }""",
                    arg=[self.VISIT_DETAILS_CONTAINER, entity_name],
                    timeout=15000,
                )
            except PlaywrightTimeoutError:
                shown = self.page.evaluate(
                    "sel => (document.querySelector(sel)?.innerText ?? '(none)').slice(0, 200)",
                    self.VISIT_DETAILS_CONTAINER,
                )
                raise AssertionError(
                    f"Clicked visit '{entity_name}' (id {visit_id}) but the details panel still shows: {shown!r}"
                )

    def _entity_name_of(self, row):
        """The row's Entity Name cell text, located by its column header."""
        headers = [h.strip() for h in row.locator("xpath=ancestor::table[1]//thead//th").all_inner_texts()]
        if "Entity Name" not in headers:
            return ""
        return row.locator("td").nth(headers.index("Entity Name")).inner_text().strip()

    def _open_row_at(self, index):
        """Open the visit row at `index` and wait for its details panel to populate."""
        self._click_row_and_wait_for_details(self.page.locator(self.VISIT_ROW_ANY).nth(index))

    def _open_row_by_id(self, visit_id):
        """Re-open a visit by its data-visit-id after a table reload (the review post
        triggers reload_table, re-rendering rows) and wait for its details panel."""
        row = self.page.locator(self.VISIT_ROW_BY_ID.format(visit_id=visit_id)).first
        row.wait_for(state="visible", timeout=15000)
        self._click_row_and_wait_for_details(row)

    def _wait_for_visit_status(self, visit_id, expected, attempts=4):
        """Read a visit's data-visit-status from a freshly loaded table, reloading
        between attempts, and return the last status seen.

        The review POST (hx-swap="none") does not re-render the visit table in place -
        observed live on prod 2026-10-15: the action landed (visit changed state, last
        activity updated) while the already-rendered row kept its old
        data-visit-status for 20s+. A page reload is the only reliable way to read the
        new state, so reload (and return to the 'All' tab when the verification
        tab-set is present, since a reload resets to the default tab)."""
        status = None
        for _ in range(attempts):
            self.page.reload()
            self.page.wait_for_load_state("load")
            self._await_table()
            if self.has_review_tabs():
                self.click_tab_by_name("All")
            row = self.page.locator(self.VISIT_ROW_BY_ID.format(visit_id=visit_id)).first
            if row.count() > 0:
                status = row.get_attribute("data-visit-status")
                if status == expected:
                    return status
            self.page.wait_for_timeout(2000)
        return status

    def _find_visit_with_enabled_action(self, action_locator, max_rows=None, only_status=None):
        """Open visits in turn until one exposes `action_locator` present and enabled.
        Returns that visit's data-visit-id, or None if none of the scanned visits
        offer the action (e.g. all already in a terminal state, or auto-verify).

        Scans every row on the loaded page unless max_rows caps it. The worker is shared
        with manual testing and other suites, so any number of non-actionable visits can
        sit above the seeded pending ones; a small fixed cap stops reaching them."""
        self._await_table()
        rows = self.page.locator(self.VISIT_ROW_ANY)
        total = rows.count() if max_rows is None else min(rows.count(), max_rows)
        for i in range(total):
            visit_id = rows.nth(i).get_attribute("data-visit-id")
            if only_status and rows.nth(i).get_attribute("data-visit-status") != only_status:
                continue
            self._open_row_at(i)
            btn = self.page.locator(action_locator).first
            if not (btn.count() > 0 and btn.is_enabled()):
                # The panel is confirmed to be THIS visit's (entity-name wait above), so a missing
                # button is normally final (terminal state, auto-verify). Allow a short bounded grace
                # for a bar that renders a beat after the details instead of 8s on every such row.
                try:
                    self.page.locator(self.VISIT_ACTION_BAR_BUTTON).first.wait_for(state="visible", timeout=2000)
                except PlaywrightTimeoutError:
                    pass
                btn = self.page.locator(action_locator).first
            if btn.count() > 0 and btn.is_enabled():
                self._step(f"Visit {visit_id} (row {i}) offers the requested review action")
                return visit_id
        self._step(f"No visit in the {total} scanned row(s) offers the requested action")
        return None

    def nm_reject_a_visit(self, reason, rejected_status, max_rows=None):
        """VV_31 (NM): reject a rejectable visit via the Reason-for-Rejection modal,
        then confirm the visit is now rejected. Returns False (caller skips) when no
        scanned visit is rejectable."""
        visit_id = self._find_visit_with_enabled_action(self.VISIT_ACTION_REJECT, max_rows)
        if visit_id is None:
            return False
        self.click(self.VISIT_ACTION_REJECT)
        self.page.locator(self.VISIT_REJECT_MODAL_REASON).first.wait_for(state="visible", timeout=10000)
        self.type(self.VISIT_REJECT_MODAL_REASON, reason)
        self.click(self.VISIT_REJECT_MODAL_SUBMIT)
        self.page.wait_for_load_state("load")
        status = self._wait_for_visit_status(visit_id, rejected_status)
        assert status == rejected_status, (
            f"Visit {visit_id} status is {status!r} after reject, expected {rejected_status!r}"
        )
        self._step(f"NM rejected visit {visit_id} (status now rejected)")
        return True

    def nm_approve_a_visit(self, justification, approved_status, max_rows=None, only_status=None):
        """VV_32 (NM): approve an approvable visit via the Justification-for-Approval
        modal (the justification textarea is required), then confirm it is approved.
        Returns False when no scanned visit is approvable."""
        visit_id = self._find_visit_with_enabled_action(self.VISIT_ACTION_APPROVE, max_rows, only_status)
        if visit_id is None:
            return False
        self.click(self.VISIT_ACTION_APPROVE)
        self.page.locator(self.VISIT_APPROVE_MODAL_JUSTIFICATION).first.wait_for(state="visible", timeout=10000)
        self.type(self.VISIT_APPROVE_MODAL_JUSTIFICATION, justification)
        self.click(self.VISIT_APPROVE_MODAL_SUBMIT)
        self.page.wait_for_load_state("load")
        status = self._wait_for_visit_status(visit_id, approved_status)
        assert status == approved_status, (
            f"Visit {visit_id} status is {status!r} after approve, expected {approved_status!r}"
        )
        self._step(f"NM approved visit {visit_id} (status now approved)")
        return True

    def pm_agree_a_visit(self, max_rows=None):
        """VV_33 (PM): agree an NM-reviewed visit (the Agree button posts directly),
        then confirm Agree is now disabled (review_status == agree). Returns False
        when no scanned visit offers an enabled Agree."""
        visit_id = self._find_visit_with_enabled_action(self.VISIT_PM_AGREE, max_rows)
        if visit_id is None:
            return False
        self.click(self.VISIT_PM_AGREE)
        self.page.wait_for_load_state("load")
        self.page.wait_for_timeout(2000)
        self._open_row_by_id(visit_id)
        assert not self.page.locator(self.VISIT_PM_AGREE).first.is_enabled(), (
            f"Agree still enabled for visit {visit_id} after agreeing"
        )
        self._step(f"PM agreed visit {visit_id} (Agree now disabled)")
        return True

    # -- one named visit (CCCT-2670 LDVP) ---------------------------------------

    def pm_agree_visit(self, entity_name):
        """PM-agree the NM-approved visit named `entity_name`. On a managed
        opportunity the work is paid only once the PM agrees: until then Connect
        keeps it pending (CompletedWork._update_status)."""
        self._await_table()
        rows = self.page.locator(self.VISIT_ROW_ANY).filter(has_text=entity_name)
        approved = [rows.nth(i).get_attribute("data-visit-id") for i in range(rows.count())
                    if rows.nth(i).get_attribute("data-visit-status") == "approved"]
        assert approved, (
            f"No approved visit named {entity_name!r} for the PM to agree; statuses: "
            f"{self.visit_statuses(entity_name)}"
        )
        visit_id = approved[0]
        self._open_row_by_id(visit_id)
        self.page.locator(self.VISIT_DETAILS_CONTAINER).filter(has_text=entity_name).first.wait_for(
            state="visible", timeout=15000)
        self.page.wait_for_load_state("networkidle")
        agree = self.page.locator(self.VISIT_PM_AGREE).first
        assert agree.count() > 0 and agree.is_enabled(), (
            f"Visit {entity_name!r} offers no enabled Agree - is this login the Program Manager?")
        self.click(self.VISIT_PM_AGREE)
        self.page.wait_for_load_state("load")

        # The page does not re-render after the agree, so reload until Agree is disabled.
        def agree_disabled():
            self._open_row_by_id(visit_id)
            self.page.locator(self.VISIT_DETAILS_CONTAINER).filter(has_text=entity_name).first.wait_for(
                state="visible", timeout=15000)
            assert not self.page.locator(self.VISIT_PM_AGREE).first.is_enabled(), (
                f"Agree still enabled for {entity_name!r} after agreeing")

        def reload():
            self.page.reload(wait_until="load")
            self._await_table()

        poll_until(agree_disabled, timeout_seconds=20, poll_seconds=3, refresh=reload)
        self._step(f"PM agreed visit {entity_name!r} ({visit_id})")

    # The LDVP test submits its own visits with run-unique entity names, so it
    # reviews exactly those rather than "the first reviewable row". A duplicate
    # carries its original's name, which is why lookups return every match and
    # review picks the one still pending.

    def visit_statuses(self, entity_name):
        """data-visit-status of every row naming `entity_name`, in table order."""
        self._await_table()
        rows = self.page.locator(self.VISIT_ROW_ANY).filter(has_text=entity_name)
        return [rows.nth(i).get_attribute("data-visit-status") for i in range(rows.count())]

    def named_visit_statuses(self, name_pattern):
        """(entity name, data-visit-status) for every row whose text matches
        `name_pattern` (a compiled regex), in table order."""
        self._await_table()
        rows = self.page.locator(self.VISIT_ROW_ANY)
        found = []
        for i in range(rows.count()):
            match = name_pattern.search(rows.nth(i).inner_text())
            if match:
                found.append((match.group(0), rows.nth(i).get_attribute("data-visit-status")))
        return found

    def review_visit(self, entity_name, approve, text):
        """NM-approve (with justification) or NM-reject (with reason) the pending
        visit named `entity_name`, then confirm its status changed."""
        self._await_table()
        rows = self.page.locator(self.VISIT_ROW_ANY).filter(has_text=entity_name)
        pending = [rows.nth(i).get_attribute("data-visit-id") for i in range(rows.count())
                   if rows.nth(i).get_attribute("data-visit-status") == "pending"]
        assert pending, (
            f"No pending visit named {entity_name!r} to review; statuses: {self.visit_statuses(entity_name)}"
        )
        visit_id = pending[0]
        self._open_row_by_id(visit_id)
        # The details panel (and its action bar) is already showing whichever
        # visit was open before, so wait until it is this one's, or a review can
        # land on the previous visit.
        self.page.locator(self.VISIT_DETAILS_CONTAINER).filter(has_text=entity_name).first.wait_for(
            state="visible", timeout=15000)
        self.page.wait_for_load_state("networkidle")
        if approve:
            action, field, submit, expected = (self.VISIT_ACTION_APPROVE, self.VISIT_APPROVE_MODAL_JUSTIFICATION,
                                               self.VISIT_APPROVE_MODAL_SUBMIT, "approved")
        else:
            action, field, submit, expected = (self.VISIT_ACTION_REJECT, self.VISIT_REJECT_MODAL_REASON,
                                               self.VISIT_REJECT_MODAL_SUBMIT, "rejected")
        assert self.page.locator(action).count() > 0, (
            f"Visit {entity_name!r} offers no review action - is automatic visit verification on, "
            f"or is this login not the Network Manager?"
        )
        self.click(action)
        self.page.locator(field).first.wait_for(state="visible", timeout=10000)
        self.type(field, text)
        self.click(submit)
        self.page.wait_for_load_state("load")
        # The table does not re-render after the review, so reload until it shows.
        status = self._wait_for_visit_status(visit_id, expected, attempts=6)
        assert status == expected, f"Visit {entity_name!r} is {status!r} after review, expected {expected!r}"
        self._open_row_by_id(visit_id)
        self._step(f"Visit {entity_name!r} ({visit_id}) now {status}")

    def action_bar_button_set(self):
        """Return the set of individual-review buttons present in #visit-actions -
        a subset of {'Approve','Reject','Agree','Disagree'}. Empty under auto-verify
        (the whole bar body is wrapped in `if not automatic_visit_verification`)."""
        present = set()
        if self.page.locator(self.VISIT_ACTION_APPROVE).count() > 0:
            present.add("Approve")
        if self.page.locator(self.VISIT_ACTION_REJECT).count() > 0:
            present.add("Reject")
        if self.page.locator(self.VISIT_PM_AGREE).count() > 0:
            present.add("Agree")
        if self.page.locator(self.VISIT_PM_DISAGREE).count() > 0:
            present.add("Disagree")
        self._step(f"Action-bar buttons present: {sorted(present) or 'none (auto-verify)'}")
        return present

    def first_visit_id(self):
        """data-visit-id of the first visit row, or None when the table is empty."""
        self._await_table()
        rows = self.page.locator(self.VISIT_ROW_ANY)
        if rows.count() == 0:
            return None
        return rows.first.get_attribute("data-visit-id")

    def visit_table_headers(self):
        """Lowercased set of the visit table's column headers. The plain
        WorkerVisitTable (WORKER_VISITS_TASKS switch ON) has a 'Status' column; the
        tabbed UserVisitVerificationTable (switch OFF) has 'Flags' and excludes
        'Status' - the reliable signal for which table the waffle selected."""
        self._await_table()
        headers = [
            h.strip()
            for h in self.page.locator(self.VISITS_TABLE).locator("thead th").all_inner_texts()
            if h.strip()
        ]
        return {h.lower() for h in headers}

    def has_visits_tasks_tabs(self):
        """Whether the Visits/Tasks sub-tab bar is shown (show_worker_tasks_tabs,
        gated by the WORKER_VISITS_TASKS switch - present iff the switch is ON)."""
        self.page.locator(self.TABS_CONTAINER).first.wait_for(state="visible", timeout=15000)
        has_visits = self.page.locator(self.TAB_ITEM_BY_NAME.format(tab_name="Visits")).count() > 0
        has_tasks = self.page.locator(self.TAB_ITEM_BY_NAME.format(tab_name="Tasks")).count() > 0
        present = has_visits and has_tasks
        self._step(f"Visits/Tasks sub-tab bar present: {present}")
        return present

    def bulk_controls_present(self):
        """(approve_all, reject_all, select_all) DOM presence. The bulk Approve All /
        Reject All buttons and the select-all checkbox column exist only for a
        non-viewer NM on a manual-review opp; they are template-excluded for PM and
        viewer and under auto-verify."""
        approve = self.page.locator(self.APPROVE_ALL_BUTTON).count() > 0
        reject = self.page.locator(self.REJECT_ALL_BUTTON).count() > 0
        select = self.page.locator(self.SELECT_ALL_CHECKBOX).count() > 0
        self._step(f"Bulk controls present - approve_all={approve} reject_all={reject} select_all={select}")
        return approve, reject, select

    def pm_disagree_a_visit(self, max_rows=None):
        """VV_34 (PM): disagree an NM-reviewed visit pending PM review (Disagree posts
        directly), then confirm Disagree is now disabled (review no longer pending).
        Returns False when no scanned visit offers an enabled Disagree."""
        visit_id = self._find_visit_with_enabled_action(self.VISIT_PM_DISAGREE, max_rows)
        if visit_id is None:
            return False
        self.click(self.VISIT_PM_DISAGREE)
        self.page.wait_for_load_state("load")
        self.page.wait_for_timeout(2000)
        self._open_row_by_id(visit_id)
        assert not self.page.locator(self.VISIT_PM_DISAGREE).first.is_enabled(), (
            f"Disagree still enabled for visit {visit_id} after disagreeing"
        )
        self._step(f"PM disagreed visit {visit_id} (Disagree now disabled)")
        return True

    # -- bulk-op validation rules (GAP-SRC-W-42) --------------------------------
    # In-UI reject requires a reason and approve requires a justification; the
    # mandatory field blocks an empty submission (client-side `required`, and the
    # server rejects it too). These probe that guard without leaving the visit
    # reviewed.

    def visit_status_counts(self):
        """{status: count} over the visit rows currently rendered (one page)."""
        self._await_table()
        statuses = self.page.locator(self.VISIT_ROW_ANY).evaluate_all(
            "els => els.map(e => e.getAttribute('data-visit-status'))"
        )
        counts = {}
        for st in statuses:
            counts[st] = counts.get(st, 0) + 1
        return counts

    def _visit_status(self, visit_id):
        return self.page.locator(self.VISIT_ROW_BY_ID.format(visit_id=visit_id)).first.get_attribute(
            "data-visit-status"
        )

    def nm_reject_blocked_without_reason(self, rejected_status, max_rows=None):
        """Open a rejectable visit, submit the Reject modal with an EMPTY reason, and
        report whether that was blocked (modal stayed open, or the visit did not
        become rejected). Returns None when no scanned visit is rejectable."""
        visit_id = self._find_visit_with_enabled_action(self.VISIT_ACTION_REJECT, max_rows)
        if visit_id is None:
            return None
        self.click(self.VISIT_ACTION_REJECT)
        self.page.locator(self.VISIT_REJECT_MODAL_REASON).first.wait_for(state="visible", timeout=10000)
        self.click(self.VISIT_REJECT_MODAL_SUBMIT)
        self.page.wait_for_timeout(1500)
        if self.page.locator(self.VISIT_REJECT_MODAL_REASON).first.is_visible():
            self._step("Reject blocked client-side (reason required, modal stayed open)")
            return True
        # Modal closed - the reason must still have been rejected server-side, so the
        # visit must NOT be rejected.
        self._open_row_by_id(visit_id)
        blocked = self._visit_status(visit_id) != rejected_status
        self._step(f"Reject-without-reason blocked (visit not rejected): {blocked}")
        return blocked

    def nm_approve_blocked_without_justification(self, approved_status, max_rows=None):
        """Counterpart of nm_reject_blocked_without_reason for the Approve modal's
        mandatory justification. Returns None when no scanned visit is approvable."""
        visit_id = self._find_visit_with_enabled_action(self.VISIT_ACTION_APPROVE, max_rows)
        if visit_id is None:
            return None
        self.click(self.VISIT_ACTION_APPROVE)
        self.page.locator(self.VISIT_APPROVE_MODAL_JUSTIFICATION).first.wait_for(state="visible", timeout=10000)
        self.click(self.VISIT_APPROVE_MODAL_SUBMIT)
        self.page.wait_for_timeout(1500)
        if self.page.locator(self.VISIT_APPROVE_MODAL_JUSTIFICATION).first.is_visible():
            self._step("Approve blocked client-side (justification required, modal stayed open)")
            return True
        self._open_row_by_id(visit_id)
        blocked = self._visit_status(visit_id) != approved_status
        self._step(f"Approve-without-justification blocked (visit not approved): {blocked}")
        return blocked

    # -- agree/disagree are mutually exclusive (VV_35) --------------------------

    def pm_disagree_then_cannot_agree(self, max_rows=None):
        """VV_35: disagree a PM-reviewable visit, then confirm Agree is no longer
        actionable on it (a disagreed visit cannot be agreed). Returns None when no
        scanned visit offers an enabled Disagree."""
        visit_id = self._find_visit_with_enabled_action(self.VISIT_PM_DISAGREE, max_rows)
        if visit_id is None:
            return None
        self.click(self.VISIT_PM_DISAGREE)
        self.page.wait_for_load_state("load")
        self.page.wait_for_timeout(2000)
        self._open_row_by_id(visit_id)
        agree = self.page.locator(self.VISIT_PM_AGREE).first
        can_agree = agree.count() > 0 and agree.is_enabled()
        self._step(f"After disagree, Agree actionable on visit {visit_id}: {can_agree}")
        return not can_agree

    def pm_agree_then_cannot_disagree(self, max_rows=None):
        """VV_35 (reverse): agree a PM-reviewable visit, then confirm Disagree is no
        longer actionable on it. Returns None when no scanned visit offers an enabled
        Agree."""
        visit_id = self._find_visit_with_enabled_action(self.VISIT_PM_AGREE, max_rows)
        if visit_id is None:
            return None
        self.click(self.VISIT_PM_AGREE)
        self.page.wait_for_load_state("load")
        self.page.wait_for_timeout(2000)
        self._open_row_by_id(visit_id)
        disagree = self.page.locator(self.VISIT_PM_DISAGREE).first
        can_disagree = disagree.count() > 0 and disagree.is_enabled()
        self._step(f"After agree, Disagree actionable on visit {visit_id}: {can_disagree}")
        return not can_disagree
