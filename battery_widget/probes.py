"""Reads the Mac: battery level (pmset) and per-app energy impact (top + ps). Parsers are pure."""
import re
import subprocess

PMSET = "/usr/bin/pmset"
TOP = "/usr/bin/top"
PS = "/bin/ps"

_TOP_ROW = re.compile(r"^\s*(\d+)[*+\-]?\s+(\d+(?:\.\d+)?)\s+(.*\S)\s*$")
_PS_ROW = re.compile(r"^\s*(\d+)\s+(.*\S)\s*$")


def parse_battery(text):
    """`pmset -g batt` -> {pct, on_ac, state} or None. pct is the menu bar figure."""
    pct = re.search(r"(\d{1,3})%", text)
    if not pct:
        return None
    source = re.search(r"drawing from '([^']+)'", text, re.I)
    state = re.search(r"\d{1,3}%;\s*([^;]+);", text)
    on_ac = bool(source and re.search(r"\bAC\b", source.group(1), re.I))
    return {
        "pct": int(pct.group(1)),
        "on_ac": on_ac,
        "state": state.group(1).strip().lower() if state else ("ac attached" if on_ac else "discharging"),
    }


def parse_top(text):
    """Rows of the LAST sample of `top -l 2 -stats pid,power,command`; the first has no interval."""
    lines = re.split(r"\r\n|\n|\r", text)
    header = -1
    for i, line in enumerate(lines):
        if re.match(r"^\s*PID\s+POWER\s+COMMAND", line):
            header = i
    if header < 0:
        return []
    rows = []
    for line in lines[header + 1:]:
        match = _TOP_ROW.match(line)
        if not match:
            break
        rows.append({"pid": int(match.group(1)), "power": float(match.group(2)), "command": match.group(3)})
    return [row for row in rows if row["power"] > 0]


def parse_ps(text):
    """`ps -o pid=,comm= -p ...` -> {pid: full executable path}."""
    paths = {}
    for line in re.split(r"\r\n|\n|\r", text):
        match = _PS_ROW.match(line)
        if match:
            paths[int(match.group(1))] = match.group(2)
    return paths


def app_name(path, fallback=""):
    """The app a process belongs to: its outermost .app bundle, else the executable's name."""
    if not path:
        return fallback.strip() or "Unknown"
    parts = [part for part in path.split("/") if part]
    for part in parts:
        if part.lower().endswith(".app"):
            return part[:-4]
    return parts[-1] if parts else (fallback.strip() or "Unknown")


def usage_by_app(rows, paths, aliases=None):
    """Rolls process rows up to apps, applying aliases: {"Google Chrome": 41.2, ...}."""
    aliases = aliases or {}
    usage = {}
    for row in rows:
        raw = app_name(paths.get(row["pid"]), row["command"])
        name = aliases.get(raw, raw)
        usage[name] = usage.get(name, 0.0) + row["power"]
    return usage


def _run(args, timeout):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)


def read_battery():
    battery = parse_battery(_run([PMSET, "-g", "batt"], 15).stdout)
    if battery is None:
        raise RuntimeError("pmset reported no battery")
    return battery


def sample_usage(cfg):
    """Blocks for one sampling interval, then returns average energy impact per app."""
    seconds = cfg["sampling"]["interval_seconds"]
    count = cfg["sampling"]["top_processes"]
    top = _run([TOP, "-l", "2", "-s", str(seconds), "-n", str(count), "-o", "power",
                "-stats", "pid,power,command"], seconds + 45)
    rows = parse_top(top.stdout)
    if not rows and top.returncode:
        raise RuntimeError("top exited %s: %s" % (top.returncode, top.stderr[:120]))
    paths = {}
    if rows:
        pids = ",".join(str(row["pid"]) for row in rows)
        paths = parse_ps(_run([PS, "-o", "pid=,comm=", "-p", pids], 15).stdout)
    return usage_by_app(rows, paths, cfg["aliases"])
