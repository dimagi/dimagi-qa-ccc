from unittest import mock

import pytest

from utils import connectid_client
from utils.connectid_client import ConnectIdCredentials, ConnectIdError, load_connectid_credentials, send_bulk

CREDS = ConnectIdCredentials(url="https://cid.example", client_id="id", client_secret="secret")


class _Settings:
    """Stands in for SettingsLoader: the file has nothing, env vars decide."""

    def get(self, section, key, env_var=None, required=False, default=None):
        import os

        return os.getenv(env_var) if env_var else default


def _response(status, json_body=None, text=""):
    resp = mock.Mock(status_code=status, text=text)
    resp.json.return_value = json_body
    return resp


def test_missing_keys_returns_none(monkeypatch):
    monkeypatch.setenv("CONNECTID_URL", "https://cid.example")
    monkeypatch.setenv("CONNECTID_QA_CLIENT_ID", "id")
    monkeypatch.delenv("CONNECTID_QA_CLIENT_SECRET", raising=False)
    assert load_connectid_credentials(_Settings(), "prod") is None


def test_staging_reads_staging_env_vars(monkeypatch):
    monkeypatch.setenv("CONNECTID_URL_STAGING", "https://cid-staging.example")
    monkeypatch.setenv("CONNECTID_QA_CLIENT_ID_STAGING", "stage-id")
    monkeypatch.setenv("CONNECTID_QA_CLIENT_SECRET_STAGING", "stage-secret")
    monkeypatch.setenv("CONNECTID_QA_CLIENT_ID", "prod-id")
    creds = load_connectid_credentials(_Settings(), "staging")
    assert creds == ConnectIdCredentials("https://cid-staging.example", "stage-id", "stage-secret")


def test_send_bulk_posts_basic_auth():
    ok = _response(200, {"all_success": True, "responses": []})
    with mock.patch.object(connectid_client.requests, "post", return_value=ok) as post:
        send_bulk(CREDS, [{"usernames": ["u"], "title": "t", "body": "b"}])
    url = post.call_args.args[0]
    assert url == "https://cid.example/messaging/send_bulk/"
    assert post.call_args.kwargs["auth"] == ("id", "secret")
    assert "messages" in post.call_args.kwargs["json"]


def test_401_raises_with_body():
    with mock.patch.object(connectid_client.requests, "post", return_value=_response(401, text="bad creds")):
        with pytest.raises(ConnectIdError) as err:
            send_bulk(CREDS, [{"usernames": ["u"], "title": "t", "body": "b"}])
    assert "401" in str(err.value) and "bad creds" in str(err.value)


def test_partial_failure_raises():
    body = {"all_success": False, "responses": [{"status": "error", "username": "u"}]}
    with mock.patch.object(connectid_client.requests, "post", return_value=_response(200, body, text="x")):
        with pytest.raises(ConnectIdError):
            send_bulk(CREDS, [{"usernames": ["u"], "title": "t", "body": "b"}])
