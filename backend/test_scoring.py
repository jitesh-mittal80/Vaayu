"""
Unit tests for scoring.py — covers all 9 cases from SRS build doc Step 1.2.
Run from project root:  python -m pytest backend/test_scoring.py -v
"""
import sys
from pathlib import Path

# Allow running with:  python -m pytest backend/test_scoring.py  (from project root)
# and also:            python -m pytest  (from inside /backend)
sys.path.insert(0, str(Path(__file__).resolve().parent))

from scoring import haversine_km, score_ground, evaluate_weather_flags


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _ground(lat=28.6095, lon=77.0378, gid="main_ground"):
    return {"ground_id": gid, "lat": lat, "lon": lon}


def _station(station_id, lat, lon, aqi, last_update):
    return {"station_id": station_id, "lat": lat, "lon": lon, "aqi": aqi, "last_update": last_update}


CLEAR_WEATHER = {
    "temp_c": 22.0, "humidity_pct": 45.0,
    "wind_speed_kmh": 10.0, "wind_dir_deg": 270.0, "visibility_km": 8.0,
}
NOW = "2026-12-17T14:00:00+05:30"


# ---------------------------------------------------------------------------
# Case 1: Close + stale vs far + fresh — stale excluded, only far_fresh counts
# ---------------------------------------------------------------------------
def test_close_stale_vs_far_fresh():
    stations = [
        _station("close_stale", 28.6120, 77.0400, aqi=380, last_update="2026-12-17T05:00:00+05:30"),
        _station("far_fresh",   28.6396, 77.1463, aqi=90,  last_update="2026-12-17T13:50:00+05:30"),
    ]
    res = score_ground(_ground(), stations, CLEAR_WEATHER, now_iso=NOW)
    # close_stale is > 180 min old so it's excluded; only far_fresh counts
    # With a single distant downwind station the weight sum may be LOW → CHECK_MANUALLY
    assert res["stations_breakdown"] == [] or len(res["stations_breakdown"]) == 1
    # Only far_fresh AQI (90) can influence result — no inflated stale AQI
    if res["weighted_aqi"] is not None:
        assert res["weighted_aqi"] < 200, "Stale high-AQI station must NOT influence result"
    # Decision must be one of the four valid enums
    assert res["decision"] in ("PRACTICE", "MODIFY", "MOVE_INDOORS", "CHECK_MANUALLY")


# ---------------------------------------------------------------------------
# Case 2: Two equidistant stations, one upwind one downwind — upwind gets more weight
# ---------------------------------------------------------------------------
def test_upwind_gets_more_weight_than_downwind():
    # Wind FROM north (0°): a station to the north of the ground is upwind
    north_station = _station("north_upwind", 28.6500, 77.0378, aqi=200, last_update="2026-12-17T13:50:00+05:30")
    south_station = _station("south_down",   28.5700, 77.0378, aqi=200, last_update="2026-12-17T13:50:00+05:30")
    weather = {**CLEAR_WEATHER, "wind_dir_deg": 0.0, "wind_speed_kmh": 10.0}
    res = score_ground(_ground(), [north_station, south_station], weather, now_iso=NOW)
    # Find rows by id
    rows = {r["station_id"]: r for r in res["stations_breakdown"]}
    assert rows["north_upwind"]["weight_pct"] > rows["south_down"]["weight_pct"]


def test_station_breakdown_exposes_each_station_report_time():
    stations = [
        _station("older", 28.6100, 77.0380, aqi=150, last_update="2026-12-17T13:42:00+05:30"),
        _station("newer", 28.6110, 77.0390, aqi=155, last_update="2026-12-17T13:55:00+05:30"),
    ]
    res = score_ground(_ground(), stations, CLEAR_WEATHER, now_iso=NOW)
    rows = {row["station_id"]: row for row in res["stations_breakdown"]}

    assert rows["older"]["age_minutes"] == 18.0
    assert rows["newer"]["age_minutes"] == 5.0
    assert rows["older"]["reported_at"] != rows["newer"]["reported_at"]


# ---------------------------------------------------------------------------
# Case 3: All stations older than 180 min → LOW confidence, no AQI
# ---------------------------------------------------------------------------
def test_all_stations_stale_returns_low_no_aqi():
    stations = [
        _station("old1", 28.6100, 77.0380, aqi=250, last_update="2026-12-17T07:00:00+05:30"),
        _station("old2", 28.6200, 77.0400, aqi=180, last_update="2026-12-17T06:00:00+05:30"),
    ]
    res = score_ground(_ground(), stations, CLEAR_WEATHER, now_iso=NOW)
    assert res["confidence_tier"] == "LOW"
    assert res["weighted_aqi"] is None
    assert res["decision"] == "CHECK_MANUALLY"


# ---------------------------------------------------------------------------
# Case 4: Empty station list → no crash, LOW confidence
# ---------------------------------------------------------------------------
def test_empty_station_list_no_crash():
    res = score_ground(_ground(), [], CLEAR_WEATHER, now_iso=NOW)
    assert res["confidence_tier"] == "LOW"
    assert res["weighted_aqi"] is None
    assert res["decision"] == "CHECK_MANUALLY"


