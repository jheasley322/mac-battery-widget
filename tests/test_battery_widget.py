import unittest
from datetime import datetime

from battery_widget import ledger, probes, publish
from battery_widget.config import CONFIG_PATH, load_config, parse_yaml, sanitize

# Real output captured from the Mac.
BATT = "Now drawing from 'Battery Power'\n -InternalBattery-0 (id=36438115)\t85%; discharging; 3:28 remaining present: true"
TOP = "\n".join([
    "Processes: 777 total", "PID    POWER COMMAND         ", "99085  0.0   MessagesBlastDoo", "97858  9.9   junkfirstsample ",
    "Processes: 772 total, 5 running", "Disks: 632475956/4546G read", "PID    POWER COMMAND         ",
    "1509   122.9 fileproviderd   ", "797    30.6  logioptionsplus_", "1018   20.8  cloudd          ", "616    14.0  WindowServer    ",
    "1057   12.3  bird            ", "23333  2.4   Codex (Aperitif ", "23228  1.5   Codex (Aperitif)", "23180  1.5   ChatGPT         ",
    "97781  0.0   secinitd        "])
PS = "\n".join([
    "  616 /System/Library/PrivateFrameworks/SkyLight.framework/Resources/WindowServer",
    "  797 /Library/Application Support/Logitech.localized/LogiOptionsPlus/logioptionsplus_agent.app/Contents/Frameworks/logioptionsplus_updater.app/Contents/MacOS/logioptionsplus_updater",
    " 1018 /System/Library/PrivateFrameworks/CloudKitDaemon.framework/Support/cloudd",
    " 1509 /System/Library/PrivateFrameworks/FileProvider.framework/Support/fileproviderd",
    "23180 /Applications/ChatGPT.app/Contents/MacOS/ChatGPT",
    "23333 /Applications/ChatGPT.app/Contents/Frameworks/Codex Framework.framework/Versions/159.0.8154.113/Helpers/Codex (Aperitif Renderer).app/Contents/MacOS/Codex (Aperitif Renderer)"])


class ProbesTest(unittest.TestCase):
    def test_battery(self):
        self.assertEqual(probes.parse_battery(BATT), {"pct": 85, "on_ac": False, "state": "discharging"})
        ac = probes.parse_battery("Now drawing from 'AC Power'\n -InternalBattery-0 (id=1)\t100%; charged; 0:00 remaining present: true")
        self.assertEqual(ac, {"pct": 100, "on_ac": True, "state": "charged"})
        self.assertIsNone(probes.parse_battery("Now drawing from 'AC Power'"))

    def test_top_uses_last_sample(self):
        rows = probes.parse_top(TOP)
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows[0], {"pid": 1509, "power": 122.9, "command": "fileproviderd"})
        self.assertEqual(probes.parse_top(TOP.replace("\n", "\r"))[0]["pid"], 1509)

    def test_rollup_and_aliases(self):
        cfg = load_config(CONFIG_PATH)
        usage = probes.usage_by_app(probes.parse_top(TOP), probes.parse_ps(PS), cfg["aliases"])
        self.assertAlmostEqual(usage["iCloud sync"], 33.1)
        self.assertAlmostEqual(usage["ChatGPT"], 3.9)
        self.assertEqual(usage["Codex (Aperitif)"], 1.5)
        self.assertIn("Logi Options+", usage)


class ConfigTest(unittest.TestCase):
    def test_file(self):
        cfg = load_config(CONFIG_PATH)
        self.assertEqual(cfg["sampling"]["interval_seconds"], 55)
        self.assertIs(cfg["report"]["align_to_clock"], True)
        self.assertEqual(cfg["publish"]["repo"], "jheasley322/mac-battery-widget")
        self.assertEqual(cfg["publish"]["gh_path"], "/opt/homebrew/bin/gh")
        self.assertEqual(cfg["aliases"]["com.apple.WebKit.WebContent"], "Safari web pages")

    def test_clamp(self):
        self.assertEqual(sanitize({"sampling": {"interval_seconds": "5; rm -rf ~"}})["sampling"]["interval_seconds"], 55)
        self.assertEqual(parse_yaml('"a b": 1\nc:\n  d: "x # y"\n  e: false  # note\n'), {"a b": 1, "c": {"d": "x # y", "e": False}})


class LedgerTest(unittest.TestCase):
    REPORT = {"window_minutes": 60, "align_to_clock": True, "min_window_minutes": 10}

    def test_boundary(self):
        at = lambda h, m: int(datetime(2027, 1, 1, h, m).timestamp() * 1000)
        self.assertEqual(ledger.boundary_for(ledger.new_window(at(8, 20), 85), self.REPORT), at(9, 0))
        self.assertEqual(ledger.boundary_for(ledger.new_window(at(8, 53), 85), self.REPORT), at(10, 0))
        self.assertEqual(ledger.boundary_for(ledger.new_window(at(23, 30), 85), self.REPORT) - at(23, 30), 30 * 60000)
        free = dict(self.REPORT, align_to_clock=False)
        self.assertEqual(ledger.boundary_for(ledger.new_window(at(8, 53), 85), free), at(9, 53))

    def test_shares_sum_to_100(self):
        self.assertEqual(ledger.whole_shares([1, 1, 1]), [34, 33, 33])
        self.assertEqual(sum(ledger.whole_shares([50.4, 30.3, 12.2, 7.1])), 100)
        self.assertEqual(ledger.whole_shares([0, 0]), [0, 0])

    def test_check_and_feed(self):
        win = ledger.new_window(1000, 85)
        for i in range(60):
            ledger.add_sample(win, {"A": 50, "B": 30, "C": 12, "D": 5, "E": 3}, 55, i < 6)
        check = ledger.summarize(win, 3601000, 78, 3)
        self.assertEqual(check["used_pct"], 7)
        self.assertEqual([item["share"] for item in check["items"]], [50, 30, 12, 8])
        self.assertTrue(check["items"][3]["other"])
        self.assertEqual(check["ac_fraction"], 0.1)
        feed = publish.build_feed(check, {"pct": 78, "on_ac": False})
        self.assertEqual(feed["at"], "1970-01-01T01:00:01Z")
        self.assertEqual(feed["sampled_min"], 55)
        self.assertEqual(feed["items"][3], {"name": "Other", "share": 8})
        self.assertEqual(feed["history"], [])
        with_past = publish.build_feed(check, {"pct": 78, "on_ac": False}, history=[check])
        self.assertEqual(with_past["history"], [{"at": "1970-01-01T01:00:01Z", "used": 7}])
        self.assertEqual(ledger.summarize(ledger.new_window(0, 50), 10, 50)["items"], [])


if __name__ == "__main__":
    unittest.main()
