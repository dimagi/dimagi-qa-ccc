"""Rebuild the web Slack chart's trend history from past full-suite runs on main.

The Slack Notify step of playwright_web.yaml keeps playwright_history_<env>.json
(in the Actions cache) and adds one entry per full-suite run on main. This script
builds the same file from the runs that happened before that existed: it lists
playwright_web.yaml runs on main whose name is "Full suite · <env>" or
"Full suite · both" (post-deploy runs included), downloads each one's JUnit
report artifact and counts it the way the Parse Results step does.

Usage (needs the gh CLI, authenticated):
    python .github/scripts/backfill_web_history.py --env prod --out playwright_history_prod.json
"""
import argparse
import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

WORKFLOW = "playwright_web.yaml"
LIMIT = 30  # the Slack chart shows the last 30 runs


def count_junit(xml_text):
    """(passed, failed) the way Parse Results counts: per testcase, a failure or an
    error is failed; a skip is neither; anything else passed."""
    passed = failed = 0
    for tc in ET.fromstring(xml_text).iter("testcase"):
        if tc.find("failure") is not None or tc.find("error") is not None:
            failed += 1
        elif tc.find("skipped") is None:
            passed += 1
    return passed, failed


def is_full_run_for(title, env):
    """A full-suite run that tested this environment."""
    parts = [p.strip() for p in (title or "").split("·")]
    return len(parts) >= 2 and parts[0] == "Full suite" and parts[1] in (env, "both")


def entry(run, passed, failed):
    return {"date": run["createdAt"][:10], "run": str(run["number"]), "passed": passed, "failed": failed,
            "pass_rate": round(100 * passed / (passed + failed), 1)}


def merge(existing, rebuilt, limit=LIMIT):
    """Rebuilt entries plus any existing ones not among them (by run number), oldest first."""
    seen = {e["run"] for e in rebuilt}
    combined = rebuilt + [e for e in existing if str(e.get("run")) not in seen]
    combined.sort(key=lambda e: (e.get("date", ""), int(e["run"]) if str(e.get("run", "")).isdigit() else 0))
    return combined[-limit:]


def gh_json(args):
    return json.loads(subprocess.run(["gh", *args], check=True, capture_output=True, text=True,
                                     encoding="utf-8").stdout)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", required=True, choices=["stage", "prod"])
    parser.add_argument("--out", required=True)
    parser.add_argument("--scan", type=int, default=400, help="how many recent runs on main to look through")
    args = parser.parse_args(argv)

    runs = gh_json(["run", "list", "-w", WORKFLOW, "-b", "main", "-L", str(args.scan),
                    "--json", "databaseId,number,displayTitle,conclusion,createdAt"])
    runs = [r for r in runs if r["conclusion"] in ("success", "failure") and is_full_run_for(r["displayTitle"], args.env)]
    runs.sort(key=lambda r: r["createdAt"])
    print(f"{len(runs)} full-suite run(s) on main for {args.env}")

    rebuilt = []
    for run in runs[-LIMIT:]:
        with tempfile.TemporaryDirectory() as tmp:
            done = subprocess.run(["gh", "run", "download", str(run["databaseId"]),
                                   "-n", f"junit-playwright-web-{args.env}", "-D", tmp],
                                  capture_output=True, text=True)
            reports = list(Path(tmp).rglob("*.xml"))
            if done.returncode or not reports:
                print(f"  run #{run['number']}: no JUnit report ({(done.stderr or '').strip()[:120]}), skipped")
                continue
            passed, failed = count_junit(reports[0].read_text(encoding="utf-8", errors="replace"))
        if passed + failed == 0:
            print(f"  run #{run['number']}: no tests counted, skipped")
            continue
        rebuilt.append(entry(run, passed, failed))
        print(f"  run #{run['number']} {run['createdAt'][:10]}: {passed} passed, {failed} failed")

    out = Path(args.out)
    existing = []
    if out.exists():
        try:
            existing = [e for e in json.loads(out.read_text(encoding="utf-8")) if isinstance(e, dict) and "run" in e]
        except ValueError:
            existing = []
    history = merge(existing, rebuilt)
    out.write_text(json.dumps(history), encoding="utf-8")
    print(f"Wrote {len(history)} entr{'y' if len(history) == 1 else 'ies'} to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
