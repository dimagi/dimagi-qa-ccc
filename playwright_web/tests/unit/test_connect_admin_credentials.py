import pytest

from pages.connect_home_page import connect_admin_credentials


class FakeSettings:
    def __init__(self, values):
        self.values = values

    def get(self, section, key, env_var=None, **_):
        return self.values.get((section, key))


def test_reads_connect_section():
    s = FakeSettings({("connect", "username"): "a@x.com", ("connect", "password"): "pw"})
    assert connect_admin_credentials(s) == ("a@x.com", "pw")


def test_falls_back_to_automation_user_section():
    s = FakeSettings({("Automation User", "username"): " b@x.com ", ("Automation User", "password"): "pw2"})
    assert connect_admin_credentials(s) == ("b@x.com", "pw2")


def test_missing_credentials_raise():
    with pytest.raises(RuntimeError, match="CONNECT_USERNAME"):
        connect_admin_credentials(FakeSettings({}))
