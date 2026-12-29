# HFProp

A live HF propagation display for the shack: which bands are open, to where, which way to beam, and what may open next. It is an independent companion to [ContestProp](https://contestprop.m0cke.co.uk) and contains no contest features.

## Try it

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
HFPROP_DEMO=1 python -m uvicorn app.main:app --port 8776     # invented data, with a banner
python -m tests.replay --port 8776                           # a recorded real snapshot
python -m pytest -q tests
```

Open <http://127.0.0.1:8776>.

## Install on the VPS

```bash
sudo ./deploy/preflight.sh     # read-only check: ports, Python, ContestProp API
sudo ./deploy/install.sh
```

This installs to `/opt/hfprop` as `hfprop.service`, running as the unprivileged user `hfprop` on `127.0.0.1:8776`. It does not change ContestProp or Caddy. To look at it before it is public:

```bash
ssh -L 8776:127.0.0.1:8776 your-vps      # then open http://127.0.0.1:8776
```

When you are happy, add `deploy/Caddyfile.example` to Caddy.

| Task | Command |
| --- | --- |
| Upgrade | `git pull && sudo ./deploy/install.sh` (backs up first, restores itself on failure) |
| Back up | `sudo ./deploy/backup.sh` (keeps five in `/var/backups/hfprop`) |
| Roll back | `sudo ./deploy/rollback.sh [archive] [--with-data]` |
| Health | `./deploy/healthcheck.sh`, `systemctl status hfprop`, `journalctl -u hfprop -n 50` |
| Feed state | `curl -s 127.0.0.1:8776/api/data-status \| python3 -m json.tool` |
| Memory | `systemctl show hfprop -p MemoryCurrent` |
| Remove | `sudo ./deploy/uninstall.sh` |

Settings are in `/opt/hfprop/.env`; `.env.example` explains each one. Restart HFProp after a change.

## Shack screen

Start the browser in kiosk mode:

```bash
chromium --kiosk --noerrdialogs --disable-session-crashed-bubble "https://hfprop.m0cke.co.uk/?kiosk=1"
```

`?kiosk=1` hides the pointer and buttons after 6 seconds and asks the browser to keep the screen on. Without it, use the **Full screen** button. The page keeps its last snapshot, retries by itself and reloads after an upgrade.

## Reading the display

| Colour | Meaning | Score |
| --- | --- | --- |
| Green | Strong | 58 or more, with at least medium confidence |
| Yellow | Moderate | 40 to 57, or higher on low confidence |
| Orange | Marginal, or weak but opening | 22 to 39 |
| Red | Poor: stations heard, but weakly | under 22 |
| Grey | No evidence, or no data | none |

- Scores use ContestProp's formula and thresholds. A band's colour describes its strongest region. The **DX** line below it has its own coloured dot.
- WSPR and CW reception show that a path exists. They do not show that SSB would get through.
- No spots does not mean closed. It can mean that nobody is transmitting.
- **Solid lines** join two real stations. **Dashed lines** run to the middle of a region that has evidence.
- The long-path heading is arithmetic, not evidence.
- **Likely next** is a ranking from a model that has not been calibrated. It is not a probability.
- Evidence is marked stale after 5 minutes without an update and removed after 3 hours.

## Worldwide use

Visitors enter their own locator under **Settings**, which is kept in their browser. Any square except the home square uses WSPR only, on all ten bands, without CW spots and without involving ContestProp. HFProp follows up to 15 of these squares at once (`HFPROP_VISITOR_SQUARES`) and starts at most five a minute, which stays within WSPR.live's limit of 20 requests a minute. Everyone in the same square shares one collection.

## How it works

One scheduler refreshes a shared snapshot of each feed, at most two requests at a time, with exponential backoff on failure. Browsers only ever read the snapshots, so fifty screens cost ContestProp the same as one. With no screen connected, live collection slows from 1 to 15 minutes.

| Module | Job |
| --- | --- |
| `app/shared_data.py` | ContestProp, WSPR.live and NOAA clients |
| `app/cache.py` | Snapshots, backoff, scheduler |
| `app/propagation.py` | Evidence, freshness and status rules |
| `app/forecast.py` | 12-hour outlook |
| `app/solar.py`, `app/bearings.py` | Sun, grey line, great circles |
| `app/store.py` | HFProp's own small SQLite file (at most 12,960 pattern rows) |

To add a feed, write a client in `shared_data.py`, register a `Source` in `main.py`, and merge its rows in `propagation.gather`.

API: `/api/live`, `/api/forecast`, `/api/data-status`, `/api/health`, `/api/config`. The first three accept `?locator=`. Any valid locator gets live evidence: the home square from ContestProp and WSPR.live, every other square from WSPR.live alone.

See [docs/data-sources.md](docs/data-sources.md) for what was checked and what is not connected, and [docs/contestprop-interface.md](docs/contestprop-interface.md) for the ContestProp review and its read-only endpoint.

## Credits

WSPR data: [WSPR.live](https://wspr.live) and wsprnet.org (free, non-commercial use). CW data: Reverse Beacon Network. Solar data: NOAA SWPC. Coastlines: Natural Earth. Map: Leaflet (BSD-2). Typeface: Barlow (OFL).
