"""
Decision agent for Clear Air Window.

Fixed pipeline:
  1. Parse location from query text (geocode via WeatherAPI)
  2. Fall back to explicit lat/lon or default ground
  3. Fetch live weather for that exact lat/lon
  4. Auto-refresh AQI snapshot if stale
  5. Score ground, retrieve policy chunks, build response
"""
import base64
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from backend.ingest import (
    DEFAULT_SNAPSHOT_PATH,
    fetch_weather_5factor,
    load_snapshot,
    run_ingestion,
)
from backend.scoring import parse_iso_timestamp, score_ground
from rag.retriever import retrieve_policy_chunks

CONTRACT_MOCK_PATH = _PROJECT_ROOT / "contract" / "mock_response.json"

REFRESH_INTERVAL_MIN = 30

DEFAULT_GROUNDS: List[Dict[str, Any]] = [
    {"ground_id": "main_cricket_ground",   "name": "Main Cricket Ground",   "lat": 28.6095, "lon": 77.0378, "has_indoor_nets": False},
    {"ground_id": "practice_turf_nets",    "name": "Practice Turf / Nets",  "lat": 28.6104, "lon": 77.0365, "has_indoor_nets": False},
    {"ground_id": "indoor_sports_complex", "name": "Indoor Nets / Complex", "lat": 28.6112, "lon": 77.0352, "has_indoor_nets": True},
]

# ── Location parsing helpers ───────────────────────────────────────────────

# Common place-name patterns in cricket queries
_LOCATION_PATTERNS = [
    # Short conversational follow-ups, e.g. "What about Rohini?"
    r'\bwhat\s+about\s+([A-Za-z][A-Za-z0-9 \-,]*?)(?=\s+(?:for|at|in|near|today|tomorrow|now)\b|[?!.,]|$)',
    # Place prepositions cover normal chat phrasing: "for Rohini", "at
    # Dwarka Sector 16A", or "near Connaught Place".
    r'\b(?:at|in|near|for)\s+([A-Za-z][A-Za-z0-9 \-,]+?)(?:\s+at\s+\d|\s+\d{1,2}\s*(?:am|pm)|\s+(?:today|tomorrow|now)\b|[?!.,]|$)',
    r'\b(?:is|are|can|should|will)\s+([A-Za-z][A-Za-z0-9 \-,]*?)\s+(?:safe|good|okay|ok|suitable)\b',
]

# Words that are NOT location names
_NON_LOCATIONS = {
    "can", "we", "do", "practice", "play", "today", "tomorrow", "morning",
    "evening", "afternoon", "night", "outdoor", "indoor", "cricket", "fielding",
    "nets", "batting", "bowling", "session", "safe", "is", "it", "the", "a",
    "am", "pm", "hr", "min", "hour", "minutes", "90", "60", "45", "30",
    "suggest", "find", "near", "nearby", "best", "good", "bad", "check",
    "sector", "phase", "block",   # keep these as they're often part of area names
}

# These describe a playing venue, not a place that should be sent to the
# geocoder. For example, WeatherAPI can resolve "Main Ground" to an unrelated
# town, which must not displace the user's GPS coordinates.
_GENERIC_VENUE_PHRASES = {
    "main ground", "main cricket ground", "cricket ground", "practice ground",
    "home ground", "my ground", "the ground", "ground", "field",
}


def _extract_location_from_query(query: str) -> Optional[str]:
    """
    Try to extract a Delhi/India location name from a cricket query.
    Returns the extracted name or None.
    """
    q = query.strip()
    for pattern in _LOCATION_PATTERNS:
        m = re.search(pattern, q, re.IGNORECASE)
        if m:
            candidate = m.group(1).strip().rstrip(",")
            candidate_key = re.sub(r"\s+", " ", candidate.lower()).strip(" .,-")
            if candidate_key in _GENERIC_VENUE_PHRASES:
                continue
            words = candidate.lower().split()
            # Reject if it's mostly stop words
            real_words = [w for w in words if w not in _NON_LOCATIONS]
            if real_words and len(candidate) > 3:
                return candidate
    return None


