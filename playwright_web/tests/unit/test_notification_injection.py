import re
from unittest import mock

import pytest

from flows import notification_injection as ni

OPP = "Demo Opportunity_31-Jul-2026 : 18:39"
SPEC_IDS = {"N1", "N2", "N3", "N9", "N10", "N13a", "N13b", "N13c", "N14", "N15"}


def test_every_spec_id_present():
    assert set(ni.load_payloads()) == SPEC_IDS


def test_build_messages_fills_opp_and_disables_push():
    messages = ni.build_messages(ni.load_payloads(), "qa_user", OPP, "opp-uuid-1")
    by_title = {m["title"]: m for m in messages}
    n1 = by_title[f"Resume your learning journey for {OPP}"]
    assert OPP in n1["body"]
    assert n1["data"]["opportunity_uuid"] == "opp-uuid-1"
    assert all(m["send_push"] is False for m in messages)
    assert all(m["usernames"] == ["qa_user"] for m in messages)
    # No opportunity action, no opportunity uuid: the credential notice is not about one.
    credential = by_title["New credential"]
    assert "opportunity_uuid" not in credential["data"]


def test_maestro_regex_matches_metacharacters():
    text = "Demo Opportunity_31-Jul-2026 : 18:39 (v2.1)"
    pattern = ni.maestro_regex(text)
    assert re.fullmatch(pattern, "prefix " + text + " suffix")
    assert not re.fullmatch(pattern, "prefix " + text.replace(".", "x") + " suffix")


def test_injected_env_keys():
    env = ni.injected_bell_env(ni.load_payloads(), OPP)
    assert set(env) == {f"INJ_{i}_TEXT" for i in SPEC_IDS}
    assert re.fullmatch(env["INJ_N1_TEXT"], ni.load_payloads()["N1"]["body"].format(opp=OPP))


def test_missing_username_skips():
    creds = mock.Mock()
    with mock.patch.object(ni, "load_connectid_credentials", return_value=creds), \
            mock.patch.object(ni, "send_bulk") as send:
        with pytest.raises(pytest.skip.Exception) as skipped:
            ni.inject_for_relearn_worker(mock.Mock(), "prod", {"connectid_username": "", "opportunity_name": OPP, "opp_id": "x"})
    assert "connectid_username" in str(skipped.value)
    send.assert_not_called()


def test_username_argument_wins_over_test_data():
    with mock.patch.object(ni, "load_connectid_credentials", return_value=mock.Mock()), \
            mock.patch.object(ni, "send_bulk") as send:
        ni.inject_for_relearn_worker(
            mock.Mock(), "prod", {"connectid_username": "", "opportunity_name": OPP, "opp_id": "x"},
            username="read_from_web",
        )
    messages = send.call_args.args[1]
    assert all(m["usernames"] == ["read_from_web"] for m in messages)


def test_missing_creds_skips():
    with mock.patch.object(ni, "load_connectid_credentials", return_value=None):
        with pytest.raises(pytest.skip.Exception) as skipped:
            ni.inject_for_relearn_worker(mock.Mock(), "prod", {"connectid_username": "u"})
    assert "[BLOCKED]" in str(skipped.value)
