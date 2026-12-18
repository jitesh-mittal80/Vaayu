import sys, json, os
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault('WKEY','dba534b192a9425a9bb75248261712')
os.environ.setdefault('CPCB_KEY','579b464db66ec23bdd00000190a592268fe04de5576ca371e2f958bd')

from backend.ingest import load_snapshot, DEFAULT_SNAPSHOT_PATH, fetch_cpcb_records, aggregate_station_aqi
from backend.scoring import parse_iso_timestamp

# ── Issue 1: What is "Roshanpura" / "Palam" in the header? ───────────────
print("=" * 60)
print("ISSUE 1: What does the header location name mean?")
print("=" * 60)
from backend.ingest import fetch_weather_5factor
w = fetch_weather_5factor(os.environ['WKEY'], 28.615, 77.021)
print(f"WeatherAPI location_name for (28.615, 77.021): '{w['location_name']}'")
print("This is the nearest WeatherAPI locality to those coords.")
print(f"Temp={w['temp_c']}C  Vis={w['visibility_km']}km  Wind={w['wind_speed_kmh']}kmh {w['wind_dir_label']}")
print()

# ── Issue 2: Why is advisor giving same response? ─────────────────────────
print("=" * 60)
print("ISSUE 2: Advisor same response for different queries")
print("=" * 60)
print("The chat sends the TEXT to /advise but always uses the")
print("same GPS coords. The backend ignores time/location text")
print("in the query — it scores the same ground with same data.")
print()
print("'sector 16 dwarka 12 pm' vs 'rohini 12pm' → both use")
print("your GPS lat/lon, so both get the same weighted AQI.")
print()

# ── Issue 3: Why 81.8 min always? ────────────────────────────────────────
print("=" * 60)
print("ISSUE 3: Every station shows exactly 81.8 min old")
print("=" * 60)
snap = load_snapshot(DEFAULT_SNAPSHOT_PATH)
reading_time = snap['reading_time']
rt_dt = parse_iso_timestamp(reading_time)
print(f"Snapshot reading_time: {reading_time}")
print(f"All stations have last_update = reading_time (stamped at ingest)")
print()

# Check what CPCB actually says right now
print("Fetching LIVE CPCB data to check real last_update values...")
records = fetch_cpcb_records(os.environ['CPCB_KEY'], city='Delhi', limit=100)
stations = aggregate_station_aqi(records)
now = datetime.now(timezone.utc)
print(f"Now (UTC): {now.isoformat()}")
for s in stations[:5]:
    lu = s['last_update']
    lu_dt = parse_iso_timestamp(lu)
    age = (now - lu_dt).total_seconds() / 60
    print(f"  {s['station_name'][:40]:40} last_update={lu}  real_age={age:.1f} min")

print()
print("FIX: Store the REAL last_update from CPCB in the snapshot,")
print("     not the snapshot reading_time. Each station has its own")
print("     reporting time and they vary.")
