"""Bounded validation for original citizen recordings."""

import base64
import binascii
import json
import subprocess
import sys

from grp_app.storage.local import LocalStorage, StoredFile


class InvalidRecording(ValueError):
    """A recording is invalid or not a supported audio format."""


class AudioValidationUnavailable(Exception):
    """The local media validator is unavailable."""


FORMATS = {
    "webm": ("webm", "audio/webm", {"opus", "vorbis"}),
    "m4a": ("mov", "audio/mp4", {"aac", "alac", "mp3"}),
    "mp4": ("mov", "audio/mp4", {"aac", "alac", "mp3"}),
    "wav": ("wav", "audio/wav", None),
    "mp3": ("mp3", "audio/mpeg", {"mp3"}),
}


def _run_media_tool(command: list[str], data: bytes, *, timeout: int) -> bytes:
    try:
        result = subprocess.run(
            command,
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except (FileNotFoundError, PermissionError, subprocess.TimeoutExpired, OSError):
        raise AudioValidationUnavailable("Audio validation is unavailable") from None
    if result.returncode != 0:
        raise InvalidRecording("Invalid recording")
    return result.stdout


def decode_and_validate_audio(encoded: str, audio_format: str) -> tuple[bytes, str]:
    if audio_format not in FORMATS or len(encoded) > 13_333_336:
        raise InvalidRecording("Invalid recording")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise InvalidRecording("Invalid recording") from None
    if not data or len(data) > 10_000_000:
        raise InvalidRecording("Invalid recording")
    expected_container, content_type, codecs = FORMATS[audio_format]
    metadata_bytes = _run_media_tool(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "pipe",
            "-show_entries",
            "format=format_name:stream=codec_type,codec_name",
            "-of",
            "json",
            "-i",
            "pipe:0",
        ],
        data,
        timeout=20,
    )
    if len(metadata_bytes) > 100_000:
        raise InvalidRecording("Invalid recording")
    try:
        metadata = json.loads(metadata_bytes)
        containers = metadata["format"]["format_name"].split(",")
        streams = metadata["streams"]
        if (
            expected_container not in containers
            or len(streams) != 1
            or streams[0]["codec_type"] != "audio"
            or (codecs is not None and streams[0]["codec_name"] not in codecs)
        ):
            raise InvalidRecording("Invalid recording")
    except (ValueError, KeyError, TypeError, IndexError):
        raise InvalidRecording("Invalid recording") from None
    # Decoding to a bounded PCM stream checks actual duration even for browser WebM
    # files without a container duration. No raw output is persisted or logged.
    pcm = _run_media_tool(
        [
            "ffmpeg",
            "-v",
            "error",
            "-xerror",
            "-nostdin",
            "-protocol_whitelist",
            "pipe",
            "-i",
            "pipe:0",
            "-map",
            "0:a:0",
            "-vn",
            "-sn",
            "-dn",
            "-t",
            "301",
            "-ac",
            "1",
            "-ar",
            "8000",
            "-f",
            "s16le",
            "pipe:1",
        ],
        data,
        timeout=30,
    )
    if not pcm or len(pcm) > 300 * 8000 * 2:
        raise InvalidRecording("Recording duration is invalid")
    return data, content_type


def save_audio(storage: LocalStorage, encoded: str, audio_format: str) -> StoredFile:
    data, content_type = decode_and_validate_audio(encoded, audio_format)
    return storage.save(data, kind="audio", extension=audio_format, content_type=content_type)


def save_evidence(storage: LocalStorage, encoded: str, content_type: str) -> StoredFile:
    formats = {"image/png": "png", "image/jpeg": "jpg", "application/pdf": "pdf"}
    if content_type not in formats or len(encoded) > 13_333_336:
        raise InvalidRecording("Invalid attachment")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise InvalidRecording("Invalid attachment") from None
    if not data or len(data) > 10_000_000:
        raise InvalidRecording("Invalid attachment")
    if content_type == "application/pdf":
        if not data.startswith(b"%PDF-"):
            raise InvalidRecording("Invalid attachment")
        # Isolate PDF parsing and suppress document-dependent diagnostics.
        program = (
            "import io,sys; from pypdf import PdfReader; "
            "r=PdfReader(io.BytesIO(sys.stdin.buffer.read()),strict=True); "
            "sys.exit(0 if not r.is_encrypted and 0<len(r.pages)<=200 else 1)"
        )
        _run_media_tool([sys.executable, "-c", program], data, timeout=15)
    else:
        probe = _run_media_tool(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "pipe",
                "-show_entries",
                "stream=codec_type,codec_name,width,height",
                "-of",
                "json",
                "-i",
                "pipe:0",
            ],
            data,
            timeout=15,
        )
        try:
            streams = json.loads(probe)["streams"]
            stream = streams[0]
            expected = "png" if content_type == "image/png" else "mjpeg"
            if (
                len(streams) != 1
                or stream["codec_type"] != "video"
                or stream["codec_name"] != expected
                or int(stream["width"]) <= 0
                or int(stream["height"]) <= 0
                or int(stream["width"]) * int(stream["height"]) > 40_000_000
            ):
                raise InvalidRecording("Invalid attachment")
        except (ValueError, KeyError, TypeError, IndexError):
            raise InvalidRecording("Invalid attachment") from None
        _run_media_tool(
            [
                "ffmpeg",
                "-v",
                "error",
                "-xerror",
                "-nostdin",
                "-protocol_whitelist",
                "pipe",
                "-i",
                "pipe:0",
                "-frames:v",
                "1",
                "-f",
                "null",
                "-",
            ],
            data,
            timeout=20,
        )
    return storage.save(
        data, kind="attachments", extension=formats[content_type], content_type=content_type
    )
