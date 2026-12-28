# nextrack

Downloads the Tracks of a YouTube Music Playlist as audio files with tags and a cover. Only a private Playlist needs a login. Where there is an Extended Mix of a Track, you get that instead, and Duplicates are only downloaded once. The Playlist itself is never changed.

## Install

You need [uv](https://docs.astral.sh/uv/) and [ffmpeg](https://ffmpeg.org/download.html); ffmpeg has to be on your `PATH`.

```
uv tool install git+https://github.com/theChroma/nextrack
```

## Use

```
nextrack <playlist-url> [options]
```

Put the URL in quotes if it contains an `&`.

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
| `--auth` | no login | `browser.json` with the login to use, for example for a private Playlist, see below |
| `--refresh` | off | Search for all Extended Mixes again instead of using remembered search results, see below |
| `--dry-run` | off | Show which version of each Track would be downloaded, which Tracks are Duplicates, which files already exist and which Tracks would get the same file name, but download nothing and ask nothing |

Tracks that YouTube Music does not assign to an album, such as most videos, have no album and year. `wav` files cannot carry a cover.

### Extended Mixes

nextrack looks for the Extended Mix of a Track in its album first, and then among the songs of YouTube Music. It only takes one by the same artists that is longer and whose title differs in nothing but words such as "Extended Mix" or "Radio Edit": for "Foo (X Remix)" that is "Foo (X Extended Remix)", but not "Foo (Extended Mix)". Labels such as "(Official Video)" do not matter. When in doubt you get the Track itself, as you do for videos uploaded by ordinary users. `--dry-run` shows the outcome:

```
[1/2] Kevin McKay, Giovi - No Scrubs -> Kevin McKay, Giovi - No Scrubs (Extended Mix)
[2/2] FISHER, Gotye, Chris Lake - Somebody
```

nextrack remembers for 7 days what its searches found, so a download after a dry run does not search again. This includes searches that found no Extended Mix, but not those that failed. `--refresh` searches again, for example for an Extended Mix that has just been released. The Playlist itself is always read anew. The results are in `nextrack/searches.db` in your cache directory, which is `%LOCALAPPDATA%` on Windows and `~/.cache` elsewhere; you can delete the file at any time.

### Duplicates

If several Tracks lead to the same version, only the first one is downloaded, for example if the Playlist contains both a Track and its Extended Mix. Two versions are the same if they are the same entry of YouTube Music, or have the same artists and the same full title; upper and lower case do not matter. `--dry-run` shows which Tracks these are:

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

nextrack looks at every Track before the first download. If some of the files already exist, which is a conflict, it asks you about each of them: skip it, replace it, or do the same with all that remain. After that you can leave it alone. `--on-conflict skip` and `--on-conflict replace` decide without asking. Without a terminal, for example in a script, `ask` skips the files.

Only a file with the same name and the same extension counts as existing, and nextrack never deletes any other. A file is replaced once the new one is complete, so it stays if the download fails.

If different Tracks would get the same file name, only the first one is downloaded, whatever `--on-conflict` says; upper and lower case do not matter. The others count as failed. To get all of them, add a field that tells them apart, such as `%(id)s`, to `--filename-template`.

### Private Playlists

A private Playlist can only be read with a login, which nextrack takes from a file called `browser.json`:

```
nextrack <playlist-url> --auth browser.json
```

Both the Playlist and the audio are then fetched with this login. The searches for Extended Mixes do not use it, so they stay out of your search history. Even with a login, nextrack never changes the Playlist.

**Keep the file as safe as a password:** whoever has it can use your account. Do not share it, and do not put it into a synchronised folder or a Git repository. nextrack sends the cookies in it to YouTube only, over encrypted connections, and does not store them anywhere else.

#### Creating the browser.json

The file contains what your browser sends to YouTube Music while you are logged in. You copy that from the browser, and [ytmusicapi](https://ytmusicapi.readthedocs.io/en/stable/setup/browser.html) turns it into the file. These steps are for Firefox; for Chrome and Edge, see step 4.

1. Open a private window. Press `Ctrl+Shift+E` (`Cmd+Option+E` on macOS) to open the network tools.
2. In that window, go to [music.youtube.com](https://music.youtube.com) and log in with the account that can see the Playlist. Do not log in to a second account or switch to another channel, because the downloads might then use the wrong one.
3. Type `browse` into the filter of the network tools, and click **Library** in YouTube Music. Look for a request with the status 200, the method POST, the domain `music.youtube.com` and a file that starts with `browse?`.
4. Right-click the request and choose **Copy Value > Copy Request Headers**; some versions call the menu **Copy**. In Chrome and Edge, click the request instead, and copy everything under **Request Headers** on the **Headers** tab, from `accept` to the end.
5. Open a terminal in the directory in which you want the file, and run the command for your system. It replaces a `browser.json` that is already there.

   | System | Command |
   |---|---|
   | Windows (PowerShell) | `Get-Clipboard \| uvx ytmusicapi browser` |
   | macOS | `pbpaste \| uvx ytmusicapi browser` |
   | Linux (Wayland) | `wl-paste \| uvx ytmusicapi browser` |
   | Linux (X11) | `xclip -o -selection clipboard \| uvx ytmusicapi browser` |

   Do not paste the headers into the terminal instead: some terminals cut off long lines, and the file is then incomplete.
6. The command ends by printing the whole login, which is normal. Close the terminal, and copy something else, so that the login does not stay in the clipboard.
7. Close the private window **without logging out**. Logging out makes the file useless, and if you go on using the window, YouTube may replace the cookies.

To check that the private Playlist can be read, without downloading anything, add `--dry-run`.

If something does not work:

| Message | What to do |
|---|---|
| `The following entries are missing in your headers` (from ytmusicapi) | Copy the headers again. Take the request headers, not the response headers, and a request as in step 3 |
| `... is not a browser.json with a login` | You were not logged in when you copied the headers, or the file is incomplete. Create it again |
| `... lacks the cookie LOGIN_INFO` | The Playlist may work, but the downloads may not use the login. Create the file again |
| `YouTube Music did not return this Playlist` | Check the link and that you used the right account. Otherwise the login has expired: create the file again |
| `YouTube no longer accepts the login` | The login has expired. Create the file again |

### Failures

If a search or a download fails, nextrack goes on with the next Track. At the end it lists the Tracks that failed with the reasons, shows the command to run again, and exits with code 1. If you skip the files that are already there, the second run only downloads what is missing. If the search for the Extended Mix or its download fails, you do not get the Track itself instead.

YouTube changes often. If downloads keep failing, an update might help:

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
