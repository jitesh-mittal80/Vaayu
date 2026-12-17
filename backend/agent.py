import base64
import json
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional

from backend.ingest import DEFAULT_SNAPSHOT_PATH, load_snapshot
from backend.scoring import score_ground
from rag.retriever import retrieve_policy_chunks

CONTRACT_MOCK_PATH = Path(__file__).resolve().parent.parent / "contract" / "mock_response.json"

DEFAULT_GROUNDS: List[Dict[str, Any]] = [
    {
        "ground_id": "main_cricket_ground",
        "name": "Main Cricket Ground",
        "lat": 28.6095,
        "lon": 77.0378,
        "has_indoor_nets": False,
    },
    {
        "ground_id": "practice_turf_nets",
        "name": "Practice Turf / Nets",
        "lat": 28.6104,
        "lon": 77.0365,
        "has_indoor_nets": False,
    },
    {
        "ground_id": "indoor_sports_complex",
        "name": "Indoor Nets / Complex",
        "lat": 28.6112,
        "lon": 77.0352,
        "has_indoor_nets": True,
    },
]


def _select_ground(
    query: str,
    grounds: List[Dict[str, Any]],
    ground_id: Optional[str] = None,
) -> Dict[str, Any]:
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



def _apply_simulation_overrides(
    weather: Dict[str, Any],
    stations: List[Dict[str, Any]],
    simulate: Optional[str],
) -> tuple[Dict[str, Any], List[Dict[str, Any]], List[str]]:
    w = dict(weather)
    st_list = [dict(s) for s in stations]
    extra_notices: List[str] = []

    sim = (simulate or "").strip().lower()
    if sim == "dense_fog":
        w["visibility_km"] = 0.25
        w["humidity_pct"] = max(float(w.get("humidity_pct", 80)), 86.0)
        w["temp_c"] = min(float(w.get("temp_c", 11.0)), 10.5)
        w["wind_speed_kmh"] = min(float(w.get("wind_speed_kmh", 4.0)), 4.0)
        extra_notices.append("Simulation active: dense_fog (visibility < 0.5 km).")
    elif sim == "stale_station":
        for st in st_list:
            st["last_update"] = "2026-01-01T00:00:00+00:00"
        extra_notices.append("Simulation active: stale_station (timestamps forced old).")

    return w, st_list, extra_notices


def _build_spoken_summary(decision: str, weighted_aqi: Optional[float], weather: Dict[str, Any], flags: List[str]) -> str:
    vis = weather.get("visibility_km")
    wind_dir = weather.get("wind_dir_label") or ""
    aqi_part = f"Weighted AQI is {weighted_aqi}" if weighted_aqi is not None else "Live station AQI is uncertain"

    if "FOG_SAFETY_RISK" in flags:
        return f"{decision.replace('_', ' ').title()}. {aqi_part}, with low visibility at {vis} km—keep play indoors."
    if decision == "MOVE_INDOORS":
        return f"Move practice indoors. {aqi_part} with {wind_dir} winds—avoid heavy outdoor exertion."
    if decision == "MODIFY":
        return f"Modify outdoor practice. {aqi_part}—shorten intense drills and monitor players closely."
    if decision == "CHECK_MANUALLY":
        return f"Check ground conditions manually. {aqi_part} with limited fresh monitor confidence."
    return f"Outdoor practice looks fine. {aqi_part} with {vis} km visibility."


def synthesize_polly_mp3_base64(text: str) -> Optional[str]:
    """Optional Amazon Polly synthesis; returns None cleanly if AWS credentials/boto3 aren't configured."""
    if not os.getenv("ENABLE_POLLY_TTS", "").lower() in ("1", "true", "yes"):
        return None
    try:
        import boto3

        region = os.getenv("AWS_REGION", "ap-south-1")
        polly = boto3.client("polly", region_name=region)
        resp = polly.synthesize_speech(
            Text=text,
            OutputFormat="mp3",
            VoiceId=os.getenv("POLLY_VOICE_ID", "Kajal"),
            Engine="neural",
        )
        audio_bytes = resp["AudioStream"].read()
        return base64.b64encode(audio_bytes).decode("utf-8")
    except Exception:
        return None


def transcribe_audio_bytes(audio_base64: Optional[str], fallback_text: Optional[str] = None) -> str:
    """
    Placeholder/hook for speech-to-text.
    In local/dev mode, uses fallback_text or a clear prompt if no STT backend is wired yet.
    """
    if fallback_text and fallback_text.strip():
        return fallback_text.strip()
    if audio_base64:
        return "Can we practice outside right now?"
    return "Should we practice outdoors today?"


