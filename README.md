# nextrack

Downloads the Tracks of a public or unlisted YouTube Music Playlist as audio files with tags and a cover, without a login. Where there is an Extended Mix of a Track, you get that instead, and Duplicates are only downloaded once. The Playlist itself is never changed.

[How nextrack works](docs/how-it-works.md) explains the steps of a run and the reasons behind them.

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
uv tool install git+https://github.com/theChroma/nextrack
```

## Use

```
nextrack <playlist-url> [options]
```

Put the URL in quotes if it contains an `&`.

nextrack first shows what it is going to do with each Track, and downloads once you confirm. `--yes` downloads without asking, which is necessary where there is no terminal, for example in a script.

| Option | Default | Meaning |
|---|---|---|
| `-o`, `--output` | current directory | Target directory |
| `--format` | `m4a` | `best`, `aac`, `alac`, `flac`, `m4a`, `mp3`, `opus`, `vorbis` or `wav`. `best` keeps whatever YouTube has |
| `--audio-quality` | `0` | `0` (best) to `10`, or a bitrate such as `320K`. Has no effect on lossless formats and on audio that is copied unchanged, as is usual for `m4a`, `aac`, `opus` and `best` |
| `--filename-template` | `Artist 1, Artist 2 - Title` | File name in [yt-dlp's template syntax](https://github.com/yt-dlp/yt-dlp#output-template), see below |
| `--no-embed-metadata` | tags on | Leave out title, artists, album and year |
| `--no-embed-thumbnail` | cover on | Leave out the cover |
| `--no-extended-search` | search on | Do not search for Extended Mixes; download each Track as it is |
| `--on-conflict` | `ask` | What to do with files that already exist: `ask`, `skip` or `replace`, see below |
| `--refresh` | off | Search for all Extended Mixes again instead of using remembered search results, see below |
| `-y`, `--yes` | off | Download without asking for confirmation. What happens to files that already exist is up to `--on-conflict` |
| `--dry-run` | off | Only show what is otherwise shown before the first download: which version of each Track would be downloaded, which Tracks are Duplicates, which files already exist and which Tracks would get the same file name. Download nothing and ask nothing |

Tracks that YouTube Music does not assign to an album, such as most videos, have no album and year. `wav` files cannot carry a cover.

### Extended Mixes

nextrack looks for the Extended Mix of a Track in its album first, and then among the songs of YouTube Music. It only takes one by the same artists that is longer and whose title differs in nothing but words such as "Extended Mix" or "Radio Edit": for "Foo (X Remix)" that is "Foo (X Extended Remix)", but not "Foo (Extended Mix)". Labels such as "(Official Video)" do not matter. When in doubt you get the Track itself, as you do for videos uploaded by ordinary users. The outcome is shown before the first download, and with `--dry-run` nothing else happens:

```
[1/2] Kevin McKay, Giovi - No Scrubs -> Kevin McKay, Giovi - No Scrubs (Extended Mix)
[2/2] FISHER, Gotye, Chris Lake - Somebody
```

In a terminal, each Track and each Extended Mix is a link wherever nextrack names it, also in questions and error messages. It leads to YouTube Music, or to YouTube for a Track that YouTube Music shows greyed out. Most terminals open it with Ctrl and a click; those that do not know links show just the text. Tracks for which you get a different version are shown in green. To switch the color off, set the environment variable `NO_COLOR` to `1`.

nextrack remembers for 7 days what its searches found, so a download after a dry run does not search again. This includes searches that found no Extended Mix, but not those that failed. `--refresh` searches again, for example for an Extended Mix that has just been released. The Playlist itself is always read anew. The results are in `nextrack/searches.db` in your cache directory, which is `%LOCALAPPDATA%` on Windows and `~/.cache` elsewhere; you can delete the file at any time.

### Duplicates

If several Tracks lead to the same version, only the first one is downloaded, for example if the Playlist contains both a Track and its Extended Mix. Two versions are the same if they are the same entry of YouTube Music, or have the same artists and the same full title; upper and lower case do not matter. The same overview shows which Tracks these are:

```
[1/2] Kevin McKay, Giovi - No Scrubs -> Kevin McKay, Giovi - No Scrubs (Extended Mix)
[2/2] Duplicate of [1/2]: Kevin McKay, Giovi - No Scrubs (Extended Mix)
```

If the first one turns out not to be available, the next one is downloaded in its place.

### File names

A template may contain directories, and the extension is added if it is missing:

```
nextrack <playlist-url> --filename-template "%(artist)s/%(release_year|Unknown)s - %(title)s"
```

These fields are known: `id`, `title`, `artist` (all of them, separated by commas), `artists` (a list, so that `%(artists.0)s` is the first one), `album`, `release_year` and `ext`. Any other field, and one that a Track lacks, comes out as `NA`, or as the text after the `|`; only yt-dlp's `autonumber` and `epoch` come out as numbers, which are of no use here. A directory whose name comes out empty is left out. Characters that Windows forbids are replaced. File systems allow 255 bytes per name; `%(title).200B` shortens a title to 200.

### Existing files

nextrack looks at every Track before the first download. If some of the files already exist, which is a conflict, it asks you about each of them: skip it, replace it, or do the same with all that remain. Once you have confirmed the download after that, you can leave it alone. `--on-conflict skip` and `--on-conflict replace` decide without asking. Without a terminal, `ask` skips the files.

Only a file with the same name and the same extension counts as existing, and nextrack never deletes any other. A file is replaced once the new one is complete, so it stays if the download fails.

If different Tracks would get the same file name, only the first one is downloaded, whatever `--on-conflict` says; upper and lower case do not matter. The others count as failed. To get all of them, add a field that tells them apart, such as `%(id)s`, to `--filename-template`.

### Failures

If a search or a download fails, nextrack goes on with the next Track. At the end it lists the Tracks that failed with the reasons, shows the command to run again, and exits with code 1. If you skip the files that are already there, the second run only downloads what is missing. If the search for the Extended Mix or its download fails, you do not get the Track itself instead.

YouTube changes often. If downloads keep failing, an update might help. Download the [latest release](https://github.com/theChroma/nextrack/releases/latest) again, or if you installed nextrack with uv:

```
uv tool upgrade nextrack
```

A Track that YouTube Music shows greyed out, and that YouTube does not play either, is reported as not available rather than as failed, because running nextrack again would not help. The exit code is 1 in that case, too.

## Develop

The tests need ffmpeg as well.

```
uv run pytest           # offline tests
uv run pytest -m live   # tests against the real YouTube
uv run mypy
```

The Live tests workflow runs the tests against the real YouTube every Friday. It can also be started by hand. YouTube often blocks downloads by GitHub's servers. The tests that this affects are skipped, so run them on your own computer now and then.

### Release

Pushing a tag such as `v0.1.0` builds the executables for Windows and Linux and publishes them as a GitHub Release, together with the licenses. Started by hand, the Release workflow only builds them, for trying them out. To build the one for your own system into `dist/`:

```
uv run --managed-python --no-dev --group build pyinstaller nextrack.spec
```

If you pass it on, the licenses have to go with it: [LICENSE](LICENSE), and the file that this writes:

```
uv run --managed-python --no-dev --isolated third_party_licenses.py > dist/THIRD_PARTY_LICENSES.txt
```

## License

Copyright (C) 2026 theChroma. nextrack is free software under the [GNU General Public License](LICENSE), version 3 or any later version, and comes without any warranty.

The executables also contain other software, such as yt-dlp, mutagen and Deno. Each release lists it in `THIRD_PARTY_LICENSES.txt`, with the licenses and where to find the source code.
