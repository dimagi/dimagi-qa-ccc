"""Cheap guard for the Maestro flows: each file parses, and every subflow a flow runs
exists. A broken reference otherwise only shows up minutes into a BrowserStack build."""

import yaml

from utils.helpers import REPO_ROOT

FLOWS = REPO_ROOT / "maestro_mobile" / "flows"


def _run_flow_targets(node):
    if isinstance(node, dict):
        target = node.get("runFlow")
        if isinstance(target, str):
            yield target
        elif isinstance(target, dict) and isinstance(target.get("file"), str):
            yield target["file"]
        for value in node.values():
            yield from _run_flow_targets(value)
    elif isinstance(node, list):
        for item in node:
            yield from _run_flow_targets(item)


def test_flows_parse_and_subflows_exist():
    missing = []
    for flow in sorted(FLOWS.glob("*.yaml")):
        docs = list(yaml.safe_load_all(flow.read_text(encoding="utf-8")))
        assert len(docs) == 2, f"{flow.name}: expected a header and a steps document, got {len(docs)}"
        for target in _run_flow_targets(docs[1]):
            if not (FLOWS / target).exists():
                missing.append(f"{flow.name} -> {target}")
    assert not missing, "runFlow targets that do not exist:\n" + "\n".join(missing)


def test_shared_bell_check_exists():
    assert (FLOWS / "shared_bell_check.yaml").exists()
