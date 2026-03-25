"""
Weather service — uses Open-Meteo (open-meteo.com).
Completely free and open source. No API key required.

Geocoding: Open-Meteo Geocoding API (also free, no key)
Weather:   Open-Meteo Forecast API
"""
import time
import httpx
from src.wardrobe.models import WeatherContext

_GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
_WEATHER_URL = "https://api.open-meteo.com/v1/forecast"

# WMO weather interpretation codes → simple condition strings
_WMO_CONDITION: dict[int, str] = {
    0: "clear",
    1: "clear", 2: "clouds", 3: "clouds",
    45: "fog", 48: "fog",
    51: "drizzle", 53: "drizzle", 55: "drizzle",
    56: "drizzle", 57: "drizzle",
    61: "rain", 63: "rain", 65: "rain",
    66: "rain", 67: "rain",
    71: "snow", 73: "snow", 75: "snow", 77: "snow",
    80: "rain", 81: "rain", 82: "rain",
    85: "snow", 86: "snow",
    95: "thunderstorm", 96: "thunderstorm", 99: "thunderstorm",
}


async def reverse_geocode(lat: float, lon: float) -> str:
    """Return a human-readable city name from coordinates using Nominatim (OSM)."""
    async with httpx.AsyncClient() as client:
        r = await client.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={"lat": lat, "lon": lon, "format": "json"},
            headers={"User-Agent": "Fashionista-bot/1.0"},
            timeout=10.0,
        )
        r.raise_for_status()
        data = r.json()

    addr = data.get("address", {})
    city = addr.get("city") or addr.get("town") or addr.get("village") or addr.get("county", "")
    country = addr.get("country", "")
    return f"{city}, {country}".strip(", ") if city else data.get("display_name", "your location")


async def geocode_location(city: str) -> tuple[float, float, str]:
    """Return (lat, lon, canonical_name) using Open-Meteo Geocoding API."""
    async with httpx.AsyncClient() as client:
        r = await client.get(
            _GEO_URL,
            params={"name": city, "count": 1, "language": "en", "format": "json"},
            timeout=10.0,
        )
        r.raise_for_status()
        data = r.json()

    results = data.get("results")
    if not results:
        raise ValueError(f"Location not found: '{city}'. Try a more specific name, e.g. 'Paris, France'")

    d = results[0]
    name = d.get("name", city)
    country = d.get("country", "")
    admin = d.get("admin1", "")   # state / region
    canonical = f"{name}, {admin}, {country}".strip(", ").replace(", ,", ",")
    return d["latitude"], d["longitude"], canonical


async def get_weather(lat: float, lon: float, location_name: str = "") -> WeatherContext:
    """Fetch current weather from Open-Meteo for given coordinates."""
    async with httpx.AsyncClient() as client:
        r = await client.get(
            _WEATHER_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "current": ",".join([
                    "temperature_2m",
                    "apparent_temperature",
                    "relative_humidity_2m",
                    "precipitation_probability",
                    "wind_speed_10m",
                    "weather_code",
                    "is_day",
                ]),
                "temperature_unit": "fahrenheit",
                "wind_speed_unit": "mph",
                "timezone": "auto",
            },
            timeout=10.0,
        )
        r.raise_for_status()
        data = r.json()

    current = data["current"]
    weather_code = int(current.get("weather_code", 0))
    condition = _WMO_CONDITION.get(weather_code, "clear")

    # precipitation_probability is 0–100 in Open-Meteo; normalise to 0–1
    rain_pct = current.get("precipitation_probability", 0) or 0
    rain_prob = rain_pct / 100.0

    return WeatherContext(
        location=location_name,
        temp_f=float(current["temperature_2m"]),
        feels_like_f=float(current["apparent_temperature"]),
        condition=condition,
        rain_prob=rain_prob,
        wind_mph=float(current.get("wind_speed_10m", 0)),
        humidity_pct=int(current.get("relative_humidity_2m", 50)),
        is_daytime=bool(current.get("is_day", 1)),
    )


async def get_weather_for_user(profile: dict) -> WeatherContext:
    """Convenience: get weather using user profile's stored coordinates."""
    lat = profile.get("latitude")
    lon = profile.get("longitude")
    location = profile.get("location", "")

    if lat is None or lon is None:
        raise ValueError("Location not configured. Use /setup to set your city.")

    return await get_weather(lat, lon, location)
