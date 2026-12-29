# Data sources checked for v1.0.0

Checked on 29 December 2026 against ContestProp v1.14.6 (`production`) and the live services.

| Source | v1.0.0 | Notes |
| --- | --- | --- |
| WSPR, 160/80/40/20/15/10 m | Yes, through ContestProp | Shared `/api/live` snapshot |
| WSPR, 60/30/17/12 m | Yes, direct | Not collected by ContestProp. About 0.05 s of server time per query |
| WSPR station paths | Yes, direct | Strongest path per band and 20 x 10 degree field, 1,500 km and beyond, last 30 minutes |
| Reverse Beacon Network | Yes, through ContestProp | Uses its existing connection. CW, regional, six bands |
| NOAA SWPC | Yes | ContestProp's copy, plus the A index and sunspot number read hourly |
| Historical observations | Yes | ContestProp `/api/history` every 6 hours, plus HFProp's own pattern table |
| PSK Reporter | No | API found suitable. See below |
| DX Cluster | No | ContestProp has no cluster feed. Needs a node choice and its operator's agreement |
| NCDXF/IARU beacons | No | The beacon schedule is known, but there is no reception feed for this station. RBN reports of beacons are a possible route |
| Ionosonde / MUF | No | GIRO publishes data-use rules that ask users to acknowledge and contact providers |

**WSPR.live** allows free, non-commercial use and 20 requests a minute. HFProp makes 2 every 5 minutes for the home square and for each visitor square, at most about 17 a minute in the worst case.

**PSK Reporter** is the best next feed. `retrieve.pskreporter.info/query` accepts a grid square with `modify=grid`, and asks for no more than one request every 5 minutes. It would add FT8 on all ten bands. FT8 needs its own scoring, because it decodes signals far too weak for SSB.
