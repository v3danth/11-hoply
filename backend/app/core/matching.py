"""Compatibility scoring and fare-estimation helpers.

Pure functions with no I/O so the discovery ranking and fare split (US-2, US-3,
US-8) can be unit-tested in isolation. Monetary amounts are in minor units
(paise) to avoid floating-point rounding on currency.
"""

from __future__ import annotations

from datetime import datetime
from math import asin, ceil, cos, radians, sin, sqrt

_EARTH_RADIUS_KM = 6371.0
_CURRENCY = "INR"

# Fare model (metro taxi), expressed in minor units (paise).
_BASE_FARE_MINOR = 5000  # flat pickup component (Rs. 50)
_PER_KM_MINOR = 1500  # Rs. 15 per kilometre

# Compatibility weights (sum to 100).
_WEIGHT_DISTANCE = 50
_WEIGHT_TIME = 35
_WEIGHT_LUGGAGE = 15


def haversine_km(
    lat1: float, lon1: float, lat2: float, lon2: float
) -> float:
    """Return the great-circle distance between two points in kilometres."""
    d_lat = radians(lat2 - lat1)
    d_lon = radians(lon2 - lon1)
    a = (
        sin(d_lat / 2) ** 2
        + cos(radians(lat1)) * cos(radians(lat2)) * sin(d_lon / 2) ** 2
    )
    return 2 * _EARTH_RADIUS_KM * asin(sqrt(a))


def time_overlap_ratio(
    a_from: datetime,
    a_until: datetime,
    b_from: datetime,
    b_until: datetime,
) -> float:
    """Return how much two departure windows overlap, as a ratio in [0, 1]."""
    latest_start = max(a_from, b_from)
    earliest_end = min(a_until, b_until)
    overlap = (earliest_end - latest_start).total_seconds()
    if overlap <= 0:
        return 0.0
    span = min(
        (a_until - a_from).total_seconds(),
        (b_until - b_from).total_seconds(),
    )
    if span <= 0:
        return 1.0
    return min(1.0, overlap / span)


def compatibility_score(
    *,
    distance_km: float | None,
    radius_km: float,
    a_from: datetime,
    a_until: datetime,
    b_from: datetime,
    b_until: datetime,
    luggage_ok: bool,
) -> int:
    """Blend destination proximity, time overlap and luggage into a 0-100 score."""
    if distance_km is None:
        distance_component = 0.5
    elif radius_km <= 0:
        distance_component = 1.0 if distance_km == 0 else 0.0
    else:
        distance_component = max(0.0, 1.0 - distance_km / radius_km)

    time_component = time_overlap_ratio(a_from, a_until, b_from, b_until)
    luggage_component = 1.0 if luggage_ok else 0.4

    score = (
        _WEIGHT_DISTANCE * distance_component
        + _WEIGHT_TIME * time_component
        + _WEIGHT_LUGGAGE * luggage_component
    )
    return max(0, min(100, round(score)))


def estimate_fare_minor(distance_km: float, passengers: int) -> tuple[int, int, int]:
    """Return (total, per-person, savings) fare in minor units for a shared ride."""
    passengers = max(1, passengers)
    total = _BASE_FARE_MINOR + round(_PER_KM_MINOR * max(0.0, distance_km))
    per_person = ceil(total / passengers)
    savings = total - per_person
    return total, per_person, savings


def currency() -> str:
    """Return the ISO 4217 currency code used by the fare model."""
    return _CURRENCY
