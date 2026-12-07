from flows.mobile_runner import apply_env_overrides

FLOW = """appId: org.commcare.dalvik
env:
  COUNTRY_CODE: "+7426"
  PHONE_NUMBER: "7426000"
---
- launchApp
- inputText: "${PHONE_NUMBER}"
"""


def test_overrides_existing_env_key():
    result = apply_env_overrides(FLOW, {"PHONE_NUMBER": "7426009"})
    assert 'PHONE_NUMBER: "7426009"' in result
    assert 'COUNTRY_CODE: "+7426"' in result, "untouched keys must survive"


def test_appends_new_env_key():
    result = apply_env_overrides(FLOW, {"OPPORTUNITY": "Demo Opp"})
    assert 'OPPORTUNITY: "Demo Opp"' in result
    assert 'PHONE_NUMBER: "7426000"' in result


def test_quotes_values_containing_colons():
    # Opportunity names carry a timestamp: "Demo Opportunity_30-Jul-2026 : 17:26"
    name = "Demo Opportunity_30-Jul-2026 : 17:26"
    result = apply_env_overrides(FLOW, {"OPPORTUNITY": name})
    assert f'OPPORTUNITY: "{name}"' in result


def test_body_steps_are_untouched():
    result = apply_env_overrides(FLOW, {"PHONE_NUMBER": "7426009"})
    body = result.split("---", 1)[1]
    assert '- inputText: "${PHONE_NUMBER}"' in body
    assert "- launchApp" in body


def test_adds_env_block_when_flow_has_none():
    flow = 'appId: org.commcare.dalvik\n---\n- launchApp\n'
    result = apply_env_overrides(flow, {"OPPORTUNITY": "Demo Opp"})
    assert "env:" in result
    assert 'OPPORTUNITY: "Demo Opp"' in result
    assert result.index("env:") < result.index("---"), "env must stay in the header"


def test_overrides_key_declared_after_a_comment_exactly_once():
    """A commented env block must not produce a duplicate key.

    Comment lines have no colon, so they used to be read as the end of the env
    block: any key below one was appended near the top and also left in place,
    emitting it twice. Python's YAML keeps the last duplicate silently, but
    BrowserStack rejects the whole suite as invalid YAML.
    """
    flow = (
        "appId: org.commcare.dalvik\n"
        "env:\n"
        '  COUNTRY_CODE: "+7426"\n'
        "  # a comment with a colon: like this\n"
        "  #\n"
        '  NOTIFICATION_BODY: "placeholder"\n'
        "---\n"
        '- assertVisible: "${NOTIFICATION_BODY}"\n'
    )
    result = apply_env_overrides(flow, {"NOTIFICATION_BODY": "You completed 'X'."})
    header = result.split("---", 1)[0]
    assert header.count("NOTIFICATION_BODY:") == 1, f"key emitted more than once:\n{header}"
    assert "NOTIFICATION_BODY: \"You completed 'X'.\"" in header
    assert '  COUNTRY_CODE: "+7426"' in header
    assert "  # a comment with a colon: like this" in header, "comments must survive"


def test_empty_env_returns_flow_unchanged():
    assert apply_env_overrides(FLOW, {}) == FLOW
    assert apply_env_overrides(FLOW, None) == FLOW


# --- per-environment worker resolution ---------------------------------------

from flows.mobile_runner import env_by_flow, resolve_worker  # noqa: E402
from run_on_browserstack import WORKER_BY_FLOW  # noqa: E402

ENTRY = {
    "country_code": "+7426",
    "phone_number": "7426426",
    "username": "Automation User 26",
    "backup_code": "123456",
    "phone_number_staging": "7426000",
    "username_staging": "Deb Test 8/12",
    "backup_code_staging": "742600",
}


def test_prod_uses_the_unsuffixed_keys():
    resolved = resolve_worker(ENTRY, "prod")
    assert {k: resolved[k] for k in ("COUNTRY_CODE", "PHONE_NUMBER", "USERNAME", "BACKUP_CODE")} == {
        "COUNTRY_CODE": "+7426",
        "PHONE_NUMBER": "7426426",
        "USERNAME": "Automation User 26",
        "BACKUP_CODE": "123456",
    }


def test_staging_overrides_win():
    resolved = resolve_worker(ENTRY, "stage")
    assert resolved["PHONE_NUMBER"] == "7426000"
    assert resolved["USERNAME"] == "Deb Test 8/12"


def test_staging_falls_back_when_no_override():
    # country_code has no _staging variant, so both environments share it.
    assert resolve_worker(ENTRY, "stage")["COUNTRY_CODE"] == "+7426"


