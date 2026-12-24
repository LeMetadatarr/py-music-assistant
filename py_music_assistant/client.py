"""HTTP client for a Music Assistant server's REST API.

A thin, synchronous wrapper over the Music Assistant ``/api`` JSON-RPC-style
endpoint that avoids the WebSocket client's connection lifecycle. It is the
single transport shared by the OVOS Music Assistant integrations
(``ovos-media-plugin-mass`` for playback, ``ovos-media-provider-mass`` for
catalog search, and the legacy ``ovos-skill-music-assistant``).
"""
import functools
import inspect
import json
import os
import re
import uuid
from typing import Any, Dict, List, Optional

import requests
from ovos_utils.log import LOG

from music_assistant_models.enums import MediaType, QueueOption
from music_assistant_models.errors import AuthenticationRequired, MusicAssistantError
from music_assistant_models.player import Player
from music_assistant_models.queue_item import QueueItem


# the names under which the providers of Music Assistant keep their secrets
_SECRET_NAME = re.compile(r"passw|token|secret|credential|cookie|authorization|api_?key|app_key|listen_key"
                          r"|private_key|client_(id|key)|pairing_pin|hue_username|(^|_)(arl|identity)($|_)",
                          re.IGNORECASE)


def _masked(value: Any) -> Any:
    """*value* with what stands under a secret name replaced, for the log."""
    if isinstance(value, dict):
        # a setting can come as {"key": <name>, "type": ..., "value": ...}
        secret = value.get("type") == "secure_string" or _SECRET_NAME.search(str(value.get("key")))
        pair = ("value", "default_value") if secret else ()
        return {k: "***" if k in pair or (isinstance(k, str) and _SECRET_NAME.search(k)) else _masked(v)
                for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        items = [_masked(v) for v in value]
        return items if isinstance(value, list) else tuple(items)
    return value


def debug_method(func):
    """Decorator to log method inputs and outputs for debugging purposes."""

    signature = inspect.signature(func)

    @functools.wraps(func)
    def wrapper(self, *args, **kwargs):
        # Format arguments for logging, by name so that secrets are masked
        arguments = dict(signature.bind(self, *args, **kwargs).arguments)
        del arguments["self"]
        shown = _masked(arguments)
        is_auth = str(arguments.get("command", "")).startswith("auth/")
        if is_auth:
            # each login provider has its own credential names, and a login code
            # is as good as a token
            shown["args"] = {k: "***" for k in arguments.get("args", {})}
        args_display = ", ".join(f"{k}={v!r}" for k, v in shown.items())

        # Log the method call
        method_name = f"{self.__class__.__name__}.{func.__name__}"
        self.log.debug(f"CALL {method_name}({args_display})")

        try:
            # Execute the function
            result = func(self, *args, **kwargs)

            # Format result for logging (truncate if too long)
            # an auth command, or a read of one secret setting, can give the
            # secret as a bare string
            if (func.__name__ == "login" or is_auth
                    or _SECRET_NAME.search(str(arguments.get("args", {}).get("key", "")))):
                result_str = "'***'"
            elif result is None:
                result_str = "None"
            elif isinstance(result, (str, int, float, bool)):
                result_str = repr(result)
            elif isinstance(result, (list, dict)):
                result_str = json.dumps(_masked(result), default=str, indent=None)
                if len(result_str) > 200:
                    result_str = result_str[:200] + "..."
            else:
                result_str = f"<{type(result).__name__} object>"

            self.log.debug(f"RETURN {method_name} -> {result_str}")
            return result

        except Exception as e:
            self.log.debug(f"ERROR {method_name} -> {type(e).__name__}: {e}")
            raise

    return wrapper


class SimpleHTTPMusicAssistantClient:
    """Simple HTTP-based Music Assistant client that avoids WebSocket issues."""

    def __init__(
        self,
        server_url: str,
        session: Optional[requests.Session] = None,
        timeout: float = 10.0,
        token: Optional[str] = None,
    ):
        self.server_url = server_url.rstrip("/")
        self.api_url = f"{self.server_url}/api"
        self.session = session or requests.Session()
        self.timeout = timeout
        self.log = LOG()
        # Music Assistant 2.11+ requires a Bearer token on every /api call.
        # Older servers without auth must keep working unauthenticated, so a
        # missing token here (and in MASS_TOKEN) simply means no header is sent.
        self.token = token or os.environ.get("MASS_TOKEN")

    @debug_method
    def send_command(self, command: str, **args) -> Any:
        """Send a command to Music Assistant via HTTP API."""
        payload = {"command": command, "message_id": uuid.uuid4().hex, "args": args}
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else None

        response = self.session.post(
            self.api_url, json=payload, headers=headers, timeout=self.timeout
        )
        if response.status_code == 200:
            return response.json()
        if response.status_code == 401:
            raise AuthenticationRequired(
                "Music Assistant requires authentication: pass token= or set "
                "MASS_TOKEN; create a token in the MA web UI under settings/users"
            )
        raise MusicAssistantError(f"HTTP {response.status_code}: {response.text}")

    @debug_method
    def login(self, username: str, password: str, device_name: Optional[str] = None) -> str:
        """Authenticate with username/password and set the resulting access token.

        Convenience wrapper over the ``auth/login`` command (unauthenticated,
        so it works before ``self.token`` is set). Sets ``self.token`` and
        returns the access token on success.
        """
        args: Dict[str, Any] = {"username": username, "password": password}
        if device_name:
            args["device_name"] = device_name
        result = self.send_command("auth/login", **args)
        if not result.get("success"):
            raise AuthenticationRequired(result.get("error") or "Music Assistant login failed")
        self.token = result["access_token"]
        return self.token

    @debug_method
    def get_players(self) -> List[Player]:
        """Get all available players."""
        result = self.send_command("players/all")
        return [Player.from_dict(player_data) for player_data in result]

    def search_media(
        self, query: str, media_types: Optional[List[MediaType]] = None, limit: int = 20
    ) -> Dict[str, Any]:
        """Search for media."""
        args = {"search_query": query, "limit": limit}
        if media_types:
            args["media_types"] = [mt.value for mt in media_types]
        return self.send_command("music/search", **args)

    def track_info(self, uri: str) -> Dict[str, Any]:
        """Resolve metadata for a single media item by uri."""
        args = {"uri": uri}
        return self.send_command("music/item_by_uri", **args)

    def recommendations(self) -> Dict[str, Any]:
        """Fetch the server's recommendations feed."""
        return self.send_command("music/recommendations")

    def recently_played(self) -> Dict[str, Any]:
        """Fetch the server's recently-played items feed."""
        return self.send_command("music/recently_played_items")

    def play_media(
        self,
        queue_id: str,
        media: str,
        option: QueueOption = QueueOption.PLAY,  # type: ignore
        radio_mode: bool = False,
    ):
        """Play media on a player queue."""
        self.log.info(
            f"Sending play_media: queue_id={queue_id}, media={media}, option={option.value}, "
            f"radio_mode={radio_mode}"
        )
        return self.send_command(
            command="player_queues/play_media",
            queue_id=queue_id,
            media=media,
            option=option.value,
            radio_mode=radio_mode,
        )

    def queue_command_play(self, queue_id: str):
        """Send PLAY command to given queue."""
        return self.send_command("player_queues/play", queue_id=queue_id)

    def queue_command_pause(self, queue_id: str):
        """Pause playback."""
        return self.send_command("player_queues/play_pause", queue_id=queue_id)

    def queue_command_next(self, queue_id: str):
        """Skip to next track."""
        return self.send_command("player_queues/next", queue_id=queue_id)

    def queue_command_previous(self, queue_id: str):
        """Go to previous track."""
        return self.send_command("player_queues/previous", queue_id=queue_id)

    def player_command_power_on(self, player_id: str):
        """Power on a player."""
        return self.send_command("players/player_command_power_on", player_id=player_id)

    def player_command_power_off(self, player_id: str):
        """Power off a player."""
        return self.send_command("players/player_command_power_off", player_id=player_id)

    # Volume control commands
    def player_command_volume_set(self, player_id: str, volume: int):
        """Set player volume (0-100)."""
        return self.send_command("players/cmd/volume_set", player_id=player_id, volume_level=volume)

    def player_command_volume_up(self, player_id: str):
        """Increase player volume."""
        return self.send_command("players/cmd/volume_up", player_id=player_id)

    def player_command_volume_down(self, player_id: str):
        """Decrease player volume."""
        return self.send_command("players/cmd/volume_down", player_id=player_id)

    def player_command_volume_mute(self, player_id: str, muted: bool = True):
        """Mute/unmute player."""
        return self.send_command("players/cmd/volume_mute", player_id=player_id, muted=muted)

    # player controls
    def player_command_seek(self, player_id: str, position: int) -> None:
        """Handle SEEK command for given player.

        - player_id: player_id of the player to handle the command.
        - position: position in seconds to seek to in the current playing item.
        """
        return self.send_command("players/cmd/seek", player_id=player_id, position=position)

    def player_command_stop(self, player_id: str) -> None:
        """Handle STOP command for given player.

        - player_id: player_id of the player to handle the command.
        """
        return self.send_command("players/cmd/stop", player_id=player_id)

    # State checking methods
    def get_player_queue_items(self, queue_id: str, limit: int = 10, offset: int = 0) -> List[QueueItem]:
        """Get current queue items for a player."""
        result = self.send_command("player_queues/items", queue_id=queue_id, limit=limit, offset=offset)
        return [QueueItem.from_dict(item) for item in result]

    def get_active_queue(self, player_id: str):
        """Get the current active queue for a player."""
        return self.send_command("player_queues/get_active_queue", player_id=player_id)

    def _find_player_by_id(self, player_id: str) -> Optional[Player]:
        """Find a player by ID."""
        players = self.get_players()
        for player in players:
            if player.player_id == player_id:
                return player
        return None

    def _extract_playback_state(self, player: Player) -> str:
        """Extract playback state from player object."""
        if not hasattr(player, "playback_state"):
            return "unknown"

        state = player.playback_state
        return state.value if hasattr(state, "value") else str(state)

    def _extract_track_from_media(self, player: Player) -> Optional[str]:
        """Extract track name from player's current_media."""
        if not (hasattr(player, "current_media") and player.current_media):
            return None

        media = player.current_media
        if not (hasattr(media, "title") and media.title):
            return None

        track_name = media.title
        if hasattr(media, "artist") and media.artist:
            return f"{media.artist} - {track_name}"
        return track_name

    def _extract_track_from_queue(self, player: Player) -> Optional[str]:
        """Extract track name from player's queue items."""
        if not (hasattr(player, "current_item_id") and player.current_item_id):
            return None

        try:
            queue_items = self.get_player_queue_items(player.player_id, limit=1)
            if not (queue_items and len(queue_items) > 0):
                return None

            item = queue_items[0]
            if hasattr(item, "name") and item.name:
                return item.name
            if hasattr(item, "media_item") and item.media_item:
                return getattr(item.media_item, "name", None)
        except Exception:
            self.log.exception("Error extracting track from queue, returning None")
        return None

    def _extract_current_track(self, player: Player) -> str:
        """Extract current track name with artist info."""
        track_name = self._extract_track_from_media(player)
        if track_name:
            return track_name

        track_name = self._extract_track_from_queue(player)
        if track_name:
            return track_name

        return "No track"

    def get_player_state(self, player_id: str):
        """Get current player state (playing, paused, etc.)."""
        player = self._find_player_by_id(player_id)
        if not player:
            return None

        return {
            "state": self._extract_playback_state(player),
            "powered": getattr(player, "powered", True),
            "volume_level": getattr(player, "volume_level", None),
            "volume_muted": getattr(player, "volume_muted", False),
            "current_track": self._extract_current_track(player),
            "player_name": getattr(player, "name", "Unknown"),
            "player_type": getattr(player, "provider", "Unknown"),
            "available": getattr(player, "available", False),
        }