def _geocode_location(wkey: str, location: str) -> Optional[Dict[str, Any]]:
    """
    Use WeatherAPI's search endpoint to geocode a location string.
    Returns {lat, lon, name} or None.
    """
    q = urllib.parse.urlencode({"key": wkey, "q": location})
    url = f"https://api.weatherapi.com/v1/search.json?{q}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ClearAirWindow/1.0"})
        with urllib.request.urlopen(req, timeout=5) as r:
            results = json.loads(r.read().decode("utf-8"))
        if results:
            best = results[0]
            return {
                "lat": float(best["lat"]),
                "lon": float(best["lon"]),
                "name": best.get("name", location),
            }
    except Exception:
        pass
    return None


# ── Snapshot helpers ───────────────────────────────────────────────────────

def _snapshot_age_minutes(snap: Dict[str, Any]) -> float:
    rt = snap.get("reading_time")
    if not rt:
        return float("inf")
    try:
        rt_dt = parse_iso_timestamp(rt)
        return (datetime.now(timezone.utc) - rt_dt).total_seconds() / 60.0
    except Exception:
        return float("inf")


def _get_or_refresh_snapshot(snapshot_path: Path = DEFAULT_SNAPSHOT_PATH) -> Dict[str, Any]:
    snap = load_snapshot(snapshot_path)
    age = _snapshot_age_minutes(snap) if snap else float("inf")

    if age > REFRESH_INTERVAL_MIN:
        wkey = os.getenv("WKEY", "").strip()
        cpcb_key = os.getenv("CPCB_KEY", "").strip()
        if wkey and cpcb_key:
            try:
                return run_ingestion(city=None, snapshot_path=snapshot_path)
            except Exception:
                pass

    if snap:
        return snap
    raise RuntimeError("No snapshot available. Set WKEY and CPCB_KEY in .env")


# ── Ground resolution ──────────────────────────────────────────────────────

def _select_ground(
    query: str,
    grounds: List[Dict[str, Any]],
    ground_id: Optional[str] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
) -> Dict[str, Any]:
    if lat is not None and lon is not None:
        return {
            "ground_id": "custom_location",
            "name": f"Your Location ({lat:.4f}, {lon:.4f})",
            "lat": lat, "lon": lon, "has_indoor_nets": False,
        }
    if ground_id:
        for g in grounds:
            if g.get("ground_id") == ground_id:
                return g
        raise ValueError(f"Unknown ground_id: {ground_id!r}")
    q = (query or "").lower()
    if "indoor" in q or "net" in q:
        for g in grounds:
            if g.get("has_indoor_nets"):
                return g
    if "turf" in q or "practice" in q:
        for g in grounds:
            if "turf" in g["ground_id"]:
                return g
    return grounds[0]


# ── Simulation overrides ───────────────────────────────────────────────────

def _apply_simulation_overrides(weather, stations, simulate):
    w = dict(weather)
    st_list = [dict(s) for s in stations]
    notices: List[str] = []
    sim = (simulate or "").strip().lower()

    if sim == "dense_fog":
        w.update({"visibility_km": 0.25, "humidity_pct": max(float(w.get("humidity_pct",80)), 86.0),
                  "temp_c": min(float(w.get("temp_c",11.0)), 10.5), "wind_speed_kmh": 4.0})
        notices.append("⚠ SIMULATED: dense_fog — visibility 0.25 km.")
    elif sim == "stale_station":
        for s in st_list: s["last_update"] = "2026-01-01T00:00:00+00:00"
        notices.append("⚠ SIMULATED: stale_station.")
    elif sim == "heatwave":
        w.update({"temp_c": 44.0, "humidity_pct": 20.0, "wind_speed_kmh": 8.0, "visibility_km": 5.0})
        notices.append("⚠ SIMULATED: heatwave — 44 °C.")
    elif sim == "no_nearby_station":
        for s in st_list: s["lat"] = float(s.get("lat", 28.6)) + 2.0
        notices.append("⚠ SIMULATED: no_nearby_station.")
    elif sim == "clean_day":
        w.update({"temp_c": 23.0, "humidity_pct": 42.0, "wind_speed_kmh": 12.0, "visibility_km": 15.0})
        for s in st_list: s["aqi"] = 45.0
        notices.append("⚠ SIMULATED: clean_day — AQI 45.")
    return w, st_list, notices


