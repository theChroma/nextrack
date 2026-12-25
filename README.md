# nextrack

Downloads the Tracks of a public or unlisted YouTube Music Playlist as `m4a` files, without a login. The Playlist itself is never changed.

## Install

You need [uv](https://docs.astral.sh/uv/) and [ffmpeg](https://ffmpeg.org/download.html); ffmpeg has to be on your `PATH`.

```
uv tool install git+https://github.com/theChroma/nextrack
```

## Use

```
nextrack <playlist-url> [-o DIR]
```

Put the URL in quotes if it contains an `&`. Files are named `Artist 1, Artist 2 - Title.m4a` and go to the current directory unless you pass `-o`. A Track whose file already exists is skipped.

## Develop

```
uv run pytest           # offline tests
uv run pytest -m live   # tests against the real YouTube
uv run mypy
```
