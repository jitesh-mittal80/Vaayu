import math
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

IST = timezone(timedelta(hours=5, minutes=30))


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
    """Initial compass bearing [0, 360) from point 1 to point 2."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_lambda = math.radians(lon2 - lon1)
    x = math.sin(d_lambda) * math.cos(phi2)
    y = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(d_lambda)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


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


def effective_distance_decay_km(wind_speed_kmh: float) -> float:
    """Calm winds shrink D_eff; breezy conditions widen it (SRS §4)."""
    if wind_speed_kmh < 6.0:
        return 7.0   # calm — tighter spatial trust
    return 12.0      # breezy — wider representativeness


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
    w = exp(-d / D_eff) × exp(-age / T) × (1 + α·cos(wind_from − bearing_s→g))
    wind_dir_deg: meteorological FROM direction (0=N, 90=E).
    Returns (weight, upwind_aligned).
    """
    d_eff = effective_distance_decay_km(wind_speed_kmh)
    spatial_factor = math.exp(-max(0.0, distance_km) / d_eff)
    freshness_factor = math.exp(-max(0.0, age_minutes) / freshness_tau_min)

    # Ignore wind alignment when station is essentially co-located (< 0.5 km)
    if distance_km < 0.5:
        align = 0.0
    else:
        # cos(wind_from − bearing_from_ground_to_station)  [SRS fix note]
        g_to_s_bearing = (station_to_ground_bearing_deg + 180.0) % 360.0
        delta_rad = math.radians(wind_dir_deg - g_to_s_bearing)
        align = math.cos(delta_rad)

    weight = spatial_factor * freshness_factor * (1.0 + upwind_alpha * align)
    return weight, align > 0.35


def evaluate_weather_flags(weather: Dict[str, Any]) -> List[str]:
    """
    SRS §5 / build doc Step 1.3 flags:
    - FOG_SAFETY_RISK : visibility < 0.5 km
    - HIGH_STAGNATION : temp < 14 °C  AND  (humidity > 70%  OR  wind < 6 km/h)
    - HEAT_RISK       : temp >= 40 °C
    """
    flags: List[str] = []
    temp_c = weather.get("temp_c")
    humidity = weather.get("humidity_pct")
    wind_kph = weather.get("wind_speed_kmh")
    vis_km = weather.get("visibility_km")

    if vis_km is not None and vis_km < 0.5:
        flags.append("FOG_SAFETY_RISK")

    # HIGH_STAGNATION: cold AND (humid OR calm) — SRS build doc Step 1.3
    if (
        temp_c is not None
        and temp_c < 14.0
        and (
            (humidity is not None and humidity > 70.0)
            or (wind_kph is not None and wind_kph < 6.0)
        )
    ):
        flags.append("HIGH_STAGNATION")

    if temp_c is not None and temp_c >= 40.0:
        flags.append("HEAT_RISK")

    return flags


def score_ground(
    ground: Dict[str, Any],
    stations: List[Dict[str, Any]],
    weather: Dict[str, Any],
    now_iso: Optional[str] = None,
    max_age_minutes: float = 180.0,
    max_distance_km: float = 50.0,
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

        # Ignore stations beyond max distance
        if dist_km > max_distance_km:
            continue

        reported_dt = parse_iso_timestamp(st["last_update"])
        age_min = max(0.0, (now_dt - reported_dt).total_seconds() / 60.0)

        # Ignore stations beyond max staleness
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
                "reported_at": reported_dt.isoformat(),
                "upwind_aligned": is_upwind,
                "_raw_w": w,
            }
        )

    notices: List[str] = []

    if not scored_rows or sum(raw_weights) <= 1e-9:
        return {
            "ground_id": ground.get("ground_id", ""),
            "decision": "CHECK_MANUALLY",
            "weighted_aqi": None,
            "confidence_tier": "LOW",
            "confidence_score": 0.0,
            "weather_flags": weather_flags + ["NO_FRESH_STATION_DATA"],
            "notices": ["No station readings within range/freshness window; verify locally before play."],
            "stations_breakdown": [],
        }

    # Confidence from raw weight SUM before normalising (SRS gap fix)
    total_w = sum(raw_weights)
    confidence_score = round(min(1.0, total_w), 2)

    if confidence_score >= 0.65:
        confidence_tier = "HIGH"
    elif confidence_score >= 0.35:
        confidence_tier = "MEDIUM"
    else:
        confidence_tier = "LOW"
        notices.append(
            "Low confidence: distant or stale station data. Treat AQI estimate with caution."
        )

    # STALE_DATA_WARNING if even the freshest station is > 90 min old
    freshest_age = min(r["age_minutes"] for r in scored_rows)
    if freshest_age > 90.0:
        weather_flags.append("STALE_DATA_WARNING")

    # Weighted AQI
    weighted_aqi = sum(r["raw_aqi"] * r["_raw_w"] for r in scored_rows) / total_w

    for r in scored_rows:
        r["weight_pct"] = round((r.pop("_raw_w") / total_w) * 100.0, 1)

    scored_rows.sort(key=lambda x: x["weight_pct"], reverse=True)

    # Decision rules — first match wins (SRS build doc Step 1.3)
    if "FOG_SAFETY_RISK" in weather_flags:
        decision = "MOVE_INDOORS"
    elif confidence_tier == "LOW":
        decision = "CHECK_MANUALLY"
    elif weighted_aqi > 200:
        decision = "MOVE_INDOORS"
    elif weighted_aqi > 100 or "HIGH_STAGNATION" in weather_flags or "HEAT_RISK" in weather_flags:
        decision = "MODIFY"
    else:
        decision = "PRACTICE"

    return {
        "ground_id": ground.get("ground_id", ""),
        "decision": decision,
        "weighted_aqi": round(weighted_aqi, 1),
        "confidence_tier": confidence_tier,
        "confidence_score": confidence_score,
        "weather_flags": weather_flags,
        "notices": notices,
        "stations_breakdown": scored_rows,
    }
