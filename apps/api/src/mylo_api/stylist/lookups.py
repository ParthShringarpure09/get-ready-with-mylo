"""Real-world facts for a styling request: where the venue is and what the
weather will be there, at that time. Never guessed: every value records its
source and when it was fetched, and "not found" is an answer.

Providers sit behind small interfaces so they can be swapped (Google Places
for venues, another weather service) and faked in tests:

- Venues and places: OpenStreetMap Nominatim (free, no key; usage policy:
  an identifying User-Agent and at most one request a second, results cached).
- Weather: Open-Meteo forecast API (free, no key; hourly forecast up to 16
  days ahead).
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import httpx

log = logging.getLogger(__name__)

FORECAST_DAYS = 16


@dataclass
class Place:
    name: str
    kind: str | None  # e.g. "bar", "restaurant", "city", "suburb"
    address: str | None
    city: str | None
    lat: float
    lon: float
    source: str
    fetched_at: str
    is_venue: bool

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Forecast:
    at: str  # the forecast hour used, local time ISO
    timezone: str
    temperature_c: float | None
    feels_like_c: float | None
    precip_probability: int | None
    precip_mm: float | None
    wind_kmh: float | None
    summary: str
    source: str
    fetched_at: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class LookupError_(RuntimeError):
    """A lookup failed (network, provider error). Message is log-safe."""


class Places(Protocol):
    def find(self, query: str, city: str | None) -> Place | None: ...


class WeatherService(Protocol):
    def forecast(self, lat: float, lon: float, when: datetime) -> Forecast | None: ...


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# WMO weather codes (Open-Meteo) in plain words.
_WMO = {
    0: "clear",
    1: "mostly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "foggy",
    48: "foggy",
    51: "light drizzle",
    53: "drizzle",
    55: "heavy drizzle",
    61: "light rain",
    63: "rain",
    65: "heavy rain",
    71: "light snow",
    73: "snow",
    75: "heavy snow",
    80: "showers",
    81: "showers",
    82: "heavy showers",
    95: "thunderstorms",
}

_VENUE_CLASSES = {"amenity", "leisure", "tourism", "shop", "building", "club"}
_PLACE_TYPES = {"city", "town", "village", "suburb", "neighbourhood", "quarter", "borough"}


class Nominatim:
    """OpenStreetMap search. One request a second at most, cached for a day."""

    URL = "https://nominatim.openstreetmap.org/search"

    def __init__(self, user_agent: str, timeout: float = 8.0) -> None:
        self._client = httpx.Client(timeout=timeout, headers={"User-Agent": user_agent})
        self._lock = threading.Lock()
        self._last = 0.0
        self._cache: dict[str, tuple[float, Place | None]] = {}

    def _get(self, q: str) -> list[dict[str, Any]]:
        with self._lock:
            wait = 1.05 - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
        try:
            r = self._client.get(
                self.URL,
                params={"q": q, "format": "jsonv2", "limit": 3, "addressdetails": 1},
            )
            r.raise_for_status()
            return r.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise LookupError_(f"OpenStreetMap search failed: {type(exc).__name__}") from exc

    def find(self, query: str, city: str | None) -> Place | None:
        q = f"{query}, {city}" if city and city.lower() not in query.lower() else query
        key = q.lower().strip()
        hit = self._cache.get(key)
        if hit and time.time() - hit[0] < 86400:
            return hit[1]
        rows = self._get(q)
        place = None
        for row in rows:
            cls, typ = row.get("category") or row.get("class"), row.get("type")
            addr = row.get("address") or {}
            town = addr.get("city") or addr.get("town") or addr.get("village")
            is_venue = cls in _VENUE_CLASSES and typ not in _PLACE_TYPES
            place = Place(
                name=row.get("name") or query,
                kind=typ,
                address=row.get("display_name"),
                city=town or city,
                lat=float(row["lat"]),
                lon=float(row["lon"]),
                source="OpenStreetMap Nominatim",
                fetched_at=_now_iso(),
                is_venue=is_venue,
            )
            break
        self._cache[key] = (time.time(), place)
        return place


class OpenMeteo:
    URL = "https://api.open-meteo.com/v1/forecast"

    def __init__(self, timeout: float = 8.0) -> None:
        self._client = httpx.Client(timeout=timeout)

    def forecast(self, lat: float, lon: float, when: datetime) -> Forecast | None:
        """The forecast for the hour nearest `when` (aware), or None if it is
        too far ahead (or in the past) for a forecast."""
        now = datetime.now(UTC)
        if when < now - timedelta(hours=2) or when > now + timedelta(days=FORECAST_DAYS - 1):
            return None
        try:
            r = self._client.get(
                self.URL,
                params={
                    "latitude": round(lat, 4),
                    "longitude": round(lon, 4),
                    "hourly": "temperature_2m,apparent_temperature,precipitation_probability,"
                    "precipitation,weather_code,wind_speed_10m",
                    "timezone": "auto",
                    "forecast_days": FORECAST_DAYS,
                },
            )
            r.raise_for_status()
            data = r.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise LookupError_(f"Open-Meteo request failed: {type(exc).__name__}") from exc
        tz = ZoneInfo(data.get("timezone") or "UTC")
        hourly = data.get("hourly") or {}
        times = hourly.get("time") or []
        if not times:
            return None
        target = when.astimezone(tz).replace(tzinfo=None)
        idx = min(
            range(len(times)),
            key=lambda i: abs(datetime.fromisoformat(times[i]) - target),
        )

        def pick(name: str) -> Any:
            vals = hourly.get(name) or []
            return vals[idx] if idx < len(vals) else None

        code = pick("weather_code")
        return Forecast(
            at=times[idx],
            timezone=str(tz),
            temperature_c=pick("temperature_2m"),
            feels_like_c=pick("apparent_temperature"),
            precip_probability=pick("precipitation_probability"),
            precip_mm=pick("precipitation"),
            wind_kmh=pick("wind_speed_10m"),
            summary=_WMO.get(code, "mixed") if code is not None else "unknown",
            source="Open-Meteo",
            fetched_at=_now_iso(),
        )


def forecast_line(f: Forecast) -> str:
    """'8°C (feels like 5°C), light rain, 70% chance of rain'."""
    parts = []
    if f.temperature_c is not None:
        t = f"{f.temperature_c:.0f}°C"
        if f.feels_like_c is not None and abs(f.feels_like_c - f.temperature_c) >= 2:
            t += f" (feels like {f.feels_like_c:.0f}°C)"
        parts.append(t)
    parts.append(f.summary)
    if f.precip_probability is not None:
        parts.append(f"{f.precip_probability}% chance of rain")
    return ", ".join(parts)
