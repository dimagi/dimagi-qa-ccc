"""Tell QA about a QA agent PR: email qa@dimagi.com and add its cases to the master sheets.

Run by qa_agent_from_pr.yaml's notify job after the QA PR is opened or updated:

    python -m utils.qa_agent_notify --pending <connect-pr-n.yaml> --connect-pr N \
        --qa-pr-url URL [--created] [--email] [--sheets]

* --sheets: writes each case into its own feature tab (its plan_tab) of the web or
  mobile master test plan (Google Sheets), in that tab's columns, continuing its ID
  numbering with a " [QA Agent]" suffix on the ID (finalize removes it), and copying
  the tab's formatting and Status dropdown. A marker in the Comments cell keys each row to Connect PR + case id, so a
  re-run updates the agent's text and never touches Status, Ticket/ Bug or the ID.
  Cases marked `regression: false` (one-off checks) and cases whose tab the sheet
  doesn't have go to the "QA Agent Generated Testcases" tab instead.
* --email: only for a newly created QA PR (--created). Lists the cases, manual and
  blocked first, since nothing else alerts anyone to them.

The pending file is written by the agent from untrusted PR text, so it is only read
as data: YAML safe_load, HTML-escaped in the email, and written to the sheet as RAW
values so nothing in it can become a formula.

Environment: WEB_SHEET_ID, MOBILE_SHEET_ID, GOOGLE_SHEETS_SA_JSON (a service account
key with edit access to both sheets), SMTP_USERNAME, SMTP_PASSWORD, EMAIL_TO.
"""

import argparse
import html
import json
import os
import re
import smtplib
import sys
from datetime import datetime, timezone
from email.mime.text import MIMEText
from pathlib import Path
from urllib.parse import quote

import yaml

TAB = "QA Agent Generated Testcases"
HEADER = ["Connect PR", "Test Case ID", "Plan tab", "Description", "Steps", "Expected",
          "Automation", "Script", "Jira", "QA PR", "Updated (UTC)", "Status", "QA Notes"]
# Columns the agent owns; the rest (Status, QA Notes) belong to QA.
AGENT_COLUMNS = HEADER.index("Updated (UTC)") + 1
REPO_ROOT = Path(__file__).resolve().parents[2]
MOBILE_PLAN = REPO_ROOT / "test_plans" / "CCC_Mobile_App_Regression_MTP.xlsx"
SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"
# Fixed id for the tab, so the header write can target it in the same batchUpdate.
TAB_SHEET_ID = 947310
EMAIL_ATTEMPTS = 3
EMAIL_RETRY_SECONDS = 30

# How a case can be tested. `candidate` is the old name for `automatable`.
AUTOMATION_LEVELS = ("automated", "automatable", "blocked", "manual")
LEGACY_AUTOMATION = {"candidate": "automatable"}
# Feature-tab header cells, matched case-insensitively by how they start.
COLUMN_NAMES = {
    "id": ("test case id",),
    "description": ("description",),
    "steps": ("steps",),
    "outcome": ("outcome", "expected outcome", "expected"),
    "ticket": ("ticket",),
    "comments": ("comments",),
}
MARKER = "QA Agent draft"
# Shown on the ID of every case the agent adds, until finalize removes it.
ID_TAG = " [QA Agent]"


def add_tab_requests(sheet_tab_id):
    """One batchUpdate that creates the tab and writes its header together, so a run
    racing another on a fresh sheet can never append rows above a missing header."""
    return [
        {"addSheet": {"properties": {"title": TAB, "sheetId": sheet_tab_id}}},
        {"updateCells": {
            "start": {"sheetId": sheet_tab_id, "rowIndex": 0, "columnIndex": 0},
            "rows": [{"values": [{"userEnteredValue": {"stringValue": h}} for h in HEADER]}],
            "fields": "userEnteredValue",
        }},
    ]


def with_retries(action, attempts=EMAIL_ATTEMPTS, wait=EMAIL_RETRY_SECONDS, sleep=None):
    """Run action(), retrying on any exception; re-raise the last one.

    The email goes out only on the run that creates the QA PR, so a send that fails
    once is never tried again by a later run: retrying here is the only chance.
    """
    import time
    sleep = sleep or time.sleep
    for attempt in range(1, attempts + 1):
        try:
            return action()
        except Exception as exc:
            if attempt == attempts:
                raise
            print(f"::warning::attempt {attempt} of {attempts} failed ({exc}); retrying in {wait * attempt}s")
            sleep(wait * attempt)


