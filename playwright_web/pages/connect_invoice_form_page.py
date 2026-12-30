"""Invoice create + review form (opportunity/invoice_create.html and
invoice_detail.html both render AutomatedPaymentInvoiceForm through the same
crispy layout, so one page object covers both - only the action bar at the
bottom differs, and only invoice_detail.html has one).

Status workflow (opportunity/utils/invoice.py::InvoiceWorkflow), for reference:
  pending_nm_review -> pending_pm_review (NM submits) or cancelled_by_nm (NM cancels)
  pending_pm_review -> ready_to_pay (PM approves) or rejected_by_pm (PM rejects)
  ready_to_pay      -> rejected_by_pm (PM can still reject before paying)
  (paid is reached only via the separate Pay action/invoice_pay view)
"""

from pages.base_page import BasePage
from utils.helpers import LocatorLoader

locators = LocatorLoader()


class InvoiceFormPage(BasePage):
    INVOICE_NUMBER = locators.get("connect_invoice_form_page", "invoice_number_field")
    DATE = locators.get("connect_invoice_form_page", "date_field")
    TITLE = locators.get("connect_invoice_form_page", "title_field")
    START_DATE = locators.get("connect_invoice_form_page", "start_date_field")
    END_DATE = locators.get("connect_invoice_form_page", "end_date_field")
    AMOUNT = locators.get("connect_invoice_form_page", "amount_field")
    AMOUNT_USD = locators.get("connect_invoice_form_page", "amount_usd_field")
    USD_CURRENCY_CHECKBOX = locators.get("connect_invoice_form_page", "usd_currency_checkbox")
    DATE_OF_EXPENSE = locators.get("connect_invoice_form_page", "date_of_expense_field")
    DESCRIPTION = locators.get("connect_invoice_form_page", "description_field")
    STATUS_FIELD = locators.get("connect_invoice_form_page", "status_field")
    SUBMIT_BUTTON = locators.get("connect_invoice_form_page", "submit_button")
    EXCHANGE_RATE_DISPLAY = locators.get("connect_invoice_form_page", "exchange_rate_display")
    BACK_TO_INVOICES = locators.get("connect_invoice_form_page", "back_to_invoices_link")
    DOWNLOAD_LINK = locators.get("connect_invoice_form_page", "download_link")
    READ_ONLY_BADGE = locators.get("connect_invoice_form_page", "read_only_badge")
    PAID_BADGE = locators.get("connect_invoice_form_page", "paid_badge")
    CANCEL_LINK = locators.get("connect_invoice_form_page", "cancel_action_link")
    SUBMIT_TO_PM_LINK = locators.get("connect_invoice_form_page", "submit_to_pm_link")
    REJECT_LINK = locators.get("connect_invoice_form_page", "reject_action_link")
    APPROVE_LINK = locators.get("connect_invoice_form_page", "approve_action_link")
    PAY_BUTTON = locators.get("connect_invoice_form_page", "pay_button")
    MODAL_BY_NAME = locators.get("connect_invoice_form_page", "modal_by_name")
    MODAL_CONFIRM_BUTTON = locators.get("connect_invoice_form_page", "modal_confirm_button")
    MODAL_CLOSE_BUTTON = locators.get("connect_invoice_form_page", "modal_close_button")
    MODAL_CERTIFY_CHECKBOX = locators.get("connect_invoice_form_page", "modal_certify_checkbox")
    MODAL_CERTIFY_BUTTON = locators.get("connect_invoice_form_page", "modal_certify_button")
    FIELD_ERROR_TEXT = locators.get("connect_invoice_form_page", "field_error_text")
    FINANCE_CONTRACTED_ENTITY = locators.get("connect_invoice_form_page", "finance_contracted_entity_field")
    FINANCE_PRIORITY = locators.get("connect_invoice_form_page", "finance_priority_field")
    FINANCE_PRIORITY_OPTIONS = locators.get("connect_invoice_form_page", "finance_priority_options")
    FINANCE_PRIORITY_SELECTED = locators.get("connect_invoice_form_page", "finance_priority_selected_option")
    FINANCE_NOTE = locators.get("connect_invoice_form_page", "finance_note_field")

    def __init__(self, page, actions, modals):
        """`actions` / `modals` are INVOICE_LIST.actions / INVOICE_LIST.modals from
        the test data (key -> review-page action label / Alpine modal name), so the
        labels and modal names have a single source."""
        super().__init__(page)
        self.actions = actions
        self.modals = modals

    # -- create ---------------------------------------------------------------

    def verify_create_loaded(self, service_delivery):
        field = self.START_DATE if service_delivery else self.DATE_OF_EXPENSE
        self.page.locator(field).first.wait_for(state="visible", timeout=15000)
        self._step(f"Invoice create form loaded (service_delivery={service_delivery}): {self.page.url}")

    def invoice_number(self):
        return self.page.locator(self.INVOICE_NUMBER).first.input_value().strip()

    def generation_date(self):
        return self.page.locator(self.DATE).first.input_value().strip()

    def fill_custom_invoice(self, amount, date_of_expense, justification):
        self.type(self.AMOUNT, str(amount))
        self.enter_date(self.DATE_OF_EXPENSE, date_of_expense)
        self.type(self.DESCRIPTION, justification)

    def submit(self):
        self._step("Submit invoice create form")
        with self.page.expect_navigation(wait_until="load"):
            self.click(self.SUBMIT_BUTTON)

    def field_errors(self):
        return [e.strip() for e in self.page.locator(self.FIELD_ERROR_TEXT).all_inner_texts() if e.strip()]

    def toggle_usd_currency(self, checked):
        box = self.page.locator(self.USD_CURRENCY_CHECKBOX).first
        if box.is_checked() != checked:
            box.click()

    def exchange_rate_preview_text(self):
        self.page.locator(self.EXCHANGE_RATE_DISPLAY).first.wait_for(state="visible", timeout=10000)
        return self.page.locator(self.EXCHANGE_RATE_DISPLAY).first.inner_text().strip()

    # -- review / detail --------------------------------------------------------

    def verify_review_loaded(self):
        self.page.locator(self.STATUS_FIELD).first.wait_for(state="visible", timeout=15000)
        self._step(f"Invoice review page loaded: {self.page.url}")

    def status_field_value(self):
        return self.page.locator(self.STATUS_FIELD).first.input_value().strip()

    @staticmethod
    def _locked(field):
        """A field the user cannot edit: Connect marks review-page fields `disabled`
        (since its "make read-only invoice fields look disabled" change) and some, like
        the date, `readonly`. Either one counts."""
        return field.get_attribute("disabled") is not None or field.get_attribute("readonly") is not None

    def is_read_only(self):
        """Every field on the review page is locked except the carve-outs (the
        service-delivery description while pending_nm_review and viewed by NM, and the
        currency toggle; see forms/invoices.py prepare_fields)."""
        return self._locked(self.page.locator(self.AMOUNT).first)

    def is_field_editable(self, field_selector):
        return not self._locked(self.page.locator(field_selector).first)

    def is_disabled(self):
        """PR #1895: the review page renders its locked fields Django-`disabled`
        (greyed out) rather than `readonly`, so a locked field no longer looks
        editable. Post-PR counterpart of is_read_only() - the amount field stands
        in for "every locked field", which is the carve-out-free check both
        is_read_only() callers used."""
        return self.page.locator(self.AMOUNT).first.get_attribute("disabled") is not None

    def is_field_disabled(self, field_selector):
        return self.page.locator(field_selector).first.get_attribute("disabled") is not None

    def read_only_badge_present(self):
        return self.page.locator(self.READ_ONLY_BADGE).count() > 0

    def paid_badge_present(self):
        return self.page.locator(self.PAID_BADGE).count() > 0

    def available_actions(self):
        selectors = {
            "cancel": self.CANCEL_LINK,
            "submit_to_pm": self.SUBMIT_TO_PM_LINK,
            "reject": self.REJECT_LINK,
            "approve": self.APPROVE_LINK,
            "pay": self.PAY_BUTTON,
        }
        present = [self.actions[key] for key, sel in selectors.items() if self.page.locator(sel).count() > 0]
        self._step(f"Available review-page actions: {present}")
        return present

    def click_back_to_invoices(self):
        self._step("Back to Invoices")
        self.click(self.BACK_TO_INVOICES)
        self.page.wait_for_load_state("load")

    # -- NM: submit / cancel -----------------------------------------------------

    def submit_to_program_manager(self):
        """Confirmed live (2026-09-23): unlike Cancel/Reject, "Submit to Program
        Manager" opens a "Certify and submit invoice" modal (showSubmitModal)
        with a required certification checkbox gating its confirm button - not
        reflected in the checked-out product repo's invoice_form_handler.html,
        which shows a plain submitInvoice() call with no modal. A successful
        submit lands on the All Invoices list, not back on this review page."""
        self._step("Open 'Submit to Program Manager' certify modal")
        self.click(self.SUBMIT_TO_PM_LINK)
        modal = self.page.locator(self.MODAL_BY_NAME.format(name=self.modals["submit"])).first
        modal.wait_for(state="visible", timeout=10000)
        modal.locator(self.MODAL_CERTIFY_CHECKBOX).first.check()
        self._step("Confirm 'Certify & Submit'")
        with self.page.expect_navigation(wait_until="load", timeout=20000):
            modal.locator(self.MODAL_CERTIFY_BUTTON).first.click()

    def open_cancel_modal(self):
        self._step("Open cancel-invoice modal")
        self.click(self.CANCEL_LINK)
        self.page.locator(self.MODAL_BY_NAME.format(name=self.modals["cancel"])).first.wait_for(
            state="visible", timeout=10000
        )

    def close_cancel_modal(self):
        self.click(self.MODAL_CLOSE_BUTTON.format(name=self.modals["cancel"]))
        self.page.wait_for_timeout(500)

    def confirm_cancel(self):
        self._step("Confirm cancel invoice")
        self.click_and_await_redirect(self.MODAL_CONFIRM_BUTTON.format(name=self.modals["cancel"]))

    # -- PM: approve / reject / pay -----------------------------------------------

    def approve_for_payment_processing(self):
        self._step("Approve for Payment Processing")
        self.click_and_await_redirect(self.APPROVE_LINK)

    def open_reject_modal(self):
        self._step("Open reject-invoice modal")
        self.click(self.REJECT_LINK)
        self.page.locator(self.MODAL_BY_NAME.format(name=self.modals["reject"])).first.wait_for(
            state="visible", timeout=10000
        )

    def close_reject_modal(self):
        self.click(self.MODAL_CLOSE_BUTTON.format(name=self.modals["reject"]))
        self.page.wait_for_timeout(500)

    def confirm_reject(self):
        self._step("Confirm reject invoice")
        self.click_and_await_redirect(self.MODAL_CONFIRM_BUTTON.format(name=self.modals["reject"]))

    def pay(self):
        self._step("Pay invoice (from review page)")
        self.click_and_await_redirect(self.PAY_BUTTON)

    # -- PM: Send to Finance form (read only - sending raises a real Finance ticket) --

    def finance_form_present(self):
        return self.page.locator(self.FINANCE_CONTRACTED_ENTITY).count() > 0

    def finance_priority_and_note_present(self):
        """Which of the (priority, note) fields are on the page."""
        return (
            self.page.locator(self.FINANCE_PRIORITY).count() > 0,
            self.page.locator(self.FINANCE_NOTE).count() > 0,
        )

    def finance_priority_options(self):
        return [o.strip() for o in self.page.locator(self.FINANCE_PRIORITY_OPTIONS).all_text_contents()]

    def finance_selected_priority(self):
        return (self.page.locator(self.FINANCE_PRIORITY_SELECTED).first.text_content() or "").strip()

    def finance_note_value(self):
        return self.page.locator(self.FINANCE_NOTE).first.input_value()

    def finance_note_max_length(self):
        return self.page.locator(self.FINANCE_NOTE).first.get_attribute("maxlength")

    def modal_message(self, modal_key):
        modal = self.page.locator(self.MODAL_BY_NAME.format(name=self.modals[modal_key])).first
        return modal.inner_text().strip()
