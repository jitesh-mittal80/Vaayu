"""Run this once to refresh snapshot with real per-station last_update timestamps."""
import os, sys
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault('WKEY', 'dba534b192a9425a9bb75248261712')
os.environ.setdefault('CPCB_KEY', '579b464db66ec23bdd00000190a592268fe04de5576ca371e2f958bd')

from backend.ingest import run_ingestion
from backend.scoring import parse_iso_timestamp

result = run_ingestion(city=None)
now = datetime.now(timezone.utc)

print(f"reading_time : {result['reading_time']}")
print(f"stations     : {len(result['stations'])}")
print()
print("Sample station last_update values (should be CPCB report times, not reading_time):")
for s in result['stations'][:5]:
    lu = s['last_update']
    try:
        lu_dt = parse_iso_timestamp(lu)
        age = (now - lu_dt).total_seconds() / 60
        print(f"  {s['station_id'][:38]:38}  last_update={lu}  age={age:.1f} min")
    except Exception as e:
        print(f"  {s['station_id'][:38]:38}  ERROR: {e}")
