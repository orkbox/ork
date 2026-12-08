"""Safe file operations in folders that another user controls (project folders, pool seat folders).

A chat (or a pool seat) can replace any folder or file inside its project with a symlink, a FIFO or
a hard link at any moment, also between Ork's check and Ork's write. Path-based code (`Path.mkdir`,
`os.replace(path, …)`, `open(path)`) follows those links and would write wherever the link points,
with Ork's rights. Everything here works on directory file descriptors instead:

- the trusted base folder (UPLOAD_DIR, SEATS_DIR, ORK_HOME/…) is opened by path; every component
  below it is opened with ``openat(…, O_NOFOLLOW | O_DIRECTORY)``: a symlink anywhere fails;
- files are created with ``O_CREAT | O_EXCL | O_NOFOLLOW`` (never through an existing entry) and
  replaced by an atomic ``rename`` inside the opened folder (a rename replaces a symlink entry, it
  never follows it);
- files are opened with ``O_NONBLOCK`` (a FIFO cannot hang Ork) and must be regular files with a
  single link (a hard link to one of Ork's own files is refused).

Errors are OSError (``SafeFsError`` for refused entries).
"""
import os
import secrets
import stat
from pathlib import Path

NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_UMASK = os.umask(0o022)     # the process umask (read once; files get mode & ~umask)
os.umask(_UMASK)
DIRFLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | NOFOLLOW | getattr(os, "O_CLOEXEC", 0)


class SafeFsError(OSError):
    pass


def _check_name(name):
    if not isinstance(name, str) or not name or name in (".", "..") or "/" in name or "\0" in name:
        raise SafeFsError(f"invalid file name: {name!r}")
    return name


def split(rel):
    """'a/b/c' -> ['a', 'b', 'c'] (no empty, '.' or '..' components)."""
    parts = [p for p in str(rel).replace("\\", "/").split("/") if p not in ("", ".")]
    for p in parts:
        _check_name(p)
    return parts


def open_base(path):
    """Open a trusted folder (Ork's own path, e.g. UPLOAD_DIR) by path."""
    return os.open(str(path), os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_CLOEXEC", 0))


def open_dir(dirfd, parts, create=False, mode=0o2775):
    """Open dirfd/<parts…> without following any symlink; with create, missing folders are made.
    Returns a new fd (the caller closes it); dirfd stays open."""
    fd = os.dup(dirfd)
    try:
        for p in parts:
            _check_name(p)
            try:
                nfd = os.open(p, DIRFLAGS, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(p, mode & 0o777, dir_fd=fd)
                except FileExistsError:
                    pass
                nfd = os.open(p, DIRFLAGS, dir_fd=fd)
                if mode & 0o7000:
                    try:
                        os.chmod(nfd, mode)
                    except OSError:
                        pass
            except OSError as e:
                if e.errno in (40, 20):      # ELOOP (a symlink), ENOTDIR
                    raise SafeFsError(f"{p}: not a folder (symlinks are not followed)") from None
                raise
            os.close(fd)
            fd = nfd
        return fd
    except BaseException:
        os.close(fd)
        raise


def open_project(base, slug, parts=(), create=False, mode=0o2775):
    """fd of <base>/<slug>/<parts…>: base trusted, the rest opened without following symlinks."""
    b = open_base(base)
    try:
        return open_dir(b, [slug, *parts], create=create, mode=mode)
    finally:
        os.close(b)


def _check_regular(fd, name):
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        raise SafeFsError(f"{name}: not a regular file")
    if st.st_nlink != 1:
        raise SafeFsError(f"{name}: has other hard links")
    return st


def write_new(dirfd, name, data, mode=0o640):
    """Create dirfd/name (it must not exist) and write data (bytes or str)."""
    _check_name(name)
    if isinstance(data, str):
        data = data.encode("utf-8")
    mode = mode & 0o666 & ~_UMASK
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | NOFOLLOW | getattr(os, "O_CLOEXEC", 0),
                 mode, dir_fd=dirfd)
    try:
        os.fchmod(fd, mode)
        view = memoryview(data)
        while view:
            n = os.write(fd, view)
            view = view[n:]
    except BaseException:
        os.close(fd)
        try:
            os.unlink(name, dir_fd=dirfd)
        except OSError:
            pass
        raise
    os.close(fd)


def write_replace(dirfd, name, data, mode=0o640):
    """Write dirfd/name atomically: a new temp file then a rename over the old entry (whatever it is:
    a symlink entry is replaced, never followed). A folder of that name is refused."""
    _check_name(name)
    try:
        st = os.stat(name, dir_fd=dirfd, follow_symlinks=False)
        if stat.S_ISDIR(st.st_mode):
            raise SafeFsError(f"{name}: is a folder")
    except FileNotFoundError:
        pass
    tmp = f".{name[:60]}.ork-{secrets.token_hex(4)}"
    write_new(dirfd, tmp, data, mode)
    try:
        os.rename(tmp, name, src_dir_fd=dirfd, dst_dir_fd=dirfd)
    except BaseException:
        try:
            os.unlink(tmp, dir_fd=dirfd)
        except OSError:
            pass
        raise


def append(dirfd, name, data, mode=0o640):
    """Append to dirfd/name (created when missing): regular file with one link only."""
    _check_name(name)
    if isinstance(data, str):
        data = data.encode("utf-8")
    fd = os.open(name, os.O_WRONLY | os.O_APPEND | os.O_CREAT | NOFOLLOW | os.O_NONBLOCK
                 | getattr(os, "O_CLOEXEC", 0), mode & 0o666, dir_fd=dirfd)
    try:
        _check_regular(fd, name)
        os.write(fd, data)
    finally:
        os.close(fd)


def open_read(dirfd, name):
    """fd of an existing regular file dirfd/name (not a symlink, FIFO or hard link)."""
    _check_name(name)
    fd = os.open(name, os.O_RDONLY | NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0), dir_fd=dirfd)
    try:
        _check_regular(fd, name)
        os.set_blocking(fd, True)
        return fd
    except BaseException:
        os.close(fd)
        raise


