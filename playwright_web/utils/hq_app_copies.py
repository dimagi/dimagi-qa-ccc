"""Pure helpers for the CommCare HQ app copies the OLP setup makes.

Every OLP run copies the Learn and Deliver masters into the automation project.
Left alone the copies pile up until Connect's Create Opportunity form times out
fetching the project's app list (it gives up on HQ after 30s and shows
HQ_APPS_LOAD_ERROR in the app dropdowns). Throwaway tests therefore delete the
copies they made; these helpers decide what is safe to delete and read the
dropdown state, so both can be unit-tested without a browser.
"""

import re
from dataclasses import dataclass

# The only HQ projects the setup copies into (see CCHQApplicationPage._create_copy).
AUTOMATION_PROJECTS = ("connectqa-automation", "connectqa-automation-prod")

# Names CCHQApplicationPage._enter_app_name gives a copy: "<prefix> [dd/mm/yyyy : hh:mm]".
_COPY_NAME = re.compile(r"^(Learn App|Delivery App) \[\d{2}/\d{2}/\d{4} : \d{2}:\d{2}\]$")
_APP_URL = re.compile(r"/a/([^/]+)/apps/view/([^/?#]+)")

# Connect's text for the single placeholder option when its HQ app-list call fails.
HQ_APPS_LOAD_ERROR = "Couldn't load apps from CommCare HQ"


@dataclass(frozen=True)
class HqAppCopy:
    domain: str
    app_id: str
    name: str


def app_ref_from_url(url):
    """(domain, app_id) from an HQ app URL such as /a/<domain>/apps/view/<id>/settings/."""
    match = _APP_URL.search(url or "")
    return (match.group(1), match.group(2)) if match else (None, None)


def is_automation_copy(copy):
    """True only for a timestamped Learn/Delivery copy in an automation project.

    The guard keeps the delete away from the masters, anything renamed (e.g. a
    "DO NOT DELETE" fixture app) and any other project, whatever a caller passes.
    """
    return bool(
        copy.domain in AUTOMATION_PROJECTS and copy.app_id and _COPY_NAME.match(copy.name or "")
    )


def app_options_state(option_texts):
    """Classify a Connect learn/deliver app <select> by its option texts.

    "ready": real apps are listed; "hq_error": the only option is Connect's
    could-not-load-from-HQ message; "loading": anything else (still fetching).
    """
    texts = [text.strip() for text in option_texts if text and text.strip()]
    if len(texts) == 1 and texts[0].startswith(HQ_APPS_LOAD_ERROR):
        return "hq_error"
    if len(option_texts) > 1 and not any(text.startswith(HQ_APPS_LOAD_ERROR) for text in texts):
        return "ready"
    return "loading"
