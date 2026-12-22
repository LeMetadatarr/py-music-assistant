"""The DEBUG log of the client holds no password and no token."""
from unittest.mock import MagicMock

from py_music_assistant.client import SimpleHTTPMusicAssistantClient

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
