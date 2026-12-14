import base64
import os

import pytest

from utils import pr_gating
from utils.helpers import ConfigLoader, SettingsLoader, TestDataLoader


def pytest_ignore_collect(collection_path):
    """The tasking setup helper is a one-off utility, not a test: don't collect it
    (so it never shows as a per-run skip) unless explicitly run with SETUP_TASKING=1."""
    if collection_path.name == "test_setup_tasking_opportunity.py":
        return os.getenv("SETUP_TASKING") != "1"
    # Same for the landing fixture builder: only with LANDING_FIXTURE set.
    if collection_path.name == "test_landing_fixtures.py":
        return not os.getenv("LANDING_FIXTURE")


def pytest_addoption(parser):
    parser.addoption(
        "--env",
        action="store",
        default="stage",
        help="Environment to run tests against: prod or stage (defaults to stage)",
    )
    parser.addoption(
        "--deployed-prs",
        action="store",
        default=None,
        help="Comma-separated commcare-connect PR numbers whose code is deployed (env DEPLOYED_PRS). "
        "Overrides --deployed-sha.",
    )
    parser.addoption(
        "--deployed-sha",
        action="store",
        default=None,
        help="Deployed commcare-connect commit (env DEPLOYED_SHA). pending_prod / replaced_by_pr "
        "tests are picked by whether their PR is in it.",
    )


def pytest_collection_modifyitems(config, items):
    """Skip each PR's pending_prod copies or replaced_by_pr originals per the deployed build."""
    pr_gating.select_tests(config, items)
    _deselect_feature_pending(config, items)


def _deselect_feature_pending(config, items):
    """Drop feature_pending tests (written ahead of an unbuilt Connect feature) from every run.

    Done here, not only in CI's -m expression, so a local run or any other runner does not
    collect them and report blocked / needs-data skips. Set INCLUDE_FEATURE_PENDING=1 to opt in.
    """
    if os.getenv("INCLUDE_FEATURE_PENDING") == "1":
        return
    pending = [item for item in items if item.get_closest_marker("feature_pending")]
    if pending:
        items[:] = [item for item in items if item not in pending]
        config.hook.pytest_deselected(items=pending)


def pytest_report_header(config):
    return [
        "Connect PR gating: pending_prod / replaced_by_pr tests are picked per deployed build "
        "(--deployed-prs / --deployed-sha)"
    ]


def pytest_terminal_summary(terminalreporter, config):
    summary = getattr(config, "_pr_gating_summary", None)
    if summary:
        terminalreporter.write_line(summary)


@pytest.fixture
def hq_app_copies(page, config):
    """List the OLP setup appends its CommCare HQ app copies to; deleted after the test.

    Each OLP run copies two apps into the HQ automation project. Once that project
    holds a few hundred apps, Connect's Create Opportunity form times out loading
    them. Use this only where the opportunity is throwaway:
    an opportunity that must stay usable needs its apps to keep existing.
    """
    from pages.cchq_application_page import CCHQApplicationPage

    copies = []
    yield copies
    hq = CCHQApplicationPage(page)
    errors = []
    for copy in copies:
        try:
            hq.delete_app_copy(copy, config)
        except Exception as error:  # delete the rest even if one fails
            errors.append(f"{copy.name}: {error}")
    assert not errors, "Could not delete HQ app copies: " + "; ".join(errors)


@pytest.fixture(scope="session")
def config(request):
    return ConfigLoader(request.config.getoption("--env"))


@pytest.fixture(scope="session")
def settings():
    return SettingsLoader()


@pytest.fixture(scope="session")
def test_data():
    return TestDataLoader()


def pytest_html_results_summary(prefix):
    """Drop the report's sticky view state so every open starts failures-first.

    pytest-html remembers the sort direction in sessionStorage and mirrors sort
    and collapse choices into the URL, so a reader who clicked around once can
    reopen the report with failures sorted last and rows collapsed. Clearing
    those keys before the report's own script runs makes the ordering from
    pytest.ini (initial_sort / render_collapsed) win every time.
    """
    prefix.append(
        "<script>try {"
        " sessionStorage.removeItem('sortAsc');"
        " sessionStorage.removeItem('collapsedIds');"
        " const url = new URL(window.location.href);"
        " if (url.searchParams.has('sort') || url.searchParams.has('collapsed')) {"
        "   url.searchParams.delete('sort'); url.searchParams.delete('collapsed');"
        "   window.history.replaceState({}, '', url.href);"
        " }"
        "} catch (e) {}</script>"
    )


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Embed screenshots of every open page into the pytest-html report on failure."""
    outcome = yield
    report = outcome.get_result()

    if report.when != "call" or not report.failed:
        return
    pytest_html = item.config.pluginmanager.getplugin("html")
    if pytest_html is None:
        return
    page = item.funcargs.get("page")
    if page is None:
        return

    extras = getattr(report, "extras", [])
    try:
        # Tests may open extra tabs (e.g. the Connect page) - capture all of them.
        for open_page in page.context.pages:
            image = base64.b64encode(open_page.screenshot(full_page=True)).decode()
            extras.append(pytest_html.extras.image(image, mime_type="image/png"))
    except Exception as exc:  # never let reporting break the test run
        extras.append(pytest_html.extras.text(f"Could not capture failure screenshot: {exc}"))
    report.extras = extras
