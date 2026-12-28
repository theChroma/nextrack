# nextrack

Prepares tracks from a YouTube Music playlist for a DJ library by downloading the best available version of each track as an audio file.

## Language

**Playlist**:
A YouTube Music playlist the user hands to nextrack as the source of tracks. nextrack only reads it, never modifies it.
_Avoid_: source list, queue

**Track**:
A single entry of a Playlist, as it appears there.
_Avoid_: song, video, item

**Album Track**:
A **Track** that YouTube Music assigns to an album. Any other Track, such as a music video or a user's upload, has neither an album nor a year.
_Avoid_: song

**Greyed-out Track**:
A **Track** that YouTube Music shows in the Playlist but does not play. YouTube itself may still play it, in which case it can be downloaded all the same.
_Avoid_: disabled track, hidden track

**Unavailable Track**:
A **Greyed-out Track** that YouTube does not play either, so there is nothing to download. A Track whose download fails for any other reason is not unavailable.
_Avoid_: dead track, missing track, failed track

**Cover**:
The picture an audio file carries. For an **Album Track** it is the square picture of the album, for any other **Track** the image YouTube shows for the video.
_Avoid_: artwork, thumbnail (except in names taken from yt-dlp, such as `--no-embed-thumbnail`)

**Extended Mix**:
A longer version of a **Track** by the same artists, made for DJs. Its title names the same recording, apart from its **Extended Label** and details such as "Radio Edit", guest artists or "Official Video". A remix by someone else is a different recording, never an Extended Mix of the original.
_Avoid_: long version, club version

**Extended Label**:
The part of a title that marks an **Extended Mix**, such as "Extended Mix", "Extended Version" or "Extended Remix".
_Avoid_: suffix, tag

**Preferred Version**:
The version of a Track that nextrack downloads: its Extended Mix if one is found, otherwise the Track itself.
_Avoid_: replacement, resolved track, best version

**Conflict**:
A file that already exists where nextrack would save a **Track**, with the same name and the same extension. The user decides whether it is skipped or replaced. Different Tracks that would get the same file name are not a Conflict.
_Avoid_: collision, clash

**Duplicate**:
A **Track** whose **Preferred Version** is the same as that of an earlier Track in the Playlist other than an **Unavailable Track**, even if the two Tracks themselves differ. Two versions are the same if they are the same YouTube Music entry, or have the same artists and the same full title.
_Avoid_: double, repeat
