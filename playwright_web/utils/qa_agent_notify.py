"""Tell QA about a QA agent PR: email qa@dimagi.com and copy its cases to the master sheets.

Run by qa_agent_from_pr.yaml's notify job after the QA PR is opened or updated:

    python -m utils.qa_agent_notify --pending <connect-pr-n.yaml> --connect-pr N \
        --qa-pr-url URL [--created] [--email] [--sheets]

* --sheets: upserts every case into the "QA Agent Generated Testcases" tab of the web
  or mobile master test plan (Google Sheets), chosen by the case's plan_tab. Rows are
  keyed by Connect PR + case id; a re-run updates the agent's columns and never
  touches the Status and QA Notes columns QA fills in.
* --email: only for a newly created QA PR (--created). Lists the cases, with the
  manual and candidate ones first, since nothing else alerts anyone to them.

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
import smtplib
import sys
from datetime import datetime, timezone
from email.mime.text import MIMEText
from pathlib import Path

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


def case_rows(pending, connect_pr, qa_pr_url, mobile, now=None):
    """{"web": [row, ...], "mobile": [...]} for the pending file's new_cases."""
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    jira = ", ".join(pending.get("jira") or [])
    rows = {"web": [], "mobile": []}
    for case in pending.get("new_cases") or []:
        plan_tab = text(case.get("plan_tab"))
        row = [f"#{connect_pr}", text(case.get("id")), plan_tab, text(case.get("description")),
               text(case.get("steps")), text(case.get("expected")), text(case.get("automation")),
               text(case.get("test")), jira, qa_pr_url, now]
        rows["mobile" if plan_tab in mobile else "web"].append(row)
    return rows


def plan_upsert(existing, rows):
    """Split rows into updates of existing sheet rows and appends.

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


class Sheets:
    def __init__(self, credentials_json):
        from google.auth.transport.requests import AuthorizedSession
        from google.oauth2 import service_account
        info = json.loads(credentials_json)
        creds = service_account.Credentials.from_service_account_info(
            info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
        self.session = AuthorizedSession(creds)

    def call(self, method, url, **kwargs):
        response = self.session.request(method, url, timeout=60, **kwargs)
        if response.status_code >= 400:
            raise RuntimeError(f"Sheets API {method} {url.split('?')[0]}: {response.status_code} {response.text[:300]}")
        return response.json() if response.content else {}

    def ensure_tab(self, sheet_id):
        meta = self.call("GET", f"{SHEETS_API}/{sheet_id}?fields=sheets.properties.title")
        titles = {s["properties"]["title"] for s in meta.get("sheets", [])}
        if TAB not in titles:
            try:
                self.call("POST", f"{SHEETS_API}/{sheet_id}:batchUpdate",
                          json={"requests": add_tab_requests(TAB_SHEET_ID)})
            except RuntimeError as exc:
                # Another run created it between our check and here; it wrote the
                # header in the same request, so there is nothing left to do.
                if "already exists" not in str(exc):
                    raise

    def values(self, sheet_id):
        rng = f"'{TAB}'!A:B"
        return self.call("GET", f"{SHEETS_API}/{sheet_id}/values/{rng}").get("values", [[]])

    def write(self, sheet_id, cell, rows):
        rng = f"'{TAB}'!{cell}"
        self.call("PUT", f"{SHEETS_API}/{sheet_id}/values/{rng}?valueInputOption=RAW",
                  json={"values": rows})

    def append(self, sheet_id, rows):
        rng = f"'{TAB}'!A1"
        self.call("POST", f"{SHEETS_API}/{sheet_id}/values/{rng}:append"
                  "?valueInputOption=RAW&insertDataOption=INSERT_ROWS", json={"values": rows})

    def upsert(self, sheet_id, rows):
        self.ensure_tab(sheet_id)
        updates, appends = plan_upsert(self.values(sheet_id), rows)
        for number, row in updates:
            self.write(sheet_id, f"A{number}", [row[:AGENT_COLUMNS]])
        if appends:
            self.append(sheet_id, [row[:AGENT_COLUMNS] for row in appends])
        return len(updates), len(appends)


EMAIL_SUBJECT_PREFIX = "[QA Agent] New test cases for review"


def email_subject(connect_pr):
    """Fixed start so the emails are easy to filter; the PR title is in the body."""
    return f"{EMAIL_SUBJECT_PREFIX} - Connect PR #{connect_pr}"


def email_body(pending, connect_pr, qa_pr_url, sheet_links):
    e = html.escape
    cases = pending.get("new_cases") or []
    updated = pending.get("updated_scripts") or []
    order = {"manual": 0, "candidate": 1, "automated": 2}
    cases = sorted(cases, key=lambda c: order.get(text(c.get("automation")), 3))
    counts = {}
    for case in cases:
        counts[text(case.get("automation")) or "unset"] = counts.get(text(case.get("automation")) or "unset", 0) + 1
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
                     "<tr><th>Case</th><th>Automation</th><th>Plan tab</th><th>Description</th></tr>")
        for case in cases:
            parts.append(
                f"<tr><td>{e(text(case.get('id')))}</td><td>{e(text(case.get('automation')))}</td>"
                f"<td>{e(text(case.get('plan_tab')))}</td><td>{e(text(case.get('description')))}</td></tr>")
        parts.append("</table>")
        parts.append("<p>Manual and candidate cases need QA to test them by hand until they are scripted.</p>")
    if sheet_links:
        parts.append("<p>Also in the master plans' &quot;" + e(TAB) + "&quot; tab: "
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
            rows = case_rows(pending, args.connect_pr, args.qa_pr_url, mobile_tabs())
            sheets = Sheets(credentials)
            for kind, kind_rows in rows.items():
                if not kind_rows:
                    continue
                try:
                    updated, added = sheets.upsert(sheet_ids[kind], kind_rows)
                    print(f"{kind} sheet: {added} case(s) added, {updated} updated in '{TAB}'.")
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