# ── Spoken summary ─────────────────────────────────────────────────────────

def _build_spoken_summary(decision, weighted_aqi, weather, flags):
    vis = weather.get("visibility_km")
    wind_dir = weather.get("wind_dir_label") or ""
    aqi_str = f"AQI {int(round(weighted_aqi))}" if weighted_aqi is not None else "uncertain AQI"
    if "FOG_SAFETY_RISK" in flags:
        return f"Move practice indoors. Dense fog at {vis} km visibility creates safety risks and traps PM2.5."
    if decision == "MOVE_INDOORS":
        return f"Move practice indoors. {aqi_str} with {wind_dir} winds means harmful PM2.5 exposure."
    if decision == "MODIFY":
        return f"Modify outdoor practice. {aqi_str} — shorten intense drills and monitor players."
    if decision == "CHECK_MANUALLY":
        return f"Check ground conditions manually. {aqi_str} confidence is low — no fresh nearby monitors."
    return f"Outdoor practice looks fine. {aqi_str} with {vis} km visibility and {wind_dir} winds."


# ── TTS ────────────────────────────────────────────────────────────────────

def synthesize_polly_mp3_base64(text: str) -> Optional[str]:
    if os.getenv("ENABLE_POLLY_TTS", "").lower() not in ("1", "true", "yes"):
        return None
    try:
        import boto3
        polly = boto3.client("polly", region_name=os.getenv("AWS_REGION", "ap-south-1"))
        resp = polly.synthesize_speech(Text=text, OutputFormat="mp3",
                                       VoiceId=os.getenv("POLLY_VOICE_ID", "Kajal"),
                                       Engine="neural", LanguageCode="en-IN")
        return base64.b64encode(resp["AudioStream"].read()).decode("utf-8")
    except Exception:
        return None


def transcribe_audio_bytes(audio_base64=None, fallback_text=None):
    if fallback_text and fallback_text.strip():
        return fallback_text.strip()
    return "Can we practice outside right now?"


# ── Main pipeline ──────────────────────────────────────────────────────────

