import os

import pytest

import safefs


def test_split_drops_empty_and_dot():
    assert safefs.split("a//b/./c") == ["a", "b", "c"]
    assert safefs.split("a\\b") == ["a", "b"]


@pytest.mark.parametrize("bad", ["../x", "a/../b", "..", "a/\0b"])
def test_split_refuses_parent_and_nul(bad):
    with pytest.raises(safefs.SafeFsError):
        safefs.split(bad)


def test_write_and_read_roundtrip(tmp_path):
    safefs.write_path(tmp_path, "d1/d2/f.txt", b"hello")
    assert (tmp_path / "d1" / "d2" / "f.txt").read_bytes() == b"hello"
    with safefs.Dir(tmp_path, "d1", "d2") as d:
        assert safefs.read(d.fd, "f.txt", 100) == b"hello"
        with pytest.raises(safefs.SafeFsError):
            safefs.read(d.fd, "f.txt", 2)          # larger than max_bytes


def test_symlinked_folder_is_refused(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    base = tmp_path / "base"
    base.mkdir()
    os.symlink(outside, base / "link")
    with pytest.raises(OSError):
        safefs.write_path(base, "link/f.txt", b"x")
    assert not (outside / "f.txt").exists()


def test_replace_does_not_follow_a_symlinked_file(tmp_path):
    target = tmp_path / "target.txt"
    target.write_bytes(b"keep")
    base = tmp_path / "base"
    base.mkdir()
    os.symlink(target, base / "f.txt")
    safefs.write_path(base, "f.txt", b"new")         # the rename replaces the link entry
    assert target.read_bytes() == b"keep"
    assert not (base / "f.txt").is_symlink()
    assert (base / "f.txt").read_bytes() == b"new"


def test_new_refuses_an_existing_entry(tmp_path):
    safefs.write_path(tmp_path, "f.txt", b"a")
    with pytest.raises(FileExistsError):
        safefs.write_path(tmp_path, "f.txt", b"b", how="new")


def test_read_refuses_symlink_fifo_and_hard_link(tmp_path):
    (tmp_path / "real.txt").write_bytes(b"secret")
    os.symlink(tmp_path / "real.txt", tmp_path / "sym")
    os.mkfifo(tmp_path / "fifo")
    os.link(tmp_path / "real.txt", tmp_path / "hard")
    with safefs.Dir(tmp_path) as d:
        for name in ("sym", "fifo", "hard"):
            with pytest.raises(OSError):
                safefs.read(d.fd, name, 100)
