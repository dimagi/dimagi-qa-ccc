"""The web trend backfill (.github/scripts/backfill_web_history.py) counts and filters like the workflow."""
import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "backfill_web_history", Path(__file__).resolve().parents[3] / ".github" / "scripts" / "backfill_web_history.py")
backfill = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(backfill)

JUNIT = """<testsuites><testsuite name="pytest" tests="5">
  <testcase name="a"/>
  <testcase name="b"/>
  <testcase name="c"><failure message="boom"/></testcase>
  <testcase name="d"><error message="setup"/></testcase>
  <testcase name="e"><skipped message="not applicable"/></testcase>
</testsuite></testsuites>"""


def test_counts_like_parse_results():
    # failure and error are failed, a skip is neither, the rest passed
    assert backfill.count_junit(JUNIT) == (2, 2)


def test_only_full_suite_runs_for_the_environment():
    assert backfill.is_full_run_for("Full suite · prod · post-deploy", "prod")
    assert backfill.is_full_run_for("Full suite · both", "stage")
    assert not backfill.is_full_run_for("Full suite · stage", "prod")
    assert not backfill.is_full_run_for("Selected tests · prod", "prod")
    assert not backfill.is_full_run_for("Connect PR #1899 · prod", "prod")
    assert not backfill.is_full_run_for("QA agent: Connect PR #1897", "prod")


def test_entry_matches_the_slack_steps_history_shape():
    run = {"createdAt": "2026-12-07T12:21:00Z", "number": 484}
    assert backfill.entry(run, 138, 2) == {"date": "2026-12-07", "run": "484", "passed": 138, "failed": 2,
                                           "pass_rate": 98.6}


def test_merge_keeps_newer_runs_and_drops_duplicates():
    existing = [{"date": "2026-12-11", "run": "600", "pass_rate": 100.0},
                {"date": "2026-12-09", "run": "554", "pass_rate": 99.0}]
    rebuilt = [{"date": "2026-12-07", "run": "484", "pass_rate": 100.0},
               {"date": "2026-12-09", "run": "554", "pass_rate": 100.0}]
    merged = backfill.merge(existing, rebuilt)
    assert [e["run"] for e in merged] == ["484", "554", "600"]
    assert merged[1]["pass_rate"] == 100.0  # the rebuilt entry wins for a run in both


def test_merge_keeps_only_the_last_30():
    rebuilt = [{"date": f"2026-11-{d:02d}", "run": str(d), "pass_rate": 100.0} for d in range(1, 31)]
    existing = [{"date": "2026-12-01", "run": "31", "pass_rate": 100.0}]
    merged = backfill.merge(existing, rebuilt)
    assert len(merged) == 30 and merged[0]["run"] == "2" and merged[-1]["run"] == "31"