def advise_from_text(
    query: str,
    simulate: Optional[str] = None,
    transcript_override: Optional[str] = None,
    snapshot_path: Path = DEFAULT_SNAPSHOT_PATH,
    ground_id: Optional[str] = None,
    grounds: Optional[List[Dict[str, Any]]] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
) -> Dict[str, Any]:
    transcript = (transcript_override or query or "").strip()
    wkey = os.getenv("WKEY", "").strip()

    # 1. A location named in the query takes priority over browser GPS. This
    # lets chat follow-ups such as "what about Rohini?" answer for Rohini,
    # while GPS remains the fallback when no place can be resolved.
    resolved_lat, resolved_lon = lat, lon
    location_label = None

    place = _extract_location_from_query(transcript)
    if place and wkey:
        geo = _geocode_location(wkey, place)
        if geo:
            resolved_lat = geo["lat"]
            resolved_lon = geo["lon"]
            location_label = geo["name"]

    ground = _select_ground(
        transcript, grounds or DEFAULT_GROUNDS,
        ground_id=ground_id, lat=resolved_lat, lon=resolved_lon,
    )
    g_lat, g_lon = float(ground["lat"]), float(ground["lon"])

    # 2. Live weather for this exact location
    live_weather_ok = False
    live_weather = None
    if wkey:
        try:
            live_weather = fetch_weather_5factor(wkey, g_lat, g_lon)
            live_weather_ok = True
        except Exception:
            pass

    # 3. AQI snapshot (auto-refresh if stale)
    try:
        snap = _get_or_refresh_snapshot(snapshot_path)
    except RuntimeError:
        if CONTRACT_MOCK_PATH.exists():
            fb = json.loads(CONTRACT_MOCK_PATH.read_text(encoding="utf-8"))
            fb.update({"transcript": transcript, "is_cached": True})
            fb.setdefault("notices", []).append("No live data — mock only. Set WKEY and CPCB_KEY.")
            return fb
        raise

    raw_weather = live_weather if live_weather_ok else (snap.get("weather") or {})
    raw_stations = snap.get("stations") or []
    reading_time = snap.get("reading_time")

    # 4. Simulation overrides
    weather, stations, sim_notices = _apply_simulation_overrides(raw_weather, raw_stations, simulate)

    # 5. Score — use real wall clock; station last_update comes directly from CPCB
    scored = score_ground(ground, stations, weather)

    flags = scored["weather_flags"]
    policies = retrieve_policy_chunks(transcript, flags, top_k=3)
    citations = [p["title"] for p in policies]

    decision = scored["decision"]
    best_ground = "indoor_sports_complex" if decision == "MOVE_INDOORS" else ground["ground_id"]
    spoken_summary = _build_spoken_summary(decision, scored["weighted_aqi"], weather, flags)
    audio_b64 = synthesize_polly_mp3_base64(spoken_summary)

    notices: List[str] = []
    if not live_weather_ok:
        notices.append("⚠ Using cached weather — live fetch failed.")
    if snap.get("is_cached"):
        notices.append("Note: serving a cached AQI snapshot.")
    notices += list(scored.get("notices") or [])
    notices += sim_notices

    policy_line = (policies[0]["content"].splitlines()[0].lstrip("- ") if policies else "")
    aqi_str = str(scored["weighted_aqi"]) if scored["weighted_aqi"] is not None else "unavailable"

    # ground_name: prefer geocoded place name if we resolved one from text
    display_name = location_label or ground["name"]

    return {
        "transcript": transcript,
        "decision": decision,
        "best_ground": best_ground,
        "ground_name": display_name,
        "ground_lat": g_lat,
        "ground_lon": g_lon,
        "weighted_aqi": scored["weighted_aqi"],
        "confidence_tier": scored["confidence_tier"],
        "confidence_score": scored["confidence_score"],
        "reading_time": reading_time,
        "weather_fetched_at": weather.get("fetched_at"),
        "is_cached": bool(snap.get("is_cached", False)),
        "weather_flags": flags,
        "weather": {
            "temp_c": weather.get("temp_c"),
            "humidity_pct": weather.get("humidity_pct"),
            "wind_speed_kmh": weather.get("wind_speed_kmh"),
            "wind_dir_label": weather.get("wind_dir_label"),
            "wind_dir_deg": weather.get("wind_dir_deg"),
            "visibility_km": weather.get("visibility_km"),
            # WeatherAPI locality nearest to queried coords — shown as "near X"
            "location_name": weather.get("location_name"),
        },
        "spoken_summary": spoken_summary,
        "explanation": (f"Evaluated {display_name} — weighted AQI {aqi_str} "
                        f"({scored['confidence_tier']} confidence). {policy_line}").strip(),
        "citations": citations,
        "notices": notices,
        "audio_base64": audio_b64,
        "stations_breakdown": scored["stations_breakdown"],
    }


def advise_from_audio(
    audio_base64=None, simulate=None, fallback_text=None,
    snapshot_path=DEFAULT_SNAPSHOT_PATH, ground_id=None, grounds=None,
    lat=None, lon=None,
):
    transcript = transcribe_audio_bytes(audio_base64, fallback_text=fallback_text)
    return advise_from_text(query=transcript, simulate=simulate,
                            transcript_override=transcript,
                            snapshot_path=snapshot_path, ground_id=ground_id,
                            grounds=grounds, lat=lat, lon=lon)


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    body = event.get("body")
    payload = json.loads(body) if isinstance(body, str) else (body or event or {})
    path = (event.get("rawPath") or event.get("path") or "/advise").lower()

    lat = float(payload["lat"]) if payload.get("lat") is not None else None
    lon = float(payload["lon"]) if payload.get("lon") is not None else None

    kwargs = dict(simulate=payload.get("simulate"), ground_id=payload.get("ground_id"),
                  lat=lat, lon=lon)

    if "voice" in path or payload.get("audio_base64"):
        result = advise_from_audio(audio_base64=payload.get("audio_base64"),
                                   fallback_text=payload.get("query") or payload.get("transcript"),
                                   **kwargs)
    else:
        result = advise_from_text(
            query=payload.get("query") or payload.get("transcript") or "Can we practice?",
            **kwargs)

    return {"statusCode": 200,
            "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
            "body": json.dumps(result)}
