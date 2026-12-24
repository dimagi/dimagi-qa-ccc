"""Rules agreed with the mobile developers for Maestro flows ("Maestro for QA
Automation and Demo Videos" doc), checked on every flow so developer-written
flows meet them before QA review.

* Shared and seed subflows carry no labels: the demo video starts at the first
  labelled step, so a label in setup would put setup into every video.
* Labels are short captions, not sentences.
* Phone numbers live in test_data/mobile_workers.yaml, never in a flow file.
"""

import re
from pathlib import Path

import pytest

FLOWS_DIR = Path(__file__).resolve().parents[3] / "maestro_mobile" / "flows"
SUBFLOW_PREFIXES = ("shared_", "seed_")
MAX_LABEL_LENGTH = 60

# A label anywhere on the line, in block style (`label: "..."` on its own line) or
# flow style (`- tapOn: {text: "Save", label: "..."}`).
LABEL = re.compile(r"""(?<![\w-])label:\s*("[^"]*"|'[^']*'|[^,}\n]*)""")
# A full number with its country code, or any run of 10+ digits. Country codes
# alone ("+7426") and dates ("20260901") stay allowed.
PHONE_NUMBER = re.compile(r"\+\d{7,}|(?<!\d)\d{10,}(?!\d)")


def strip_comment(line):
    """The line without its YAML comment. A '#' starts a comment only outside quotes
    and at the start of the line or after whitespace, so "Open item #5" survives."""
    quote = None
    for i, char in enumerate(line):
        if quote:
            if char == quote:
                quote = None
        elif char in "\"'":
            quote = char
        elif char == "#" and (i == 0 or line[i - 1].isspace()):
            return line[:i]
    return line


def code_lines(path):
    """(line number, text) for each line, with YAML comments dropped."""
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        text = strip_comment(line)
        if text.strip():
            yield number, text


COMMAND = re.compile(r"^\s*-\s*([A-Za-z]+)")


def labelled_steps(path):
    """(line number, label, command) for each label; command is the Maestro step it
    belongs to (the nearest `- command` on or above the label's line)."""
    command = None
    for number, text in code_lines(path):
        step = COMMAND.match(text)
        if step:
            command = step.group(1)
        for match in LABEL.finditer(text):
            yield number, match.group(1).strip().strip("\"'"), command


def labels(path):
    for number, text, _ in labelled_steps(path):
        yield number, text


FLOWS = sorted(FLOWS_DIR.glob("*.yaml"))
SUBFLOWS = [f for f in FLOWS if f.name.startswith(SUBFLOW_PREFIXES)]


def test_flows_are_found():
    assert FLOWS, f"no flows under {FLOWS_DIR}"
    assert SUBFLOWS, "no shared_/seed_ subflows found"


@pytest.mark.parametrize("flow", SUBFLOWS, ids=lambda f: f.name)
def test_subflows_have_no_labels(flow):
    found = [f"line {n}: {text!r}" for n, text in labels(flow)]
    assert not found, (
        f"{flow.name} is a shared subflow, so it must not carry labels "
        f"(they would put setup into every demo video): {found}"
    )


@pytest.mark.parametrize("flow", FLOWS, ids=lambda f: f.name)
def test_labels_are_short_captions(flow):
    # A label on an assertion is the failure hint Maestro reports when the check
    # fails (e.g. landing_tabs.yaml names the missing fixture), so it may be longer.
    bad = [
        f"line {n}: {text!r}"
        for n, text, command in labelled_steps(flow)
        if not (command or "").startswith("assert")
        and (not text or len(text) > MAX_LABEL_LENGTH or text.endswith("."))
    ]
    assert not bad, (
        f"{flow.name}: labels are video captions - short imperative phrases such as "
        f"'Open Manage Profile', at most {MAX_LABEL_LENGTH} characters, no full stop: {bad}"
    )


@pytest.mark.parametrize("flow", FLOWS, ids=lambda f: f.name)
def test_no_phone_numbers_in_flows(flow):
    found = [f"line {n}" for n, text in code_lines(flow) if PHONE_NUMBER.search(text)]
    assert not found, (
        f"{flow.name} has what looks like a phone number ({', '.join(found)}). "
        "Put it in test_data/mobile_workers.yaml; run_on_browserstack.py writes it "
        "into the flow's env: block at upload time. If it is not a phone number "
        "(a long id or timestamp), move it to test_data too, or ask QA to adjust "
        "PHONE_NUMBER in this file."
    )


