"""Runs the nextrack command, for `python -m nextrack` and the standalone executable."""

import sys

from nextrack.cli import main

if __name__ == "__main__":
    sys.exit(main())
