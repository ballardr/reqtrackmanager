"""
Module: storage_backends.base

Defines the FileStorageBackend interface (I-M-10): file storage must be
implemented such that different backends can be used interchangeably. Every
uploaded file is addressed by an opaque `key` string chosen by the caller
(`app/services/files.py` generates it); a backend only needs to store and
retrieve bytes for that key.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import IO, Protocol

#: The size of one piece of a stored file read as a stream.
STREAM_CHUNK_BYTES = 1024 * 1024


class FileStorageBackend(Protocol):
    """Interface every file storage backend must implement."""

    name: str

    def save(self, key: str, data: bytes) -> None:
        """Stores `data` under `key`, creating/overwriting as needed."""
        ...

    def save_file(self, key: str, file: IO[bytes]) -> None:
        """Stores a seekable open file from its start under `key` without holding it whole in memory; the caller closes it."""
        ...

    def stream(self, key: str) -> Iterator[bytes]:
        """The data stored under `key`, in pieces. The key is resolved before the first piece is asked for.

        Raises:
            FileNotFoundError: If no data is stored under `key`.
        """
        ...

    def read(self, key: str) -> bytes:
        """Returns the bytes stored under `key`.

        Raises:
            FileNotFoundError: If no data is stored under `key`.
        """
        ...

    def delete(self, key: str) -> None:
        """Deletes the data stored under `key`, if present (no-op otherwise)."""
        ...

    def exists(self, key: str) -> bool:
        """Whether data is stored under `key`, without transferring it (disaster-recovery integrity probes)."""
        ...
