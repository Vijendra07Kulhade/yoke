"""Local, explicit-scope backup validation and new-directory restore; no cloud I/O."""

import hashlib
import json
import os
import re
import stat
import zipfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import TypedDict, cast

from yoke.core.errors import BackupError as BackupError
from yoke.security.policy import PolicyDenied
from yoke.storage.backup_files import (
    BackupSource,
    MAX_FILES,
    MAX_FILE_BYTES,
    MAX_TOTAL_BYTES,
    SECRET_NAMES,
    SECRET_SUFFIXES,
    excluded,
    safe_relative,
)

MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024
CONSISTENCY = "operator_quiesced_with_change_detection_not_a_snapshot"
SCOPE = {
    "external_systems": "not_captured_task_references_only",
    "environment_credentials": "not_captured",
    "empty_directories": "not_captured",
    "restore_permissions": "files_0600_directories_0700",
}


class BackupFile(TypedDict):
    path: str
    size: int
    sha256: str
    mtime_ns: int


class BackupManifest(TypedDict):
    format: str
    created_at: str
    completed_at: str
    consistency: str
    includes: list[str]
    exclude_secrets: list[str]
    excluded_names: list[str]
    excluded_suffixes: list[str]
    files: list[BackupFile]
    skipped: list[dict[str, str]]
    scope: dict[str, str]


def _new_path(path: Path) -> Path:
    path = path.expanduser()
    if not path.name or path.name in {".", ".."}:
        raise BackupError("An explicit new archive or restore path is required.")
    result = path.parent.resolve(strict=True) / path.name
    if result.exists() or result.is_symlink():
        raise BackupError("Destination already exists; overwrite is refused.")
    return result


def create_backup(
    root: Path,
    archive: Path,
    *,
    includes: tuple[str, ...],
    exclude_secrets: tuple[str, ...] = (),
    quiesced: bool = False,
) -> BackupManifest:
    """Caller must stop writers; change detection is not cross-process locking."""
    output: Path | None = None
    created_identity: tuple[int, int] | None = None
    try:
        if quiesced is not True or not includes:
            raise BackupError("Pause writers, supply explicit includes, and confirm quiescence.")
        includes = tuple(dict.fromkeys(safe_relative(item) for item in includes))
        exclude_secrets = tuple(dict.fromkeys(safe_relative(item) for item in exclude_secrets))
        source = BackupSource(root)
        output = _new_path(archive)
        if output.is_relative_to(source.root):
            raise BackupError("Write the archive outside the source root.")
        started = datetime.now(UTC).isoformat()
        inventory = source.collect(includes, exclude_secrets)
        payloads: dict[str, bytes] = {}
        records: list[BackupFile] = []
        total = 0
        for name, expected in inventory.files.items():
            data = source.read(name, expected)
            total += len(data)
            if total > MAX_TOTAL_BYTES:
                raise BackupError("Backup exceeds the total byte limit.")
            payloads[name] = data
            records.append(
                {
                    "path": name,
                    "size": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "mtime_ns": expected[3],
                }
            )
        if source.collect(includes, exclude_secrets) != inventory:
            raise BackupError("Backup scope changed; pause writers and try again.")
        manifest: BackupManifest = {
            "format": "yoke-backup-v1",
            "created_at": started,
            "completed_at": datetime.now(UTC).isoformat(),
            "consistency": CONSISTENCY,
            "includes": list(includes),
            "exclude_secrets": list(exclude_secrets),
            "excluded_names": sorted(SECRET_NAMES),
            "excluded_suffixes": sorted(SECRET_SUFFIXES),
            "files": records,
            "skipped": inventory.skipped,
            "scope": dict(SCOPE),
        }
        encoded = json.dumps(manifest, ensure_ascii=True, allow_nan=False, indent=2).encode()
        if len(encoded) > MAX_MANIFEST_BYTES:
            raise BackupError("Backup manifest exceeds its byte limit.")
        descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        info = os.fstat(descriptor)
        created_identity = (info.st_dev, info.st_ino)
        with os.fdopen(descriptor, "wb") as handle:
            with zipfile.ZipFile(
                handle, "w", compression=zipfile.ZIP_STORED, allowZip64=False
            ) as bundle:
                bundle.writestr("manifest.json", encoded)
                for name, data in payloads.items():
                    bundle.writestr("data/" + name, data)
            handle.flush()
            os.fsync(handle.fileno())
        if validate_backup(output) != manifest:
            raise BackupError("Backup verification did not match the captured manifest.")
        return manifest
    except (OSError, ValueError, RuntimeError, PolicyDenied, BackupError) as exc:
        if output is not None and created_identity is not None:
            try:
                info = output.lstat()
                if (info.st_dev, info.st_ino) == created_identity:
                    output.unlink()
            except OSError:
                pass
        if isinstance(exc, BackupError):
            raise
        raise BackupError(
            "Cannot create the local backup; source/output is unavailable or changed."
        ) from None


