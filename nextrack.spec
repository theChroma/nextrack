"""How PyInstaller builds the standalone executable. The README has the command."""

import os

from deno import find_deno_bin
from PyInstaller.utils.hooks import collect_data_files

# Where find_deno_bin() looks for it in the unpacked executable.
SCRIPTS = "Scripts" if os.name == "nt" else "bin"

analysis = Analysis(
    ["src/nextrack/__main__.py"],
    binaries=[(find_deno_bin(), SCRIPTS)],
    datas=collect_data_files("ytmusicapi"),
    # Only optional for some packages. readline would bring along a library of the build machine.
    excludes=["readline", "setuptools"],
)
EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    analysis.binaries,
    analysis.datas,
    name="nextrack",
    # Compressed executables are often mistaken for malware on Windows.
    upx=False,
)
