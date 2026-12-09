from utils.qa_agent_notify import (AGENT_COLUMNS, HEADER, TAB, Sheets, add_tab_requests, case_rows,
                                   email_body, email_subject, load_pending, mobile_tabs, plan_upsert,
                                   text, with_retries)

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
    # the old "candidate" level is shown as "automatable"
    assert "1 manual" in body and "1 automatable" in body


def test_load_pending_rejects_non_mapping(tmp_path):
    bad = tmp_path / "p.yaml"
    bad.write_text("- just a list\n", encoding="utf-8")
    try:
        load_pending(bad)
    except ValueError:
        return
    raise AssertionError("expected ValueError")


# --- retries and tab creation ------------------------------------------------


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


def test_subject_is_fixed_apart_from_the_pr_number():
    assert email_subject(1871) == "[QA Agent] New test cases for review - Connect PR #1871"

# --- feature tabs ----------------------------------------------------------------

from utils.qa_agent_notify import (MARKER, automation_of, column_letter, feature_writes,  # noqa: E402
                                   header_columns, id_scheme, route_cases)

WEB_TAB = [
    ["Test Case ID", "Description", "Steps", "Outcome", "Status (Pass/Fail)", "Ticket/ Bug", "Comments"],
    ["", "Module: Connect Workers tab"],
    ["Connect_worker_01", "Verify the list", "1. Open", "- Listed", "Pass"],
    ["", "Verify search (no id)", "", "- Found"],
    ["Connect_worker_09", "Verify suspend", "1. Suspend", "- Suspended"],
]
CASES = [
    {"id": "TC-WORKER-NEW-1", "plan_tab": "Connect workers page", "description": "Verify bulk suspend",
     "steps": ["Select two workers", "Suspend"], "expected": "- Both suspended", "automation": "automatable",
     "automation_note": "Needs a worker that can be suspended and restored"},
    {"id": "TC-WORKER-NEW-2", "plan_tab": "Connect workers page", "description": "Verify the API scope",
     "steps": ["Call the API"], "expected": "- 403", "automation": "blocked",
     "automation_note": "Needs an OAuth token without the write scope"},
]


def test_header_and_columns_are_found_by_name():
    row, cols = header_columns(WEB_TAB)
    assert row == 0
    assert cols == {"id": 0, "description": 1, "steps": 2, "outcome": 3, "ticket": 5, "comments": 6}


def test_mobile_layout_maps_expected_outcome():
    tab = [["Test Case ID", "Description", "Steps", "Expected Outcome", "Status (Pass/Fail)",
            "Ticket/ Bug ID", "Comments", "Notes"]]
    assert header_columns(tab)[1]["outcome"] == 3


def test_ids_continue_the_tab_numbering():
    assert id_scheme(WEB_TAB, 0, "Connect workers page") == ("Connect_worker_", 10, 2)


def test_a_tab_without_ids_starts_from_its_name():
    assert id_scheme([WEB_TAB[0]], 0, "Header Context Selector") == ("Header_Context_Selector_", 1, 2)


def test_new_cases_get_tagged_real_ids_and_a_marker():
    updates, rows, width = feature_writes(WEB_TAB, "Connect workers page", CASES, 1894, "Bulk suspend")
    assert updates == [] and width == 7
    assert [r[0] for r in rows] == ["Connect_worker_10 [QA Agent]", "Connect_worker_11 [QA Agent]"]
    first = rows[0]
    assert first[2] == "1. Select two workers\n2. Suspend" and first[3] == "- Both suspended"
    assert first[4] == "" and first[5] == ""  # Status and Ticket/ Bug are QA's
    assert first[6].startswith(f"{MARKER} · Connect PR #1894 · TC-WORKER-NEW-1 · automatable")
    assert "Needs a worker" in first[6]


def test_a_rerun_updates_its_own_rows_and_keeps_status_and_id():
    _, rows, _ = feature_writes(WEB_TAB, "Connect workers page", CASES, 1894, "Bulk suspend")
    tab = WEB_TAB + rows
    tab[-1][4] = "Fail"  # QA ran it
    changed = [dict(CASES[0], description="Verify bulk suspend (reworded)"), CASES[1],
               {"id": "TC-WORKER-NEW-3", "plan_tab": "Connect workers page", "description": "Verify unsuspend",
                "steps": ["Unsuspend"], "expected": "- Active", "automation": "manual",
                "automation_note": "Push notification on a real device"}]
    updates, new_rows, _ = feature_writes(tab, "Connect workers page", changed, 1894, "Bulk suspend")
    assert [n for n, _ in updates] == [6, 7]
    assert updates[0][1][1] == "Verify bulk suspend (reworded)"
    assert all(4 not in cells and 0 not in cells for _, cells in updates)
    assert [r[0] for r in new_rows] == ["Connect_worker_12 [QA Agent]"]


def test_one_off_cases_and_unknown_tabs_go_to_the_fallback_tab():
    cases = [CASES[0], dict(CASES[1], regression=False), dict(CASES[0], id="X", plan_tab="No such tab")]
    by_tab, fallback = route_cases(cases, {"Connect workers page": 1, TAB: 2})
    assert [c["id"] for c in by_tab["Connect workers page"]] == ["TC-WORKER-NEW-1"]
    assert [c["id"] for c in fallback] == ["TC-WORKER-NEW-2", "X"]


def test_a_tab_without_a_header_is_refused():
    try:
        feature_writes([["Notes"]], "Read Me", CASES, 1, "t")
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_legacy_candidate_reads_as_automatable():
    assert automation_of({"automation": "candidate"}) == "automatable"
    assert automation_of({"automation": "Blocked"}) == "blocked"


def test_column_letters():
    assert [column_letter(i) for i in (0, 6, 25, 26)] == ["A", "G", "Z", "AA"]


def test_tab_names_match_ignoring_surrounding_spaces():
    case = dict(CASES[0], plan_tab="Case List map")
    by_tab, fallback = route_cases([case], {"Case List map ": 5})
    assert list(by_tab) == ["Case List map "] and fallback == []


def test_a_blank_comments_header_uses_the_column_after_ticket():
    tab = [["Test Case ID", "Description", "Steps", "Expected Outcome", "Status (Pass/Fail)", "Ticket/ Bug ID", "", ""],
           ["Integration Tests_68", "Verify the visit list"]]
    _, cols = header_columns(tab)
    assert cols["comments"] == 6 and cols["outcome"] == 3
    _, rows, _ = feature_writes(tab, "Integration Tests (Connect)", CASES[:1], 1889, "Learn-less")
    assert rows[0][0] == "Integration Tests_69 [QA Agent]" and rows[0][6].startswith(MARKER)


def test_tagged_ids_keep_the_numbering_going():
    tab = WEB_TAB + [["Connect_worker_10 [QA Agent]", "Verify x"]]
    assert id_scheme(tab, 0, "Connect workers page") == ("Connect_worker_", 11, 2)
