"""Propagation regions.

Codes, centres and (with two noted exceptions) boundaries match ContestProp's, so evidence keyed by region means the
same thing in both applications. The display names are HFProp's own.
"""
from __future__ import annotations

REGIONS = (
    "EU_NORTH", "EU_WEST", "EU_SOUTH", "EU_EAST", "RU_EU",
    "NA_EAST", "NA_CENTRAL", "NA_WEST", "CENTRAL_AMERICA", "CARIBBEAN",
    "SA_NORTH", "SA_SOUTH",
    "AF_NORTH", "AF_WEST", "AF_EAST", "AF_SOUTH",
    "MIDDLE_EAST", "AS_CENTRAL", "AS_SOUTH", "AS_SE", "AS_EAST", "JAPAN",
    "RU_AS_WEST", "RU_AS_EAST",
    "AUSTRALIA", "NEW_ZEALAND", "PACIFIC",
)

REGION_NAMES = {
    "EU_NORTH": "Northern Europe", "EU_WEST": "Western Europe", "EU_SOUTH": "Southern Europe",
    "EU_EAST": "Eastern Europe", "RU_EU": "European Russia",
    "NA_EAST": "East Coast USA", "NA_CENTRAL": "Central USA", "NA_WEST": "West Coast USA",
    "CENTRAL_AMERICA": "Central America", "CARIBBEAN": "Caribbean",
    "SA_NORTH": "Northern S. America", "SA_SOUTH": "Southern S. America",
    "AF_NORTH": "North Africa", "AF_WEST": "West Africa", "AF_EAST": "East Africa",
    "AF_SOUTH": "Southern Africa",
    "MIDDLE_EAST": "Middle East", "AS_CENTRAL": "Central Asia", "AS_SOUTH": "South Asia",
    "AS_SE": "Southeast Asia", "AS_EAST": "East Asia", "JAPAN": "Japan",
    "RU_AS_WEST": "Siberia", "RU_AS_EAST": "Russian Far East",
    "AUSTRALIA": "Australia", "NEW_ZEALAND": "New Zealand", "PACIFIC": "Pacific Islands",
}

# What each bucket really covers where the short name is narrower than the area.
REGION_NOTES = {
    "NA_EAST": "Eastern USA and eastern Canada, east of 85\u00b0W",
    "NA_CENTRAL": "Central USA and central Canada, 85\u00b0W to 105\u00b0W",
    "NA_WEST": "Western USA, western Canada and Alaska, west of 105\u00b0W",
    "CENTRAL_AMERICA": "Central America and southern Mexico",
    "AS_CENTRAL": "Central and north Asia",
    "AF_WEST": "West and central Africa",
}

REGION_GROUPS = (
    ("Europe", ("EU_NORTH", "EU_WEST", "EU_SOUTH", "EU_EAST", "RU_EU")),
    ("North America", ("NA_EAST", "NA_CENTRAL", "NA_WEST", "CENTRAL_AMERICA", "CARIBBEAN")),
    ("South America", ("SA_NORTH", "SA_SOUTH")),
    ("Africa", ("AF_NORTH", "AF_WEST", "AF_EAST", "AF_SOUTH")),
    ("Asia", ("MIDDLE_EAST", "AS_CENTRAL", "AS_SOUTH", "AS_SE", "AS_EAST", "JAPAN", "RU_AS_WEST", "RU_AS_EAST")),
    ("Oceania", ("AUSTRALIA", "NEW_ZEALAND", "PACIFIC")),
)

