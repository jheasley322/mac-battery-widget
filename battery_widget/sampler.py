"""The long-running loop: sample, total each hour, publish. Run with: python3 -m battery_widget.sampler"""
import json
import sys
import time

from . import ledger, probes, publish
from .config import load_config, storage_dir


HISTORY_SHOWN = 12  # hourly bars the widget has room for


def log(message):
    print("%s  %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), message), flush=True)


def now_ms():
    return int(time.time() * 1000)


class Store:
    """state.json (the running window) and history.jsonl (one line per check)."""

    def __init__(self, folder):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)

    def load(self):
        try:
            state = json.loads((self.folder / "state.json").read_text())
            return state if state.get("version") == 1 else None
        except (OSError, ValueError):
            return None

    def save(self, state):
        tmp = self.folder / "state.json.tmp"
        tmp.write_text(json.dumps(state))
        tmp.replace(self.folder / "state.json")

    def append_history(self, check):
        with open(self.folder / "history.jsonl", "a") as handle:
            handle.write(json.dumps(check) + "\n")

    def recent_history(self, count):
        """The last `count` checks, oldest first."""
        try:
            lines = (self.folder / "history.jsonl").read_text().splitlines()[-count:]
            return [json.loads(line) for line in lines if line.strip()]
        except (OSError, ValueError):
            return []


def close_window(state, store, cfg, end_ms, end_pct, battery, min_seconds=1):
    """Ends the window as a check when it holds readings, and queues it for publishing."""
    win = state.get("window")
    if not win or win["sampled_s"] < min_seconds:
        return False
    check = ledger.summarize(win, end_ms, end_pct, cfg["report"]["top_n"])
    state["report"] = check
    store.append_history(check)
    state["pending"] = publish.build_feed(check, battery, history=store.recent_history(HISTORY_SHOWN))
    top = ", ".join("%s %s%%" % (item["name"], item["share"]) for item in check["items"])
    log("check: used %s%% (%s)" % (check["used_pct"], top))
    return True


def flush(state, cfg):
    """Pushes the queued feed; on failure it stays queued for the next reading."""
    if not state.get("pending") or not cfg["publish"]["enabled"]:
        return
    try:
        publish.push_feed(cfg, state["pending"])
        log("published %s" % state["pending"]["at"])
        state["pending"] = None
    except Exception as error:  # offline, gh not signed in, etc.
        log("publish failed, will retry: %s" % error)


def tick(state, store, cfg, first):
    report_cfg = cfg["report"]
    gap_ms = report_cfg["sleep_gap_minutes"] * 60000
    min_s = report_cfg["min_window_minutes"] * 60
    battery = probes.read_battery()
    now = now_ms()
    if state.get("window") and state.get("last_ms") and now - state["last_ms"] > gap_ms:
        close_window(state, store, cfg, state["last_ms"], state.get("last_pct", battery["pct"]), battery, min_s)
        state["window"] = None
    if not state.get("window"):
        state["window"] = ledger.new_window(now, battery["pct"])

    started = now_ms()
    usage = probes.sample_usage(cfg)
    elapsed = now_ms() - started
    battery = probes.read_battery()
    now = now_ms()
    seconds = cfg["sampling"]["interval_seconds"]

    if elapsed > seconds * 1000 + gap_ms:
        # The Mac slept through this reading: end the window where it stood and start over.
        close_window(state, store, cfg, started, state.get("last_pct", battery["pct"]), battery, min_s)
        state["window"] = ledger.new_window(now, battery["pct"])
    else:
        ledger.add_sample(state["window"], usage, seconds, battery["on_ac"])
        if now >= ledger.boundary_for(state["window"], report_cfg):
            close_window(state, store, cfg, now, battery["pct"], battery)
            state["window"] = ledger.new_window(now, battery["pct"])
        elif first and cfg["publish"]["publish_on_start"] and not state.get("pending"):
            so_far = ledger.summarize(state["window"], now, battery["pct"], report_cfg["top_n"])
            state["pending"] = publish.build_feed(so_far, battery, partial=True,
                                                  history=store.recent_history(HISTORY_SHOWN))
    state["last_ms"] = now
    state["last_pct"] = battery["pct"]
    flush(state, cfg)
    store.save(state)


def main():
    cfg = load_config()
    store = Store(storage_dir(cfg))
    state = store.load() or {"version": 1, "window": None, "report": None, "pending": None}
    log("sampler started; feed %s@%s" % (cfg["publish"]["repo"], cfg["publish"]["branch"]))
    first = True
    while True:
        try:
            tick(state, store, cfg, first)
            first = False
        except Exception as error:
            log("reading failed, retrying in 30 s: %s" % error)
            time.sleep(30)


if __name__ == "__main__":
    sys.exit(main())
