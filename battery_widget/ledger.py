"""Hourly bookkeeping: a window collects energy per app, then is summarized into a check."""
from datetime import datetime


def new_window(now_ms, pct):
    return {"start_ms": now_ms, "start_pct": pct, "energy": {}, "sampled_s": 0, "ac_s": 0, "samples": 0}


def add_sample(win, usage, seconds, on_ac):
    """Adds one reading. usage is average energy impact per app over `seconds`."""
    for name, power in usage.items():
        win["energy"][name] = win["energy"].get(name, 0.0) + power * seconds
    win["sampled_s"] += seconds
    if on_ac:
        win["ac_s"] += seconds
    win["samples"] += 1
    return win


def boundary_for(win, report):
    """When the window is due for its check, in ms."""
    span = report["window_minutes"] * 60000
    start = win["start_ms"]
    if not report["align_to_clock"]:
        return start + span
    local = datetime.fromtimestamp(start / 1000)
    midnight = int(local.replace(hour=0, minute=0, second=0, microsecond=0).timestamp() * 1000)
    due = midnight + ((start - midnight) // span + 1) * span
    if due - start < report["min_window_minutes"] * 60000:
        due += span
    return due


def whole_shares(values):
    """Whole-number shares that add up to exactly 100 (largest remainder)."""
    total = sum(values)
    if total <= 0:
        return [0 for _ in values]
    exact = [value / total * 100 for value in values]
    shares = [int(value) for value in exact]
    order = sorted(range(len(values)), key=lambda i: exact[i] - shares[i], reverse=True)
    for i in order[: 100 - sum(shares)]:
        shares[i] += 1
    return shares


def summarize(win, end_ms, end_pct, top_n=3):
    """A check: battery used plus the top apps and Other, as shares of energy."""
    ranked = sorted(win["energy"].items(), key=lambda item: item[1], reverse=True)
    top = ranked[:top_n]
    rest = sum(value for _, value in ranked[top_n:])
    shares = whole_shares([value for _, value in top] + [rest])
    items = [{"name": name, "share": shares[i]} for i, (name, _) in enumerate(top)]
    if len(ranked) > top_n:
        items.append({"name": "Other", "share": shares[len(top)], "other": True})
    return {
        "start_ms": win["start_ms"],
        "end_ms": end_ms,
        "start_pct": win["start_pct"],
        "end_pct": end_pct,
        "used_pct": win["start_pct"] - end_pct,
        "sampled_s": win["sampled_s"],
        "ac_fraction": round(win["ac_s"] / win["sampled_s"], 3) if win["sampled_s"] else 0,
        "items": items if ranked else [],
    }