def test_values_are_stringified():
    # YAML happily parses an unquoted number; Maestro env values must be strings.
    assert resolve_worker({"phone_number": 7426426}, "prod")["PHONE_NUMBER"] == "7426426"


def test_each_flow_gets_its_own_worker():
    resolved = env_by_flow(["login_signup_success.yaml", "login_account_locked.yaml"], "prod")
    assert resolved["login_signup_success.yaml"]["PHONE_NUMBER"] != (
        resolved["login_account_locked.yaml"]["PHONE_NUMBER"]
    ), "the locked-account flow must not be handed the signup account"


def test_flows_without_an_entry_are_left_alone():
    # Subflows inherit env from their caller, so injecting into them is wrong.
    assert env_by_flow(["shared_login_signup.yaml"], "prod") == {}


def test_real_data_resolves_per_environment():
    stage = env_by_flow(["worker_relearn_task.yaml"], "stage")["worker_relearn_task.yaml"]
    prod = env_by_flow(["worker_relearn_task.yaml"], "prod")["worker_relearn_task.yaml"]
    assert stage["PHONE_NUMBER"] != prod["PHONE_NUMBER"], (
        "a shared number would evict one environment's session mid-run"
    )


def test_wrong_backup_code_never_equals_the_real_one():
    # Prod's signup account really does use "123456", which is why this is derived.
    assert resolve_worker({"backup_code": "123456"}, "prod")["WRONG_BACKUP_CODE"] != "123456"
    assert resolve_worker({"backup_code": "000000"}, "prod")["WRONG_BACKUP_CODE"] != "000000"


def test_wrong_backup_code_differs_from_every_real_account():
    for env in ("stage", "prod"):
        for flow, resolved in env_by_flow(list(WORKER_BY_FLOW), env).items():
            assert resolved["WRONG_BACKUP_CODE"] != resolved.get("BACKUP_CODE"), (
                f"{flow} on {env} would log in with its 'wrong' code"
            )


def test_ldvp_flows_resolve_their_workers():
    # CCCT-2670: the uninvited flow must sign in as a different worker from the
    # one the LDVP opportunity invites, or TC-INV-004 asserts on the wrong account.
    from flows.mobile_runner import env_by_flow

    flows = ["ldvp_uninvited.yaml", "ldvp_learn.yaml", "ldvp_assess_fail.yaml",
             "ldvp_assess_pass.yaml", "ldvp_deliver.yaml",
             "ldvp_payment.yaml", "ldvp_decline_confirm.yaml", "ldvp_rollback.yaml",
             "ldvp_manual_review.yaml", "landing_list.yaml", "landing_tabs.yaml",
             "landing_visits.yaml"]
    env = env_by_flow(flows, "stage")
    assert set(env) == set(flows)
    invited = {env[f]["PHONE_NUMBER"] for f in flows[1:]}
    assert invited == {"7426091"}
    assert env["ldvp_uninvited.yaml"]["PHONE_NUMBER"] == "7426092"


def test_landing_task_flow_signs_in_as_the_tasking_worker():
    # F4 needs a worker with a task on TASKING_HYBRID, not the LDVP worker.
    from flows.mobile_runner import env_by_flow

    for env_name in ("stage", "prod"):
        env = env_by_flow(["landing_task.yaml", "worker_relearn_task.yaml"], env_name)
        assert env["landing_task.yaml"]["PHONE_NUMBER"] == env["worker_relearn_task.yaml"]["PHONE_NUMBER"]


def test_ldvp_workers_differ_per_environment():
    from flows.mobile_runner import env_by_flow

    stage = env_by_flow(["ldvp_learn.yaml"], "stage")["ldvp_learn.yaml"]["PHONE_NUMBER"]
    prod = env_by_flow(["ldvp_learn.yaml"], "prod")["ldvp_learn.yaml"]["PHONE_NUMBER"]
    assert stage != prod


# --- suites ------------------------------------------------------------------


def test_core_suite_is_a_subset_of_the_full_suite():
    # The PersonalID deploy hook runs --suite core (CI-1069): every core flow must
    # also run in the daily full suite, so dropping one from TEST_FLOWS fails here.
    from run_on_browserstack import CORE_FLOWS, SUITES, TEST_FLOWS

    assert CORE_FLOWS and set(CORE_FLOWS) <= set(TEST_FLOWS)
    assert SUITES == {"full": TEST_FLOWS, "core": CORE_FLOWS}
