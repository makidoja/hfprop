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


def region_from_latlon(lat: float, lon: float) -> str | None:
    """Map a remote station coordinate to a propagation region.

    These are intentionally propagation buckets rather than political borders. The order
    resolves overlaps such as Japan/East Asia and Egypt/Middle East.
    """
    # HFProp departs from ContestProp in two places, for its own direct data only.
    # Christmas and Cocos Islands lie in the Indian Ocean, not among the Pacific Islands.
    if -15 <= lat < -9 and 95 <= lon < 110:
        return "AS_SE"
    # ContestProp's North Africa box takes in southern
    # Turkey, which puts the beam heading about 45 degrees out from the UK.
    if 35 <= lat <= 38 and 30 <= lon < 32:
        return "MIDDLE_EAST"
    if 29 <= lat <= 46 and 128 <= lon <= 147:
        return "JAPAN"
    if -50 <= lat <= -30 and 160 <= lon <= 180:
        return "NEW_ZEALAND"
    if -45 <= lat <= -9 and 110 <= lon <= 155:
        return "AUSTRALIA"
    if 45 <= lat <= 72 and 30 <= lon < 60:
        return "RU_EU"
    if 50 <= lat <= 82 and 60 <= lon < 120:
        return "RU_AS_WEST"
    if 45 <= lat <= 82 and 120 <= lon <= 180:
        return "RU_AS_EAST"
    if 55 <= lat <= 72 and -25 <= lon < 30:
        return "EU_NORTH"
    if 35 <= lat < 45 and -12 <= lon < 30:
        return "EU_SOUTH"
    if 45 <= lat < 60 and 18 <= lon < 30:
        return "EU_EAST"
    if 35 <= lat <= 72 and -25 <= lon < 18:
        return "EU_WEST"
    if 10 <= lat <= 27 and -88 <= lon <= -58:
        return "CARIBBEAN"
    if 7 <= lat <= 23 and -118 <= lon < -77:
        return "CENTRAL_AMERICA"
    if 23 <= lat <= 84 and -170 <= lon < -105:
        return "NA_WEST"
    if 23 <= lat <= 84 and -105 <= lon < -85:
        return "NA_CENTRAL"
    if 23 <= lat <= 84 and -85 <= lon <= -50:
        return "NA_EAST"
    if -15 <= lat < 15 and -90 <= lon <= -30:
        return "SA_NORTH"
    if -60 <= lat < -15 and -90 <= lon <= -30:
        return "SA_SOUTH"
    if 20 <= lat <= 38 and -20 <= lon < 32:
        return "AF_NORTH"
    if -15 <= lat < 20 and -20 <= lon < 15:
        return "AF_WEST"
    if -15 <= lat < 20 and 15 <= lon <= 55:
        return "AF_EAST"
    if -36 <= lat < -15 and -20 <= lon <= 55:
        return "AF_SOUTH"
    if 12 <= lat <= 42 and 32 <= lon < 65:
        return "MIDDLE_EAST"
    if 35 <= lat < 55 and 60 <= lon < 95:
        return "AS_CENTRAL"
    if 5 <= lat < 35 and 65 <= lon < 95:
        return "AS_SOUTH"
    if -10 <= lat < 25 and 95 <= lon < 140:
        return "AS_SE"
    if 20 <= lat < 55 and 95 <= lon <= 150:
        return "AS_EAST"
    if -50 <= lat <= 30 and (105 <= lon <= 180 or -180 <= lon <= -120):
        return "PACIFIC"
    return None
