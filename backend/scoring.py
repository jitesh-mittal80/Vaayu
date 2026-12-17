from datetime import datetime, timezone
from datetime import datetime, timedelta, timezone
import math
from typing import Any, Dict, List, Optional, Tuple


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r_earth_km = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    return 2.0 * r_earth_km * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Initial compass bearing in degrees [0, 360) from point 1 to point 2."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_lambda = math.radians(lon2 - lon1)

    x = math.sin(d_lambda) * math.cos(phi2)
    y = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(d_lambda)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def parse_iso_timestamp(ts_str: str) -> datetime:
    s = str(ts_str).strip()
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        pass

    # Fallback for CPCB data.gov.in format: "17-12-2026 13:00:00" (IST)
    for fmt in ("%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M"):
        try:
            dt = datetime.strptime(s, fmt)
            return dt.replace(tzinfo=IST).astimezone(timezone.utc)
        except ValueError:
            continue

    raise ValueError(f"Unsupported timestamp format: {ts_str!r}")


def effective_distance_decay_km(wind_speed_kmh: float, base_d_km: float = 5.0) -> float:
    """Calm winds trap local air; stronger winds widen spatial representativeness."""
    if wind_speed_kmh < 6.0:
        return max(2.0, base_d_km * 0.65)
    if wind_speed_kmh > 15.0:
        return base_d_km * 1.25
    return base_d_km


def compute_station_weight(
    distance_km: float,
    age_minutes: float,
    station_to_ground_bearing_deg: float,
    wind_speed_kmh: float,
    wind_dir_deg: float,
    freshness_tau_min: float = 90.0,
    upwind_alpha: float = 0.25,
) -> Tuple[float, bool]:
    """
    Returns (weight, upwind_aligned).
    wind_dir_deg is meteorological direction wind comes FROM (0=N, 90=E, 180=S, 270=W).
    Wind blows TOWARD (wind_dir_deg + 180) % 360.
    """
    d_eff = effective_distance_decay_km(wind_speed_kmh)
    spatial_factor = math.exp(-max(0.0, distance_km) / d_eff)
    freshness_factor = math.exp(-max(0.0, age_minutes) / freshness_tau_min)

    wind_to_deg = (wind_dir_deg + 180.0) % 360.0
    delta_rad = math.radians(wind_to_deg - station_to_ground_bearing_deg)
    alignment = math.cos(delta_rad)  # +1 if station is directly upwind of ground
    upwind_bonus = max(0.5, 1.0 + upwind_alpha * alignment)

    weight = spatial_factor * freshness_factor * upwind_bonus
    return weight, alignment > 0.35


def evaluate_weather_flags(weather: Dict[str, Any]) -> List[str]:
    flags: List[str] = []
    temp_c = weather.get("temp_c")
    humidity = weather.get("humidity_pct")
    wind_kph = weather.get("wind_speed_kmh")
    vis_km = weather.get("visibility_km")

    if vis_km is not None and vis_km < 0.5:
        flags.append("FOG_SAFETY_RISK")
    if (
        temp_c is not None
        and humidity is not None
        and wind_kph is not None
        and temp_c < 14.0
        and humidity > 70.0
        and wind_kph < 6.0
    ):
        flags.append("HIGH_STAGNATION")
    return flags


def score_ground(
    ground: Dict[str, Any],
    stations: List[Dict[str, Any]],
    weather: Dict[str, Any],
    now_iso: Optional[str] = None,
    max_age_minutes: float = 240.0,
) -> Dict[str, Any]:
    now_dt = parse_iso_timestamp(now_iso) if now_iso else datetime.now(timezone.utc)
    g_lat = float(ground["lat"])
    g_lon = float(ground["lon"])

    wind_kph = float(weather.get("wind_speed_kmh", 0.0))
    wind_deg = float(weather.get("wind_dir_deg", 0.0))
    weather_flags = evaluate_weather_flags(weather)

    scored_rows: List[Dict[str, Any]] = []
    raw_weights: List[float] = []

    for st in stations:
        s_lat = float(st["lat"])
        s_lon = float(st["lon"])
        dist_km = haversine_km(g_lat, g_lon, s_lat, s_lon)
        reported_dt = parse_iso_timestamp(st["last_update"])
        age_min = max(0.0, (now_dt - reported_dt).total_seconds() / 60.0)

        if age_min > max_age_minutes:
            continue

        s_to_g_bearing = bearing_deg(s_lat, s_lon, g_lat, g_lon)
        w, is_upwind = compute_station_weight(
            distance_km=dist_km,
            age_minutes=age_min,
            station_to_ground_bearing_deg=s_to_g_bearing,
            wind_speed_kmh=wind_kph,
            wind_dir_deg=wind_deg,
        )
        raw_weights.append(w)
        scored_rows.append(
            {
                "station_id": st["station_id"],
                "raw_aqi": float(st["aqi"]),
                "distance_km": round(dist_km, 2),
                "age_minutes": round(age_min, 1),
                "upwind_aligned": is_upwind,
                "_raw_w": w,
            }
        )

    notices: List[str] = []

    if not scored_rows or sum(raw_weights) <= 1e-9:
        return {
            "ground_id": ground["ground_id"],
            "decision": "CHECK_MANUALLY",
            "weighted_aqi": None,
            "confidence_tier": "LOW",
            "confidence_score": 0.0,
            "weather_flags": weather_flags + ["NO_FRESH_STATION_DATA"],
            "notices": ["No station readings within max staleness window; verify locally before play."],
            "stations_breakdown": [],
        }

    total_w = sum(raw_weights)
    weighted_aqi = sum(r["raw_aqi"] * r["_raw_w"] for r in scored_rows) / total_w
    max_w = max(raw_weights)
    confidence_score = round(min(1.0, max_w), 2)

    if confidence_score >= 0.65:
        confidence_tier = "HIGH"
    elif confidence_score >= 0.35:
        confidence_tier = "MEDIUM"
    else:
        confidence_tier = "LOW"
        notices.append("Low confidence due to station distance or stale timestamps; treat AQI estimate with caution.")

    for r in scored_rows:
        r["weight_pct"] = round((r.pop("_raw_w") / total_w) * 100.0, 1)

    scored_rows.sort(key=lambda x: x["weight_pct"], reverse=True)

    # Map to contract enums: PRACTICE, MODIFY, MOVE_INDOORS, CHECK_MANUALLY
    if confidence_tier == "LOW" and "FOG_SAFETY_RISK" not in weather_flags:
        decision = "CHECK_MANUALLY"
    elif "FOG_SAFETY_RISK" in weather_flags or weighted_aqi >= 301:
        decision = "MOVE_INDOORS"
    elif weighted_aqi >= 151 or "HIGH_STAGNATION" in weather_flags:
        decision = "MODIFY"
    else:
        decision = "PRACTICE"

    return {
        "ground_id": ground["ground_id"],
        "decision": decision,
        "weighted_aqi": round(weighted_aqi, 1),
        "confidence_tier": confidence_tier,
        "confidence_score": confidence_score,
        "weather_flags": weather_flags,
        "notices": notices,
        "stations_breakdown": scored_rows,
    }