@pytest.mark.parametrize(
    "text, is_phone",
    [("+917426000123", True), ("7426000123", True), ('COUNTRY_CODE: "+7426"', False),
     ('Q4_ANSWER: "20260901"', False), ('PHONE_NUMBER: "7426000"', False)],
)
def test_phone_number_pattern(text, is_phone):
    assert bool(PHONE_NUMBER.search(text)) is is_phone


def test_label_and_comment_parsing(tmp_path):
    flow = tmp_path / "shared_x.yaml"
    flow.write_text(
        '# label: in a comment\n- tapOn:\n    text: "Save"\n    label: "Save the email"\n'
        '- assertVisible: "Saved"  # label: trailing comment\n',
        encoding="utf-8",
    )
    assert list(labels(flow)) == [(4, "Save the email")]


def test_flow_style_labels_and_hash_in_strings(tmp_path):
    flow = tmp_path / "shared_y.yaml"
    flow.write_text(
        '- tapOn: {text: "Save", label: "Save the email"}\n'
        "- tapOn: {label: 'Open item #5', text: \"Item #5\"}  # a comment\n"
        '- assertVisible: "Open item #5"\n',
        encoding="utf-8",
    )
    assert list(labels(flow)) == [(1, "Save the email"), (2, "Open item #5")]


def test_label_knows_its_step(tmp_path):
    flow = tmp_path / "x.yaml"
    flow.write_text(
        '- tapOn:\n    text: "Save"\n    label: "Save the email"\n'
        '- assertNotVisible:\n    text: "Error"\n    label: "A long failure hint naming the fixture to rebuild if this fails"\n',
        encoding="utf-8",
    )
    assert [(c, t) for _, t, c in labelled_steps(flow)] == [
        ("tapOn", "Save the email"),
        ("assertNotVisible", "A long failure hint naming the fixture to rebuild if this fails"),
    ]
    assert strip_comment('- assertVisible: "Open item #5"') == '- assertVisible: "Open item #5"'
    assert strip_comment('- launchApp  # a comment') == "- launchApp  "


# --- every flow is run by something ------------------------------------------

REPO_ROOT = FLOWS_DIR.parents[1]
# Flows that run from somewhere other than TEST_FLOWS name themselves in that place:
# the hybrid web tests (by file name in their code or in test_data/*.yaml) or the
# local data-driven runner.
RUNNER_SOURCES = ["playwright_web/**/*.py", "test_data/*.yaml", "maestro_mobile/scripts/run_tests.py"]
# Known exceptions, each with the reason. Keep this short: a flow nothing runs
# rots unnoticed.
NOT_RUN = {
    # Answered its experiment (see its header) and is "kept as a regression test",
    # but no suite runs it. Owner to decide: add it to TEST_FLOWS or delete it.
    "messaging_consent_history.yaml",
    # CCCT-2548's offline half: BrowserStack skips setAirplaneMode, so the device
    # stays online and "Sync Failed!" never shows. Run locally for the demo video.
    "connect_sync_dialog_offline.yaml",
}


def runner_text():
    text = []
    for pattern in RUNNER_SOURCES:
        for path in REPO_ROOT.glob(pattern):
            if "unit" not in path.parts:
                text.append(path.read_text(encoding="utf-8", errors="ignore"))
    return "\n".join(text)


def test_every_flow_is_run_by_something():
    import sys
    scripts = str(REPO_ROOT / "maestro_mobile" / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    from run_on_browserstack import TEST_FLOWS

    used = runner_text()
    unrun = [
        f.name for f in FLOWS
        if not f.name.startswith(SUBFLOW_PREFIXES + ("probe_",))
        and f.name not in TEST_FLOWS
        and f.name not in NOT_RUN
        and f.name not in used
    ]
    assert not unrun, (
        f"{unrun} would be uploaded to BrowserStack but never run. Add each to TEST_FLOWS "
        "in maestro_mobile/scripts/run_on_browserstack.py (or, for a hybrid flow, name it "
        "in the web test or test_data that runs it)."
    )


def test_not_run_exceptions_still_exist():
    names = {f.name for f in FLOWS}
    assert NOT_RUN <= names, f"remove deleted flows from NOT_RUN: {sorted(NOT_RUN - names)}"
