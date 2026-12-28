"""What ffprobe finds in an audio file."""

import json
import subprocess
from pathlib import Path
from typing import Any


def probe(file: Path) -> dict[str, Any]:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(file)],
        capture_output=True,
        check=True,
    )
    return dict(json.loads(result.stdout))
