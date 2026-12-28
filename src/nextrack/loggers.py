"""What yt-dlp may print. Errors arrive as exceptions anyway."""

import sys


class Silence:
    def debug(self, message: str) -> None:
        pass

    def warning(self, message: str) -> None:
        pass

    def error(self, message: str) -> None:
        pass


class WarningsOnly(Silence):
    def __init__(self) -> None:
        self._login_has_expired = False

    def warning(self, message: str) -> None:
        # yt-dlp says so several times for each video.
        if "cookies are no longer valid" in message:
            if self._login_has_expired:
                return
            self._login_has_expired = True
            message = (
                "YouTube no longer accepts the login, so downloads go on without it. "
                "Make a new browser.json."
            )
        print(f"Warning: {message}", file=sys.stderr)
