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
    def warning(self, message: str) -> None:
        print(f"Warning: {message}", file=sys.stderr)
