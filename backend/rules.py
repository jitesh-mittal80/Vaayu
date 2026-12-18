"""
rules.py — deterministic flag and decision functions (SRS build doc Work 2).
No network or AWS calls; fully testable in isolation.
"""
from typing import Any, Dict, List


def flags(w: Dict[str, Any]) -> List[str]:
    """
    Emit weather flags from a 5-factor weather dict.
    Keys expected: visibility_km, temp_c, humidity_pct, wind_kmh (or wind_speed_kmh).
    """
    out: List[str] = []
    vis = w.get("visibility_km")
    temp = w.get("temp_c")
    humidity = w.get("humidity_pct")
    wind = w.get("wind_speed_kmh") or w.get("wind_kmh")

    if vis is not None and vis < 0.5:
        out.append("FOG_SAFETY_RISK")

    # HIGH_STAGNATION: cold AND (humid OR calm) — SRS build doc Step 1.3
    if (
        temp is not None and temp < 14.0
        and (
            (humidity is not None and humidity > 70.0)
            or (wind is not None and wind < 6.0)
        )
    ):
        out.append("HIGH_STAGNATION")

    if temp is not None and temp >= 40.0:
        out.append("HEAT_RISK")

    return out


def decide(result: Dict[str, Any], fl: List[str]) -> str:
    """
    Apply decision rules in priority order; first match wins (SRS build doc Step 1.3).
    result must have: confidence_tier, weighted_aqi.
    """
    if "FOG_SAFETY_RISK" in fl:
        return "MOVE_INDOORS"
    if result.get("confidence_tier") == "LOW":
        return "CHECK_MANUALLY"
    aqi = result.get("weighted_aqi")
    if aqi is None:
        return "CHECK_MANUALLY"
    if aqi > 200:
        return "MOVE_INDOORS"
    if aqi > 100 or "HIGH_STAGNATION" in fl or "HEAT_RISK" in fl:
        return "MODIFY"
    return "PRACTICE"
