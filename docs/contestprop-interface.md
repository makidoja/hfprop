# ContestProp: review and read-only endpoint

What HFProp relies on, and the one endpoint added for it.

## How HFProp uses the existing API

| Endpoint | Used | Interval | Why |
| --- | --- | --- | --- |
| `/api/live?locator=IO92` | Yes | 60 s, or 15 min with no screen connected | The bare square shares ContestProp's own cached snapshot. `IO92VU` would be a separate cache entry and a separate WSPR query |
| `/api/live/matrix` | If present | With `/api/live` | Full band and region table, from ContestProp 1.14.7 |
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

## `GET /api/live/matrix`

Submitted to ContestProp as v1.14.7. It returns every band and region row behind the last `/api/live` snapshot, from memory: no WSPR query, no locator registration and no database access. It answers `404` until `/api/live` has been requested for that square.

HFProp uses the rows only when their `generated_at` matches the snapshot it has just read. Without the endpoint it uses the `/api/live` summary.
