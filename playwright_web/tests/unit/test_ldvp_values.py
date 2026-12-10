from flows.ldvp_values import expected_earned, new_run

# 1793253193 -> stamp "253193": the last six digits of the epoch second.
NOW = 1793253193.0


def test_visit_names_and_ids_follow_stamp():
    run = new_run(now=NOW)
    assert run.stamp == "253193"
    assert run.visits["V1"] == ("LDVP-V1-253193", "2531931")
    assert run.visits["V2"] == ("LDVP-V2-253193", "2531932")
    assert run.visits["V3"] == ("LDVP-V3-253193", "2531933")


def test_duplicate_reuses_v1_exactly():
    # TC-DLV-004 only tests duplicate detection if the second submission is
    # identical to the first - a different id would make it a new visit.
    run = new_run(now=NOW)
    assert run.visits["V1_DUP"] == run.visits["V1"]


def test_device_env_has_every_visit():
    env = new_run(now=NOW).device_env()
    assert env["VISIT_NAME_V1"] == "LDVP-V1-253193"
    assert env["VISIT_NAME_V2"] == "LDVP-V2-253193"
    assert env["VISIT_ID_V1_DUP"] == "2531931"
    assert env["VISIT_ID_V3"] == "2531933"


def test_expected_earned_counts_only_approved():
    assert expected_earned(approved=1, unit_amount=100) == 100
    assert expected_earned(approved=0, unit_amount=100) == 0


# --- N8: "Assessment ... scored" on the bell list ---

def test_n8_env_prod_checks_in_the_scoring_session():
    from flows.ldvp_values import n8_bell_env
    env = n8_bell_env("prod", "Opp: A (1)", previous_ran=True)
    assert env["N8_CHECK_NOW"] == "true"
    assert env["N8_CHECK_PREVIOUS"] == "false"
    assert env["N8_TEXT"] == r".*Assessment\ for\ opportunity\ 'Opp:\ A\ \(1\)'\ scored,\ check\ your\ status.*"


def test_n8_env_stage_checks_in_the_next_session():
    from flows.ldvp_values import n8_bell_env
    env = n8_bell_env("stage", "Opp", previous_ran=True)
    assert (env["N8_CHECK_NOW"], env["N8_CHECK_PREVIOUS"]) == ("false", "true")


def test_n8_env_stage_skips_when_the_scoring_session_did_not_run():
    # A resumed run: the previous session ran in an earlier run, so its notice
    # may already be gone or be a leftover.
    from flows.ldvp_values import n8_bell_env
    env = n8_bell_env("stage", "Opp", previous_ran=False)
    assert (env["N8_CHECK_NOW"], env["N8_CHECK_PREVIOUS"]) == ("false", "false")
