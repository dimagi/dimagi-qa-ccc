import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_tests  # noqa: E402


@pytest.fixture
def ran(monkeypatch):
    """Capture what would be handed to maestro, while the temp copy still exists."""
    seen = {}

    def fake(flow_file, args=()):
        seen["path"] = flow_file
        seen["text"] = flow_file.read_text(encoding="utf-8")
        seen["siblings"] = {p.name for p in flow_file.parent.iterdir()}
        return 0

    monkeypatch.setattr(run_tests, "_maestro_test", fake)
    return seen


def test_flow_file_gets_its_workers_values(ran):
    original = (run_tests.FLOWS_DIR / "profile_view.yaml").read_text(encoding="utf-8")
    assert run_tests.run_flow_file("profile_view.yaml") == 0
    username = run_tests.bs.env_by_flow(["profile_view.yaml"])["profile_view.yaml"]["USERNAME"]
    assert f'USERNAME: "{username}"' in ran["text"]
    assert "shared_recover_account.yaml" in ran["siblings"]
    assert (run_tests.FLOWS_DIR / "profile_view.yaml").read_text(encoding="utf-8") == original
    assert not ran["path"].exists()


def test_unknown_flow_file_stops(ran):
    with pytest.raises(SystemExit):
        run_tests.run_flow_file("no_such_flow.yaml")
    assert not ran


def test_case_data_flow_points_to_its_case_key(ran):
    with pytest.raises(SystemExit, match="run_tests.py PID_48"):
        run_tests.run_flow_file("pid_48_link_prompt.yaml")
    assert not ran
