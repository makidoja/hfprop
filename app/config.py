"""Environment configuration. Nothing here is shared with ContestProp's own .env."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import os

from .maidenhead import normalise_locator4

APP_ROOT = Path(__file__).resolve().parents[1]
# ContestProp's collector keeps only the default square plus one other current, so a
# third monitored square would push somebody else's square out of its collection cycle.
MAX_SQUARES = 2


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int, low: int, high: int) -> int:
    try:
        value = int(os.getenv(name, "") or default)
    except ValueError:
        value = default
    return max(low, min(high, value))


def _squares(default_locator: str, extra: str) -> tuple[str, ...]:
    squares = [normalise_locator4(default_locator)]
    for item in extra.split(","):
        if item.strip():
            square = normalise_locator4(item)
            if square not in squares:
                squares.append(square)
    if len(squares) > MAX_SQUARES:
        raise ValueError(f"HFPROP_EXTRA_SQUARES allows at most {MAX_SQUARES - 1} extra square")
    return tuple(squares)


@dataclass(frozen=True)
class Settings:
    callsign: str = "M0CKE"
    locator: str = "IO92VU"
    extra_squares: str = ""
    contestprop_url: str = "http://127.0.0.1:8775"
    data_dir: Path = APP_ROOT / "data"
    visitor_squares: int = 15
    demo: bool = False
    direct_wspr: bool = True
    direct_noaa: bool = True
    contact: str = "https://hfprop.m0cke.co.uk"
    live_interval: int = 60
    idle_interval: int = 900
    wspr_interval: int = 300
    noaa_interval: int = 3600
    status_interval: int = 900
    history_interval: int = 21600
    idle_after: int = 600
    squares: tuple[str, ...] = field(default=())

    def __post_init__(self) -> None:
        if not self.squares:
            object.__setattr__(self, "squares", _squares(self.locator, self.extra_squares))


def load_settings() -> Settings:
    d = Settings
    return Settings(
        callsign=(os.getenv("HFPROP_CALLSIGN") or d.callsign).strip().upper()[:12],
        locator=(os.getenv("HFPROP_LOCATOR") or d.locator).strip().upper(),
        extra_squares=os.getenv("HFPROP_EXTRA_SQUARES", ""),
        contestprop_url=(os.getenv("HFPROP_CONTESTPROP_URL") or d.contestprop_url).rstrip("/"),
        data_dir=Path(os.getenv("HFPROP_DATA_DIR") or d.data_dir),
        visitor_squares=_int("HFPROP_VISITOR_SQUARES", 15, 0, 25),
        demo=_bool("HFPROP_DEMO", False),
        direct_wspr=_bool("HFPROP_DIRECT_WSPR", True),
        direct_noaa=_bool("HFPROP_DIRECT_NOAA", True),
        contact=os.getenv("HFPROP_CONTACT") or d.contact,
        live_interval=_int("HFPROP_LIVE_INTERVAL", 60, 60, 900),
        idle_interval=_int("HFPROP_IDLE_INTERVAL", 900, 300, 3600),
        wspr_interval=_int("HFPROP_WSPR_INTERVAL", 300, 120, 3600),
        noaa_interval=_int("HFPROP_NOAA_INTERVAL", 3600, 900, 21600),
        status_interval=_int("HFPROP_STATUS_INTERVAL", 900, 300, 7200),
        history_interval=_int("HFPROP_HISTORY_INTERVAL", 21600, 3600, 86400),
    )
