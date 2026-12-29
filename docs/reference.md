# nextrack reference

```
nextrack <playlist-url> [options]
```

`<playlist-url>` is a link to a public or unlisted playlist on YouTube Music or YouTube, which contains `list=`. Put it in quotes if it contains an `&`.

Terms such as track, extended mix and duplicate are defined in the [glossary](../GLOSSARY.md).

## Options

| Option | Default | Meaning |
|---|---|---|
| `-o`, `--output` | Current directory | Target directory. It is created if it is missing |
| `--format` | `m4a` | Audio format, see [Formats](#formats) |
| `--audio-quality` | `0` | `0` (best) to `10`, or a bitrate such as `320K`, see [Audio quality](#audio-quality) |
| `--filename-template` | `Artist 1, Artist 2 - Title` | File name, see [File name templates](#file-name-templates) |
| `--no-embed-metadata` | Tags on | Leave out title, artists, album and year |
| `--no-embed-thumbnail` | Cover on | Leave out the cover |
| `--no-extended-search` | Search on | Do not search for extended mixes; download each track as it is |
| `--on-conflict` | `ask` | What to do with files that already exist: `ask`, `skip` or `replace`, see [Existing files](#existing-files) |
| `--refresh` | Off | Search for all extended mixes again instead of using [remembered searches](#remembered-searches) |
| `-y`, `--yes` | Off | Download without asking for confirmation. Necessary where there is no terminal, except with `--dry-run`. What happens to files that already exist is up to `--on-conflict` |
| `--dry-run` | Off | Only show the [overview](#overview). Download nothing and ask nothing |
| `-h`, `--help` | | Show the options and exit |
| `--version` | | Show the version and exit |

## Formats

| `--format` | Extension | Quality | Cover |
|---|---|---|---|
| `aac` | `.m4a` | Lossy | Yes |
| `alac` | `.m4a` | Lossless | Yes |
| `flac` | `.flac` | Lossless | Yes |
| `m4a` | `.m4a` | Lossy | Yes |
| `mp3` | `.mp3` | Lossy | Yes |
| `opus` | `.opus` | Lossy | Yes |
| `vorbis` | `.ogg` | Lossy | Yes |
| `wav` | `.wav` | Lossless | No |
| `best` | `.opus`, `.ogg` or `.m4a` | Whatever YouTube has | Yes |

Tracks that YouTube Music does not assign to an album, such as most videos, have no album and year in their tags.

### Audio quality

`--audio-quality` has no effect on lossless formats and on audio that is copied unchanged, as is usual for `m4a`, `aac`, `opus` and `best`. A number above 10 is a bitrate in kbit/s, with or without the `K`.

## File name templates

`--filename-template` uses [yt-dlp's template syntax](https://github.com/yt-dlp/yt-dlp#output-template) with the fields below. Put the template in quotes:

```
nextrack "<playlist-url>" --filename-template "%(artist)s/%(title)s"
```

| Field | Content |
|---|---|
| `id` | ID of the YouTube video |
| `title` | Title |
| `artist` | All artists, separated by commas |
| `artists` | List of the artists; `%(artists.0)s` is the first one |
| `album` | Album |
| `release_year` | Year in which the album was released |
| `ext` | Extension that goes with the format |

For "No Scrubs" by Kevin McKay and Giovi, with the ID `abc123` and without an album:

| Template | File |
|---|---|
| `%(artists.0)s - %(title)s [%(id)s]` | `Kevin McKay - No Scrubs [abc123].m4a` |
| `%(artist)s/%(release_year\|Unknown)s - %(title)s` | `Kevin McKay, Giovi/Unknown - No Scrubs.m4a` |
| `%(album)s/%(title)s` | `NA/No Scrubs.m4a` |
| `%(album\|)s/%(title)s` | `No Scrubs.m4a` |

- **Missing and unknown fields** come out as `NA`, or as the text after the `|`. The exceptions are yt-dlp's `autonumber` and `epoch`, which come out as numbers that are of no use here.
- **Directories**: a `/` separates directories, which are created in the target directory. A directory whose name comes out empty is left out. A template that itself starts with `/` or `../` leads out of the target directory.
- **Extension**: it is added if it is missing.
- **Forbidden characters**: characters that Windows forbids are replaced on every system.
- **Length**: file systems allow 255 bytes per name. `%(title).200B` shortens a title to 200. The default name is shortened automatically.

If different tracks would get the same file name, only the first one is downloaded, whatever `--on-conflict` says; upper and lower case do not matter. The others count as failed. A field that tells them apart, such as `%(id)s`, avoids this.

## Overview

Before the first download, nextrack shows a line for each track. With `--dry-run` it stops after that.

| Line | Meaning |
|---|---|
| `[1/9] Artist - Title` | The track itself is downloaded |
| `[1/9] Artist - Title -> Artist - Title (Extended Mix)` | Its extended mix is downloaded. The line is green |
| `[2/9] Duplicate of [1/9]: …` | [Leads to the same version](how-it-works.md#recognizing-duplicates) as an earlier track, and is not downloaded again |
| `… (already exists: <file>)` | There is a file with this name already, see [Existing files](#existing-files) |
| `[3/9] Not available: … (<reason>)` | YouTube Music shows the track greyed out, and YouTube does not play it either |
| `[4/9] <error>` | Failed, for example because the search did or because an earlier track has the same file name |

In a terminal, each track and each extended mix is a link wherever nextrack names it, also in questions and error messages. It leads to YouTube Music, or to YouTube for a track that YouTube Music shows greyed out. Most terminals open it with Ctrl and a click; those that do not know links show just the text.

## Existing files

A file exists already if it has the same name and the same extension. nextrack never deletes or replaces any other.

| `--on-conflict` | Effect |
|---|---|
| `ask` | Ask about each file, after the overview and before the first download. Without a terminal, same as `skip` |
| `skip` | Keep the existing file |
| `replace` | Replace the file once the new one is complete. If the download fails, the old one stays |

The answers to `ask`:

| Answer | Effect |
|---|---|
| `s` or Enter | Skip this file |
| `r` | Replace this file |
| `sa` | Skip this and all remaining files |
| `ra` | Replace this and all remaining files |

## Failures

If a search or a download fails, nextrack goes on with the next track. At the end it lists the tracks that failed with the reasons, and shows the command to run again. If the search for the extended mix or its download fails, you do not get the track itself instead.

## Exit codes

| Code | Meaning |
|---|---|
| `0` | No track failed, and all available ones were downloaded or already there. Also after a dry run or a declined download, unless a track failed |
| `1` | At least one track failed or, except after a dry run or a declined download, was not available. Also if nextrack had to stop, for example because ffmpeg is missing, the playlist cannot be read or you pressed Ctrl+C |
| `2` | The command line is not valid, for example because of an unknown option or a link that does not lead to a playlist |

## Remembered searches

nextrack remembers for 7 days what its searches for extended mixes found. The playlist itself is always read anew. `--refresh` searches again and replaces the remembered results.

| System | File |
|---|---|
| Windows | `%LOCALAPPDATA%\nextrack\searches.db` |
| Others | `$XDG_CACHE_HOME/nextrack/searches.db`, or `~/.cache/nextrack/searches.db` if the variable is not set |

You can delete the file at any time.

## Environment variables

| Variable | Effect |
|---|---|
| `NO_COLOR` | Any value that is not empty, such as `1`, switches the color off |
| `XDG_CACHE_HOME`, on Windows `LOCALAPPDATA` | Cache directory, see [Remembered searches](#remembered-searches) |
