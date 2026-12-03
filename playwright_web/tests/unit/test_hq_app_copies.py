import pytest

from utils.hq_app_copies import HqAppCopy, app_options_state, app_ref_from_url, is_automation_copy


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://staging.commcarehq.org/a/connectqa-automation/apps/view/abc123/", ("connectqa-automation", "abc123")),
        ("https://www.commcarehq.org/a/connectqa-automation-prod/apps/view/f0e1/settings/", ("connectqa-automation-prod", "f0e1")),
        ("https://staging.commcarehq.org/a/connectqa-automation/apps/view/abc123?x=1", ("connectqa-automation", "abc123")),
        ("https://staging.commcarehq.org/a/connectqa-automation/dashboard/", (None, None)),
        (None, (None, None)),
    ],
)
def test_app_ref_from_url(url, expected):
    assert app_ref_from_url(url) == expected


@pytest.mark.parametrize(
    "copy",
    [
        HqAppCopy("connectqa-automation", "id1", "Learn App [02/12/2026 : 10:05]"),
        HqAppCopy("connectqa-automation-prod", "id2", "Delivery App [31/01/2027 : 23:59]"),
    ],
)
def test_is_automation_copy_accepts_run_copies(copy):
    assert is_automation_copy(copy)


@pytest.mark.parametrize(
    "copy",
    [
        HqAppCopy("connectqa-automation", "id", "[Master] Learn App"),
        HqAppCopy("connectqa-automation", "id", "[Master] Delivery App"),
        HqAppCopy("connectqa-automation", "id", "Learn App [02/12/2026 : 10:05] DO NOT DELETE"),
        HqAppCopy("connectqa-automation", "id", "DO NOT DELETE Delivery App [02/12/2026 : 10:05]"),
        HqAppCopy("some-other-project", "id", "Learn App [02/12/2026 : 10:05]"),
        HqAppCopy("connectqa-automation", "", "Learn App [02/12/2026 : 10:05]"),
        HqAppCopy("connectqa-automation", None, "Learn App [02/12/2026 : 10:05]"),
        HqAppCopy("connectqa-automation", "id", None),
    ],
)
def test_is_automation_copy_rejects_everything_else(copy):
    assert not is_automation_copy(copy)


@pytest.mark.parametrize(
    "options, expected",
    [
        (["---------", "Learn App [02/12/2026 : 10:05]"], "ready"),
        (["Couldn't load apps from CommCare HQ. Try again."], "hq_error"),
        (["  Couldn't load apps from CommCare HQ. Try again.  "], "hq_error"),
        (["---------"], "loading"),
        ([], "loading"),
        (["Loading..."], "loading"),
    ],
)
def test_app_options_state(options, expected):
    assert app_options_state(options) == expected