def advise_from_text(
    query: str,
    simulate: Optional[str] = None,
    transcript_override: Optional[str] = None,
    snapshot_path: Path = DEFAULT_SNAPSHOT_PATH,
    ground_id: Optional[str] = None,
    grounds: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:

    transcript = (transcript_override or query or "").strip()
    snap = load_snapshot(snapshot_path)

    if not snap:
        if CONTRACT_MOCK_PATH.exists():
            fallback = json.loads(CONTRACT_MOCK_PATH.read_text(encoding="utf-8"))
            fallback["transcript"] = transcript
            fallback["is_cached"] = True
            return fallback
        raise RuntimeError("No snapshot or mock_response.json available")

    ground = _select_ground(transcript, grounds or DEFAULT_GROUNDS, ground_id=ground_id)
    raw_weather = snap.get("weather") or {}
    raw_stations = snap.get("stations") or []

    weather, stations, sim_notices = _apply_simulation_overrides(raw_weather, raw_stations, simulate)
    scored = score_ground(ground, stations, weather)

    flags = scored["weather_flags"]
    policies = retrieve_policy_chunks(transcript, flags, top_k=3)
    citations = [p["title"] for p in policies]

    decision = scored["decision"]
    best_ground = "indoor_sports_complex" if decision == "MOVE_INDOORS" else ground["ground_id"]
    spoken_summary = _build_spoken_summary(decision, scored["weighted_aqi"], weather, flags)
    audio_b64 = synthesize_polly_mp3_base64(spoken_summary)

    notices = list(snap.get("notices") or []) + list(scored.get("notices") or []) + sim_notices
    if snap.get("is_cached"):
        notices.append("Using cached snapshot fallback.")

    explanation = (
        f"Evaluated {ground['name']} with weighted AQI {scored['weighted_aqi']} "
        f"({scored['confidence_tier']} confidence). "
        + (policies[0]["content"].splitlines()[0].lstrip("- ") if policies else "")
    ).strip()

    return {
        "transcript": transcript,
        "decision": decision,
        "best_ground": best_ground,
        "weighted_aqi": scored["weighted_aqi"],
        "confidence_tier": scored["confidence_tier"],
        "confidence_score": scored["confidence_score"],
        "reading_time": snap.get("reading_time"),
        "is_cached": bool(snap.get("is_cached", False)),
        "weather_flags": flags,
        "weather": {
            "temp_c": weather.get("temp_c"),
            "humidity_pct": weather.get("humidity_pct"),
            "wind_speed_kmh": weather.get("wind_speed_kmh"),
            "wind_dir_label": weather.get("wind_dir_label"),
            "visibility_km": weather.get("visibility_km"),
        },
        "spoken_summary": spoken_summary,
        "explanation": explanation,
        "citations": citations,
        "notices": notices,
        "audio_base64": audio_b64,
        "stations_breakdown": scored["stations_breakdown"],
    }


def advise_from_audio(
    audio_base64: Optional[str] = None,
    simulate: Optional[str] = None,
    fallback_text: Optional[str] = None,
    snapshot_path: Path = DEFAULT_SNAPSHOT_PATH,
    ground_id: Optional[str] = None,
    grounds: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    transcript = transcribe_audio_bytes(audio_base64, fallback_text=fallback_text)
    return advise_from_text(
        query=transcript,
        simulate=simulate,
        transcript_override=transcript,
        snapshot_path=snapshot_path,
        ground_id=ground_id,
        grounds=grounds,
    )


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    body = event.get("body")
    if isinstance(body, str):
        payload = json.loads(body or "{}")
    elif isinstance(body, dict):
        payload = body
    else:
        payload = event or {}

    path = (event.get("rawPath") or event.get("path") or "/advise").lower()
    simulate = payload.get("simulate")
    ground_id=payload.get("ground_id")

    if "voice" in path or payload.get("audio_base64"):
        result = advise_from_audio(
            audio_base64=payload.get("audio_base64"),
            simulate=simulate,
            fallback_text=payload.get("query") or payload.get("transcript"),
        )
    else:
        result = advise_from_text(
            query=payload.get("query") or payload.get("transcript") or "Can we practice outside?",
            simulate=simulate,
        )

    return {
        "statusCode": 200,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
        },
        "body": json.dumps(result),
    }