def load_pending(path):
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a pending test-plan mapping")
    return data


def mobile_tabs(path=MOBILE_PLAN):
    import openpyxl
    return {name.strip() for name in openpyxl.load_workbook(path, read_only=True).sheetnames}


def text(value):
    if value is None:
        return ""
    if isinstance(value, list):
        return "\n".join(f"{i}. {step}" for i, step in enumerate(value, 1))
    return str(value).strip()


def automation_of(case):
    level = text(case.get("automation")).lower()
    return LEGACY_AUTOMATION.get(level, level)


def is_regression(case):
    """One-off checks (`regression: false`) stay out of the feature tabs."""
    return case.get("regression", True) is not False


def split_cases(pending, mobile):
    """{"web": [case, ...], "mobile": [...]} for the pending file's new_cases."""
    split = {"web": [], "mobile": []}
    for case in pending.get("new_cases") or []:
        split["mobile" if text(case.get("plan_tab")) in mobile else "web"].append(case)
    return split


def fallback_rows(cases, pending, connect_pr, qa_pr_url, now):
    """Rows in the fallback tab's layout (HEADER), agent columns only."""
    jira = ", ".join(pending.get("jira") or [])
    return [[f"#{connect_pr}", text(c.get("id")), text(c.get("plan_tab")), text(c.get("description")),
             text(c.get("steps")), text(c.get("expected")), automation_of(c), text(c.get("test")),
             jira, qa_pr_url, now] for c in cases]


def case_rows(pending, connect_pr, qa_pr_url, mobile, now=None):
    """{"web": [row, ...], "mobile": [...]} in the fallback tab's layout."""
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    return {kind: fallback_rows(cases, pending, connect_pr, qa_pr_url, now)
            for kind, cases in split_cases(pending, mobile).items()}


def plan_upsert(existing, rows):
    """Split fallback-tab rows into updates of existing sheet rows and appends.

    existing: the tab's values (header first). Returns (updates, appends), where
    updates is [(sheet row number, row)] and each row holds only the agent's columns.
    """
    index = {(r[0], r[1]): number for number, r in enumerate(existing[1:], 2) if len(r) >= 2}
    updates, appends = [], []
    for row in rows:
        number = index.get((row[0], row[1]))
        if number:
            updates.append((number, row))
        else:
            appends.append(row)
    return updates, appends


# --- feature tabs -----------------------------------------------------------------


def header_columns(values):
    """(header row index, {key: column index}) for a feature tab, or (None, {}) if the
    tab has no "Test Case ID" header in its first five rows."""
    for row_index, row in enumerate(values[:5]):
        cells = [str(c).strip().lower() for c in row]
        if cells and cells[0].startswith("test case id"):
            columns = {}
            for key, names in COLUMN_NAMES.items():
                for col, cell in enumerate(cells):
                    if key not in columns and any(cell.startswith(name) for name in names):
                        columns[key] = col
            # Some tabs (e.g. mobile "Integration Tests (Connect)") leave the Comments
            # header blank: use the column after Ticket/ Bug, where Comments sits elsewhere.
            if "comments" not in columns and "ticket" in columns:
                columns["comments"] = columns["ticket"] + 1
            return row_index, columns
    return None, {}


def id_scheme(values, header_row, tab):
    """(prefix, next number, width) continuing the tab's own ids, e.g. ("Connect_worker_", 34, 2).

    Uses the prefix of the last numbered id in column A. A tab with none starts a
    scheme from its name, e.g. "Header Context Selector" -> Header_Context_Selector_01.
    """
    ids = [str(r[0]).replace(ID_TAG.strip(), "").strip() for r in values[header_row + 1:]
           if r and str(r[0]).strip()]
    numbered = [m for m in (re.match(r"^(.*?)(\d+)$", i) for i in ids) if m]
    if not numbered:
        return re.sub(r"\W+", "_", tab).strip("_") + "_", 1, 2
    prefix = numbered[-1].group(1)
    same = [m for m in numbered if m.group(1) == prefix]
    width = max(len(m.group(2)) for m in same)
    return prefix, max(int(m.group(2)) for m in same) + 1, width


