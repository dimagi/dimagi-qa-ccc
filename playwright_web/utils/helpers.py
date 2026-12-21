import configparser
import os
import re
import time
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

import yaml

PLAYWRIGHT_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[2]

# The Connect opportunity list paginates (default ~20 rows) with no search. Staging
# is flooded with leftover "Demo Opportunity" rows (weekly cleanup has been failing),
# which push standing opps onto later pages where a first-page row lookup can't see
# them. Loading the list with a large page_size puts every opp on one page.
OPP_LIST_PAGE_SIZE = 100

# Marker the Opportunities List sets once a filter form is submitted (CCCT-2882);
# until it is on the URL the list applies its defaults (Active, non-test only).
OPP_LIST_FILTERED_PARAM = "filtered"


def with_page_size(url, size=OPP_LIST_PAGE_SIZE):
    """Return `url` with the page_size query param set to `size` (added or replaced)."""
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    query["page_size"] = [str(size)]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query, doseq=True), parts.fragment))


def with_page_number(url, page):
    """Return `url` with the `page` query param set to `page` (added or replaced)."""
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    query["page"] = [str(page)]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query, doseq=True), parts.fragment))


def with_all_opportunities(url):
    """Return `url` with the filtered marker (`filtered=1`) set. The Opportunities List opens on default
    filters (Active, non-test only - CCCT-2882) until a filter form is submitted,
    and `filtered` is the marker for that; with no other filter params it means
    "show everything". Older builds ignore the param."""
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    query[OPP_LIST_FILTERED_PARAM] = ["1"]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query, doseq=True), parts.fragment))


class LocatorLoader:
    def __init__(self, file_path="locators/web_locators.yaml"):
        with open(PLAYWRIGHT_ROOT / file_path, "r") as f:
            self.data = yaml.safe_load(f)

    def get(self, page, element):
        locator_value = self.data[page][element]
        # Values already prefixed with 'xpath=' pass through (covers axis-based
        # locators like ancestor::). Absolute (//, () and relative (.//, ./) XPaths
        # get the prefix added; anything else is treated as a bare element id.
        if locator_value.startswith("xpath="):
            return locator_value
        if locator_value.startswith(("//", "(", ".//", "./")):
            return f"xpath={locator_value}"
        return f"#{locator_value}"


class ConfigLoader:
    def __init__(self, env):
        with open(REPO_ROOT / "config" / "env.yaml", "r") as f:
            data = yaml.safe_load(f)
        self.env = env or data["default"]
        self.config = data[self.env]

    def get(self, key):
        return self.config.get(key)


class SettingsLoader:
    def __init__(self):
        # interpolation=None: read values literally, so a password containing % works.
        self.config = configparser.ConfigParser(interpolation=None)
        cfg_path = REPO_ROOT / "settings.cfg"
        if cfg_path.exists():
            try:
                self.config.read(cfg_path)
            except configparser.Error:
                pass

    def get(self, section, key, env_var=None, required=False, default=None):
        if env_var:
            env_value = os.getenv(env_var)
            if env_value:
                return env_value
        if self.config.has_option(section, key):
            return self.config.get(section, key)
        if default is not None:
            return default
        if required:
            raise RuntimeError(f"Missing setting: env_var={env_var} or [{section}].{key}")
        return None


def parse_org_and_opp(url):
    """Extract (org_slug, opp_id) from any Connect opportunity URL.

    Connect URLs look like https://<host>/a/<org_slug>/opportunity/<opp_id>/...
    The assigned-tasks page has no navigation entry, so tasking tests build its
    URL from these parts.
    """
    # opp ids are numeric on some deployments and UUIDs on others (staging)
    match = re.search(r"/a/([^/]+)/opportunity/([0-9a-fA-F-]+)(?:/|$|\?)", url)
    if not match:
        raise ValueError(f"Not an opportunity URL: {url}")
    return match.group(1), match.group(2)


class TestDataLoader:
    def __init__(self, file_path="test_data/web_test_data.yaml"):
        with open(REPO_ROOT / file_path, "r") as f:
            self.data = yaml.safe_load(f) or {}

    def get(self, tc_id):
        if tc_id not in self.data:
            raise KeyError(f"No test data found for {tc_id}")
        return self.data[tc_id]


def poll_until(check, timeout_seconds, poll_seconds, refresh):
    """Call `check` until it stops raising AssertionError; return its result.

    For web reads of state a device produced: the submission travels device ->
    CommCare HQ -> Connect, which takes minutes on staging, so a single read
    reports lag as a failure. `refresh` (usually a page reload) runs between
    attempts. On timeout the last assertion is re-raised, so the failure says
    what was actually seen rather than just "timed out".
    """
    deadline = time.monotonic() + timeout_seconds
    while True:
        try:
            return check()
        except AssertionError:
            if time.monotonic() >= deadline:
                raise
        time.sleep(poll_seconds)
        refresh()
