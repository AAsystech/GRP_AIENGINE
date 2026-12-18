"""Private, generated-key file storage under the repository storage directory."""

import os
import re
import stat
import time
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from uuid import uuid4


@dataclass(frozen=True)
class StoredFile:
    key: str
    name: str
    content_type: str
    size: int
    attachment_type: str


class StorageError(Exception):
    """Storage is unavailable or a storage key is invalid."""


def _reject_link(path: Path) -> None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise StorageError("Storage path is not permitted")


class LocalStorage:
    def __init__(self, root: Path | None = None):
        self.root = root or Path(__file__).resolve().parents[2] / "storage"

    def _directory(self, kind: str) -> Path:
        if kind not in {"audio", "attachments"}:
            raise StorageError("Invalid storage category")
        _reject_link(self.root)
        self.root.mkdir(mode=0o700, parents=False, exist_ok=True)
        _reject_link(self.root)
        folder = self.root / kind
        _reject_link(folder)
        folder.mkdir(mode=0o700, exist_ok=True)
        _reject_link(folder)
        return folder

    def save(self, content: bytes, *, kind: str, extension: str, content_type: str) -> StoredFile:
        if (
            not content
            or len(content) > 10_000_000
            or not re.fullmatch(r"[a-z0-9]{2,5}", extension)
        ):
            raise StorageError("Invalid file")
        folder = self._directory(kind)
        identifier = uuid4().hex
        name = f"{identifier}.{extension}"
        temporary = folder / f".{identifier}.tmp"
        final = folder / name
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        created = False
        try:
            descriptor = os.open(temporary, flags, 0o600)
            created = True
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            _reject_link(folder)
            os.replace(temporary, final)
        except (OSError, StorageError):
            if created:
                try:
                    _reject_link(self.root)
                    _reject_link(folder)
                    temporary.unlink(missing_ok=True)
                except (OSError, StorageError):
                    # The non-destructive storage audit can report an orphan if
                    # the filesystem also refuses the immediate cleanup.
                    pass
            raise StorageError("Unable to store file") from None
        return StoredFile(
            f"{kind}/{name}",
            name,
            content_type,
            len(content),
            "AUDIO" if kind == "audio" else "EVIDENCE",
        )

    def read(self, key: str) -> bytes:
        path = PurePosixPath(key)
        if (
            len(path.parts) != 2
            or path.parts[0] not in {"audio", "attachments"}
            or not re.fullmatch(r"[0-9a-f]{32}\.[a-z0-9]{2,5}", path.parts[1])
        ):
            raise StorageError("Invalid storage key")
        _reject_link(self.root)
        folder = self.root / path.parts[0]
        _reject_link(folder)
        target = folder / path.parts[1]
        _reject_link(target)
        try:
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
            descriptor = os.open(target, flags)
            with os.fdopen(descriptor, "rb") as handle:
                content = handle.read(10_000_001)
            if len(content) > 10_000_000:
                raise StorageError("Stored file is too large")
            return content
        except OSError:
            raise StorageError("Stored file is unavailable") from None

    def discard_unreferenced(self, stored: StoredFile) -> None:
        """Remove a newly created file only when the caller proved it was not registered."""
        path = PurePosixPath(stored.key)
        if len(path.parts) != 2 or path.parts[0] not in {"audio", "attachments"}:
            raise StorageError("Invalid storage key")
        if not re.fullmatch(r"[0-9a-f]{32}\.[a-z0-9]{2,5}", path.parts[1]):
            raise StorageError("Invalid storage key")
        _reject_link(self.root)
        folder = self.root / path.parts[0]
        _reject_link(folder)
        target = folder / path.parts[1]
        _reject_link(target)
        try:
            target.unlink(missing_ok=True)
        except OSError:
            raise StorageError("Unable to remove unused file") from None

    def old_file_candidates(self, *, age_seconds: int = 86400, limit: int = 1000) -> list[str]:
        """List old generated files for a non-destructive database-reference audit."""
        if age_seconds < 86400 or not 1 <= limit <= 1000:
            raise ValueError("Invalid audit limits")
        _reject_link(self.root)
        candidates = []
        for category in ("audio", "attachments"):
            folder = self.root / category
            _reject_link(folder)
            if not folder.is_dir():
                continue
            for item in folder.iterdir():
                if not re.fullmatch(
                    r"(?:[0-9a-f]{32}\.[a-z0-9]{2,5}|\.[0-9a-f]{32}\.tmp)", item.name
                ):
                    continue
                _reject_link(item)
                info = item.stat()
                if stat.S_ISREG(info.st_mode) and info.st_mtime < time.time() - age_seconds:
                    candidates.append(f"{category}/{item.name}")
                    if len(candidates) >= limit:
                        return candidates
        return candidates