def read(dirfd, name, max_bytes):
    """Content of dirfd/name, at most max_bytes (SafeFsError when larger)."""
    fd = open_read(dirfd, name)
    try:
        chunks, n = [], 0
        while True:
            b = os.read(fd, 1 << 20)
            if not b:
                break
            n += len(b)
            if n > max_bytes:
                raise SafeFsError(f"{name}: larger than {max_bytes} bytes")
            chunks.append(b)
        return b"".join(chunks)
    finally:
        os.close(fd)


def list_files(dirfd):
    """[(name, size)] of the regular files directly in dirfd (no symlinks, no dot files)."""
    out = []
    with os.scandir(dirfd) as it:
        for e in it:
            if e.name.startswith("."):
                continue
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode):
                out.append((e.name, st.st_size))
    return sorted(out)


def rename(src_dirfd, src, dst_dirfd, dst):
    _check_name(src)
    _check_name(dst)
    os.rename(src, dst, src_dir_fd=src_dirfd, dst_dir_fd=dst_dirfd)


def unlink(dirfd, name):
    _check_name(name)
    os.unlink(name, dir_fd=dirfd)


def exists(dirfd, name):
    try:
        os.stat(_check_name(name), dir_fd=dirfd, follow_symlinks=False)
        return True
    except FileNotFoundError:
        return False


class Dir:
    """`with safefs.Dir(base, "slug", "pool-inbox", "abc", create=True) as d:` -> d.fd"""

    def __init__(self, base, *parts, create=False, mode=0o2775):
        self.base, self.parts, self.create, self.mode = Path(base), [str(p) for p in parts], create, mode
        self.fd = None

    def __enter__(self):
        b = open_base(self.base)
        try:
            self.fd = open_dir(b, self.parts, create=self.create, mode=self.mode)
        finally:
            os.close(b)
        return self

    def __exit__(self, *exc):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        return False


def write_path(base, rel, data, mode=0o640, create_dirs=True, dir_mode=0o2775, how="replace"):
    """Write <base>/<rel> safely; how = replace | new | append."""
    parts = split(rel)
    if not parts:
        raise SafeFsError("empty path")
    with Dir(base, *parts[:-1], create=create_dirs, mode=dir_mode) as d:
        if how == "new":
            write_new(d.fd, parts[-1], data, mode)
        elif how == "append":
            append(d.fd, parts[-1], data, mode)
        else:
            write_replace(d.fd, parts[-1], data, mode)