REGION_CENTRES = {
    "EU_NORTH": (61.5, 12.0), "EU_WEST": (50.0, 4.0),
    "EU_SOUTH": (40.0, 13.0), "EU_EAST": (52.0, 24.0), "RU_EU": (56.0, 43.0),
    "NA_EAST": (41.0, -73.0), "NA_CENTRAL": (43.0, -96.0), "NA_WEST": (40.0, -120.0),
    "CENTRAL_AMERICA": (17.0, -96.0), "CARIBBEAN": (19.0, -69.0),
    "SA_NORTH": (2.0, -63.0), "SA_SOUTH": (-32.0, -61.0),
    "AF_NORTH": (29.0, 10.0), "AF_WEST": (5.0, -2.0),
    "AF_EAST": (1.0, 36.0), "AF_SOUTH": (-27.0, 25.0),
    "MIDDLE_EAST": (28.0, 47.0), "AS_CENTRAL": (44.0, 75.0),
    "AS_SOUTH": (22.0, 78.0), "AS_SE": (8.0, 108.0), "AS_EAST": (35.0, 116.0),
    "JAPAN": (36.0, 138.0), "RU_AS_WEST": (60.0, 90.0), "RU_AS_EAST": (58.0, 145.0),
    "AUSTRALIA": (-27.0, 134.0), "NEW_ZEALAND": (-41.0, 173.0), "PACIFIC": (-10.0, -160.0),
}


# Checked in order; the first match wins, which settles overlaps such as Japan and East Asia.
# These are propagation buckets, not political borders. Each box is lat from, lat below, lon
# from, lon below. The .01 edges include four-character locator centres that sit on the line.
# HFProp departs from ContestProp in the first two rows, for its own direct data only:
# Christmas and Cocos Islands are not Pacific Islands, and southern Turkey is not North Africa,
# which would put the beam heading about 45 degrees out from the UK.
REGION_BOXES = (
    ("AS_SE", -15, -9, 95, 110),
    ("MIDDLE_EAST", 35, 38.01, 30, 32),
    ("JAPAN", 29, 46.01, 128, 147.01),
    ("NEW_ZEALAND", -50, -29.99, 160, 180.01),
    ("AUSTRALIA", -45, -8.99, 110, 155.01),
    ("RU_EU", 45, 72.01, 30, 60),
    ("RU_AS_WEST", 50, 82.01, 60, 120),
    ("RU_AS_EAST", 45, 82.01, 120, 180.01),
    ("EU_NORTH", 55, 72.01, -25, 30),
    ("EU_SOUTH", 35, 45, -12, 30),
    ("EU_EAST", 45, 60, 18, 30),
    ("EU_WEST", 35, 72.01, -25, 18),
    ("CARIBBEAN", 10, 27.01, -88, -57.99),
    ("CENTRAL_AMERICA", 7, 23.01, -118, -77),
    ("NA_WEST", 23, 84.01, -170, -105),
    ("NA_CENTRAL", 23, 84.01, -105, -85),
    ("NA_EAST", 23, 84.01, -85, -49.99),
    ("SA_NORTH", -15, 15, -90, -29.99),
    ("SA_SOUTH", -60, -15, -90, -29.99),
    ("AF_NORTH", 20, 38.01, -20, 32),
    ("AF_WEST", -15, 20, -20, 15),
    ("AF_EAST", -15, 20, 15, 55.01),
    ("AF_SOUTH", -36, -15, -20, 55.01),
    ("MIDDLE_EAST", 12, 42.01, 32, 65),
    ("AS_CENTRAL", 35, 55, 60, 95),
    ("AS_SOUTH", 5, 35, 65, 95),
    ("AS_SE", -10, 25, 95, 140),
    ("AS_EAST", 20, 55, 95, 150.01),
    ("PACIFIC", -50, 30.01, 105, 180.01),
    ("PACIFIC", -50, 30.01, -180, -119.99),
)


def region_from_latlon(lat: float, lon: float) -> str | None:
    """Map a remote station coordinate to a propagation region."""
    for region, south, north, west, east in REGION_BOXES:
        if south <= lat < north and west <= lon < east:
            return region
    return None


def region_sql(lat: str, lon: str) -> str:
    """The same table as a ClickHouse expression. Unmapped places become 'OTHER'."""
    tests = ",".join(f"{lat}>={s} AND {lat}<{n} AND {lon}>={w} AND {lon}<{e},'{r}'"
                     for r, s, n, w, e in REGION_BOXES)
    return f"multiIf({tests},'OTHER')"
