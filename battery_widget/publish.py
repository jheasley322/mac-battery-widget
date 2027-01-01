"""Builds the widget's feed file and pushes it to GitHub with the gh CLI (uses your gh login)."""
import base64
import json
import subprocess
from datetime import datetime, timezone


def _iso(ms):
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_feed(check, battery, partial=False, history=()):
    """The JSON the widget reads. Keep keys stable: widget.js depends on them.

    history: earlier checks, oldest first; the widget draws them as hourly bars.
    """
    return {
        "at": _iso(check["end_ms"]),
        "start": _iso(check["start_ms"]),
        "battery_pct": battery["pct"],
        "on_ac": bool(battery["on_ac"]),
        "used_pct": check["used_pct"],
        "ac_fraction": check["ac_fraction"],
        "sampled_min": round(check["sampled_s"] / 60),
        "partial": bool(partial),
        "items": [{"name": item["name"][:40], "share": item["share"]} for item in check["items"]],
        "history": [{"at": _iso(past["end_ms"]), "used": past["used_pct"]} for past in history],
    }


def _gh(cfg, args, payload=None):
    return subprocess.run([cfg["publish"]["gh_path"], "api"] + args, capture_output=True, text=True,
                          timeout=45, input=json.dumps(payload) if payload is not None else None)


def _ensure_branch(cfg):
    repo, branch = cfg["publish"]["repo"], cfg["publish"]["branch"]
    if _gh(cfg, ["repos/%s/branches/%s" % (repo, branch)]).returncode == 0:
        return
    info = _gh(cfg, ["repos/%s" % repo])
    if info.returncode:
        raise RuntimeError("cannot read repo %s: %s" % (repo, info.stderr.strip()[:160]))
    default = json.loads(info.stdout)["default_branch"]
    head = json.loads(_gh(cfg, ["repos/%s/git/ref/heads/%s" % (repo, default)]).stdout)["object"]["sha"]
    made = _gh(cfg, ["-X", "POST", "repos/%s/git/refs" % repo, "--input", "-"],
               {"ref": "refs/heads/%s" % branch, "sha": head})
    if made.returncode:
        raise RuntimeError("cannot create branch %s: %s" % (branch, made.stderr.strip()[:160]))


def push_feed(cfg, feed):
    """Creates or updates the feed file on the feed branch. Raises on failure so the caller retries."""
    pub = cfg["publish"]
    _ensure_branch(cfg)
    target = "repos/%s/contents/%s" % (pub["repo"], pub["path"])
    current = _gh(cfg, ["%s?ref=%s" % (target, pub["branch"])])
    payload = {
        "message": "battery check %s" % feed["at"],
        "branch": pub["branch"],
        "content": base64.b64encode((json.dumps(feed, indent=1) + "\n").encode()).decode(),
    }
    if current.returncode == 0:
        payload["sha"] = json.loads(current.stdout)["sha"]
    result = _gh(cfg, ["-X", "PUT", target, "--input", "-"], payload)
    if result.returncode:
        raise RuntimeError("push failed: %s" % result.stderr.strip()[:200])
