"""Connect's opportunity "Send Message" page (send_message_mobile_users,
templates/opportunity/send_message.html): a table of the opportunity's workers
(checkbox, Name, Username), a title, a body, and Confirm. Sending stores a
notification for each selected worker - it shows on their Notifications list with
no tap action - and pushes it.
"""

from pages.base_page import BasePage
from utils.helpers import LocatorLoader

locators = LocatorLoader()


class ConnectSendMessagePage(BasePage):
    ROW_BY_NAME = locators.get("connect_send_message_page", "row_by_name")
    ROW_CHECKBOX = locators.get("connect_send_message_page", "row_checkbox")
    TITLE_INPUT = locators.get("connect_send_message_page", "title_input")
    BODY_INPUT = locators.get("connect_send_message_page", "body_input")
    CONFIRM_BTN = locators.get("connect_send_message_page", "confirm_btn")
    INVALID = locators.get("connect_send_message_page", "invalid")

    def goto(self, base_url, org_slug, opp_id):
        self.page.goto(f"{base_url}/a/{org_slug}/opportunity/{opp_id}/send_message")
        self.page.wait_for_load_state("load")
        self._step("Send Message page loaded")

    def send(self, worker_name, title, body):
        """Send to one worker and return their PersonalID username, read from the
        table's Username column (the address connect-id stores notifications under)."""
        row = self.page.locator(self.ROW_BY_NAME.format(name=worker_name.strip())).first
        row.wait_for(state="visible", timeout=15000)
        username = row.locator("td").nth(2).inner_text().strip()
        row.locator(self.ROW_CHECKBOX).check()
        self.page.locator(self.TITLE_INPUT).fill(title)
        self.page.locator(self.BODY_INPUT).fill(body)
        self.click(self.CONFIRM_BTN)
        self.page.wait_for_load_state("load")
        assert "send_message" not in self.page.url or self.page.locator(self.INVALID).count() == 0, (
            f"Send Message was not accepted - still on {self.page.url} with form errors"
        )
        self._step(f"Message sent to {worker_name} ({username})")
        return username
