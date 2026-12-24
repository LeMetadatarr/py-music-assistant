"""The DEBUG log of the client holds no password and no token."""
from unittest.mock import MagicMock

import pytest
import requests

from py_music_assistant.client import SimpleHTTPMusicAssistantClient, debug_method

PASSWORD = "DUMMYPASSWORD123"
TOKEN = "DUMMYTOKEN456"


def client(reply):
    response = MagicMock(status_code=200)
    response.json.return_value = reply
    session = MagicMock()
    session.post.return_value = response
    c = SimpleHTTPMusicAssistantClient("http://ma.example.org:8095", session=session)
    c.log = MagicMock()
    return c


def logged(c):
    return "\n".join(str(call.args[0]) for call in c.log.debug.call_args_list)


def test_login_logs_no_password_and_no_token():
    c = client({"success": True, "access_token": TOKEN})
    assert c.login("user", PASSWORD) == TOKEN
    assert PASSWORD not in logged(c) and TOKEN not in logged(c)
    assert "username='user'" in logged(c) and "auth/login" in logged(c)


def test_a_nested_secret_of_a_command_is_masked():
    c = client({"values": [{"client_secret": TOKEN, "name": "kept"}]})
    c.send_command("config/providers/save", values={"password": PASSWORD})
    assert PASSWORD not in logged(c) and TOKEN not in logged(c)
    assert "kept" in logged(c)


@pytest.mark.parametrize("command", ["auth/token/create", "auth/join_code/exchange"])
def test_the_result_of_an_auth_command_is_masked(command):
    c = client(TOKEN)  # the server gives the new token as a bare string
    assert c.send_command(command, name="x") == TOKEN
    assert TOKEN not in logged(c) and command in logged(c)


@pytest.mark.parametrize("command, name", [("auth/join_code/exchange", "code"), ("auth/exchange", "code_verifier"),
                                           ("auth/login", "pin")])
def test_the_arguments_of_an_auth_command_are_masked(command, name):
    c = client({"success": True})
    c.send_command(command, **{name: TOKEN})
    assert TOKEN not in logged(c)
    assert command in logged(c) and name in logged(c)


def test_a_setting_of_the_secure_type_is_masked_under_any_name():
    c = client([{"key": "other", "type": "secure_string", "value": TOKEN, "default_value": TOKEN}])
    c.send_command("config/providers/get_entries", instance_id="x")
    assert TOKEN not in logged(c)
    assert "other" in logged(c)


# the names of the secure settings of the Music Assistant providers, and the
# settings that hold a key or a pairing code without that type
SECRET_NAMES = ["_api_key", "_api_secret", "_user_token", "api_key", "api_password", "api_secret", "api_token",
                "app_key", "arl_token", "arl", "auth_token", "authorization", "client_id", "client_key",
                "client_secret", "cookie", "cookies", "identity", "manual_token", "music_app_token",
                "music_user_manual_token", "pairing_password", "password", "refresh_token", "secret",
                "soloist_api_key", "ssl_private_key", "sxm_password", "token", "listen_key", "hue_username",
                "pairing_pin", "mrp_pairing_pin", "companion_pairing_pin", "pairing_token"]


@pytest.mark.parametrize("name", SECRET_NAMES)
def test_a_secret_setting_is_masked_in_each_shape(name):
    c = client([{"key": name, "value": TOKEN, "default_value": TOKEN}])
    c.send_command("config/providers/save", values={name: TOKEN},
                   entries=({"key": name, "value": TOKEN},), pair=({name: TOKEN},))
    assert TOKEN not in logged(c)
    assert name in logged(c)


def test_a_secret_that_is_read_by_its_key_is_masked():
    c = client(TOKEN)
    c.send_command("config/providers/get_value", instance_id="ytmusic", key="cookie")
    assert TOKEN not in logged(c)


def test_other_settings_stay_in_the_log():
    c = client([{"key": "year_early", "value": "kept-reply"}])
    c.send_command("config/providers/save", values=({"username": "kept-arg"},))
    assert "kept-reply" in logged(c) and "kept-arg" in logged(c)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="py-music-assistant#18")
@pytest.mark.parametrize("command, args, reply", [
    ("config/flows/submit", {"values": {"user_session": TOKEN}}, {}),
    ("config/flows/submit", {"values": {"post_login_url": f"https://example.org/?code={TOKEN}"}}, {}),
    ("party/url", {}, f"http://ma.example.org:8095/?join={TOKEN}"),
    ("dashboard/get_url", {"dashboard": "party"}, f"http://ma.example.org:8095?dashboard={TOKEN}"),
])
def test_no_command_logs_a_secret(command, args, reply):
    c = client(reply)
    assert c.send_command(command, **args) == reply
    assert TOKEN not in logged(c)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="py-music-assistant#18")
def test_an_error_logs_no_token():
    # requests repeats a header that it refuses in the text of the exception
    c = SimpleHTTPMusicAssistantClient("http://ma.example.org:8095", token=TOKEN + "\n")
    c.log = MagicMock()
    with pytest.raises(requests.exceptions.InvalidHeader):
        c.get_players()
    assert TOKEN not in logged(c)


@pytest.mark.xfail(strict=True, raises=AttributeError, reason="py-music-assistant#18")
def test_debug_method_accepts_a_method_with_its_own_args():
    class Other:
        log = MagicMock()

        @debug_method
        def run(self, *args):
            return args

    assert Other().run(1, 2) == (1, 2)
