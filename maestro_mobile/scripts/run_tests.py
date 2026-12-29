import argparse
import configparser
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

import hq_client
import run_on_browserstack as bs

# The Maestro suite runs against staging; override with HQ_BASE_URL if needed.
HQ_BASE_URL = os.getenv("HQ_BASE_URL", "https://staging.commcarehq.org")

FLOWS_DIR = Path(__file__).parent.parent / "flows"
TEST_DATA_FILE = Path(__file__).parent.parent / "test_data" / "mobile_test_data.yaml"
# Mobile worker credentials are secrets - kept in the gitignored settings.cfg at
# the repo root (same file the web suite uses), not in the committed yaml.
SETTINGS_FILE = Path(__file__).parent.parent.parent / "settings.cfg"

FLOW_BY_CASE = {
    "TC_1": "login_signup_success.yaml",
    "TC_2": "login_account_locked.yaml",
    # Personal ID - Traditional App Install & Login (PID_48-55). All share the
    # PID_TRADITIONAL_LINK test-data entry.
    "PID_48": "pid_48_link_prompt.yaml",
    "PID_49": "pid_49_link_declined.yaml",
    "PID_51": "pid_51_link_accepted.yaml",
    "PID_53": "pid_53_unlink_prompt.yaml",
    "PID_54": "pid_54_unlink_accepted.yaml",
    "PID_55": "pid_55_unlink_declined.yaml",
    # Case List Map - mobile "View on Map" cases. Map_10/Map_11 share the
    # Case_list worker (multi-entity list). Map_08/09 are MANUAL - their
    # data-driven map rendering does not appear on the BrowserStack device farm
    # (default world view, no geo overlay), though it works on a physical device.
    "MAP_10": "map_10_toggle_panel_visible.yaml",
    "MAP_11": "map_11_toggle_switches.yaml",
}

# Cases that read a shared test-data entry rather than one keyed by the case id.
DATA_KEY_BY_CASE = {c: "PID_TRADITIONAL_LINK" for c in FLOW_BY_CASE if c.startswith("PID_")}
DATA_KEY_BY_CASE.update({"MAP_10": "MAP_CASE_LIST", "MAP_11": "MAP_CASE_LIST"})

# Secret fields sourced from settings.cfg [mobile] (or an env override), never
# the committed yaml. env_var wins, then settings.cfg, then any yaml fallback.
SECRET_FIELDS = {
    "mw_username": ("mobile", "mw_username", "MW_USERNAME"),
    "mw_password": ("mobile", "mw_password", "MW_PASSWORD"),
}


def load_test_data(case_key):
    with open(TEST_DATA_FILE) as f:
        data = yaml.safe_load(f)
    entry = dict(data[DATA_KEY_BY_CASE.get(case_key, case_key)])
    if case_key.startswith("PID_"):
        entry.update(_load_mobile_secrets())
        # The install code is tied to one build and goes stale on every publish,
        # so resolve it fresh from HQ (domain + app_id -> current code) instead of
        # hardcoding it. Mechanism mirrored from hq_client.py (Kankana Bordoloi).
        domain = entry.pop("domain")
        app_id = entry.pop("app_id")
        entry["app_code"] = _resolve_app_code(domain, app_id)
    return entry


def _resolve_app_code(domain, app_id):
    cfg = configparser.ConfigParser()
    cfg.read(SETTINGS_FILE)
    user = os.getenv("hq_username") or cfg.get("creds", "hq_username", fallback="").strip()
    pwd = os.getenv("hq_password") or cfg.get("creds", "hq_password", fallback="").strip()
    if not user or not pwd:
        sys.exit("Missing HQ credentials: set [creds] hq_username/hq_password in settings.cfg.")
    client = hq_client.HQClient(base_url=HQ_BASE_URL, domain=domain)
    client.login(user, pwd)
    # release_first=False: read the current top build's code without publishing.
    code = client.get_app_install_code(app_id, release_first=False)
    print(f"Resolved app install code for {domain}/{app_id}: {code}")
    return code


def _load_mobile_secrets():
    cfg = configparser.ConfigParser()
    cfg.read(SETTINGS_FILE)
    resolved = {}
    for field, (section, key, env_var) in SECRET_FIELDS.items():
        value = os.getenv(env_var) or (
            cfg.get(section, key, fallback="").strip() if cfg.has_section(section) else ""
        )
        if not value:
            sys.exit(
                f"Missing {field}: set [{section}] {key} in settings.cfg "
                f"(or the {env_var} env var)."
            )
        resolved[field] = value
    return resolved


def build_env_args(data):
    """One -e KEY=value per data field (keys upper-cased to match the flows)."""
    return [arg for key, value in data.items() for arg in ("-e", f"{key.upper()}={value}")]


def _maestro_test(flow_file, args=()):
    maestro_path = shutil.which("maestro")
    if not maestro_path:
        sys.exit("maestro CLI not found on PATH. See maestro_mobile/README.md for install instructions.")
    return subprocess.run([maestro_path, "test", str(flow_file), *args]).returncode


def run_flow(case_key):
    data = load_test_data(case_key)
    return _maestro_test(FLOWS_DIR / FLOW_BY_CASE[case_key], build_env_args(data))


def run_flow_file(name, app_env=None):
    """Run any flow with its account from test_data/mobile_workers.yaml.

    The values are written into a temporary copy of the flows folder, the same
    way run_on_browserstack.py does before upload, so a flow's own env: header
    cannot win over them. The copy keeps sub-flow paths working.
    """
    if not (FLOWS_DIR / name).is_file():
        sys.exit(f"No flow named {name} in {FLOWS_DIR}")
    env = bs.env_by_flow([name], app_env).get(name)
    if env is None:
        case = next((c for c, f in FLOW_BY_CASE.items() if f == name), None)
        if case:
            sys.exit(f"{name} needs its case data; run: python scripts/run_tests.py {case}")
        print(f"{name} has no WORKER_BY_FLOW entry; running it with its own env: header.")
    with tempfile.TemporaryDirectory() as tmp:
        flows = Path(tmp) / "flows"
        shutil.copytree(FLOWS_DIR, flows)
        target = flows / name
        target.write_text(
            bs.apply_env_overrides(target.read_text(encoding="utf-8"), env), encoding="utf-8"
        )
        return _maestro_test(target)


def main():
    parser = argparse.ArgumentParser(description="Run Connect Maestro mobile flows locally")
    parser.add_argument(
        "case",
        help=f"a flow file name in flows/ (e.g. profile_view.yaml) or a case key: {', '.join(sorted(FLOW_BY_CASE))}",
    )
    parser.add_argument(
        "--app-env",
        choices=sorted(bs.APK_BY_ENV),
        default=bs.DEFAULT_APP_ENV,
        help="which environment's account values a flow file gets (default: %(default)s)",
    )
    args = parser.parse_args()

    if args.case.endswith(".yaml"):
        sys.exit(run_flow_file(args.case, args.app_env))
    if args.case not in FLOW_BY_CASE:
        parser.error(f"unknown case {args.case!r}")
    sys.exit(run_flow(args.case))


if __name__ == "__main__":
    main()
