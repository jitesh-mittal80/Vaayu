from collections import defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional
import urllib.parse
import urllib.request

CPCB_RESOURCE_URL = "https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
WEATHERAPI_CURRENT_URL = "https://api.weatherapi.com/v1/current.json"
DEFAULT_SNAPSHOT_PATH = Path(__file__).resolve().parent / "latest_snapshot.json"


def _http_get_json(url: str, params: Dict[str, Any], timeout: int = 15) -> Dict[str, Any]:
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    full_url = f"{url}?{query}" if query else url
    req = urllib.request.Request(full_url, headers={"User-Agent": "ClearAirWindow/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_weather_5factor(api_key: str, lat: float, lon: float) -> Dict[str, Any]:
    payload = _http_get_json(WEATHERAPI_CURRENT_URL, {"key": api_key, "q": f"{lat},{lon}"})
    if "error" in payload:
        raise RuntimeError(f"WeatherAPI error: {payload['error']}")
    cur = payload["current"]
    return {
        "location_name": payload.get("location", {}).get("name"),
        "temp_c": float(cur["temp_c"]),
        "humidity_pct": float(cur["humidity"]),
        "wind_speed_kmh": float(cur["wind_kph"]),
        "wind_dir_deg": float(cur["wind_degree"]),
        "wind_dir_label": str(cur.get("wind_dir", "")),
        "visibility_km": float(cur["vis_km"]),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }


def fetch_cpcb_records(api_key: str, city: Optional[str] = None, limit: int = 1000) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    offset = 0
    while True:
        params: Dict[str, Any] = {
            "api-key": api_key,
            "format": "json",
            "limit": limit,
            "offset": offset,
        }
        if city:
            params["filters[city]"] = city
        data = _http_get_json(CPCB_RESOURCE_URL, params)
        batch = data.get("records") or []
        if not batch:
            break
        records.extend(batch)
        if len(batch) < limit:
            break
        offset += limit
    return records


def aggregate_station_aqi(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[str, Dict[str, Any]] = {}
    pollutants_by_station: Dict[str, Dict[str, float]] = defaultdict(dict)
    # A station has multiple pollutant rows. Keep each row's timestamp so
    # that the age belongs to the pollutant that actually sets its AQI.
    pollutant_updates: Dict[str, Dict[str, str]] = defaultdict(dict)

    for row in records:
        station_name = (row.get("station") or "").strip()
        if not station_name:
            continue

        try:
            lat = float(row.get("latitude"))
            lon = float(row.get("longitude"))
        except (TypeError, ValueError):
            continue

        pollutant = (row.get("pollutant_id") or "").strip().upper()
        raw_val = row.get("avg_value")
        try:
            sub_idx = float(raw_val)
        except (TypeError, ValueError):
            continue

        station_id = station_name.lower().replace(" ", "_").replace(",", "")
        if station_id not in grouped:
            grouped[station_id] = {
                "station_id": station_id,
                "station_name": station_name,
                "city": row.get("city"),
                "lat": lat,
                "lon": lon,
                "last_update": row.get("last_update"),
            }
        elif row.get("last_update"):
            grouped[station_id]["last_update"] = row.get("last_update")

        if pollutant:
            pollutants_by_station[station_id][pollutant] = sub_idx
            if row.get("last_update"):
                pollutant_updates[station_id][pollutant] = str(row["last_update"])

    stations: List[Dict[str, Any]] = []
    for st_id, meta in grouped.items():
        p_map = pollutants_by_station[st_id]
        has_pm = ("PM2.5" in p_map) or ("PM10" in p_map)
        if len(p_map) >= 3 and has_pm:
            dominant_pollutant = max(p_map, key=p_map.get)
            stations.append({
                **meta,
                "last_update": (
                    pollutant_updates[st_id].get(dominant_pollutant)
                    or meta.get("last_update")
                ),
                "aqi": round(max(p_map.values()), 1),
                "dominant_pollutant": dominant_pollutant,
                "pollutant_count": len(p_map),
                "pollutants": p_map,
            })
    return stations


def save_snapshot(snapshot: Dict[str, Any], path: Path = DEFAULT_SNAPSHOT_PATH) -> None:
    path.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")


def load_snapshot(path: Path = DEFAULT_SNAPSHOT_PATH) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    # Preserve is_cached from file; it's set to False on fresh writes
    # but callers may set it True when serving stale data
    return data


def write_dynamodb_stations(stations: List[Dict[str, Any]], table_name: str, region: str = "ap-south-1") -> int:
    import boto3

    ddb = boto3.resource("dynamodb", region_name=region)
    table = ddb.Table(table_name)
    written = 0
    for st in stations:
        item = {
            "station_id": st["station_id"],
            "timestamp": str(st.get("last_update") or datetime.now(timezone.utc).isoformat()),
            "station_name": st["station_name"],
            "city": st.get("city") or "",
            "lat": str(st["lat"]),
            "lon": str(st["lon"]),
            "aqi": str(st["aqi"]),
            "pollutant_count": int(st["pollutant_count"]),
        }
        table.put_item(Item=item)
        written += 1
    return written


def run_ingestion(
    ground_lat: float = 28.6095,
    ground_lon: float = 77.0378,
    city: Optional[str] = "Delhi",
    snapshot_path: Path = DEFAULT_SNAPSHOT_PATH,
) -> Dict[str, Any]:
    wkey = os.getenv("WKEY", "").strip()
    cpcb_key = os.getenv("CPCB_KEY", "").strip()
    ddb_table = os.getenv("DYNAMODB_TABLE", "").strip()
    aws_region = os.getenv("AWS_REGION", "ap-south-1").strip()

    try:
        if not wkey or not cpcb_key:
            raise RuntimeError("Missing WKEY or CPCB_KEY in environment")
        weather = fetch_weather_5factor(wkey, ground_lat, ground_lon)
        raw_records = fetch_cpcb_records(cpcb_key, city=city)
        stations = aggregate_station_aqi(raw_records)
        if not stations:
            raise RuntimeError("No stations met the >=3 pollutants + PM2.5/PM10 rule")

        snapshot = {
            "reading_time": datetime.now(timezone.utc).isoformat(),
            "is_cached": False,
            "weather": weather,
            "stations": stations,
        }
        save_snapshot(snapshot, snapshot_path)

        if ddb_table:
            write_dynamodb_stations(stations, ddb_table, aws_region)

        return snapshot
    except Exception as exc:
        cached = load_snapshot(snapshot_path)
        if cached is not None:
            cached["fallback_reason"] = str(exc)
            return cached
        raise


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    lat = float(event.get("lat", 28.6095))
    lon = float(event.get("lon", 77.0378))
    city = event.get("city", "Delhi")
    snap = run_ingestion(ground_lat=lat, ground_lon=lon, city=city)
    return {
        "statusCode": 200,
        "station_count": len(snap.get("stations", [])),
        "is_cached": snap.get("is_cached", False),
        "reading_time": snap.get("reading_time"),
    }


if __name__ == "__main__":
    result = run_ingestion()
    print(json.dumps({
        "reading_time": result.get("reading_time"),
        "is_cached": result.get("is_cached"),
        "weather": result.get("weather"),
        "stations_count": len(result.get("stations", [])),
        "sample_stations": result.get("stations", [])[:3],
    }, indent=2))

