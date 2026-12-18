"""
ground_finder.py — scan candidate locations around a user's position,
score each one, and return them ranked from cleanest air to worst.

This solves: "where nearby can I play?" rather than just "can I play here?".
"""
import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from backend.scoring import haversine_km, score_ground, parse_iso_timestamp


# Cardinal / intercardinal direction from bearing
def _bearing_to_direction(bearing_deg: float) -> str:
    dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    idx = round(bearing_deg / 45.0) % 8
    return dirs[idx]


def _bearing_from(lat1, lon1, lat2, lon2) -> float:
    """Compass bearing from point-1 to point-2, degrees [0, 360)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(phi2)
    y = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def _candidate_locations(
    user_lat: float,
    user_lon: float,
    radii_km: List[float],
) -> List[Dict[str, Any]]:
    """
    Generate candidate points around user at given radii in 8 compass directions,
    plus the user's exact location itself.
    """
    candidates = [
        {"name": "Your location", "lat": user_lat, "lon": user_lon,
         "distance_km": 0.0, "direction": "Here"},
    ]
    # 1 degree latitude ≈ 111 km; 1 degree longitude ≈ 111 * cos(lat) km
    cos_lat = math.cos(math.radians(user_lat))
    bearings = [
        (0,   "N"),  (45,  "NE"), (90,  "E"),  (135, "SE"),
        (180, "S"),  (225, "SW"), (270, "W"),  (315, "NW"),
    ]
    for r_km in radii_km:
        for bearing, label in bearings:
            rad = math.radians(bearing)
            dlat = (r_km / 111.0) * math.cos(rad)
            dlon = (r_km / 111.0) * math.sin(rad) / max(cos_lat, 0.01)
            clat = user_lat + dlat
            clon = user_lon + dlon
            d = haversine_km(user_lat, user_lon, clat, clon)
            candidates.append({
                "name": f"{label} ({r_km:.0f} km from you)",
                "lat": clat,
                "lon": clon,
                "distance_km": round(d, 1),
                "direction": label,
            })
    return candidates


def _find_real_station_candidates(
    user_lat: float,
    user_lon: float,
    stations: List[Dict[str, Any]],
    max_scan_km: float = 25.0,
) -> List[Dict[str, Any]]:
    """
    Use actual CPCB station locations as candidate grounds — they represent
    real monitoring points and give the most accurate local AQI.
    """
    candidates = []
    for st in stations:
        slat = float(st["lat"])
        slon = float(st["lon"])
        d = haversine_km(user_lat, user_lon, slat, slon)
        if d > max_scan_km:
            continue
        bearing = _bearing_from(user_lat, user_lon, slat, slon)
        direction = _bearing_to_direction(bearing)
        candidates.append({
            "name": st.get("station_name", st["station_id"]),
            "lat": slat,
            "lon": slon,
            "distance_km": round(d, 1),
            "direction": direction,
            "station_id": st["station_id"],
        })
    # Sort by distance; keep at most 20 nearest
    candidates.sort(key=lambda x: x["distance_km"])
    return candidates[:20]


def scan_nearby_grounds(
    user_lat: float,
    user_lon: float,
    stations: List[Dict[str, Any]],
    weather: Dict[str, Any],
    reading_time: Optional[str] = None,
    max_scan_km: float = 25.0,
    max_results: int = 6,
) -> List[Dict[str, Any]]:
    """
    Score multiple candidate locations near the user and return them
    sorted best-air-quality first.

    Returns list of dicts with:
        name, lat, lon, distance_km, direction,
        weighted_aqi, decision, confidence_tier, confidence_score,
        weather_flags, stations_breakdown (top 3)
    """
    # Use real CPCB station locations as candidates — most accurate
    candidates = _find_real_station_candidates(
        user_lat, user_lon, stations, max_scan_km
    )

    # Always include user's exact spot
    candidates.insert(0, {
        "name": "Your location",
        "lat": user_lat,
        "lon": user_lon,
        "distance_km": 0.0,
        "direction": "Here",
    })

    results = []
    for cand in candidates:
        ground = {
            "ground_id": cand.get("station_id", "custom"),
            "lat": cand["lat"],
            "lon": cand["lon"],
        }
        scored = score_ground(ground, stations, weather)

        if scored["weighted_aqi"] is None:
            continue  # skip locations with no usable station data

        results.append({
            "name": cand["name"],
            "lat": cand["lat"],
            "lon": cand["lon"],
            "distance_km": cand["distance_km"],
            "direction": cand["direction"],
            "weighted_aqi": scored["weighted_aqi"],
            "decision": scored["decision"],
            "confidence_tier": scored["confidence_tier"],
            "confidence_score": scored["confidence_score"],
            "weather_flags": scored["weather_flags"],
            "stations_breakdown": scored["stations_breakdown"][:3],
        })

    # Sort: best decision first (PRACTICE > MODIFY > CHECK_MANUALLY > MOVE_INDOORS),
    # then by AQI ascending within same decision tier
    decision_rank = {"PRACTICE": 0, "MODIFY": 1, "CHECK_MANUALLY": 2, "MOVE_INDOORS": 3}
    results.sort(key=lambda x: (
        decision_rank.get(x["decision"], 4),
        x["weighted_aqi"],
    ))

    return results[:max_results]
