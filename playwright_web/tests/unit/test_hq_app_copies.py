import pytest

from utils.hq_app_copies import HqAppCopy, app_options_state, app_ref_from_url, hq_target, is_automation_copy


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
    "cchq_url, expected",
    [
        ("https://staging.commcarehq.org/a/connectqa-automation/login/", ("https://staging.commcarehq.org", "connectqa-automation")),
        ("https://www.commcarehq.org/a/connectqa-automation-prod/login/", ("https://www.commcarehq.org", "connectqa-automation-prod")),
    ],
)
def test_hq_target_reads_host_and_project_from_cchq_url(cchq_url, expected):
    assert hq_target(cchq_url) == expected


@pytest.mark.parametrize("cchq_url", ["https://staging.commcarehq.org/accounts/login/", "", None])
def test_hq_target_rejects_url_without_project(cchq_url):
    with pytest.raises(AssertionError):
        hq_target(cchq_url)


PROJECT = "connectqa-automation"


@pytest.mark.parametrize(
    "copy, project",
    [
        (HqAppCopy(PROJECT, "id1", "Learn App [02/12/2026 : 10:05]"), PROJECT),
        (HqAppCopy("connectqa-automation-prod", "id2", "Delivery App [31/01/2027 : 23:59]"), "connectqa-automation-prod"),
    ],
)
def test_is_automation_copy_accepts_run_copies(copy, project):
    assert is_automation_copy(copy, project)


@pytest.mark.parametrize(
    "copy",
    [
        HqAppCopy("connectqa-automation", "id", "[Master] Learn App"),
        HqAppCopy("connectqa-automation", "id", "[Master] Delivery App"),
        HqAppCopy("connectqa-automation", "id", "Learn App [02/12/2026 : 10:05] DO NOT DELETE"),
        HqAppCopy("connectqa-automation", "id", "DO NOT DELETE Delivery App [02/12/2026 : 10:05]"),
        HqAppCopy("some-other-project", "id", "Learn App [02/12/2026 : 10:05]"),
        HqAppCopy("connectqa-automation-prod", "id", "Learn App [02/12/2026 : 10:05]"),
        HqAppCopy("connectqa-automation", "", "Learn App [02/12/2026 : 10:05]"),
        HqAppCopy("connectqa-automation", None, "Learn App [02/12/2026 : 10:05]"),
        HqAppCopy("connectqa-automation", "id", None),
    ],
)
def test_is_automation_copy_rejects_everything_else(copy):
    assert not is_automation_copy(copy, PROJECT)


def test_is_automation_copy_rejects_when_project_unknown():
    assert not is_automation_copy(HqAppCopy(PROJECT, "id", "Learn App [02/12/2026 : 10:05]"), None)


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


def test_copy_app_name_plain_and_protected():
    from datetime import datetime

    from utils.hq_app_copies import copy_app_name

    when = datetime(2026, 12, 4, 9, 5)
    plain = copy_app_name("Learn App", when)
    protected = copy_app_name("Learn App", when, protect=True)
    assert plain == "Learn App [04/12/2026 : 09:05]"
    assert protected == "[DO NOT DELETE] Learn App [04/12/2026 : 09:05]"
    # The throwaway-copy delete takes the plain name and refuses the protected one.
    assert is_automation_copy(HqAppCopy("connectqa-automation", "id", plain), "connectqa-automation")
    assert not is_automation_copy(HqAppCopy("connectqa-automation", "id", protected), "connectqa-automation")
