"""Settings: a small YAML reader (no third-party packages) plus defaults and clamping."""
from copy import deepcopy
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_DIR / "config.yaml"

# Safety net only; config.yaml is the source of truth.
FALLBACK = {
    "sampling": {"interval_seconds": 55, "top_processes": 40},
    "report": {"window_minutes": 60, "align_to_clock": True, "min_window_minutes": 10,
               "top_n": 3, "sleep_gap_minutes": 10},
    "publish": {"enabled": True, "repo": "", "branch": "feed", "path": "battery.json",
                "gh_path": "/opt/homebrew/bin/gh", "publish_on_start": True},
    "storage": {"dir": "state"},
    "aliases": {},
}


def _scalar(text):
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    bare = text.split(" #", 1)[0].strip()
    if bare in ("true", "false"):
        return bare == "true"
    try:
        return int(bare)
    except ValueError:
        try:
            return float(bare)
        except ValueError:
            return bare


def parse_yaml(text):
    """Reads nested maps of scalars (space indentation, # comments). Enough for config.yaml."""
    root = {}
    stack = [(-1, root)]
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line[0] in "\"'":
            end = line.find(line[0], 1)
            key, rest = line[1:end], line[end + 1:].lstrip()
            if not rest.startswith(":"):
                continue
            value = rest[1:].strip()
        else:
            key, sep, value = line.partition(":")
            if not sep:
                continue
            key, value = key.strip(), value.strip()
        indent = len(raw) - len(raw.lstrip(" "))
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        if value == "" or value.startswith("#"):
            parent[key] = {}
            stack.append((indent, parent[key]))
        else:
            parent[key] = _scalar(value)
    return root


def merge(base, over):
    out = deepcopy(base)
    for key, value in (over or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merge(out[key], value)
        else:
            out[key] = value
    return out


def _int(value, low, high, fallback):
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return fallback


def sanitize(cfg):
    """Clamp every number, so nothing odd reaches a command line."""
    c = merge(FALLBACK, cfg)
    s, r = c["sampling"], c["report"]
    s["interval_seconds"] = _int(s["interval_seconds"], 5, 300, 55)
    s["top_processes"] = _int(s["top_processes"], 5, 200, 40)
    r["window_minutes"] = _int(r["window_minutes"], 5, 1440, 60)
    r["min_window_minutes"] = _int(r["min_window_minutes"], 0, r["window_minutes"], 10)
    r["top_n"] = _int(r["top_n"], 1, 8, 3)
    r["sleep_gap_minutes"] = _int(r["sleep_gap_minutes"], 2, 240, 10)
    return c


def load_config(path=CONFIG_PATH):
    try:
        return sanitize(parse_yaml(Path(path).read_text(encoding="utf-8")))
    except OSError:
        return sanitize({})


def storage_dir(cfg):
    path = Path(str(cfg["storage"]["dir"])).expanduser()
    return path if path.is_absolute() else PROJECT_DIR / path
