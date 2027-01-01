# mac-battery-widget

Feeds a Claude Home Screen widget with an hourly battery check from this Mac:
current battery %, percentage points used since the last check, and the top 3 apps
plus Other as shares of the hour's energy use.

## How it works

```mermaid
flowchart LR
  A[launch agent<br/>com.joe.battery.sampler] -->|top, ps, pmset every ~55 s| B[hourly check]
  B -->|gh api| C[battery.json on the feed branch]
  C -->|raw.githubusercontent.com| D[Claude widget]
```

| Piece | Where | Job |
| --- | --- | --- |
| `battery_widget/probes.py` | Mac | Runs `pmset`, `top`, `ps`; pure parsers |
| `battery_widget/ledger.py` | Mac | Accumulates energy per app, builds the hourly check |
| `battery_widget/publish.py` | Mac | Pushes `battery.json` to the `feed` branch with `gh` |
| `battery_widget/sampler.py` | Mac | The loop the launch agent runs |
| `config.yaml` | Mac | All settings |
| `state/` | Mac, not in git | `state.json`, `history.jsonl`, `sampler.log` |
| Claude widget | Claude app | Polls the feed file and draws it |

## Notes

- **The feed is public.** The widget cannot hold a token, so anyone with the URL can read
  the battery % and top app names.
- Shares come from the macOS energy-impact estimate (`top -stats power`). It does not
  directly measure display brightness or GPU draw.
- A pause of 10+ minutes (sleep, shutdown) ends the window early. Battery lost while
  asleep is not attributed to any app.
- No third-party Python packages. Runs on the system `/usr/bin/python3`.

## Commands

```bash
# install or reinstall the agent
./launchd/install.sh

# restart after editing config.yaml
launchctl kickstart -k gui/$(id -u)/com.joe.battery.sampler

# stop and remove
launchctl bootout gui/$(id -u)/com.joe.battery.sampler
rm ~/Library/LaunchAgents/com.joe.battery.sampler.plist

# watch it work
tail -f state/sampler.log

# tests
python3 -m unittest discover -s tests
```

## Feed format (`battery.json`)

```json
{
  "at": "2027-01-01T15:00:04Z",
  "start": "2027-01-01T14:00:02Z",
  "battery_pct": 78,
  "on_ac": false,
  "used_pct": 7,
  "ac_fraction": 0.0,
  "sampled_min": 58,
  "partial": false,
  "items": [
    {"name": "Google Chrome", "share": 38},
    {"name": "Zoom", "share": 24},
    {"name": "Slack", "share": 11},
    {"name": "Other", "share": 27}
  ],
  "history": [{"at": "2027-01-01T14:00:02Z", "used": 5}, {"at": "2027-01-01T15:00:04Z", "used": 7}]
}
```

`used_pct` is negative when the battery gained charge. `partial` is true for the
"so far" reading pushed right after the agent starts. `history` holds the last 12 checks,
oldest first.