def marker_key(connect_pr, case_id):
    return f"{MARKER} · Connect PR #{connect_pr} · {case_id} ·"


def comment_for(connect_pr, case):
    """Comments cell: the marker re-runs match on, then how the case can be tested."""
    parts = [f"{marker_key(connect_pr, text(case.get('id')))} {automation_of(case)}"]
    if text(case.get("automation_note")):
        parts.append(text(case.get("automation_note")))
    if text(case.get("test")):
        parts.append(f"Script: {text(case.get('test'))}")
    return "\n".join(parts)


def first_line(value):
    return str(value).split("\n")[0]


def cell(row, col):
    return str(row[col]) if col is not None and len(row) > col else ""


def feature_writes(values, tab, cases, connect_pr, title):
    """Plan the writes for one feature tab.

    Returns (updates, new_rows, width): updates is [(sheet row number, {column: value})]
    for cases this PR already wrote (found by the Comments marker; only Description,
    Steps, Outcome and Comments are rewritten, never the ID, Status or Ticket/ Bug),
    new_rows is the rows to append below the tab's last row, each ID ending in ID_TAG,
    and width is the number of columns they span.
    """
    header_row, cols = header_columns(values)
    if header_row is None or not {"id", "description", "comments"} <= cols.keys():
        raise ValueError(f"tab '{tab}' has no recognisable header row")
    width = max(len(values[header_row]), max(cols.values()) + 1)
    pr_rows = {number: cell(row, cols["comments"]) for number, row in enumerate(values, 1)
               if f"{MARKER} · Connect PR #{connect_pr} ·" in cell(row, cols["comments"])}
    prefix, number, digits = id_scheme(values, header_row, tab)

    def content(case):
        return {col: value for col, value in (
            (cols["description"], text(case.get("description"))),
            (cols.get("steps"), text(case.get("steps"))),
            (cols.get("outcome"), text(case.get("expected"))),
            (cols["comments"], comment_for(connect_pr, case))) if col is not None}

    updates, new_rows = [], []
    for case in cases:
        key = marker_key(connect_pr, text(case.get("id")))
        row_number = next((n for n, comment in pr_rows.items() if key in comment), None)
        if row_number:
            updates.append((row_number, content(case)))
            continue
        row = [""] * width
        row[cols["id"]] = f"{prefix}{str(number).zfill(digits)}{ID_TAG}"
        number += 1
        for col, value in content(case).items():
            row[col] = value
        new_rows.append(row)
    return updates, new_rows, width


def column_letter(index):
    letters = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


