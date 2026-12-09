"""Every pending test-plan file must load the way the QA agent's notify job reads it.

The agent writes test_plans/pending/connect-pr-<n>.yaml from untrusted PR text. A file
that isn't valid YAML (Connect PR #1889's first draft quoted only the start of a value)
used to pass the verify job and then fail the notify job, after the QA PR was already
open, so the email and the sheet rows were silently lost. The verify job runs these unit
tests on the agent's patch, so a bad file now stops the run before anything is published.
"""

import re
from pathlib import Path

import openpyxl
import pytest

from utils.qa_agent_notify import MOBILE_PLAN, load_pending

PLANS = Path(__file__).resolve().parents[3] / "test_plans"
PENDING_FILES = sorted((PLANS / "pending").glob("connect-pr-*.yaml"))
WEB_PLAN = PLANS / "CCC_Web_Platform_MTP.xlsx"
# "candidate" is the old name for "automatable"; still read so older drafts load.
AUTOMATION = {"automated", "automatable", "blocked", "manual", "candidate"}
CASE_KEYS = ("id", "plan_tab", "description", "automation")


def sheet_names(path):
    return {name.strip() for name in openpyxl.load_workbook(path, read_only=True).sheetnames}


@pytest.fixture(scope="module")
def plan_tabs():
    return sheet_names(WEB_PLAN) | sheet_names(MOBILE_PLAN)


@pytest.mark.parametrize("path", PENDING_FILES, ids=lambda p: p.name)
def test_pending_file_loads_with_the_expected_shape(path, plan_tabs):
    plan = load_pending(path)  # raises on invalid YAML or a non-mapping file

    number = int(re.search(r"connect-pr-(\d+)\.yaml$", path.name).group(1))
    assert plan.get("connect_pr") == number, f"{path.name}: connect_pr is {plan.get('connect_pr')!r}"

    cases = plan.get("new_cases") or []
    assert isinstance(cases, list), f"{path.name}: new_cases must be a list"
    for case in cases:
        assert isinstance(case, dict), f"{path.name}: each new case must be a mapping, got {case!r}"
        label = f"{path.name} {case.get('id')}"
        missing = [key for key in CASE_KEYS if not case.get(key)]
        assert not missing, f"{label}: missing {missing}"
        assert case["automation"] in AUTOMATION, f"{label}: automation {case['automation']!r}"
        if case["automation"] == "blocked":
            assert case.get("automation_note"), f"{label}: a blocked case needs an automation_note saying what unblocks it"
        # Finalize mode and the sheets both file a case under its plan_tab.
        assert case["plan_tab"].strip() in plan_tabs, (
            f"{label}: plan_tab {case['plan_tab']!r} is not a tab of either master test plan"
        )


def test_a_half_quoted_value_is_caught(tmp_path):
    """The #1889 mistake: quotes around only the first words of a value."""
    bad = tmp_path / "connect-pr-1.yaml"
    bad.write_text(
        'connect_pr: 1\nnew_cases:\n  - id: X\n    description: "Start learning" fails cleanly\n',
        encoding="utf-8",
    )
    with pytest.raises(Exception):
        load_pending(bad)
