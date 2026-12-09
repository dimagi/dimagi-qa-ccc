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


# --- retries and tab creation ------------------------------------------------

from utils.qa_agent_notify import TAB, Sheets, add_tab_requests, with_retries  # noqa: E402


def test_retries_until_the_send_works():
    calls, waits = [], []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise OSError("SMTP connection reset")
        return "sent"

    assert with_retries(flaky, attempts=3, wait=5, sleep=waits.append) == "sent"
    assert len(calls) == 3 and waits == [5, 10]


def test_gives_up_after_the_last_attempt():
    def always_fails():
        raise OSError("down")

    try:
        with_retries(always_fails, attempts=2, wait=0, sleep=lambda s: None)
    except OSError:
        return
    raise AssertionError("expected the last error to be raised")


def test_tab_and_header_are_created_in_one_request():
    requests = add_tab_requests(7)
    assert requests[0]["addSheet"]["properties"] == {"title": TAB, "sheetId": 7}
    header = [v["userEnteredValue"]["stringValue"] for v in requests[1]["updateCells"]["rows"][0]["values"]]
    assert header == HEADER and requests[1]["updateCells"]["start"]["sheetId"] == 7


class FakeSheets(Sheets):
    def __init__(self, titles, post_error=None):
        self.titles, self.post_error, self.posts = titles, post_error, []

    def call(self, method, url, **kwargs):
        if method == "GET":
            return {"sheets": [{"properties": {"title": t}} for t in self.titles]}
        self.posts.append(kwargs["json"])
        if self.post_error:
            raise RuntimeError(self.post_error)
        return {}


def test_existing_tab_is_left_alone():
    sheets = FakeSheets([TAB])
    sheets.ensure_tab("id")
    assert sheets.posts == []


def test_tab_created_by_a_racing_run_is_fine():
    sheets = FakeSheets([], post_error=f'Sheets API POST: 400 A sheet with the name "{TAB}" already exists.')
    sheets.ensure_tab("id")  # no exception
    assert len(sheets.posts) == 1


def test_other_tab_errors_still_fail():
    sheets = FakeSheets([], post_error="Sheets API POST: 403 The caller does not have permission")
    try:
        sheets.ensure_tab("id")
    except RuntimeError:
        return
    raise AssertionError("expected a permission error to be raised")


from utils.qa_agent_notify import email_subject  # noqa: E402


def test_subject_is_fixed_apart_from_the_pr_number():
    assert email_subject(1871) == "[QA Agent] New test cases for review - Connect PR #1871"
