"""Streaming reader for multipart/form-data request bodies (file uploads).

Python 3.13 removed the cgi module; this replaces cgi.FieldStorage for Ork's upload endpoint.
Each file part is written to a temporary file in the destination folder while it is read, so
large uploads never sit in memory.

    for part in read_parts(rfile, content_type, content_length, tmp_dir):
        part.name, part.filename, part.path   # path: temporary file (None for plain fields)
        part.value                            # bytes of a plain (non-file) field
"""
import os
import re
import tempfile

CHUNK = 1 << 16
MAX_HEADER = 16 * 1024
MAX_FIELD = 1 << 20          # plain fields are small; files have no limit here


class MultipartError(ValueError):
    pass


class Part:
    def __init__(self, name, filename, path=None, value=b""):
        self.name, self.filename, self.path, self.value = name, filename, path, value


def boundary_of(content_type):
    m = re.search(r'boundary="?([^";]+)"?', content_type or "")
    if not m:
        raise MultipartError("missing multipart boundary")
    return m.group(1).encode("latin-1")


def _disposition(headers):
    """name and filename from a Content-Disposition header (filename* is honoured)."""
    disp = headers.get("content-disposition", "")
    name = re.search(r'\bname="([^"]*)"', disp)
    fname = re.search(r'\bfilename\*=UTF-8\'\'([^;]+)', disp, re.I)
    if fname:
        from urllib.parse import unquote
        filename = unquote(fname.group(1))
    else:
        f2 = re.search(r'\bfilename="([^"]*)"', disp)
        filename = f2.group(1) if f2 else None
    return (name.group(1) if name else ""), filename


class _Reader:
    """Reads at most `length` bytes from `fp`, with a push-back buffer."""

    def __init__(self, fp, length):
        self.fp, self.left, self.buf = fp, length, b""

    def fill(self, n=CHUNK):
        if self.left > 0:
            data = self.fp.read(min(n, self.left))
            if not data:
                raise MultipartError("request body ended early")
            self.left -= len(data)
            self.buf += data
            return True
        return False


def read_parts(fp, content_type, content_length, tmp_dir):
    """Yield the parts of the body; file parts are already on disk when yielded."""
    delim = b"--" + boundary_of(content_type)
    r = _Reader(fp, int(content_length or 0))
    # preamble up to the first delimiter
    while delim not in r.buf:
        if not r.fill():
            raise MultipartError("no multipart delimiter found")
    r.buf = r.buf[r.buf.index(delim) + len(delim):]
    sep = b"\r\n" + delim
    while True:
        while len(r.buf) < 2 and r.fill():
            pass
        if r.buf.startswith(b"--"):          # closing delimiter
            return
        if not r.buf.startswith(b"\r\n"):
            raise MultipartError("malformed multipart body")
        r.buf = r.buf[2:]
        while b"\r\n\r\n" not in r.buf:
            if len(r.buf) > MAX_HEADER or not r.fill():
                raise MultipartError("malformed part headers")
        raw, r.buf = r.buf.split(b"\r\n\r\n", 1)
        headers = {}
        for line in raw.decode("utf-8", "replace").split("\r\n"):
            k, _, v = line.partition(":")
            headers[k.strip().lower()] = v.strip()
        name, filename = _disposition(headers)
        out, path, value = None, None, b""
        if filename is not None:
            fd, path = tempfile.mkstemp(prefix=".upload-", dir=tmp_dir)
            out = os.fdopen(fd, "wb")
        try:
            while True:
                i = r.buf.find(sep)
                if i >= 0:
                    data, r.buf = r.buf[:i], r.buf[i + len(sep):]
                    if out:
                        out.write(data)
                    else:
                        value += data
                    break
                # keep a tail that could be the start of the separator
                keep = len(sep) - 1
                if len(r.buf) > keep:
                    data, r.buf = r.buf[:-keep], r.buf[-keep:]
                    if out:
                        out.write(data)
                    else:
                        value += data
                        if len(value) > MAX_FIELD:
                            raise MultipartError("form field too large")
                if not r.fill():
                    raise MultipartError("unterminated multipart part")
        except BaseException:
            if out:
                out.close()
                os.unlink(path)
            raise
        if out:
            out.close()
        yield Part(name, filename, path, value)
