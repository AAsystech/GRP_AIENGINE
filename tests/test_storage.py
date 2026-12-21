import base64
import io
import os
import shutil
import struct
import subprocess
import wave
import zlib
import time

import pytest
from pypdf import PdfWriter

from grp_app.storage.local import LocalStorage, StorageError
from grp_app.storage.service import InvalidRecording, decode_and_validate_audio, save_evidence


def wav_bytes(seconds=1):
    target = io.BytesIO()
    with wave.open(target, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b"\x00\x00" * (8000 * seconds))
    return target.getvalue()


def png_bytes():
    def chunk(name, data):
        return (
            struct.pack(">I", len(data))
            + name
            + data
            + struct.pack(">I", zlib.crc32(name + data) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00"))
        + chunk(b"IEND", b"")
    )


@pytest.mark.skipif(
    not shutil.which("ffprobe") or not shutil.which("ffmpeg"), reason="FFmpeg absent"
)
def test_audio_validates_actual_format_and_duration():
    source = wav_bytes()
    encoded = base64.b64encode(source).decode()
    assert decode_and_validate_audio(encoded, "wav") == (source, "audio/wav")
    with pytest.raises(InvalidRecording):
        decode_and_validate_audio(encoded, "webm")
    with pytest.raises(InvalidRecording):
        decode_and_validate_audio(base64.b64encode(wav_bytes(301)).decode(), "wav")
    with pytest.raises(InvalidRecording):
        decode_and_validate_audio("not-base64!", "wav")


@pytest.mark.skipif(
    not shutil.which("ffprobe") or not shutil.which("ffmpeg"), reason="FFmpeg absent"
)
@pytest.mark.parametrize("fmt", ["webm", "m4a"])
def test_client_audio_containers(fmt):
    output = "webm" if fmt == "webm" else "mp4"
    codec = "libopus" if fmt == "webm" else "aac"
    command = ["ffmpeg", "-v", "error", "-f", "wav", "-i", "pipe:0", "-c:a", codec]
    if fmt == "m4a":
        command += ["-movflags", "frag_keyframe+empty_moov"]
    result = subprocess.run(
        command + ["-f", output, "pipe:1"],
        input=wav_bytes(),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    decoded, _ = decode_and_validate_audio(base64.b64encode(result.stdout).decode(), fmt)
    assert decoded == result.stdout


@pytest.mark.skipif(
    not shutil.which("ffprobe") or not shutil.which("ffmpeg"), reason="FFmpeg absent"
)
def test_m4a_with_end_metadata(tmp_path):
    path = tmp_path / "synthetic.m4a"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "wav", "-i", "pipe:0", "-c:a", "aac", str(path)],
        input=wav_bytes(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    source = path.read_bytes()
    assert decode_and_validate_audio(base64.b64encode(source).decode(), "m4a")[0] == source


def test_private_keys_are_generated_and_traversal_is_rejected(tmp_path):
    storage = LocalStorage(tmp_path / "private")
    stored = storage.save(b"sample", kind="audio", extension="wav", content_type="audio/wav")
    assert storage.read(stored.key) == b"sample"
    for invalid in ["../secret", "audio/../../secret", "/etc/passwd", "audio/file.wav"]:
        with pytest.raises(StorageError):
            storage.read(invalid)
    storage.discard_unreferenced(stored)
    with pytest.raises(StorageError):
        storage.read(stored.key)


def test_failed_file_write_removes_only_its_own_temporary_file(tmp_path, monkeypatch):
    storage = LocalStorage(tmp_path / "private")

    def fail_replace(*args):
        raise OSError("synthetic failure")

    monkeypatch.setattr("grp_app.storage.local.os.replace", fail_replace)
    with pytest.raises(StorageError):
        storage.save(b"synthetic", kind="audio", extension="wav", content_type="audio/wav")
    assert list((storage.root / "audio").iterdir()) == []


def test_exclusive_create_failure_never_removes_existing_file(tmp_path, monkeypatch):
    storage = LocalStorage(tmp_path / "private")
    folder = storage._directory("audio")
    name = "a" * 32
    existing = folder / f".{name}.tmp"
    existing.write_bytes(b"existing")
    monkeypatch.setattr("grp_app.storage.local.uuid4", lambda: type("Id", (), {"hex": name})())
    with pytest.raises(StorageError):
        storage.save(b"synthetic", kind="audio", extension="wav", content_type="audio/wav")
    assert existing.read_bytes() == b"existing"


@pytest.mark.skipif(
    not shutil.which("ffprobe") or not shutil.which("ffmpeg"), reason="FFmpeg absent"
)
def test_evidence_content_is_validated(tmp_path):
    storage = LocalStorage(tmp_path / "private")
    image = png_bytes()
    stored = save_evidence(storage, base64.b64encode(image).decode(), "image/png")
    assert storage.read(stored.key) == image
    jpeg = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "image2pipe",
            "-i",
            "pipe:0",
            "-frames:v",
            "1",
            "-c:v",
            "mjpeg",
            "-f",
            "image2pipe",
            "pipe:1",
        ],
        input=image,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
    ).stdout
    saved_jpeg = save_evidence(storage, base64.b64encode(jpeg).decode(), "image/jpeg")
    assert storage.read(saved_jpeg.key) == jpeg
    with pytest.raises(InvalidRecording):
        save_evidence(storage, base64.b64encode(image).decode(), "image/jpeg")
    pdf = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(pdf)
    saved = save_evidence(storage, base64.b64encode(pdf.getvalue()).decode(), "application/pdf")
    assert storage.read(saved.key) == pdf.getvalue()
    with pytest.raises(InvalidRecording):
        save_evidence(storage, base64.b64encode(b"%PDF-not-a-real-pdf").decode(), "application/pdf")


def test_symlink_root_is_rejected(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "private"
    try:
        link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Creating symlinks is not permitted")
    with pytest.raises(StorageError):
        LocalStorage(link).save(b"sample", kind="audio", extension="wav", content_type="audio/wav")


def test_old_file_audit_is_bounded_and_does_not_delete(tmp_path):
    storage = LocalStorage(tmp_path / "private")
    old = storage.save(b"old", kind="audio", extension="wav", content_type="audio/wav")
    fresh = storage.save(b"fresh", kind="audio", extension="wav", content_type="audio/wav")
    timestamp = time.time() - 100_000
    os.utime(storage.root / old.key, (timestamp, timestamp))
    assert storage.old_file_candidates() == [old.key]
    assert storage.read(old.key) == b"old" and storage.read(fresh.key) == b"fresh"
    with pytest.raises(ValueError):
        storage.old_file_candidates(age_seconds=1)
