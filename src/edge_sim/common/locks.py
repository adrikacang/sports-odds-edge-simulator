"""Kunci antarproses sederhana berbasis berkas (Windows dan Linux), tanpa dependensi tambahan."""

from __future__ import annotations

import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .logging import get_logger

log = get_logger("locks")


@contextmanager
def file_lock(path: Path, timeout: float = 60.0) -> Iterator[None]:
    """Eksklusif antarproses dan antar-thread selama blok `with`. Tidak reentrant."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+b") as handle:
        if os.name == "nt":
            import msvcrt

            deadline = time.monotonic() + timeout
            while True:
                try:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() > deadline:
                        raise TimeoutError(f"kunci {path.name} tidak bisa diambil dalam {timeout:.0f} detik") from None
                    time.sleep(0.05)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            deadline = time.monotonic() + timeout
            locked = False
            while True:
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    locked = True
                    break
                except BlockingIOError:
                    if time.monotonic() > deadline:
                        raise TimeoutError(f"kunci {path.name} tidak bisa diambil dalam {timeout:.0f} detik") from None
                    time.sleep(0.05)
                except OSError as exc:
                    # Sebagian mount (mis. folder Windows di dalam Docker) tidak mendukung flock.
                    log.warning("kunci berkas tidak didukung", extra={"path": str(path), "error": str(exc)})
                    break
            try:
                yield
            finally:
                if locked:
                    fcntl.flock(handle, fcntl.LOCK_UN)
