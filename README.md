# nextrack

Turns a YouTube Music playlist into audio files for your DJ library, with the extended mix of each track where there is one.

Finding, downloading and tagging the extended mix of every track by hand is tedious. nextrack does it for the whole playlist:

- **Extended mixes without searching**: where YouTube Music has no extended mix, you get the track as it is in the playlist.
- **Files ready for your library**: they are named the same way throughout, and have tags and a cover. Duplicates are only downloaded once.
- **A playlist that can keep growing**: add tracks to it and run nextrack again. If you skip the files you already have, only the new ones are downloaded.
- **No login**: the playlist only has to be public or unlisted, and nextrack never changes it.

**On this page**

- [Install](#install): [as an executable](#as-an-executable) or [with uv](#with-uv)
- [Use](#use), and what to do [if tracks fail](#if-tracks-fail)
- [Develop](#develop) and [release](#release)
- [License](#license)

**More documentation**

- [Reference](https://github.com/theChroma/nextrack/blob/main/docs/reference.md): all options, formats, file name templates and exit codes
- [How nextrack works](https://github.com/theChroma/nextrack/blob/main/docs/how-it-works.md): the steps of a run and the reasons behind them
- [Glossary](https://github.com/theChroma/nextrack/blob/main/GLOSSARY.md): what terms such as track and extended mix mean

## Install

Either way you need [ffmpeg](https://ffmpeg.org/download.html), and it has to be on your `PATH`.

### As an executable

This needs no Python. Download the file for your system from the [latest release](https://github.com/theChroma/nextrack/releases/latest): `nextrack.exe` for Windows or `nextrack` for Linux, both for x86-64 processors. On Linux, make it executable:

```
chmod +x nextrack
```

Run it from the directory it is in, as `.\nextrack.exe` on Windows and `./nextrack` on Linux, or put it in a directory on your `PATH` to run it as `nextrack` from anywhere. Windows may warn about an unknown publisher, because the executable is not signed.

### With uv

You need [uv](https://docs.astral.sh/uv/).

```
uv tool install nextrack
```

## Use

```
nextrack "<playlist-url>"
```

nextrack first shows which version of each track you will get, and downloads to the current directory once you confirm:

```
[1/2] Kevin McKay, Giovi - No Scrubs -> Kevin McKay, Giovi - No Scrubs (Extended Mix)
[2/2] FISHER, Gotye, Chris Lake - Somebody
```

Some common options to add:

| To | Add |
|---|---|
| Only see what would be downloaded | `--dry-run` |
| Get MP3 files in the directory `music` | `--format mp3 -o music` |
| Be asked nothing and keep existing files, for example in a script | `--yes --on-conflict skip` |
| Get each track as it is in the playlist | `--no-extended-search` |

The [reference](https://github.com/theChroma/nextrack/blob/main/docs/reference.md) has all options, formats, file name templates and exit codes.

### If tracks fail

nextrack lists the tracks that failed at the end, together with the command to run again. If you skip the files that are already there, the second run only downloads what is missing.

YouTube changes often. If downloads keep failing, an update might help. Download the [latest release](https://github.com/theChroma/nextrack/releases/latest) again, or if you installed nextrack with uv:

```
uv tool upgrade nextrack
```

## Develop

The tests need ffmpeg as well.

```
uv run pytest           # offline tests
uv run pytest -m live   # tests against the real YouTube
uv run mypy
```

The Live tests workflow runs the tests against the real YouTube every Friday. It can also be started by hand. YouTube often blocks downloads by GitHub's servers. The tests that this affects are skipped, so run them on your own computer now and then.

### Release

Raise the version, then push a tag with the same version, here for the step from 1.0.1 to 1.1.0:

```
uv version --bump minor   # or patch, major
git commit -m "chore: release v1.1.0" pyproject.toml uv.lock
git tag v1.1.0
git push origin main v1.1.0
```

The tag starts the Release workflow. It builds the executables for Windows and Linux and publishes them as a GitHub Release, together with the licenses. It also publishes the package on [PyPI](https://pypi.org/project/nextrack/), which accepts each version only once. If the tag does not match the version in `pyproject.toml`, the workflow fails and publishes nothing.

Started by hand, the workflow only builds the executables, for trying them out. To build the one for your own system into `dist/`:

```
uv run --managed-python --no-dev --group build pyinstaller nextrack.spec
```

If you pass it on, the licenses have to go with it: [LICENSE](https://github.com/theChroma/nextrack/blob/main/LICENSE), and the file that this writes:

```
uv run --managed-python --no-dev --isolated third_party_licenses.py > dist/THIRD_PARTY_LICENSES.txt
```

## License

Copyright (C) 2026 theChroma. nextrack is free software under the [GNU General Public License](https://github.com/theChroma/nextrack/blob/main/LICENSE), version 3 or any later version, and comes without any warranty.

The executables also contain other software, such as yt-dlp, mutagen and Deno. Each release lists it in `THIRD_PARTY_LICENSES.txt`, with the licenses and where to find the source code.
