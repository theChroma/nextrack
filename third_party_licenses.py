"""Prints the licenses of everything the standalone executable contains besides nextrack.

Has to run in an environment with nothing but nextrack and what it needs. The README has the
command.
"""

import platform
import re
import sys
from importlib.metadata import Distribution, distributions
from urllib.request import urlopen

INTRODUCTION = """\
The standalone executables of nextrack contain the packages below. Each is followed by the place
where its source code is, and by its license. nextrack itself, and an executable as a whole, are
licensed under GPL-3.0-or-later.

The executables are built with PyInstaller (https://pyinstaller.org), whose license permits this
without any conditions for the result."""

# Unlike the license that comes with Python, this includes those of the libraries within Python.
PYTHON_LICENSES = "https://raw.githubusercontent.com/python/cpython/v{version}/Doc/license.rst"


def main() -> None:
    # Otherwise the encoding is that of the system.
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    print(INTRODUCTION)
    version = platform.python_version()
    with urlopen(PYTHON_LICENSES.format(version=version), timeout=30) as response:
        text = response.read().decode("utf-8")
    print_section(f"Python {version}", f"https://www.python.org/ftp/python/{version}/", text)
    packages = {package.name.lower(): package for package in distributions()}
    for name, package in sorted(packages.items()):
        if name != "nextrack":
            source = f"https://pypi.org/project/{package.name}/{package.version}/#files"
            print_section(f"{package.name} {package.version}", source, license_of(package))


def license_of(package: Distribution) -> str:
    texts = [
        file.read_text("utf-8").strip()
        for file in package.files or ()
        if ".dist-info" in file.parts[0]
        and re.match("LICEN[CS]E|COPYING|NOTICE|AUTHORS", file.name, re.IGNORECASE)
    ]
    if not texts:
        sys.exit(f"{package.name} comes without a license")
    return "\n\n".join(texts)


def print_section(title: str, source: str, text: str) -> None:
    print(f"\n\n{'=' * 80}\n{title}\n{source}\n{'=' * 80}\n\n{text.strip()}")


if __name__ == "__main__":
    main()
