from backend.scoring import score_ground


def test_close_fresh_beats_far_stale():
    ground = {"ground_id": "main_ground", "lat": 28.6095, "lon": 77.0378}
    weather = {
        "temp_c": 18.0,
        "humidity_pct": 55.0,
        "wind_speed_kmh": 8.0,
        "wind_dir_deg": 315.0,
        "visibility_km": 2.5,
    }
    stations = [
        {
            "station_id": "near_stale",
            "lat": 28.6120,
            "lon": 77.0400,
            "aqi": 380,
            "last_update": "2026-12-17T09:00:00+05:30",
        },
        {
            "station_id": "far_fresh",
            "lat": 28.6396,
            "lon": 77.1463,
            "aqi": 210,
            "last_update": "2026-12-17T13:30:00+05:30",
        },
    ]
    res = score_ground(ground, stations, weather, now_iso="2026-12-17T13:41:00+05:30")
    assert res["weighted_aqi"] < 295
    assert res["decision"] in ("PRACTICE", "MODIFY", "MOVE_INDOORS", "CHECK_MANUALLY")
    assert res["confidence_tier"] in ("HIGH", "MEDIUM", "LOW")


def test_dense_fog_forces_move_indoors_even_at_moderate_aqi():
    ground = {"ground_id": "main_ground", "lat": 28.6095, "lon": 77.0378}
    weather = {
        "temp_c": 11.0,
        "humidity_pct": 85.0,
        "wind_speed_kmh": 4.0,
        "wind_dir_deg": 300.0,
        "visibility_km": 0.3,
    }
    stations = [
        {
            "station_id": "local_st",
            "lat": 28.6091,
            "lon": 77.0325,
            "aqi": 140,
            "last_update": "2026-12-17T13:35:00+05:30",
        }
    ]
    res = score_ground(ground, stations, weather, now_iso="2026-12-17T13:41:00+05:30")
    assert "FOG_SAFETY_RISK" in res["weather_flags"]
    assert "HIGH_STAGNATION" in res["weather_flags"]
    assert res["decision"] == "MOVE_INDOORS"


def test_no_fresh_stations_returns_check_manually():
    ground = {"ground_id": "remote_ground", "lat": 30.1453, "lon": 78.7806}
    weather = {
        "temp_c": 16.0,
        "humidity_pct": 50.0,
        "wind_speed_kmh": 7.0,
        "wind_dir_deg": 180.0,
        "visibility_km": 4.0,
    }
    stations = [
        {
            "station_id": "old_st",
            "lat": 30.2000,
            "lon": 78.8000,
            "aqi": 120,
            "last_update": "2026-12-17T05:00:00+05:30",
        }
    ]
    res = score_ground(ground, stations, weather, now_iso="2026-12-17T13:41:00+05:30")
    assert res["decision"] == "CHECK_MANUALLY"
    assert res["confidence_tier"] == "LOW"

