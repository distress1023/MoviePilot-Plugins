"""Read local videos and build eMule-compatible eD2k links."""

import os
import stat
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from urllib.parse import quote


PART_SIZE = 9_728_000
READ_SIZE = 1024 * 1024
VIDEO_SUFFIXES = frozenset({
    ".avi", ".flv", ".m2ts", ".m4v", ".mkv", ".mov", ".mp4", ".mpeg",
    ".mpg", ".rmvb", ".ts", ".vob", ".webm", ".wmv",
})


class JobCancelled(Exception):
    """The plugin stopped before the job completed."""


def check_cancelled(cancel: Event) -> None:
    if cancel.is_set():
        raise JobCancelled


def displayable(name: str) -> bool:
    # Skip filesystem byte names and XML-invalid/control characters.
    return all(
        ord(character) >= 32 and not 0xD800 <= ord(character) <= 0xDFFF
        and ord(character) not in (0xFFFE, 0xFFFF)
        for character in name
    )


def is_video(name: str) -> bool:
    return displayable(name) and Path(name).suffix.lower() in VIDEO_SUFFIXES


@contextmanager
def open_directory(path: Path):
    """Open directory components without following symlinks on Linux."""
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("目录路径无效")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    current = os.open(path.anchor, flags)
    try:
        for part in path.parts[1:]:
            next_fd = os.open(part, flags, dir_fd=current)
            os.close(current)
            current = next_fd
        yield current
    finally:
        os.close(current)


def directory_entries(directory_fd: int) -> tuple[list[str], list[str]]:
    folders, videos = [], []
    with os.scandir(directory_fd) as entries:
        for entry in entries:
            if entry.name.startswith(".") or not displayable(entry.name):
                continue
            if entry.is_dir(follow_symlinks=False):
                folders.append(entry.name)
            elif is_video(entry.name) and entry.is_file(follow_symlinks=False):
                videos.append(entry.name)
    return sorted(folders, key=str.casefold), sorted(videos, key=str.casefold)


def ed2k_digest(stream, cancel: Event) -> str:
    from Crypto.Hash import MD4

    combined = MD4.new()
    part = MD4.new()
    used = 0
    full_parts = 0
    while True:
        check_cancelled(cancel)
        data = stream.read(min(READ_SIZE, PART_SIZE - used))
        if not data:
            break
        part.update(data)
        used += len(data)
        if used == PART_SIZE:
            combined.update(part.digest())
            part = MD4.new()
            used = 0
            full_parts += 1
    if not full_parts:
        return part.hexdigest()
    # eMule includes the empty final part for a positive exact multiple.
    combined.update(part.digest())
    return combined.hexdigest()


def _file_version(info: os.stat_result) -> tuple[int, ...]:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def video_link(directory_fd: int, name: str, cancel: Event) -> str:
    if "/" in name or "\\" in name or name.startswith(".") or not is_video(name):
        raise ValueError("请选择普通视频文件")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, dir_fd=directory_fd), "rb") as stream:
        original = os.fstat(stream.fileno())
        if not stat.S_ISREG(original.st_mode) or original.st_size == 0:
            raise ValueError("请选择非空普通视频文件")
        digest = ed2k_digest(stream, cancel)
        current = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
        if _file_version(original) != _file_version(current):
            raise ValueError("文件在计算中发生变化")
    return f"ed2k://|file|{quote(name, safe='')}|{original.st_size}|{digest}|/"
