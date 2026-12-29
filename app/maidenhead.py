"""Maidenhead helpers, shared with ContestProp so both apps agree on squares."""
from __future__ import annotations


def normalise_locator4(locator: str) -> str:
    """Validate a Maidenhead locator and return its canonical 4-character square.

    HFProp accepts 6/8-character station locators for a more exact station
    position, but evidence is collected by the enclosing XX## square so the
    model remains practical for arbitrary locations worldwide.
    """
    loc = locator.strip().upper()
    if len(loc) not in (4, 6, 8):
        raise ValueError("locator must contain at least a 4-character Maidenhead square")
    # Reuse the full validator before truncating.
    locator_to_latlon(loc)
    return loc[:4]


def locator4_bounds(locator: str) -> tuple[float, float, float, float]:
    """Return south, north, west, east bounds of the enclosing 4-char square."""
    loc4 = normalise_locator4(locator)
    lat, lon = locator_to_latlon(loc4)
    return lat - 0.5, lat + 0.5, lon - 1.0, lon + 1.0


def locator_to_latlon(locator: str) -> tuple[float, float]:
    """Return the centre latitude/longitude of a 2, 4, 6 or 8 char Maidenhead locator."""
    loc = locator.strip().upper()
    if len(loc) not in (2, 4, 6, 8):
        raise ValueError("locator must be 2, 4, 6 or 8 characters")
    if not ("A" <= loc[0] <= "R" and "A" <= loc[1] <= "R"):
        raise ValueError("invalid Maidenhead field")

    lon = (ord(loc[0]) - ord("A")) * 20.0 - 180.0
    lat = (ord(loc[1]) - ord("A")) * 10.0 - 90.0
    lon_size, lat_size = 20.0, 10.0

    if len(loc) >= 4:
        if not (loc[2].isdigit() and loc[3].isdigit()):
            raise ValueError("invalid Maidenhead square")
        lon += int(loc[2]) * 2.0
        lat += int(loc[3]) * 1.0
        lon_size, lat_size = 2.0, 1.0

    if len(loc) >= 6:
        if not ("A" <= loc[4] <= "X" and "A" <= loc[5] <= "X"):
            raise ValueError("invalid Maidenhead subsquare")
        lon += (ord(loc[4]) - ord("A")) * (2.0 / 24.0)
        lat += (ord(loc[5]) - ord("A")) * (1.0 / 24.0)
        lon_size, lat_size = 2.0 / 24.0, 1.0 / 24.0

    if len(loc) >= 8:
        if not (loc[6].isdigit() and loc[7].isdigit()):
            raise ValueError("invalid Maidenhead extended square")
        lon += int(loc[6]) * (lon_size / 10.0)
        lat += int(loc[7]) * (lat_size / 10.0)
        lon_size /= 10.0
        lat_size /= 10.0

    return lat + lat_size / 2.0, lon + lon_size / 2.0
