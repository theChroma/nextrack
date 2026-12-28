"""Turning downloaded audio into the file the user asked for, with yt-dlp's ffmpeg code."""

from pathlib import Path
from typing import Any

from yt_dlp import YoutubeDL
from yt_dlp.postprocessor import EmbedThumbnailPP, FFmpegExtractAudioPP, FFmpegMetadataPP
from yt_dlp.utils import PostProcessingError

from nextrack.audio import Audio, AudioSettings, ConversionFailed
from nextrack.loggers import WarningsOnly
from nextrack.playlist import Track

# yt-dlp gives AAC a bare stream instead of the m4a container that goes with the file extension.
_YTDLP_FORMATS = {"aac": "m4a"}

# yt-dlp knows that ALAC needs this, but drops it and encodes AAC instead.
_ENCODER_ARGS = {"alac": ["-acodec", "alac"]}

_WITHOUT_COVER = {"wav"}


def finish_audio(
    raw: Path, track: Track, settings: AudioSettings, cover: Path | None = None
) -> Audio:
    """Convert the file, and add tags and the cover as far as the format allows.

    Works in the directory of the raw file. Neither that file nor the cover survives.
    Raises ConversionFailed.
    """
    try:
        return _finish(raw, track, settings, cover)
    except PostProcessingError as error:
        reason = str(error).removeprefix("WARNING: ")
        raise ConversionFailed(f"Cannot turn the audio into {settings.format}: {reason}") from error


def _finish(raw: Path, track: Track, settings: AudioSettings, cover: Path | None) -> Audio:
    encoder_args = _ENCODER_ARGS.get(settings.format, [])
    options = {
        "logger": WarningsOnly(),
        "postprocessor_args": {"extractaudio+ffmpeg": encoder_args},
    }
    info: dict[str, Any] = {
        "ext": raw.suffix.removeprefix("."),
        "filepath": str(raw),
        "vcodec": "none",
    }
    with YoutubeDL(options) as ytdl:
        extract = FFmpegExtractAudioPP(
            ytdl,
            _YTDLP_FORMATS.get(settings.format, settings.format),
            _quality(settings),
        )
        original_codec = extract.get_audio_codec(str(raw))
        _, info = extract.run(info)
        copied = extract.get_audio_codec(info["filepath"]) == original_codec
        if settings.embed_metadata:
            _, info = FFmpegMetadataPP(ytdl).run(info | _tags(track))
        if cover and settings.format not in _WITHOUT_COVER:
            thumbnails = [{"filepath": str(cover)}]
            _, info = EmbedThumbnailPP(ytdl).run(info | {"thumbnails": thumbnails})
    return Audio(Path(info["filepath"]), copied)


def _quality(settings: AudioSettings) -> str:
    quality = int(settings.quality.rstrip("kK"))
    if settings.format == "opus" and quality <= 10:
        # yt-dlp has no levels for Opus and ignores them. These bitrates are about those that
        # its levels give MP3.
        quality = 256 - 19 * quality
    return str(quality)


def _tags(track: Track) -> dict[str, str]:
    """Under the names with which yt-dlp takes tags as they are, without adding its own."""
    tags = {
        "meta_title": track.title,
        "meta_artist": ", ".join(track.artists),
        "meta_album": track.album,
        "meta_date": track.year and str(track.year),
    }
    return {name: value for name, value in tags.items() if value}
