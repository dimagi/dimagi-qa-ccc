"""Invoices List page - "All Invoices" and "Payment Report" tabs
(opportunity/invoice_base.html + invoice_list.html + invoice_payment_report.html).

Both tabs render exactly one django-tables2 base-table
(PaymentInvoiceTable / PaymentReportTable), so the same "first base-table on
the page" xpath used elsewhere in the suite applies to either tab.
"""

from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from pages.base_page import BasePage
from utils.helpers import LocatorLoader, with_page_number, with_page_size

locators = LocatorLoader()


class InvoiceListPage(BasePage):
    TAB_BY_LABEL = locators.get("connect_invoice_list_page", "tab_by_label")
    ACTIVE_TAB_LABEL = locators.get("connect_invoice_list_page", "active_tab_label")
    CREATE_INVOICE_BUTTON = locators.get("connect_invoice_list_page", "create_invoice_button")
    CREATE_INVOICE_MENU_ITEM_BY_TYPE = locators.get("connect_invoice_list_page", "create_invoice_menu_item_by_type")
    TABLE = locators.get("connect_invoice_list_page", "table")
    TABLE_HEADERS = locators.get("connect_invoice_list_page", "table_headers")
    TABLE_ROWS = locators.get("connect_invoice_list_page", "table_rows")
    EMPTY_TEXT = locators.get("connect_invoice_list_page", "empty_text")
    ROW_BY_INVOICE_NUMBER = locators.get("connect_invoice_list_page", "row_by_invoice_number")
    ROW_CELLS = locators.get("connect_invoice_list_page", "row_cells")
    CELL_STATUS_BADGE = locators.get("connect_invoice_list_page", "cell_status_badge")
    ROW_REVIEW_LINK = locators.get("connect_invoice_list_page", "row_review_link")
    ROW_PAY_BUTTON = locators.get("connect_invoice_list_page", "row_pay_button")
    CURRENCY_TOGGLE_LINKS = locators.get("connect_invoice_list_page", "currency_toggle_links")
    REPORT_CARD_AMOUNTS = locators.get("connect_invoice_list_page", "report_card_amounts")
    REPORT_CARD_META = locators.get("connect_invoice_list_page", "report_card_meta")

    # -- structure / tabs --------------------------------------------------------

    def verify_loaded(self):
        # Every run adds invoices and nothing cleans them up; show a large page so
        # this run's invoices are on the first page once the table paginates.
        if "page_size=" not in self.page.url:
            self.page.goto(with_page_size(self.page.url))
            self.page.wait_for_load_state("load")
        self.page.locator(self.TABLE).first.wait_for(state="visible", timeout=20000)
        assert "/invoice" in self.page.url, f"Not on an invoice page: {self.page.url}"
        self._step(f"Invoice page loaded: {self.page.url}")

    def tabs_present(self, labels):
        present = [label for label in labels if self.page.locator(self.TAB_BY_LABEL.format(label=label)).count() > 0]
        self._step(f"Invoice tabs present: {present}")
        return present

    def active_tab(self):
        return self.page.locator(self.ACTIVE_TAB_LABEL).first.inner_text().strip()

    def open_tab(self, label):
        self._step(f"Open '{label}' tab")
        self.click(self.TAB_BY_LABEL.format(label=label))
        self.page.wait_for_load_state("load")

    # -- All Invoices tab ---------------------------------------------------------

    def create_invoice_button_present(self):
        present = self.page.locator(self.CREATE_INVOICE_BUTTON).count() > 0
        self._step(f"'Create Invoice' button present: {present}")
        return present

    def open_create_invoice(self, invoice_type):
        """invoice_type in {'custom', 'service_delivery'}."""
        self._step(f"Create Invoice -> {invoice_type}")
        self.click(self.CREATE_INVOICE_BUTTON)
        self.click(self.CREATE_INVOICE_MENU_ITEM_BY_TYPE.format(type=invoice_type))
        self.page.wait_for_load_state("load")

    def column_headers(self):
        """Full header list, including any blank <th> (e.g. a row-select column) -
        callers that index into a row's <td>s by column name (row_status) need
        position to stay aligned with the real DOM, not a filtered display list."""
        self.page.locator(self.TABLE_HEADERS).first.wait_for(state="visible", timeout=15000)
        headers = [h.strip() for h in self.page.locator(self.TABLE_HEADERS).all_inner_texts()]
        self._step(f"Invoice table columns: {headers}")
        return headers

    def verify_columns(self, expected):
        headers = self.column_headers()
        joined = " | ".join(headers)
        missing = [c for c in expected if c not in joined]
        assert not missing, f"Missing columns {missing}. Present: {headers}"

    def row_count(self):
        return self.page.locator(self.TABLE_ROWS).count()

    def is_empty(self):
        return self.page.locator(self.EMPTY_TEXT).count() > 0

    MAX_PAGES_SEARCHED = 20

    def _find_invoice_page(self, invoice_number):
        """Walk the list pages (from page 1) until the invoice's row is present; True
        and left on that page if found, False and left on page 1 if not.

        The list is oldest-first and page_size tops out at 100 (larger values fall
        back to 20), and every run adds invoices that nothing cleans up, so a freshly
        created invoice sits on a later page - confirmed live 2026-11-09: 144
        invoices in the month, this run's on page 2."""
        locator = self.page.locator(self.ROW_BY_INVOICE_NUMBER.format(invoice_number=invoice_number))
        self.page.locator(self.TABLE).first.wait_for(state="visible", timeout=15000)
        # A page past the end shows the LAST page again (django-tables2 default; checked on staging
        # with ?page=99), so row_count never reaches 0: stop when a page repeats the one before it.
        # `page_size=` also contains "page=", hence the query-param check rather than a substring.
        on_page = 1 if "page" not in parse_qs(urlsplit(self.page.url).query) else None
        previous_first = None
        for page_no in range(1, self.MAX_PAGES_SEARCHED + 1):
            if on_page != page_no:
                self.page.goto(with_page_number(self.page.url, page_no))
                self.page.wait_for_load_state("load")
                self.page.locator(self.TABLE).first.wait_for(state="visible", timeout=15000)
                on_page = page_no
            if locator.count() > 0:
                return True
            rows = self.page.locator(self.TABLE_ROWS)
            if rows.count() == 0:
                break
            first = rows.first.inner_text().strip()
            if first == previous_first:
                break
            previous_first = first
        if on_page != 1:
            self.page.goto(with_page_number(self.page.url, 1))
            self.page.wait_for_load_state("load")
        return False

    def row_by_invoice_number(self, invoice_number):
        self._find_invoice_page(invoice_number)
        row = self.page.locator(self.ROW_BY_INVOICE_NUMBER.format(invoice_number=invoice_number)).first
        row.wait_for(state="visible", timeout=15000)
        return row

    def has_invoice(self, invoice_number):
        return self._find_invoice_page(invoice_number)

    def row_status(self, invoice_number, status_column):
        headers = self.column_headers()
        col = headers.index(status_column)
        row = self.row_by_invoice_number(invoice_number)
        text = row.locator(self.ROW_CELLS).nth(col).inner_text().strip()
        self._step(f"Invoice {invoice_number} status (list): {text!r}")
        return text

    def row_status_badge(self, invoice_number, status_column):
        """(text, [css classes]) of the badge in the row's status cell, or (None, [])
        when the status is not rendered as a badge."""
        col = self.column_headers().index(status_column)
        cell = self.row_by_invoice_number(invoice_number).locator(self.ROW_CELLS).nth(col)
        badge = cell.locator(self.CELL_STATUS_BADGE)
        if badge.count() == 0:
            self._step(f"Invoice {invoice_number} has no status badge")
            return None, []
        text = badge.first.inner_text().strip()
        classes = (badge.first.get_attribute("class") or "").split()
        self._step(f"Invoice {invoice_number} status badge: {text!r} {classes}")
        return text, classes

    def open_review(self, invoice_number):
        row = self.row_by_invoice_number(invoice_number)
        self._step(f"Open review for invoice {invoice_number}")
        row.locator(self.ROW_REVIEW_LINK).click()
        self.page.wait_for_load_state("load")

    def pay_from_row(self, invoice_number):
        row = self.row_by_invoice_number(invoice_number)
        button = row.locator(self.ROW_PAY_BUTTON)
        self._step(f"Pay invoice {invoice_number} from the list row")
        try:
            with self.page.expect_navigation(timeout=20000, wait_until="load"):
                button.click()
        except PlaywrightTimeoutError:
            self._step("no redirect followed - response was re-rendered in place")
        self.page.wait_for_load_state("load")

    def wait_for_invoice_row(self, invoice_number, timeout_s=20):
        """Poll for a newly created/updated invoice to appear (page reload after
        an htmx redirect can lag slightly behind the click that triggered it)."""
        import time

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self.has_invoice(invoice_number):
                return True
            self.page.wait_for_timeout(1000)
            self.page.reload()
            self.page.wait_for_load_state("load")
        return False

    # -- Payment Report tab --------------------------------------------------------

    def report_cards(self):
        self.page.locator(self.REPORT_CARD_AMOUNTS).first.wait_for(state="visible", timeout=15000)
        amounts = [a.strip() for a in self.page.locator(self.REPORT_CARD_AMOUNTS).all_inner_texts()]
        meta = [m.strip() for m in self.page.locator(self.REPORT_CARD_META).all_inner_texts()]
        self._step(f"Payment report cards: amounts={amounts} meta={meta}")
        return amounts, meta

    def currency_toggle_labels(self):
        links = self.page.locator(self.CURRENCY_TOGGLE_LINKS)
        return [l.strip() for l in links.all_inner_texts()]

    def active_currency(self):
        """Which of the two currency chips currently carries the active style."""
        links = self.page.locator(self.CURRENCY_TOGGLE_LINKS)
        for i in range(links.count()):
            classes = links.nth(i).get_attribute("class") or ""
            if "chip-active" in classes or links.nth(i).get_attribute("aria-current") == "true":
                return links.nth(i).inner_text().strip()
        return None

    def toggle_to_usd(self):
        links = self.page.locator(self.CURRENCY_TOGGLE_LINKS)
        self._step("Toggle Payment Report to USD")
        links.nth(1).click()
        self.page.wait_for_load_state("load")

    def toggle_to_local(self):
        links = self.page.locator(self.CURRENCY_TOGGLE_LINKS)
        self._step("Toggle Payment Report to local currency")
        links.nth(0).click()
        self.page.wait_for_load_state("load")