class Sheets:
    def __init__(self, credentials_json):
        from google.auth.transport.requests import AuthorizedSession
        from google.oauth2 import service_account
        info = json.loads(credentials_json)
        creds = service_account.Credentials.from_service_account_info(
            info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
        self.session = AuthorizedSession(creds)

    # Google allows about 60 writes a minute per user, which a full sync can go over,
    # so quota (429) and server (5xx) errors are retried with backoff.
    RETRY_STATUSES = (429, 500, 502, 503, 504)
    ATTEMPTS = 5

    def call(self, method, url, sleep=None, **kwargs):
        import time
        sleep = sleep or time.sleep
        for attempt in range(1, self.ATTEMPTS + 1):
            response = self.session.request(method, url, timeout=60, **kwargs)
            if response.status_code in self.RETRY_STATUSES and attempt < self.ATTEMPTS:
                print(f"::warning::Sheets API {response.status_code}; retrying in {15 * attempt}s")
                sleep(15 * attempt)
                continue
            if response.status_code >= 400:
                raise RuntimeError(
                    f"Sheets API {method} {url.split('?')[0]}: {response.status_code} {response.text[:300]}")
            return response.json() if response.content else {}

    def tabs(self, sheet_id):
        """{tab title: tab id (gid)}."""
        meta = self.call("GET", f"{SHEETS_API}/{sheet_id}?fields=sheets.properties(title,sheetId)")
        return {s["properties"]["title"]: s["properties"].get("sheetId") for s in meta.get("sheets", [])}

    def ensure_tab(self, sheet_id):
        if TAB not in self.tabs(sheet_id):
            try:
                self.call("POST", f"{SHEETS_API}/{sheet_id}:batchUpdate",
                          json={"requests": add_tab_requests(TAB_SHEET_ID)})
            except RuntimeError as exc:
                # Another run created it between our check and here; it wrote the
                # header in the same request, so there is nothing left to do.
                if "already exists" not in str(exc):
                    raise

    def read(self, sheet_id, tab, cols="A:Z"):
        rng = quote(f"'{tab}'!{cols}", safe="")
        return self.call("GET", f"{SHEETS_API}/{sheet_id}/values/{rng}").get("values", [])

    def write(self, sheet_id, cell_ref, rows, tab=TAB):
        rng = quote(f"'{tab}'!{cell_ref}", safe="")
        self.call("PUT", f"{SHEETS_API}/{sheet_id}/values/{rng}?valueInputOption=RAW",
                  json={"values": rows})

    def write_cells(self, sheet_id, tab, cells):
        """Write {"B7": value, ...} in one request: one write per tab, not one per cell."""
        if cells:
            self.call("POST", f"{SHEETS_API}/{sheet_id}/values:batchUpdate", json={
                "valueInputOption": "RAW",
                "data": [{"range": f"'{tab}'!{ref}", "values": [[value]]} for ref, value in cells.items()]})

    def append(self, sheet_id, rows):
        rng = quote(f"'{TAB}'!A1", safe="")
        self.call("POST", f"{SHEETS_API}/{sheet_id}/values/{rng}:append"
                  "?valueInputOption=RAW&insertDataOption=INSERT_ROWS", json={"values": rows})

    def upsert(self, sheet_id, rows):
        """Fallback tab: one row per case, keyed by Connect PR + case id."""
        self.ensure_tab(sheet_id)
        updates, appends = plan_upsert(self.read(sheet_id, TAB, "A:B") or [[]], rows)
        for number, row in updates:
            self.write(sheet_id, f"A{number}", [row[:AGENT_COLUMNS]])
        if appends:
            self.append(sheet_id, [row[:AGENT_COLUMNS] for row in appends])
        return len(updates), len(appends)

    # A run that loses a race with another run writing the same tab re-adds its cases.
    WRITE_ATTEMPTS = 3

    def write_feature_tab(self, sheet_id, tab, gid, cases, connect_pr, title, sleep=None):
        """Write one PR's cases into a feature tab; returns (updated, added).

        Two runs writing the same tab at once both append from the same last row, so
        the later write overwrites the earlier one's new rows. After writing, the tab is
        read again; any of this PR's cases whose Comments marker is missing is appended
        again below the rows now there (with the next free ID), after a short random wait.
        """
        import random
        import time
        sleep = sleep or time.sleep
        updated = added = 0
        last_case, width, added_markers = None, 0, set()
        for attempt in range(1, self.WRITE_ATTEMPTS + 1):
            values = self.read(sheet_id, tab)
            updates, new_rows, row_width = feature_writes(values, tab, cases, connect_pr, title)
            width = max(width, row_width)
            if attempt == 1:
                header_row, _ = header_columns(values)
                last_case = max((n for n, r in enumerate(values, 1)
                                 if n > header_row + 1 and r and str(r[0]).strip()), default=None)
                updated = len(updates)
                self.write_cells(sheet_id, tab, {f"{column_letter(col)}{number}": value
                                                 for number, cells in updates for col, value in cells.items()})
            if not new_rows:
                break
            comments_col = header_columns(values)[1]["comments"]
            added_markers |= {first_line(r[comments_col]) for r in new_rows}
            if attempt > 1:
                print(f"::warning::'{tab}': {len(new_rows)} case(s) were overwritten by another run; adding them again")
            # Grow the grid first so the new rows always fit.
            self.call("POST", f"{SHEETS_API}/{sheet_id}:batchUpdate", json={"requests": [
                {"appendDimension": {"sheetId": gid, "dimension": "ROWS", "length": len(new_rows)}}]})
            self.write(sheet_id, f"A{len(values) + 1}", new_rows, tab=tab)
            added += len(new_rows) if attempt == 1 else 0
            if attempt < self.WRITE_ATTEMPTS:
                sleep(random.uniform(3, 10))
        else:
            # The last attempt's rows were written but not yet re-checked. Warn rather
            # than raise: raising would also copy the cases into the fallback tab, and a
            # later run (or qa_agent_sheet_sync) adds whatever is still missing.
            if feature_writes(self.read(sheet_id, tab), tab, cases, connect_pr, title)[1]:
                print(f"::warning::'{tab}': another run kept overwriting this PR's cases; "
                      "re-run qa_agent_sheet_sync for it")
        # The cases are in the tab; formatting only tidies them, so a failure here is a
        # warning (raising would copy the cases into the fallback tab as well).
        if added and last_case:
            try:
                self.copy_case_format(sheet_id, tab, gid, last_case, width, added_markers)
            except Exception as exc:
                print(f"::warning::'{tab}': cases written, but copying the tab's format failed ({exc})")
        return updated, added

    def copy_case_format(self, sheet_id, tab, gid, source_row, width, markers):
        """The tab's own look and Status dropdown, from its last case row before this run,
        onto the rows this run added (found by their markers; older rows keep any
        formatting QA has given them since)."""
        values = self.read(sheet_id, tab)
        _, cols = header_columns(values)
        rows = [n for n, r in enumerate(values, 1)
                if first_line(cell(r, cols.get("comments"))) in markers]
        source = {"sheetId": gid, "startRowIndex": source_row - 1, "endRowIndex": source_row,
                  "startColumnIndex": 0, "endColumnIndex": width}
        self.call("POST", f"{SHEETS_API}/{sheet_id}:batchUpdate", json={"requests": [
            {"copyPaste": {"source": source, "pasteType": paste, "destination": {
                "sheetId": gid, "startRowIndex": n - 1, "endRowIndex": n,
                "startColumnIndex": 0, "endColumnIndex": width}}}
            for n in rows for paste in ("PASTE_FORMAT", "PASTE_DATA_VALIDATION")]})


def route_cases(cases, tab_titles):
    """({feature tab title: [case, ...]}, [fallback case, ...]).

    Tab names are matched ignoring surrounding spaces (the mobile master has "Case List map ");
    the keys are the sheet's own titles, which the API needs."""
    titles = {title.strip(): title for title in tab_titles}
    by_tab, fallback = {}, []
    for case in cases:
        tab = titles.get(text(case.get("plan_tab")))
        if is_regression(case) and tab and tab != TAB:
            by_tab.setdefault(tab, []).append(case)
        else:
            fallback.append(case)
    return by_tab, fallback


def write_cases(sheets, sheet_id, cases, pending, connect_pr, qa_pr_url, now):
    """Each case into its feature tab; one-off cases and unknown tabs into TAB.
    Returns report lines."""
    tabs = sheets.tabs(sheet_id)
    by_tab, fallback = route_cases(cases, tabs)
    report = []
    for tab, tab_cases in by_tab.items():
        try:
            updated, added = sheets.write_feature_tab(sheet_id, tab, tabs[tab], tab_cases, connect_pr,
                                                      text(pending.get("title")))
            report.append(f"'{tab}': {added} added, {updated} updated")
        except Exception as exc:  # keep the cases: put them in the fallback tab instead
            print(f"::warning::'{tab}': {exc}; using the '{TAB}' tab for its cases")
            fallback.extend(tab_cases)
    if fallback:
        updated, added = sheets.upsert(sheet_id, fallback_rows(fallback, pending, connect_pr, qa_pr_url, now))
        report.append(f"'{TAB}': {added} added, {updated} updated")
    return report


# --- email ------------------------------------------------------------------------

EMAIL_SUBJECT_PREFIX = "[QA Agent] New test cases for review"


def email_subject(connect_pr):
    """Fixed start so the emails are easy to filter; the PR title is in the body."""
    return f"{EMAIL_SUBJECT_PREFIX} - Connect PR #{connect_pr}"


def email_body(pending, connect_pr, qa_pr_url, sheet_links):
    e = html.escape
    cases = pending.get("new_cases") or []
    updated = pending.get("updated_scripts") or []
    order = {"manual": 0, "blocked": 1, "automatable": 2, "automated": 3}
    cases = sorted(cases, key=lambda c: order.get(automation_of(c), 4))
    counts = {}
    for case in cases:
        counts[automation_of(case) or "unset"] = counts.get(automation_of(case) or "unset", 0) + 1
    connect_url = f"https://github.com/dimagi/commcare-connect/pull/{connect_pr}"
    parts = [
        f"<h2>QA agent: Connect PR #{connect_pr}</h2>",
        f"<p><b>{e(text(pending.get('title')))}</b></p>",
        f'<p>Connect PR: <a href="{e(connect_url)}">{e(connect_url)}</a><br>'
        f'QA PR to review: <a href="{e(qa_pr_url)}">{e(qa_pr_url)}</a></p>',
        f"<p>{len(cases)} new test case(s): "
        + ", ".join(f"{n} {e(kind)}" for kind, n in counts.items())
        + f"; {len(updated)} existing script(s) updated.</p>",
    ]
    if cases:
        parts.append('<table border="1" cellpadding="4" cellspacing="0">'
                     "<tr><th>Case</th><th>Automation</th><th>Plan tab</th><th>Description</th>"
                     "<th>Why / what unblocks it</th></tr>")
        for case in cases:
            parts.append(
                f"<tr><td>{e(text(case.get('id')))}</td><td>{e(automation_of(case))}</td>"
                f"<td>{e(text(case.get('plan_tab')))}</td><td>{e(text(case.get('description')))}</td>"
                f"<td>{e(text(case.get('automation_note')))}</td></tr>")
        parts.append("</table>")
        parts.append("<p>Manual cases need a tester. Blocked cases need the setup in the last column "
                     "first. Automatable cases can be scripted once someone picks them up.</p>")
    if sheet_links:
        parts.append("<p>Added to the master plans, each in its feature tab: "
                     + ", ".join(f'<a href="{e(url)}">{e(name)}</a>' for name, url in sheet_links) + "</p>")
    parts.append("<p>Sent by qa_agent_from_pr.yaml in dimagi-qa-ccc.</p>")
    return "\n".join(parts)


def send_email(subject, body, username, password, to):
    message = MIMEText(body, "html", "utf-8")
    message["Subject"] = subject
    message["From"] = username
    message["To"] = to
    with smtplib.SMTP("smtp.gmail.com", 587, timeout=60) as smtp:
        smtp.starttls()
        smtp.login(username, password)
        smtp.sendmail(username, [a.strip() for a in to.split(",") if a.strip()], message.as_string())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--pending", required=True)
    parser.add_argument("--connect-pr", required=True, type=int)
    parser.add_argument("--qa-pr-url", required=True)
    parser.add_argument("--created", action="store_true", help="the QA PR was just opened")
    parser.add_argument("--email", action="store_true")
    parser.add_argument("--sheets", action="store_true")
    args = parser.parse_args(argv)

    pending = load_pending(args.pending)
    sheet_ids = {"web": os.environ.get("WEB_SHEET_ID", ""), "mobile": os.environ.get("MOBILE_SHEET_ID", "")}
    sheet_links = [(f"{kind} master plan", f"https://docs.google.com/spreadsheets/d/{sid}")
                   for kind, sid in sheet_ids.items() if sid]
    problems = []

    if args.sheets:
        credentials = os.environ.get("GOOGLE_SHEETS_SA_JSON", "")
        if not credentials or not all(sheet_ids.values()):
            print("::notice::Sheets not configured (GOOGLE_SHEETS_SA_JSON, WEB_SHEET_ID, MOBILE_SHEET_ID); skipping.")
        else:
            now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
            sheets = Sheets(credentials)
            for kind, cases in split_cases(pending, mobile_tabs()).items():
                if not cases:
                    continue
                try:
                    report = write_cases(sheets, sheet_ids[kind], cases, pending, args.connect_pr,
                                         args.qa_pr_url, now)
                    print(f"{kind} sheet: " + "; ".join(report) + ".")
                except Exception as exc:  # report and carry on with the email
                    problems.append(f"{kind} sheet: {exc}")

    if args.email:
        if not args.created:
            print("QA PR updated, not created: no email.")
        elif not (os.environ.get("SMTP_USERNAME") and os.environ.get("SMTP_PASSWORD")):
            print("::notice::Email not configured (SMTP_USERNAME, SMTP_PASSWORD); skipping.")
        else:
            subject = email_subject(args.connect_pr)
            try:
                body = email_body(pending, args.connect_pr, args.qa_pr_url, sheet_links)
                with_retries(lambda: send_email(subject, body, os.environ["SMTP_USERNAME"],
                                                os.environ["SMTP_PASSWORD"],
                                                os.environ.get("EMAIL_TO", "qa@dimagi.com")))
                print(f"Email sent to {os.environ.get('EMAIL_TO', 'qa@dimagi.com')}.")
            except Exception as exc:
                problems.append(f"email: {exc}")

    for problem in problems:
        print(f"::error::{problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
