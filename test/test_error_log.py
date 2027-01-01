"""The ERROR log and the exception text of the client hold no token."""
import io
import logging
from unittest.mock import MagicMock

import pytest
import requests

from py_music_assistant.client import SimpleHTTPMusicAssistantClient

PLAYER = {
    "player_id": "kitchen", "provider": "test", "type": "player", "name": "Kitchen",
    "available": True, "device_info": {},
    "current_media": {"uri": "library://track/1", "queue_item_id": "item1"},
}


def state_and_log(queue_reply):
    client = SimpleHTTPMusicAssistantClient("http://ma.example.org:8095", session=MagicMock(), token="DUMMYTOKEN")
    client.session.post.side_effect = [
        MagicMock(status_code=200, json=lambda: [PLAYER]),
        queue_reply,
    ]
    stream = io.StringIO()
    client.log = logging.Logger("test", logging.ERROR)
    client.log.addHandler(logging.StreamHandler(stream))
    return client.get_player_state("kitchen"), stream.getvalue()


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="py-music-assistant#20")
def test_a_failed_queue_request_logs_no_token():
    reply = MagicMock(status_code=500, text="bad request: Authorization: Bearer DUMMYTOKEN")
    state, log = state_and_log(reply)
    assert state["current_track"] == "No track"
    assert "Error extracting track" in log
    assert "DUMMYTOKEN" not in log


def test_an_empty_queue_logs_no_error():
    state, log = state_and_log(MagicMock(status_code=200, json=lambda: []))
    assert state["current_track"] == "No track"
    assert log == ""


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="py-music-assistant#19")
def test_no_exception_contains_the_token():
    client = SimpleHTTPMusicAssistantClient("http://127.0.0.1:9", token="DUMMYTOKEN\n")
    with pytest.raises(requests.exceptions.RequestException) as error:
        client.get_players()
    assert "DUMMYTOKEN" not in str(error.value)


def test_a_clean_token_gives_a_connection_error():
    client = SimpleHTTPMusicAssistantClient("http://127.0.0.1:9", token="DUMMYTOKEN")
    with pytest.raises(requests.exceptions.ConnectionError):
        client.get_players()


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="py-music-assistant#19")
def test_a_refused_header_raises_invalid_header_without_the_token():
    client = SimpleHTTPMusicAssistantClient("http://127.0.0.1:9", token="SECRET\nVALUE")
    with pytest.raises(requests.exceptions.InvalidHeader) as error:
        client.get_players()
    assert "SECRET" not in str(error.value)
    assert "VALUE" not in str(error.value)
