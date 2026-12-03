"""Minimal client for connect-id's messaging API, used to inject notifications that no
existing device session can trigger for real (see the re-learn/notifications design,
docs/superpowers/specs/2026-12-03-relearn-tasks-and-notifications-design.md).

connect-id authenticates these endpoints with ClientProtectedResourceAuth: HTTP Basic
with an OAuth application's client id and secret, no token exchange. The credentials are
a dedicated QA application's, never Connect's own server secret.
"""

from dataclasses import dataclass

import requests

# (section key, env var stem). Staging appends "_STAGING" to the env var.
_KEYS = {
    "url": "CONNECTID_URL",
    "qa_client_id": "CONNECTID_QA_CLIENT_ID",
    "qa_client_secret": "CONNECTID_QA_CLIENT_SECRET",
}


@dataclass(frozen=True)
class ConnectIdCredentials:
    url: str
    client_id: str
    client_secret: str


class ConnectIdError(Exception):
    def __init__(self, status, body):
        super().__init__(f"connect-id answered {status}: {body}")
        self.status = status
        self.body = body


def _section_key(key, env):
    # The cfg file keeps one section per environment's values side by side.
    return key if env == "prod" else f"{key}_staging"


def load_connectid_credentials(settings, env):
    """The QA application's credentials for `env` ("prod" or "staging"), or None when
    any of them is not configured."""
    suffix = "" if env == "prod" else "_STAGING"
    values = {
        key: settings.get("connectid", _section_key(key, env), env_var=stem + suffix)
        for key, stem in _KEYS.items()
    }
    if not all(values.values()):
        return None
    return ConnectIdCredentials(
        url=values["url"].rstrip("/"),
        client_id=values["qa_client_id"],
        client_secret=values["qa_client_secret"],
    )


def send_bulk(creds, messages, timeout=30):
    """POST the messages to /messaging/send_bulk/. Raises ConnectIdError unless every
    recipient succeeded, so a notification that was never stored fails on web."""
    response = requests.post(
        f"{creds.url}/messaging/send_bulk/",
        json={"messages": messages},
        auth=(creds.client_id, creds.client_secret),
        timeout=timeout,
    )
    if not 200 <= response.status_code < 300:
        raise ConnectIdError(response.status_code, response.text)
    result = response.json()
    if not result.get("all_success"):
        raise ConnectIdError(response.status_code, result)
    return result
