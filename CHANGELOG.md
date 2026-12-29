# Changelog

## 1.0.1 (2026-12-29)

- Reads ContestProp's `/api/live/matrix` when it is available (1.14.7 and later), so every band open to a region is shown, not only the best one. Works as before with older versions.

## 1.0.0 (2026-12-29)

First release.

- One-screen 1920 x 1080 display: ten bands, world map, beam compass, open now, likely next, grey line, solar conditions.
- Shares ContestProp's WSPR and RBN evidence over loopback, with one upstream request for any number of browsers.
- Adds 60, 30, 17 and 12 m and real station-to-station paths from WSPR.live, and the A index and sunspot number from NOAA.
- 12-hour outlook from the sun's position along the path, ContestProp's 30-day history, recorded patterns and current evidence.
- Stale, expired and missing data are marked. Recovers by itself after network failures and upgrades.
- Installer, pre-deployment check, backup, rollback and health-check scripts.
