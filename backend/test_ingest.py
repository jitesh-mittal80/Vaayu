"""Tests for preserving the timestamp of the pollutant that sets station AQI."""
from backend.ingest import aggregate_station_aqi


def test_station_uses_timestamp_of_dominant_pollutant():
    common = {
        "station": "Example Station",
        "city": "Delhi",
        "latitude": "28.61",
        "longitude": "77.04",
    }
    records = [
        {**common, "pollutant_id": "PM2.5", "avg_value": "211", "last_update": "18-12-2026 10:18:00"},
        {**common, "pollutant_id": "PM10", "avg_value": "160", "last_update": "18-12-2026 10:00:00"},
        {**common, "pollutant_id": "NO2", "avg_value": "30", "last_update": "18-12-2026 10:05:00"},
    ]

    stations = aggregate_station_aqi(records)

    assert len(stations) == 1
    assert stations[0]["aqi"] == 211.0
    assert stations[0]["dominant_pollutant"] == "PM2.5"
    assert stations[0]["last_update"] == "18-12-2026 10:18:00"
