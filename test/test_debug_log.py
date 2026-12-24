"""The DEBUG log of the client holds no password, no token and no login code."""
from unittest.mock import MagicMock

import pytest
import requests

from py_music_assistant.client import SimpleHTTPMusicAssistantClient, debug_method

PASSWORD = "DUMMYPASSWORD123"
TOKEN = "DUMMYTOKEN456"


def client(reply, status_code=200):
    response = MagicMock(status_code=status_code, text=str(reply))
    response.json.return_value = reply
    session = MagicMock()
    session.post.return_value = response
    c = SimpleHTTPMusicAssistantClient("http://ma.example.org:8095", session=session)
    c.log = MagicMock()
    return c


def logged(c):
    return "\n".join(str(call.args[0]) for call in c.log.method_calls)


def test_login_logs_no_password_and_no_token():
    c = client({"success": True, "access_token": TOKEN})
    assert c.login("user", PASSWORD) == TOKEN
    assert PASSWORD not in logged(c) and TOKEN not in logged(c)
    assert "auth/login" in logged(c) and "password" in logged(c)


@pytest.mark.parametrize("command, args, reply", [
    ("auth/token/create", {"name": "x"}, TOKEN),
    ("auth/join_code/exchange", {"code": TOKEN}, {"access_token": TOKEN}),
    ("config/providers/save", {"values": {"password": TOKEN}}, {"values": [{"client_secret": TOKEN}]}),
    ("config/providers/get_entries", {"instance_id": "x"}, [{"type": "secure_string", "value": TOKEN}]),
    ("config/providers/get_value", {"instance_id": "ytmusic", "key": "cookie"}, TOKEN),
    ("config/flows/submit", {"values": {"user_session": TOKEN}}, {}),
    ("config/flows/submit", {"values": {"post_login_url": f"https://example.org/?code={TOKEN}"}}, {}),
    ("party/url", {}, f"http://ma.example.org:8095/?join={TOKEN}"),
    ("dashboard/get_url", {"dashboard": "party"}, f"http://ma.example.org:8095?dashboard={TOKEN}"),
    ("music_quiz/join", {"code": TOKEN}, {"player_id": TOKEN}),
    ("music/tracks/preview", {"item_id": "x"}, f"http://ma.example.org:8095/preview?token={TOKEN}"),
])
def test_no_command_logs_a_secret(command, args, reply):
    c = client(reply)
    assert c.send_command(command, **args) == reply
    assert TOKEN not in logged(c)
    assert command in logged(c) and all(name in logged(c) for name in args)


def test_an_error_logs_no_token():
    # requests repeats a header that it refuses in the text of the exception
    c = SimpleHTTPMusicAssistantClient("http://ma.example.org:8095", token=TOKEN + "\n")
    c.log = MagicMock()
    with pytest.raises(requests.exceptions.InvalidHeader):
        c.get_players()
    assert TOKEN not in logged(c)
    assert "ERROR players/all -> InvalidHeader" in logged(c)


def test_an_error_text_of_the_server_goes_to_the_caller_and_not_to_the_log():
    c = client(f"bad value {TOKEN}", status_code=500)
    with pytest.raises(Exception, match=f"HTTP 500: bad value {TOKEN}"):
        c.send_command("config/providers/save", values={})
    assert TOKEN not in logged(c)


def test_a_player_command_is_logged_with_its_values():
    c = client(None)
    c.player_command_volume_set("kitchen", 40)
    assert "players/cmd/volume_set" in logged(c)
    assert "'kitchen'" in logged(c) and "40" in logged(c)
    assert "-> NoneType" in logged(c)


def test_the_size_of_a_reply_is_logged():
    c = client([{"a": 1}, {"b": 2}, {"c": 3}])
    c.send_command("music/search", search_query="queen")
    assert "'queen'" in logged(c) and "-> list of 3" in logged(c)


def test_debug_method_accepts_a_method_with_its_own_args():
    class Other:
        log = MagicMock()

        @debug_method
        def run(self, *args):
            return args

    assert Other().run(1, 2) == (1, 2)
