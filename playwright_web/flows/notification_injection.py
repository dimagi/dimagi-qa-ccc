"""Inject the notifications no device session can trigger for real, and build the
device env the bell-list checks read (design §6, §7.3).

The payloads are production's, verbatim (test_data/notification_payloads.yaml), so the
device sees exactly what a real worker would; they are stored without a push
(send_push=False) because only the Notifications list is under test here.
"""

import re

import yaml

from utils.connectid_client import load_connectid_credentials, send_bulk
from utils.helpers import REPO_ROOT
from utils.skips import skip_blocked

PAYLOADS_FILE = REPO_ROOT / "test_data" / "notification_payloads.yaml"


def load_payloads():
    with open(PAYLOADS_FILE, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _fill(text, opp_name):
    return text.replace("{opp}", opp_name)


def build_messages(payloads, username, opp_name, opp_uuid):
    messages = []
    for payload in payloads.values():
        title = _fill(payload["title"], opp_name)
        body = _fill(payload["body"], opp_name)
        data = dict(payload.get("data") or {})
        if str(data.get("action", "")).startswith(("ccc_learn", "ccc_delivery", "ccc_generic")):
            data["opportunity_uuid"] = opp_uuid
        if data:
            # Commcare-connect carries title and body inside data too.
            data.update(title=title, body=body)
        messages.append(
            {"usernames": [username], "title": title, "body": body, "data": data, "send_push": False}
        )
    return messages


def maestro_regex(text):
    """A pattern Maestro (Java regex, whole-text match) accepts for an element whose
    text contains `text` literally - opportunity names carry ':' and may carry '(' or
    '.'. re.escape's escapes are all valid, literal escapes in Java regex too."""
    return ".*" + re.escape(text) + ".*"


def injected_bell_env(payloads, opp_name):
    return {
        f"INJ_{nid}_TEXT": maestro_regex(_fill(payload["body"], opp_name))
        for nid, payload in payloads.items()
    }


def inject_for_relearn_worker(settings, env, hybrid, username=None):
    """Store every injected notification for the re-learn worker and return the device
    env for the bell check. Skips ([BLOCKED]) when the QA credentials are not set;
    credentials that are set but rejected raise ConnectIdError and fail the test."""
    creds = load_connectid_credentials(settings, env)
    if creds is None:
        skip_blocked(
            "connect-id QA credentials not configured: set CONNECTID_URL / "
            "CONNECTID_QA_CLIENT_ID / CONNECTID_QA_CLIENT_SECRET (with _STAGING on staging) "
            "or the [connectid] section of settings.cfg"
        )
    # The caller normally reads it off Connect's Send Message page; test data is the fallback.
    username = username or hybrid.get("connectid_username")
    if not username:
        skip_blocked(
            "TASKING_HYBRID.connectid_username is not set - the re-learn worker's PersonalID "
            "username is needed to address the injected notifications"
        )
    payloads = load_payloads()
    opp_name = hybrid["opportunity_name"]
    send_bulk(creds, build_messages(payloads, username, opp_name, hybrid["opp_id"]))
    return injected_bell_env(payloads, opp_name)
