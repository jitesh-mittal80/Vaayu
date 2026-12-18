"""Location extraction and resolution cases used by the advisor chat."""
import backend.agent as agent
from backend.agent import _extract_location_from_query


def test_extracts_short_what_about_follow_up():
    assert _extract_location_from_query("what about rohini?") == "rohini"


def test_extracts_location_from_safety_question():
    assert _extract_location_from_query("is connaught place safe for cricket?") == "connaught place"


def test_does_not_treat_a_pronoun_as_a_location():
    assert _extract_location_from_query("what about it?") is None


def test_does_not_geocode_generic_venue_name():
    assert _extract_location_from_query("Can we do 90 min fielding at Main Ground at 7 AM?") is None


def test_extracts_place_after_for_in_chat_follow_up():
    assert _extract_location_from_query("okay for dwarka sector 16A") == "dwarka sector 16A"
    assert _extract_location_from_query("for rohini") == "rohini"


def test_does_not_treat_a_request_as_a_location():
    assert _extract_location_from_query("give me details to play at 12 pm today") is None


def test_named_chat_location_overrides_gps_coordinates(monkeypatch):
    monkeypatch.setenv("WKEY", "test-key")
    monkeypatch.setattr(
        agent,
        "_geocode_location",
        lambda _key, place: {"lat": 28.73, "lon": 77.12, "name": place.title()},
    )
    monkeypatch.setattr(
        agent,
        "fetch_weather_5factor",
        lambda *_args: {
            "temp_c": 22, "humidity_pct": 45, "wind_speed_kmh": 8,
            "wind_dir_deg": 270, "wind_dir_label": "W", "visibility_km": 8,
        },
    )
    monkeypatch.setattr(agent, "retrieve_policy_chunks", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(
        agent,
        "_get_or_refresh_snapshot",
        lambda *_args: {
            "reading_time": "2026-12-18T05:00:00+00:00",
            "is_cached": False,
            "stations": [{
                "station_id": "station", "lat": 28.73, "lon": 77.12,
                "aqi": 110, "last_update": "2030-01-01T00:00:00+00:00",
            }],
        },
    )

    result = agent.advise_from_text("what about rohini?", lat=28.6145, lon=77.0211)

    assert result["ground_name"] == "Rohini"
    assert result["ground_lat"] == 28.73
    assert result["ground_lon"] == 77.12
