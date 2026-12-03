from flows.landing_setup import credential_config_problem

ON = {"enable_credentials": True, "learn_level": "LEARN_PASSED", "delivery_level": "25_DELIVERIES"}


def test_matching_config_has_no_problem():
    assert credential_config_problem(ON, learn="LEARN_PASSED", delivery="25_DELIVERIES") is None


def test_only_the_asked_level_is_checked():
    assert credential_config_problem({**ON, "delivery_level": ""}, learn="LEARN_PASSED") is None


def test_switched_off_is_reported():
    problem = credential_config_problem({**ON, "enable_credentials": False}, learn="LEARN_PASSED")
    assert "Manage Credentials" in problem and "off" in problem


def test_wrong_level_names_both_values():
    problem = credential_config_problem({**ON, "delivery_level": "50_DELIVERIES"}, delivery="25_DELIVERIES")
    assert "25_DELIVERIES" in problem and "50_DELIVERIES" in problem


def test_section_missing_is_reported():
    # The section is behind Connect's opportunity_credentials switch.
    problem = credential_config_problem({"name": "x"}, learn="LEARN_PASSED")
    assert "opportunity_credentials" in problem
