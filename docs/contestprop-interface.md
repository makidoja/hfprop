# ContestProp: review and proposed read-only endpoint

ContestProp has not been changed. This records what HFProp relies on and what would improve it.

## How HFProp uses the existing API

| Endpoint | Used | Interval | Why |
| --- | --- | --- | --- |
| `/api/live?locator=IO92` | Yes | 60 s, or 15 min with no screen connected | The bare square shares ContestProp's own cached snapshot. `IO92VU` would be a separate cache entry and a separate WSPR query |
| `/api/data-status` | Yes | 15 min | Collector health and history depth |
| `/api/history` | Yes | 6 h, saved to disk | It re-reads up to 400 stored forecasts per call. Hourly averages hardly move in 6 hours |
| `/api/health` | Pre-install check only | | |
| `/api/bandwatch`, `/api/space-weather` | No | | Same data as `/api/live` |
| `/api/forecast`, `/api/target`, `/api/cqww` | Never | | They run full forecasts, and `/api/forecast` also stores a snapshot |

## Points found in the review

1. **Only two squares are kept current.** `collect_recent` serves the default square and the one most recently asked for. HFProp therefore refuses to request any square that is not in its configuration.
2. **`/api/live` is a summary.** It gives six openings and the best band for each region. If Japan is open on 20 and 15 m, only the better one is visible.
3. **`kp_now` can differ from the observed Kp.** At 06:22 UTC on 29 December it was 1.67, while `solar.kp` was 3.67 and NOAA's WWV bulletin also gave 3.67. `kp_now` takes the latest started slot in NOAA's forecast file, which can be a prediction. HFProp uses `solar.kp`.
4. **Placeholder solar values.** With an empty database, `latest_solar()` returns F10.7 120 and Kp 2 with `source: "bootstrap"`. HFProp shows these as unavailable.
5. **Storm scales default to 0.** If NOAA's scales feed fails, `r_scale` is 0, the same as "no blackout". HFProp checks `partial_errors`.
6. **Region boxes.** Southern Turkey (35 to 38 N, 30 to 32 E) falls in North Africa. HFProp places it in the Middle East for its own direct data.

## Proposal: `GET /api/live/matrix`

Returns every band and region cell that ContestProp has already calculated, from its existing cache.

```json
{"generated_at": "...", "locator4": "IO92", "source": "wspr.live",
 "cells": [{"band": 20, "region": "JAPAN", "score": 61.2, "trend_label": "OPENING",
            "confidence": "medium", "paths_30": 14, "rbn_spots_30": 9,
            "latest": "...", "normal_score": 48.0, "delta_vs_normal": 13.2}]}
```

- `_build_payload` already has these rows in `live_rows` and drops all but the summary. The endpoint would keep that list beside the cached payload.
- It would be read-only: no WSPR query, no locator registration, no database write, and `404` if the square is not in the cache.
- Roughly 20 lines plus a test. HFProp would use it when present and fall back to `/api/live`.

This needs approval before any work on ContestProp.
