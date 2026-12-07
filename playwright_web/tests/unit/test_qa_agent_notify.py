from utils.qa_agent_notify import (AGENT_COLUMNS, HEADER, case_rows, email_body, load_pending,
                                   mobile_tabs, plan_upsert, text)

PENDING = {
    "connect_pr": 1888,
    "title": "Shared reassignment checks",
    "jira": ["CCCT-2958"],
    "new_cases": [
        {"id": "TC-MICRO-NEW-1", "plan_tab": "Microplanning", "description": "Reassign keeps status",
         "steps": ["Open the map", "Reassign a group"], "expected": "Status kept",
         "automation": "candidate", "test": None},
        {"id": "TC-NOTIF-NEW-1", "plan_tab": "Connect Notifications", "description": "Push to old worker",
         "steps": ["Reassign"], "expected": "One push", "automation": "manual", "test": None},
    ],
    "updated_scripts": [],
}


def test_text_numbers_steps_and_blanks_none():
    assert text(["a", "b"]) == "1. a\n2. b"
    assert text(None) == ""
    assert text("  x ") == "x"


def test_rows_go_to_the_plan_that_owns_the_tab():
    rows = case_rows(PENDING, 1888, "https://qa/pr/145", {"Connect Notifications"}, now="2026-12-07 10:00")
    assert [r[1] for r in rows["web"]] == ["TC-MICRO-NEW-1"]
    assert [r[1] for r in rows["mobile"]] == ["TC-NOTIF-NEW-1"]
    web = rows["web"][0]
    assert len(web) == AGENT_COLUMNS == len(HEADER) - 2
    assert web[0] == "#1888" and web[4] == "1. Open the map\n2. Reassign a group" and web[8] == "CCCT-2958"


def test_real_mobile_plan_tabs_are_read():
    assert "Connect Notifications" in mobile_tabs()


def test_upsert_updates_known_cases_and_appends_new_ones():
    existing = [HEADER, ["#1888", "TC-MICRO-NEW-1", "x"], ["#1875", "TC-MICRO-NEW-1"], []]
    rows = [["#1888", "TC-MICRO-NEW-1", "new"], ["#1888", "TC-MICRO-NEW-2", "new"]]
    updates, appends = plan_upsert(existing, rows)
    assert updates == [(2, rows[0])]
    assert appends == [rows[1]]


def test_upsert_on_an_empty_tab_appends_everything():
    assert plan_upsert([[]], [["#1", "A"]]) == ([], [["#1", "A"]])


def test_email_lists_manual_first_and_escapes_agent_text():
    pending = dict(PENDING, title="<script>x</script>")
    body = email_body(pending, 1888, "https://qa/pr/145", [("web master plan", "https://sheet")])
    assert "<script>" not in body and "&lt;script&gt;" in body
    assert body.index("TC-NOTIF-NEW-1") < body.index("TC-MICRO-NEW-1")
    assert "1 manual" in body and "1 candidate" in body


def test_load_pending_rejects_non_mapping(tmp_path):
    bad = tmp_path / "p.yaml"
    bad.write_text("- just a list\n", encoding="utf-8")
    try:
        load_pending(bad)
    except ValueError:
        return
    raise AssertionError("expected ValueError")
