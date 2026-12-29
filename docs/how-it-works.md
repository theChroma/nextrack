# How nextrack works

nextrack turns a YouTube Music playlist into audio files in two phases. It first decides what to do with every track, and only then downloads. Everything it needs to ask you comes between the two, so a long download never stops halfway to wait for an answer.

Terms such as track, extended mix and duplicate are defined in the [glossary](../GLOSSARY.md). For the options mentioned here, see the [reference](reference.md#options).

## The steps of a run

```mermaid
flowchart TD
    check[Check the link, ffmpeg and the terminal] --> read[Read the playlist]
    read --> plan[Make a plan for each track and show it]
    plan -->|dry run| stop[Stop]
    plan --> ask[Ask about existing files, then for confirmation]
    ask --> download[Download, convert and save track by track]
    download --> summary[Show the summary and what failed]
    memory[(Remembered searches)] <--> plan
```

Until you confirm, nextrack writes nothing except its [memory of searches](#the-memory-of-searches). It does not even create the target directory.

Tracks are handled one after the other, in the order of the playlist. A track that fails is noted, and the run goes on with the next one.

## Where the data comes from

YouTube Music and YouTube have no official API that offers what nextrack needs. It relies on two libraries that follow the frequent changes of these sites, which is also [why it is written in Python](adr/0001-python.md):

| Library | Used for |
|---|---|
| [ytmusicapi](https://github.com/sigma67/ytmusicapi) | Reading the playlist and albums, and searching for songs on YouTube Music |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | Downloading from YouTube, filling gaps in the playlist, naming files, and converting them with ffmpeg |

Neither of them logs in, so nextrack only sees playlists that are public or unlisted, and cannot change them.

YouTube Music leaves some things out. A greyed-out track comes without the ID of its video, and now and then the name of an artist is missing. In these cases nextrack also reads the playlist from YouTube itself, and matches the two lists by title and channel. That is how it can download a greyed-out track that YouTube still plays.

## How a track gets its plan

For each track, nextrack answers these questions in turn:

1. **Which version is wanted?** The extended mix if there is one, otherwise the track itself. This is the preferred version.
2. **Is it a duplicate?** If an earlier track leads to the same version, nothing more is needed.
3. **Can YouTube play it?** nextrack only asks for greyed-out tracks, and for all tracks with `--format best`, where the format depends on the answer. YouTube Music plays the others, so asking would only cost an extra request for each.
4. **What will the file be called, and is the name free?** The name may belong to an earlier track, or to a file that already exists.

The result is one of five plans: download, already there, duplicate, not available or failed.

### Finding the extended mix

nextrack looks at the track's album first, which may contain both versions, and searches the songs of YouTube Music only if the album has no extended mix. It does not look at all if the track is already extended or was uploaded by an ordinary user.

Both places return many candidates, most of them wrong. Downloading the wrong recording is worse than missing an extended mix, so a candidate has to pass every one of these tests:

- It is marked as extended, and its title otherwise names the same recording.
- All artists of one of the two appear on the other.
- It is not a remix by an artist the track lacks, unless the track is a remix as well.
- It is longer than the track.

If several pass, the longest one wins.

To compare titles, nextrack ignores case, accents, punctuation, guest artists ("feat. …") and labels such as "(Official Video)". It then splits the title into the name and the additions, which are in brackets or after a dash. Words such as "Extended", "Mix", "Edit" and "Radio" do not say which recording it is, so they are dropped from the additions. Whatever remains has to be equal:

| Title | Name | Rest of the additions |
|---|---|---|
| Foo (Radio Edit) | foo | |
| Foo (feat. Bo) [Official Video] | foo | |
| Foo (Extended Mix) | foo | |
| Foo (X Remix) | foo | x |
| Foo (X Extended Remix) | foo | x |

"Foo (Extended Mix)" can therefore stand in for the first two, but not for "Foo (X Remix)", whose counterpart is "Foo (X Extended Remix)".

### Recognizing duplicates

Duplicates are found by comparing preferred versions rather than tracks. A track and its extended mix are different entries of the playlist, but lead to the same file.

Two versions are the same if they have the same video ID, or the same artists and the same title. Titles are compared more strictly than for extended mixes: case and spacing do not matter, but punctuation and additions do. A mistake here would silently leave out a track.

A track that turns out not to be available does not count as the first of its duplicates. The next one takes its place.

## The memory of searches

Every album and every search is a request to YouTube Music, and a dry run is often followed by a real run with the same playlist. nextrack therefore keeps what its searches found for 7 days, in a small SQLite database in your cache directory. The reference says [where it is](reference.md#remembered-searches).

- **What is kept**: all candidates that an album or a search returned, not the extended mix that was chosen. The choice is made again in every run, so an improved rule in a new version of nextrack takes effect at once.
- **Finding nothing also counts.** A search without a suitable result is remembered like any other. One that failed is not, so the next run tries again.
- **When it expires**: 7 days after the search, however often the result has been used since. Expired results are deleted the next time a run opens the database.
- **`--refresh`** ignores the remembered results, but still saves the new ones.
- **After an update**: each result is stored along with the names of the fields it consists of. If a new version of nextrack changes these fields, it does not find the old results and searches again.

The memory only saves time, so nothing depends on it. If the database cannot be used, nextrack shows a warning and searches as if there were none.

The playlist itself is read anew in every run. Within a run, an album that is needed for both the search and the year is only read once.

## From video to finished file

1. **Look up the year.** YouTube Music only gives it for the album as a whole, not for the track.
2. **Download the audio.** nextrack prefers audio that fits the wanted format as it is, because converting it from one lossy format to another costs quality. For `m4a`, YouTube usually has such audio, so it is copied unchanged.
3. **Get the cover.** An album track gets the square picture of its album, any other track the image of the video.
4. **Convert the file, and add tags and cover.** nextrack does this in a step of its own instead of leaving it to the download by yt-dlp, which [gets some formats wrong](adr/0002-yt-dlp-only-downloads.md).
5. **Move the file to its place.**

Up to the last step, all work happens in a temporary directory whose name starts with `.nextrack-`, in the target directory or as close to it as possible. The finished file is then only renamed. This way there is never a half-finished file under the final name, and a file that is to be replaced stays until the new one is complete.

## What nextrack knows about earlier runs

Apart from the memory of searches, nextrack keeps no record of what it did. Whether a track has already been downloaded is decided by the file name alone: if a file with that name exists, nextrack takes it for the track. You can move, delete or add files without nextrack getting out of step, and after a failed run you just run it again.

The price is that a name has to mean the same track every time. If different tracks would get the same name, nextrack does not number them but [lets all but the first fail](adr/0003-shared-file-names-fail.md).

## Where to find it in the code

All modules are in [`src/nextrack`](../src/nextrack):

| Module | Responsible for |
|---|---|
| [`cli.py`](../src/nextrack/cli.py) | The course of a run: options, questions, output and summary |
| [`playlist.py`](../src/nextrack/playlist.py) | Reading the playlist and albums, and filling the gaps |
| [`planning.py`](../src/nextrack/planning.py) | The plan for each track |
| [`versions.py`](../src/nextrack/versions.py) | Extended mixes and duplicates |
| [`memory.py`](../src/nextrack/memory.py) | The memory of searches |
| [`filenames.py`](../src/nextrack/filenames.py) | File names and templates |
| [`audio.py`](../src/nextrack/audio.py) | Saving a file without touching any other |
| [`youtube.py`](../src/nextrack/youtube.py) | Downloading with yt-dlp |
| [`conversion.py`](../src/nextrack/conversion.py) | Format, tags and cover |
| [`terminal.py`](../src/nextrack/terminal.py), [`loggers.py`](../src/nextrack/loggers.py) | Colors, links and progress, and what yt-dlp may print |

`playlist.py`, `versions.py` and `audio.py` do not create their connection to YouTube Music or YouTube themselves. They only describe what they need from it, and `cli.py` passes in the real one. The offline tests pass in replacements with recorded answers instead.
