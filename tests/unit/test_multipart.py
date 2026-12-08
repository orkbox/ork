import io

import pytest

import multipart


def _body(boundary, parts):
    out = b""
    for name, filename, data in parts:
        disp = f'form-data; name="{name}"' + (f'; filename="{filename}"' if filename else "")
        out += f"--{boundary}\r\nContent-Disposition: {disp}\r\n\r\n".encode() + data + b"\r\n"
    return out + f"--{boundary}--\r\n".encode()


def test_boundary_of():
    assert multipart.boundary_of('multipart/form-data; boundary="abc"') == b"abc"
    assert multipart.boundary_of("multipart/form-data; boundary=xyz") == b"xyz"
    with pytest.raises(multipart.MultipartError):
        multipart.boundary_of("multipart/form-data")


def test_fields_and_files(tmp_path):
    payload = b"line1\r\n--not-the-boundary\r\nline3"
    body = _body("BND", [("path", None, b"docs"), ("file", "a.txt", payload)])
    parts = list(multipart.read_parts(io.BytesIO(body), "multipart/form-data; boundary=BND", len(body), tmp_path))
    by = {p.name: p for p in parts}
    assert by["path"].value == b"docs" and by["path"].filename in (None, "")
    assert by["file"].filename == "a.txt"
    with open(by["file"].path, "rb") as f:
        assert f.read() == payload


def test_missing_delimiter(tmp_path):
    body = b"no delimiter here"
    with pytest.raises(multipart.MultipartError):
        list(multipart.read_parts(io.BytesIO(body), "multipart/form-data; boundary=BND", len(body), tmp_path))
