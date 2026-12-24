"""Invoicing-guide link shown on the invoice list, create and review pages
(opportunity/invoice_list.html, invoice_create.html, invoice_detail.html)."""

from pages.base_page import BasePage
from utils.helpers import LocatorLoader

locators = LocatorLoader()


class InvoiceGuideLinks(BasePage):
    GUIDE_LINKS = locators.get("connect_invoice_guide_links", "guide_links_pr1954")

    def __init__(self, page, guide_url):
        super().__init__(page)
        self.guide_url = guide_url
        self.links = page.locator(self.GUIDE_LINKS.format(guide_url=guide_url))

    def visible_links(self):
        """[(text, href, target)] for every guide link the user can see on the page."""
        self.links.first.wait_for(state="visible", timeout=15000)
        found = [
            (link.inner_text().strip(), link.get_attribute("href"), link.get_attribute("target"))
            for link in self.links.all()
            if link.is_visible()
        ]
        self._step(f"Guide links: {found}")
        return found

    def open_in_new_tab(self):
        """Click the guide link; return the URL the new tab loads, then close that tab."""
        self._step("Click the guide link")
        with self.page.context.expect_page(timeout=20000) as opened:
            self.links.first.click()
        tab = opened.value
        try:
            tab.wait_for_url(lambda url: url != "about:blank", wait_until="commit", timeout=30000)
            self._step(f"New tab opened: {tab.url}")
            return tab.url
        finally:
            tab.close()
