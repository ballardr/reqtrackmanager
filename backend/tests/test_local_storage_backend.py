"""Unit tests for LocalFileStorageBackend (I-M-10), exercised directly
rather than through the HTTP API: the default dev/test stack runs
STORAGE_BACKEND=s3 against the bundled S3-compatible storage service, so
nothing else in the suite ever instantiates the local filesystem backend."""

import io

import pytest

from app.storage_backends.local import LocalFileStorageBackend


def test_save_read_delete_round_trip(tmp_path):
    backend = LocalFileStorageBackend(str(tmp_path))
    backend.save("org/some-key.txt", b"hello world")

    assert backend.read("org/some-key.txt") == b"hello world"

    backend.delete("org/some-key.txt")
    with pytest.raises(FileNotFoundError):
        backend.read("org/some-key.txt")


def test_read_missing_key_raises_file_not_found(tmp_path):
    backend = LocalFileStorageBackend(str(tmp_path))
    with pytest.raises(FileNotFoundError):
        backend.read("does/not/exist.txt")


def test_delete_missing_key_is_a_no_op(tmp_path):
    backend = LocalFileStorageBackend(str(tmp_path))
    backend.delete("never-existed.txt")  # must not raise


def test_nested_keys_create_parent_directories(tmp_path):
    backend = LocalFileStorageBackend(str(tmp_path))
    backend.save("a/b/c/deep.txt", b"data")
    assert backend.read("a/b/c/deep.txt") == b"data"


@pytest.mark.parametrize("key", ["", "/etc/passwd", "../../etc/passwd", "org/../../x", "org//x", "./x", "org\\x"])
def test_a_key_that_is_not_a_plain_relative_path_is_rejected(tmp_path, key):
    """Every operation refuses the key, and neither write leaves a file behind."""
    backend = LocalFileStorageBackend(str(tmp_path / "store"))
    for operation in (
        lambda: backend.save(key, b"malicious"),
        lambda: backend.save_file(key, io.BytesIO(b"malicious")),
        lambda: backend.read(key),
        lambda: backend.stream(key),
        lambda: backend.delete(key),
    ):
        with pytest.raises(ValueError):
            operation()
    assert [path for path in tmp_path.rglob("*") if path.is_file()] == []


def test_a_link_that_leads_out_of_the_store_is_rejected(tmp_path):
    """The resolved path decides, and a sibling folder that begins with the store's name is outside it."""
    outside = tmp_path / "store-other"
    outside.mkdir()
    backend = LocalFileStorageBackend(str(tmp_path / "store"))
    (tmp_path / "store" / "org").symlink_to(outside)
    with pytest.raises(ValueError):
        backend.save("org/x.txt", b"malicious")
    with pytest.raises(ValueError):
        backend.save_file("org/x.txt", io.BytesIO(b"malicious"))
    with pytest.raises(ValueError):
        backend.read("org/x.txt")
    assert list(outside.iterdir()) == []


def test_an_open_file_is_stored_from_its_start(tmp_path):
    """`save_file` copies the whole file wherever its position was, and `stream` returns it."""
    backend = LocalFileStorageBackend(str(tmp_path))
    source = io.BytesIO(b"hello world")
    source.read(5)
    backend.save_file("org/x.txt", source)
    assert b"".join(backend.stream("org/x.txt")) == b"hello world"


def test_disk_usage_percent_is_a_sane_percentage(tmp_path):
    backend = LocalFileStorageBackend(str(tmp_path))
    usage = backend.disk_usage_percent()
    assert 0.0 <= usage <= 100.0