def _manifest(value: object) -> BackupManifest:
    fields = set(BackupManifest.__annotations__)
    if not isinstance(value, dict) or set(value) != fields:
        raise BackupError("Archive manifest has an unsupported schema.")
    if (
        value["format"] != "yoke-backup-v1"
        or value["consistency"] != CONSISTENCY
        or value["scope"] != SCOPE
        or value["excluded_names"] != sorted(SECRET_NAMES)
        or value["excluded_suffixes"] != sorted(SECRET_SUFFIXES)
    ):
        raise BackupError("Archive manifest has unsupported format or scope.")
    times = []
    for name in ("created_at", "completed_at"):
        if not isinstance(value[name], str):
            raise BackupError("Invalid backup timestamp.")
        timestamp = datetime.fromisoformat(value[name])
        offset = timestamp.utcoffset()
        if offset is None or offset.total_seconds() != 0:
            raise BackupError("Backup timestamps must use UTC.")
        times.append(timestamp)
    if times[1] < times[0]:
        raise BackupError("Backup timestamps are out of order.")
    for name in ("includes", "exclude_secrets"):
        if not isinstance(value[name], list) or len(value[name]) > MAX_FILES:
            raise BackupError("Invalid backup include/exclusion list.")
        for item in value[name]:
            safe_relative(item)
        if len(set(value[name])) != len(value[name]):
            raise BackupError("Duplicate backup scope entries.")
    if (
        not value["includes"]
        or not isinstance(value["files"], list)
        or len(value["files"]) > MAX_FILES
    ):
        raise BackupError("Invalid backup file list.")
    names: set[str] = set()
    for item in value["files"]:
        if not isinstance(item, dict) or set(item) != {"path", "size", "sha256", "mtime_ns"}:
            raise BackupError("Invalid backup file metadata.")
        path = safe_relative(item["path"])
        if (
            path.casefold() in names
            or excluded(path, tuple(value["exclude_secrets"]))
            or not any(
                path == include or path.startswith(include + "/") for include in value["includes"]
            )
            or type(item["size"]) is not int
            or not 0 <= item["size"] <= MAX_FILE_BYTES
            or type(item["mtime_ns"]) is not int
            or not isinstance(item["sha256"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", item["sha256"])
        ):
            raise BackupError("Unsafe or inconsistent backup file metadata.")
        names.add(path.casefold())
    for name in names:
        if any(
            parent.as_posix() in names
            for parent in PurePosixPath(name).parents
            if parent.as_posix() != "."
        ):
            raise BackupError("Archive has conflicting file/directory paths.")
    if not isinstance(value["skipped"], list) or len(value["skipped"]) > 5000:
        raise BackupError("Invalid skipped-source report.")
    for item in value["skipped"]:
        if not isinstance(item, dict) or set(item) != {"path", "reason"}:
            raise BackupError("Invalid skipped-source record.")
        safe_relative(item["path"])
        if item["reason"] not in {
            "secret_or_operational_exclusion",
            "symlink_hardlink_or_special_file",
        }:
            raise BackupError("Invalid skipped-source reason.")
    return cast(BackupManifest, value)


def _load(archive: Path) -> tuple[BackupManifest, dict[str, bytes]]:
    try:
        if not hasattr(os, "O_NOFOLLOW"):
            raise BackupError("Safe archive access is unsupported on this platform.")
        descriptor = os.open(archive.expanduser(), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_ARCHIVE_BYTES:
                raise BackupError("Archive is not a bounded regular file.")
            with zipfile.ZipFile(handle) as bundle:
                entries = bundle.infolist()
                if len(entries) > MAX_FILES + 1:
                    raise BackupError("Archive has too many entries.")
                names: set[str] = set()
                for entry in entries:
                    name = safe_relative(entry.filename)
                    mode = stat.S_IFMT(entry.external_attr >> 16)
                    if (
                        entry.orig_filename != name
                        or name.casefold() in names
                        or entry.is_dir()
                        or mode not in {0, stat.S_IFREG}
                        or entry.compress_type != zipfile.ZIP_STORED
                        or entry.flag_bits & 1
                        or entry.file_size > MAX_FILE_BYTES
                    ):
                        raise BackupError(
                            "Archive contains duplicate, linked, compressed or unsafe entries."
                        )
                    names.add(name.casefold())
                metadata = bundle.getinfo("manifest.json")
                if metadata.file_size > MAX_MANIFEST_BYTES:
                    raise BackupError("Archive manifest exceeds its byte limit.")
                manifest = _manifest(json.loads(bundle.read(metadata)))
                expected = {
                    "manifest.json",
                    *("data/" + item["path"] for item in manifest["files"]),
                }
                if {entry.filename for entry in entries} != expected:
                    raise BackupError("Archive members do not match the manifest.")
                if sum(item["size"] for item in manifest["files"]) > MAX_TOTAL_BYTES:
                    raise BackupError("Archive payload exceeds its total byte limit.")
                payloads = {}
                for item in manifest["files"]:
                    member = bundle.getinfo("data/" + item["path"])
                    if member.file_size != item["size"]:
                        raise BackupError("Archive file size disagrees with the manifest.")
                    data = bundle.read(member)
                    if hashlib.sha256(data).hexdigest() != item["sha256"]:
                        raise BackupError("Archive checksum verification failed.")
                    payloads[item["path"]] = data
                return manifest, payloads
    except BackupError:
        raise
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        RuntimeError,
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
    ):
        raise BackupError("Archive is corrupt, unavailable, or unsupported.") from None


def validate_backup(archive: Path) -> BackupManifest:
    """Validate metadata, paths, membership, CRCs and SHA-256 without restoring."""
    return _load(archive)[0]


def _write_restored(root: int, name: str, data: bytes) -> None:
    descriptors: list[int] = []
    parent = root
    parts = PurePosixPath(name).parts
    try:
        for part in parts[:-1]:
            try:
                os.mkdir(part, 0o700, dir_fd=parent)
            except FileExistsError:
                pass
            parent = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            descriptors.append(parent)
        descriptor = os.open(
            parts[-1], os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent
        )
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def restore_backup(archive: Path, destination: Path) -> BackupManifest:
    """Validate everything first; create an exclusive private destination, never merge."""
    try:
        output = _new_path(destination)
        manifest, payloads = _load(archive)
        # Refuse unsupported platforms before creating a destination.
        if (
            os.open not in os.supports_dir_fd
            or not hasattr(os, "O_NOFOLLOW")
            or not hasattr(os, "O_DIRECTORY")
        ):
            raise BackupError("Descriptor-relative restoration is unsupported on this platform.")
        output.mkdir(mode=0o700)
        root = os.open(output, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for name, data in payloads.items():
                _write_restored(root, name, data)
            os.fsync(root)
        finally:
            os.close(root)
        return manifest
    except BackupError:
        raise
    except (OSError, ValueError, RuntimeError, NotImplementedError):
        raise BackupError(
            "Restore failed; a newly created destination may contain a partial restore. Existing files were not merged."
        ) from None
