# Changelog

## 1.1.0 (2026-12-29)

- Live spots for any locator in the world. Squares other than the home square use WSPR on all ten bands, read directly from WSPR.live.
- Up to 15 visitor squares at once, each dropped 10 minutes after its last viewer.
- A **Set your station** button for first-time visitors.
- Regions within 700 km show as local, because a heading to their centre would mean nothing.
- Band totals now count every spot, including those outside the mapped regions.
- Shorter note under Open now, so it stays on one line.

## 1.0.2 (2026-12-29)

- The map now shows the whole world on first load. The southern hemisphere could be cut off.
- New **Whole world** button after zooming or dragging the map.
- The grey-line panel explains itself when a band above 40 m is selected.
- Christmas and Cocos Islands count as Southeast Asia, not Pacific Islands.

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
