# nextrack

Downloads the Tracks of a public or unlisted YouTube Music Playlist as audio files with tags and a cover, without a login. The Playlist itself is never changed.

## Install

You need [uv](https://docs.astral.sh/uv/) and [ffmpeg](https://ffmpeg.org/download.html); ffmpeg has to be on your `PATH`.

```
uv tool install git+https://github.com/theChroma/nextrack
```

## Use

```
nextrack <playlist-url> [options]
```

Put the URL in quotes if it contains an `&`. A Track whose file already exists is skipped.

| Option | Default | Meaning |
|---|---|---|
| `-o`, `--output` | current directory | Target directory |
| `--format` | `m4a` | `best`, `aac`, `alac`, `flac`, `m4a`, `mp3`, `opus`, `vorbis` or `wav`. `best` keeps whatever YouTube has |
| `--audio-quality` | `0` | `0` (best) to `10`, or a bitrate such as `320K`. Has no effect on lossless formats and on audio that is copied unchanged, as is usual for `m4a`, `aac`, `opus` and `best` |
| `--filename-template` | `Artist 1, Artist 2 - Title` | File name in [yt-dlp's template syntax](https://github.com/yt-dlp/yt-dlp#output-template), see below |
| `--no-embed-metadata` | tags on | Leave out title, artists, album and year |
| `--no-embed-thumbnail` | cover on | Leave out the cover |

Tracks that YouTube Music does not assign to an album, such as most videos, have no album and year. `wav` files cannot carry a cover.

### File names

A template may contain directories, and the extension is added if it is missing:

```
nextrack <playlist-url> --filename-template "%(artist)s/%(release_year|Unknown)s - %(title)s"
```

These fields are known: `id`, `title`, `artist` (all of them, separated by commas), `artists` (a list, so that `%(artists.0)s` is the first one), `album`, `release_year` and `ext`. Any other field, and one that a Track lacks, comes out as `NA`, or as the text after the `|`; only yt-dlp's `autonumber` and `epoch` come out as numbers, which are of no use here. A directory whose name comes out empty is left out. Characters that Windows forbids are replaced. File systems allow 255 bytes per name; `%(title).200B` shortens a title to 200.

## Develop

The tests need ffmpeg as well.

```
uv run pytest           # offline tests
uv run pytest -m live   # tests against the real YouTube
uv run mypy
```
