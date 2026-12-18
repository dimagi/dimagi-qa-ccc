import time
from datetime import date, timedelta
from urllib.parse import urljoin, urlsplit

from utils.helpers import LocatorLoader

from pages.base_page import BasePage

locators = LocatorLoader()

EXPECTED_COLUMNS = ["Connect Worker", "Status", "Task Type", "Assigned Date", "Due Date", "Assigned By"]


class ConnectAssignedTasksPage(BasePage):
    PAGE_HEADING = locators.get("connect_assigned_tasks_page", "page_heading")
    METRIC_VALUE_BY_LABEL = locators.get("connect_assigned_tasks_page", "metric_value_by_label")
    TABLE_WRAPPER = locators.get("connect_assigned_tasks_page", "table_wrapper")
    CREATE_TASK_BTN = locators.get("connect_assigned_tasks_page", "create_task_btn")
    DELETE_TASKS_BTN = locators.get("connect_assigned_tasks_page", "delete_tasks_btn")
    FILTER_BTN = locators.get("connect_assigned_tasks_page", "filter_btn")
    COLUMN_HEADERS = locators.get("connect_assigned_tasks_page", "column_headers")
    ROW_BY_WORKER = locators.get("connect_assigned_tasks_page", "row_by_worker")
    ROW_CHECKBOX_BY_WORKER = locators.get("connect_assigned_tasks_page", "row_checkbox_by_worker")
    ROW_EDIT_BTN_BY_WORKER = locators.get("connect_assigned_tasks_page", "row_edit_btn_by_worker")
    STATUS_BADGE_BY_WORKER = locators.get("connect_assigned_tasks_page", "status_badge_by_worker")
    ROW_BY_WORKER_STATUS = locators.get("connect_assigned_tasks_page", "row_by_worker_status")
    ROW_EDIT_BTN_BY_WORKER_STATUS = locators.get("connect_assigned_tasks_page", "row_edit_btn_by_worker_status")
    ROW_CHECKBOX_BY_WORKER_STATUS = locators.get("connect_assigned_tasks_page", "row_checkbox_by_worker_status")
    STATUS_BADGE_BY_TASK_ID = locators.get("connect_assigned_tasks_page", "status_badge_by_task_id")
    ALL_STATUS_BADGES = locators.get("connect_assigned_tasks_page", "all_status_badges")
    ALL_ROW_CHECKBOXES = locators.get("connect_assigned_tasks_page", "all_row_checkboxes")
    ALL_EDIT_BUTTONS = locators.get("connect_assigned_tasks_page", "all_edit_buttons")
    CREATE_TASK_FORM = locators.get("connect_assigned_tasks_page", "create_task_form")
    TASK_SELECT = locators.get("connect_assigned_tasks_page", "task_select")
    WORKER_SELECT = locators.get("connect_assigned_tasks_page", "worker_select")
    DUE_DATE_INPUT = locators.get("connect_assigned_tasks_page", "due_date_input")
    CREATE_TASK_SAVE_BTN = locators.get("connect_assigned_tasks_page", "create_task_save_btn")
    CREATE_TASK_CANCEL_BTN = locators.get("connect_assigned_tasks_page", "create_task_cancel_btn")
    FORM_ERROR_TEXT = locators.get("connect_assigned_tasks_page", "form_error_text")
    CREATE_TASK_FORM_WRAPPER = locators.get("connect_assigned_tasks_page", "create_task_form_wrapper")
    CREATE_TASK_FIELD_ERRORS = locators.get("connect_assigned_tasks_page", "create_task_field_errors")
    EDIT_ASSIGNED_FORM = locators.get("connect_assigned_tasks_page", "edit_assigned_form")
    EDIT_DUE_DATE_INPUT = locators.get("connect_assigned_tasks_page", "edit_due_date_input")
    EDIT_REASON_INPUT = locators.get("connect_assigned_tasks_page", "edit_reason_input")
    EDIT_ASSIGNED_SAVE_BTN = locators.get("connect_assigned_tasks_page", "edit_assigned_save_btn")
    CONFIRM_MODAL_TITLE = locators.get("connect_assigned_tasks_page", "confirm_modal_title")
    CONFIRM_DELETE_BTN = locators.get("connect_assigned_tasks_page", "confirm_delete_btn")
    SUCCESS_MESSAGE = locators.get("connect_assigned_tasks_page", "success_message")
    ERROR_MESSAGE = locators.get("connect_assigned_tasks_page", "error_message")
    FILTER_STATUS_SELECT = locators.get("connect_assigned_tasks_page", "filter_status_select")
    FILTER_TASK_TYPE_SELECT = locators.get("connect_assigned_tasks_page", "filter_task_type_select")
    FILTER_APPLY_BTN = locators.get("connect_assigned_tasks_page", "filter_apply_btn")

    # -- navigation / structure -----------------------------------------------

    def goto_task_list(self, base_url, org_slug, opp_id):
        self._step(f"Navigate to assigned task list for opp {opp_id}")
        self.page.goto(f"{base_url}/a/{org_slug}/opportunity/{opp_id}/assigned_tasks/")
        self.page.wait_for_load_state("load")

    def verify_page_loaded(self):
        self.page.locator(self.PAGE_HEADING).first.wait_for(state="visible")
        self._step("Task List page loaded")

    def metric(self, label):
        value = self.get_text(self.METRIC_VALUE_BY_LABEL.format(label=label)).strip()
        self._step(f"Metric '{label}' = {value}")
        return int(value)

    def verify_columns(self):
        headers = [h.strip() for h in self.page.locator(self.COLUMN_HEADERS).all_inner_texts()]
        self._step(f"Table columns: {headers}")
        for col in EXPECTED_COLUMNS:
            assert col in headers, f"Missing column '{col}' in {headers}"
        assert "Task ID" not in headers, "Task ID column should have been removed (PR #1375)"
        return headers

    # -- create ------------------------------------------------------------------

    def open_create_modal(self):
        self._step("Open Create Task modal")
        self.click(self.CREATE_TASK_BTN)
        # modal is a <template x-if> - the form only exists after the click
        self.page.locator(self.CREATE_TASK_FORM).first.wait_for(state="visible", timeout=15000)

    def cancel_create_modal(self):
        self.click(self.CREATE_TASK_CANCEL_BTN)
        self.page.wait_for_timeout(500)

    def create_modal_task_type_labels(self):
        self.open_create_modal()
        options = self.page.locator(f"{self.TASK_SELECT} option").all_inner_texts()
        labels = [o.strip() for o in options if o.strip() and not o.strip().startswith("Select")]
        self._step(f"Create Task modal task options: {labels}")
        self.cancel_create_modal()
        return labels

    def create_modal_worker_labels(self):
        """Worker options offered by the Create Task modal.

        Only workers who have accepted the opportunity invite (and are not
        suspended) are listed, so this doubles as an enrolment check.
        """
        self.open_create_modal()
        options = self.page.locator(f"{self.WORKER_SELECT} option").all_inner_texts()
        labels = [o.strip() for o in options if o.strip() and not o.strip().startswith("Select")]
        self._step(f"Create Task modal worker options: {labels}")
        self.cancel_create_modal()
        return labels

    def _fill_create_form(self, task_type, worker, due_in_days):
        self.open_create_modal()
        self.select_tomselect_by_label("id_task", task_type, scope=self.CREATE_TASK_FORM)
        self.select_tomselect_by_label("id_access", worker, scope=self.CREATE_TASK_FORM)
        due = (date.today() + timedelta(days=due_in_days)).isoformat()
        self._step(f"Set due date {due}")
        self.page.locator(self.CREATE_TASK_FORM).locator("#id_due_date").fill(due)
        return due

    CREATE_TASK_ATTEMPTS = 3
    # Retries used by create_task in this page object's lifetime; tests record it
    # (record_property) so a retry that starts firing on most runs gets noticed.
    create_task_retries = 0
    # Set when the last create_task found its task on the reloaded list after a failed
    # save: the page was reloaded, so "Task created successfully" is gone and
    # verify_success_message accepts the To Do row already confirmed instead.
    created_without_message = False

    def create_task(self, task_type, worker, due_in_days=7):
        """Fill and save Create Task, retrying only when the save got no usable answer.

        Staging sometimes answers the save with a 5xx (or not in time): htmx swaps
        nothing, so the modal just stays open with no error. Only that case is
        retried, up to CREATE_TASK_ATTEMPTS, and only after the reloaded list shows
        the task was not created anyway, so a slow success is never assigned twice.
        A real rejection (4xx, or a 200 that re-renders the form) fails at once.
        """
        self.created_without_message = False
        # Counted before saving, so a To Do row left over from earlier cannot pass
        # for this save having gone through.
        pending_before = self._pending_task_row_count(worker, task_type)
        for attempt in range(1, self.CREATE_TASK_ATTEMPTS + 1):
            due = self._fill_create_form(task_type, worker, due_in_days)
            save = self.page.locator(self.CREATE_TASK_SAVE_BTN).first
            self._step(f"Save task '{task_type}' for '{worker}' via button {save.inner_text().strip()!r}")
            status = self._save_create_form()
            if status is not None and status < 500:
                break
            self._step(
                f"Create Task save attempt {attempt}/{self.CREATE_TASK_ATTEMPTS} got "
                f"{'no response' if status is None else f'HTTP {status}'}"
            )
            self.page.reload(wait_until="load")
            if self._pending_task_row_count(worker, task_type) > pending_before:
                self._step("The task was created after all - not saving again")
                self.created_without_message = True
                return due
            if attempt == self.CREATE_TASK_ATTEMPTS:
                raise AssertionError(
                    f"Create Task save for '{task_type}' / '{worker}' got no usable response "
                    f"{self.CREATE_TASK_ATTEMPTS} times (last: "
                    f"{'no response' if status is None else f'HTTP {status}'})"
                )
            self.create_task_retries += 1
            self.page.wait_for_timeout(5000 * attempt)
        self._raise_if_create_form_still_open()
        return due

    def _save_create_form(self):
        """Click Save and return the HTTP status of the form's POST, or None if none arrived."""
        form = self.page.locator(self.CREATE_TASK_FORM).first
        target = form.get_attribute("hx-post") or form.get_attribute("action")
        # Without a declared target, any POST from the page is the save: matching the
        # page's own path instead would turn a real 4xx into "no response".
        target_path = urlsplit(urljoin(self.page.url, target)).path if target else None
        responses = []

        def collect(response):
            if response.request.method != "POST":
                return
            if target_path is None or urlsplit(response.url).path == target_path:
                responses.append(response.status)

        self.page.on("response", collect)
        try:
            self.click_and_await_redirect(self.CREATE_TASK_SAVE_BTN)
        finally:
            self.page.remove_listener("response", collect)
        return responses[-1] if responses else None

    def _pending_task_row_count(self, worker, task_type):
        rows = self.page.locator(self.ROW_BY_WORKER_STATUS.format(worker=worker, status="To Do"))
        return sum(task_type in text for text in rows.all_inner_texts())

    def _raise_if_create_form_still_open(self):
        """Surface a rejected submission.

        A valid submission answers with HX-Redirect and the modal goes away; a
        rejected one is swapped back into #create-task-form-wrapper, which
        otherwise looks like silence.
        """
        wrapper = self.page.locator(self.CREATE_TASK_FORM_WRAPPER)
        if not wrapper.count():
            return
        # The field text alone says nothing about *why*, so also report what rejected it:
        # a Django error banner, server field errors, or the browser's own validation
        # (e.g. a due date below the input's `min`) that stops the form being submitted.
        # Visible ones only: Connect renders the "Failed to load task" banner and the
        # OCS-account notice on every page, hidden, and inner text still returns a
        # hidden element's text - which made every rejection look like that error.
        banners = self._visible_texts(self.page.locator(self.ERROR_MESSAGE))
        field_errors = self._visible_texts(wrapper.locator(self.CREATE_TASK_FIELD_ERRORS))
        invalid_inputs = wrapper.evaluate(
            "el => [...el.querySelectorAll('input,select,textarea')]"
            ".filter(e => !e.checkValidity()).map(e => (e.id || e.name) + ': ' + e.validationMessage)"
        )
        raise AssertionError(
            "Create Task form was not accepted - it is still open showing: "
            f"{' | '.join(t.strip() for t in wrapper.all_inner_texts())!r}. "
            f"Error banners: {banners or 'none'}; field errors: {field_errors or 'none'}; "
            f"browser-invalid inputs: {invalid_inputs or 'none'}"
        )

    @staticmethod
    def _visible_texts(locator):
        return [el.inner_text().strip() for el in locator.all() if el.is_visible() and el.inner_text().strip()]

    def check_past_due_date_cannot_be_selected(self, days_ago=3):
        """Verify the due-date field will not accept a date before today.

        Returns (min_attribute, validity). CreateTaskForm sets the input's `min` to
        today, which is what greys out earlier days in the date picker, so a past due
        date cannot be picked. To show that typing round the picker does not work
        either, a past value is forced in and the browser's own ValidityState is read:
        `rangeUnderflow` is precisely the "earlier than min" condition, and an invalid
        field blocks submission - so the past date never reaches the server.

        The modal is left closed.
        """
        self.open_create_modal()
        due_input = self.page.locator(self.CREATE_TASK_FORM).locator("#id_due_date")
        min_attr = due_input.get_attribute("min")
        past = (date.today() - timedelta(days=days_ago)).isoformat()
        validity = due_input.evaluate(
            "(el, value) => { el.value = value; return {"
            "  valid: el.checkValidity(),"
            "  rangeUnderflow: el.validity.rangeUnderflow,"
            "  min: el.min,"
            "}; }",
            past,
        )
        self._step(f"Due date min={min_attr!r}; forcing {past} gives {validity}")
        self.cancel_create_modal()
        return min_attr, validity

    def attempt_duplicate_task(self, task_type, worker, due_in_days=7):
        """Submit a duplicate assignment; returns the rejection message text.

        The rejection is NOT an inline form error. CreateTaskForm validates fine -
        it only excludes already-assigned types from the dropdown when the view
        knows the worker up front, which it does not for a freshly opened modal.
        AssignedTask.assign then raises TaskAlreadyAssignedError, and the view
        catches it, flashes a Django error message and still answers with
        HX-Redirect. So the modal closes, the list reloads, and the reason is in an
        error banner.
        """
        self._fill_create_form(task_type, worker, due_in_days)
        self._step("Submit expected-duplicate assignment")
        self.click_and_await_redirect(self.CREATE_TASK_SAVE_BTN)
        banner = self.page.locator(self.ERROR_MESSAGE).first
        try:
            banner.wait_for(state="visible", timeout=15000)
        except Exception:
            shown = self.page.locator(self.SUCCESS_MESSAGE).all_inner_texts()
            raise AssertionError(
                "Duplicate assignment produced no error banner - it looks like it was accepted. "
                f"Success messages on the page: {shown or 'none'}"
            ) from None
        text = banner.inner_text().strip()
        self._step(f"Duplicate assignment rejected with: {text}")
        return text

    # -- row assertions -------------------------------------------------------------

    def verify_success_message(self, fragment):
        if self.created_without_message:
            # See created_without_message: the reload after a failed save cleared the
            # banner, and the new To Do row was what proved the create instead.
            self.created_without_message = False
            self._step(f"No {fragment!r} banner expected - the task was confirmed on the reloaded list")
            return
        # Filter on the text rather than reading the first banner: several
        # actions can leave messages behind (a delete before a create), and the
        # HX-Redirect that carries the new one may not have landed yet.
        banner = self.page.locator(self.SUCCESS_MESSAGE).filter(has_text=fragment).first
        try:
            banner.wait_for(state="visible", timeout=15000)
        except Exception:
            shown = self.page.locator(self.SUCCESS_MESSAGE).all_inner_texts()
            raise AssertionError(
                f"No success message containing {fragment!r}; messages on page: {shown or 'none'}"
            ) from None
        self._step(f"Success message shown: {banner.inner_text().strip()}")

    def verify_task_row(self, worker, task_type, due_date_iso=None, status="To Do"):
        row = self.page.locator(self.ROW_BY_WORKER.format(worker=worker)).first
        row.wait_for(state="visible", timeout=15000)
        text = row.inner_text()
        assert task_type in text, f"Row missing task type: {text!r}"
        badge = self.get_text(self.STATUS_BADGE_BY_WORKER.format(worker=worker)).strip()
        assert badge == status, f"Expected status {status!r}, got {badge!r}"
        if due_date_iso:
            due = date.fromisoformat(due_date_iso)
            # Both date columns are DMYTColumn, which renders a plain date with
            # utils.tables.DATE_FORMAT ("%d-%b-%Y") and a tz-aware datetime with
            # DATE_TIME_FORMAT ("%d-%b-%Y %H:%M"). due_date is a date, so no time
            # part - e.g. "10-Aug-2026" next to an assigned date of
            # "03-Aug-2026 12:38".
            expected = due.strftime("%d-%b-%Y")
            assert expected in text, (
                f"Row does not show due date {expected} (from {due_date_iso}): {text!r}"
            )
        self._step(f"Task row verified for '{worker}': {status}, {task_type}")

    def row_exists(self, worker):
        return self.page.locator(self.ROW_BY_WORKER.format(worker=worker)).count() > 0

    def worker_row_texts(self, worker):
        """Every task row for this worker. The static opportunity accumulates
        completed rows, so callers usually need to look for a specific task type
        rather than assume there is one row."""
        rows = [r.strip() for r in self.page.locator(self.ROW_BY_WORKER.format(worker=worker)).all_inner_texts()]
        self._step(f"{len(rows)} task row(s) for '{worker}'")
        return rows

    def status_badge(self, worker):
        locator = self.page.locator(self.STATUS_BADGE_BY_WORKER.format(worker=worker)).first
        return locator.inner_text().strip() if locator.count() else ""

    def pending_task_id(self, worker, task_type):
        """Id of the worker's single pending row of this task type on the current page.

        Lets a test follow the task it created rather than count rows: the list
        shows 20 rows a page, newest first, so once a worker has 20+ rows a new
        one pushes an old one off the page and row counts stop changing.
        """
        rows = self.page.locator(self.ROW_BY_WORKER_STATUS.format(worker=worker, status="To Do"))
        ids = [
            row.locator("input[name='row_select']").first.get_attribute("value")
            for row in rows.all()
            if task_type in row.inner_text()
        ]
        assert len(ids) == 1, (
            f"Expected one pending '{task_type}' row for '{worker}', found {len(ids)}"
        )
        self._step(f"Pending '{task_type}' task for '{worker}' has id {ids[0]}")
        return ids[0]

    def task_status(self, task_id):
        """Status badge of one task by id, or '' when its row is not on this page."""
        locator = self.page.locator(self.STATUS_BADGE_BY_TASK_ID.format(task_id=task_id)).first
        status = locator.inner_text().strip() if locator.count() else ""
        self._step(f"Task {task_id} status: {status or '(not on page)'}")
        return status

    def wait_for_task_status(self, worker, status="Complete", timeout_seconds=900, poll_seconds=20):
        """Reload the task list until the worker's task reaches `status`.

        Completion is driven from the mobile side: the worker submits the task
        form, CommCare HQ forwards it to Connect and the form receiver matches
        it to the assigned task. That round trip is asynchronous, so the web
        assertion has to poll rather than read once.
        """
        deadline = time.monotonic() + timeout_seconds
        attempt = 0
        while True:
            attempt += 1
            self.page.reload(wait_until="load")
            current = self.status_badge(worker)
            self._step(f"Status check {attempt} for '{worker}': {current or '(no row)'}")
            if current == status:
                return current
            if time.monotonic() >= deadline:
                raise AssertionError(
                    f"Task for '{worker}' was '{current or 'missing'}', not '{status}', "
                    f"after {timeout_seconds}s of polling"
                )
            self.page.wait_for_timeout(poll_seconds * 1000)

    # -- edit ---------------------------------------------------------------------

    def edit_due_date(self, worker, due_in_days, reason):
        self._step(f"Edit due date for '{worker}'s task")
        self.click(self.ROW_EDIT_BTN_BY_WORKER.format(worker=worker))
        self.page.locator(self.EDIT_ASSIGNED_FORM).wait_for(state="attached", timeout=15000)
        due = (date.today() + timedelta(days=due_in_days)).isoformat()
        self.page.locator(self.EDIT_DUE_DATE_INPUT).first.fill(due)
        self.page.locator(self.EDIT_REASON_INPUT).first.fill(reason)
        self.click_and_await_redirect(self.EDIT_ASSIGNED_SAVE_BTN)
        return due

    # -- delete ---------------------------------------------------------------------

    def delete_tasks_for_workers(self, workers):
        selected = 0
        for worker in set(workers):
            self._step(f"Select task row(s) for '{worker}'")
            for box in self.page.locator(self.ROW_CHECKBOX_BY_WORKER.format(worker=worker)).all():
                # Completed rows render their checkbox disabled - they cannot be deleted.
                if box.is_enabled():
                    box.check()
                    selected += 1
        if not selected:
            self._step("No deletable (pending) task rows found - nothing to delete")
            return
        self._step("Click Delete Task(s)")
        self.click(self.DELETE_TASKS_BTN)
        self.page.locator(self.CONFIRM_MODAL_TITLE).first.wait_for(state="visible")
        self._step("Confirm deletion")
        self.click_and_await_redirect(self.CONFIRM_DELETE_BTN)

    # -- filters ------------------------------------------------------------------------

    def apply_status_filter(self, status_label):
        self._step(f"Filter by status '{status_label}'")
        self.click(self.FILTER_BTN)
        self.page.locator(self.FILTER_STATUS_SELECT).first.wait_for(state="visible")
        self.select_by_visible_text(self.FILTER_STATUS_SELECT, status_label)
        self.click(self.FILTER_APPLY_BTN)
        self.page.wait_for_timeout(2000)  # htmx swaps #task-list-table

    def clear_filters(self):
        self._step("Clear filters via URL reload")
        base = self.page.url.split("?")[0]
        self.page.goto(base)
        self.page.wait_for_load_state("load")

    def visible_status_badges(self):
        badges = [b.strip() for b in self.page.locator(self.ALL_STATUS_BADGES).all_inner_texts()]
        self._step(f"Visible status badges: {badges}")
        return badges

    # -- permissions -----------------------------------------------------------------------

    def manage_controls_visible(self):
        create_visible = self.page.locator(self.CREATE_TASK_BTN).count() > 0
        delete_visible = self.page.locator(self.DELETE_TASKS_BTN).count() > 0
        checkbox_visible = self.page.locator(self.ALL_ROW_CHECKBOXES).count() > 0
        self._step(
            f"Manage controls - create: {create_visible}, delete: {delete_visible}, checkboxes: {checkbox_visible}"
        )
        return create_visible, delete_visible, checkbox_visible

    def edit_buttons_visible(self):
        visible = self.page.locator(self.ALL_EDIT_BUTTONS).count() > 0
        self._step(f"Edit buttons visible: {visible}")
        return visible

    # -- completed rows -----------------------------------------------------------------------

    def row_edit_button_count(self, worker, status="Complete"):
        """Edit buttons on this worker's rows with the given status.

        assigned_task_edit_button.html renders the button only for
        status == "assigned", so a completed row has none (TC-TAS-009). Scoped by
        status because the worker can simultaneously hold a pending task, whose row
        legitimately does have an Edit button.
        """
        count = self.page.locator(
            self.ROW_EDIT_BTN_BY_WORKER_STATUS.format(worker=worker, status=status)
        ).count()
        self._step(f"Edit buttons on '{worker}' rows with status {status}: {count}")
        return count

    def row_checkbox_states(self, worker, status="Complete"):
        """Enabled state of each select checkbox on this worker's rows of `status`.

        Completed rows still render the checkbox but with the disabled attribute
        set (AssignedTaskListTable._task_select_td_extra), which is what makes
        them undeletable (TC-TDL-003).
        """
        boxes = self.page.locator(
            self.ROW_CHECKBOX_BY_WORKER_STATUS.format(worker=worker, status=status)
        ).all()
        states = [box.is_enabled() for box in boxes]
        self._step(f"Checkboxes for '{worker}' rows with status {status} - enabled: {states or 'none'}")
        return states

    def row_exists_with_status(self, worker, status):
        return self.page.locator(self.ROW_BY_WORKER_STATUS.format(worker=worker, status=status)).count() > 0
