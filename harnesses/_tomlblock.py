"""Reading the TOML blocks Ork writes into harness config files (Codex, Grok).

Python 3.11+ has tomllib. On 3.10 a small parser reads the subset Ork itself writes: table headers
`[section.name]` and `key = "string"` lines (strings escaped with \\\\ and \\"), comments and blank
lines. Anything else raises TOMLDecodeError, and the callers start the block afresh."""
try:
    import tomllib as _tomllib
except ImportError:          # Python 3.10
    _tomllib = None

if _tomllib is not None:
    TOMLDecodeError = _tomllib.TOMLDecodeError
    loads = _tomllib.loads
else:
    import re as _re

    class TOMLDecodeError(ValueError):
        pass

    _HEADER = _re.compile(r"^\[([A-Za-z0-9_-]+)\.([A-Za-z0-9_.:-]+|\"(?:[^\"\\]|\\.)*\")\]$")
    _PAIR = _re.compile(r"^([A-Za-z0-9_-]+)\s*=\s*\"((?:[^\"\\]|\\.)*)\"$")

    def _unq(s):
        out, i = [], 0
        while i < len(s):
            if s[i] == "\\" and i + 1 < len(s) and s[i + 1] in "\\\"":
                out.append(s[i + 1]); i += 2
            else:
                out.append(s[i]); i += 1
        return "".join(out)

    def loads(text):
        data, table = {}, None
        for n, raw in enumerate(text.splitlines(), 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            h = _HEADER.match(line)
            if h:
                name = h.group(2)
                name = _unq(name[1:-1]) if name.startswith('"') else name
                table = data.setdefault(h.group(1), {}).setdefault(name, {})
                continue
            p = _PAIR.match(line)
            if p and table is not None:
                table[p.group(1)] = _unq(p.group(2))
                continue
            raise TOMLDecodeError(f"line {n}: not in the subset Ork writes: {line[:60]!r}")
        return data