# ---------------------------------------------------------------------------
# Case 5: Wind from 350°, station bearing 10° — wrap-around cosine works
# ---------------------------------------------------------------------------
def test_wind_wraparound_does_not_crash():
    # Wind from 350°, station almost directly upwind at ~10° bearing from ground
    station = _station("north_wrap", 28.6600, 77.0378, aqi=120, last_update="2026-12-17T13:50:00+05:30")
    weather = {**CLEAR_WEATHER, "wind_dir_deg": 350.0, "wind_speed_kmh": 10.0}
    res = score_ground(_ground(), [station], weather, now_iso=NOW)
    assert res["weighted_aqi"] is not None  # should not crash
    # Station is roughly upwind (wind from 350, station is north at ~0°)
    rows = res["stations_breakdown"]
    assert len(rows) == 1


# ---------------------------------------------------------------------------
# Case 6: Visibility 0.35 km with moderate AQI → still MOVE_INDOORS
# ---------------------------------------------------------------------------
def test_fog_forces_indoors_with_moderate_aqi():
    stations = [
        _station("local", 28.6091, 77.0325, aqi=140, last_update="2026-12-17T13:50:00+05:30"),
    ]
    foggy_weather = {
        "temp_c": 11.0, "humidity_pct": 85.0,
        "wind_speed_kmh": 4.0, "wind_dir_deg": 300.0, "visibility_km": 0.35,
    }
    res = score_ground(_ground(), stations, foggy_weather, now_iso=NOW)
    assert "FOG_SAFETY_RISK" in res["weather_flags"]
    assert res["decision"] == "MOVE_INDOORS"


# ---------------------------------------------------------------------------
# Case 7: Humid coastal weather at 30 °C — no stagnation flag (temp not < 14)
# ---------------------------------------------------------------------------
def test_humid_coastal_at_30c_no_stagnation():
    coastal_weather = {
        "temp_c": 30.0, "humidity_pct": 85.0,
        "wind_speed_kmh": 3.0, "wind_dir_deg": 180.0, "visibility_km": 6.0,
    }
    flags = evaluate_weather_flags(coastal_weather)
    assert "HIGH_STAGNATION" not in flags
    assert "FOG_SAFETY_RISK" not in flags


# ---------------------------------------------------------------------------
# Case 8: HIGH_STAGNATION requires temp < 14 AND (humidity > 70 OR wind < 6)
# ---------------------------------------------------------------------------
def test_stagnation_or_condition():
    # Cold + humid but calm — should flag
    w1 = {"temp_c": 10.0, "humidity_pct": 75.0, "wind_speed_kmh": 8.0, "visibility_km": 2.0, "wind_dir_deg": 0.0}
    assert "HIGH_STAGNATION" in evaluate_weather_flags(w1)

    # Cold + calm but dry — should flag
    w2 = {"temp_c": 10.0, "humidity_pct": 50.0, "wind_speed_kmh": 3.0, "visibility_km": 2.0, "wind_dir_deg": 0.0}
    assert "HIGH_STAGNATION" in evaluate_weather_flags(w2)

    # Cold but neither humid nor calm — no stagnation
    w3 = {"temp_c": 10.0, "humidity_pct": 50.0, "wind_speed_kmh": 10.0, "visibility_km": 2.0, "wind_dir_deg": 0.0}
    assert "HIGH_STAGNATION" not in evaluate_weather_flags(w3)


# ---------------------------------------------------------------------------
# Case 9: AQI > 200 → MOVE_INDOORS
# ---------------------------------------------------------------------------
def test_very_poor_aqi_move_indoors():
    stations = [
        _station("bad_st", 28.6100, 77.0380, aqi=350, last_update="2026-12-17T13:50:00+05:30"),
    ]
    res = score_ground(_ground(), stations, CLEAR_WEATHER, now_iso=NOW)
    assert res["decision"] == "MOVE_INDOORS"
    assert res["weighted_aqi"] is not None and res["weighted_aqi"] > 200


# ---------------------------------------------------------------------------
# Case 10: AQI > 100 with stagnation → MODIFY
# ---------------------------------------------------------------------------
def test_moderate_aqi_plus_stagnation_is_modify():
    stations = [
        _station("mid_st", 28.6100, 77.0380, aqi=130, last_update="2026-12-17T13:50:00+05:30"),
    ]
    stagnant_weather = {
        "temp_c": 11.0, "humidity_pct": 75.0,
        "wind_speed_kmh": 3.0, "wind_dir_deg": 270.0, "visibility_km": 2.0,
    }
    res = score_ground(_ground(), stations, stagnant_weather, now_iso=NOW)
    assert "HIGH_STAGNATION" in res["weather_flags"]
    assert res["decision"] == "MODIFY"


# ---------------------------------------------------------------------------
# Case 11: Station at ground (distance ≈ 0) — no crash, alignment ignored
# ---------------------------------------------------------------------------
def test_station_at_ground_no_crash():
    stations = [
        _station("at_ground", 28.6095, 77.0378, aqi=150, last_update="2026-12-17T13:50:00+05:30"),
    ]
    res = score_ground(_ground(), stations, CLEAR_WEATHER, now_iso=NOW)
    assert res["weighted_aqi"] is not None
    assert abs(res["weighted_aqi"] - 150.0) < 1.0
