# yt-dlp only downloads

nextrack has yt-dlp download the audio, and then runs yt-dlp's converters for format, tags and Cover as a step of its own on the downloaded file. Passing all of this to yt-dlp as options would be simpler, but some files come out wrong: `alac` contains AAC, `aac` can be a bare stream in an `m4a` file, `wav` fails if it is to carry a Cover, and the date tag is the date of the upload. In a step of its own each of these can be corrected, and every format can be tested offline with the real ffmpeg.

## Consequences

- nextrack calls yt-dlp's converters directly, so an update of yt-dlp that changes them can break the conversion. The offline tests show that.
