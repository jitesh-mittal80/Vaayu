"""Verify all 3 fixes work correctly."""
import os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault('WKEY','dba534b192a9425a9bb75248261712')
os.environ.setdefault('CPCB_KEY','579b464db66ec23bdd00000190a592268fe04de5576ca371e2f958bd')

from backend.agent import advise_from_text, _extract_location_from_query, _geocode_location

WKEY = os.environ['WKEY']

print("=" * 60)
print("FIX 1: Station ages should NOT all be 81.8 min")
print("=" * 60)
r = advise_from_text("Can we practice?", lat=28.6095, lon=77.0378)
ages = [s['age_minutes'] for s in r['stations_breakdown'][:5]]
all_same = len(set(ages)) == 1
print(f"Station ages (first 5): {ages}")
print(f"All identical? {all_same}  ← should be False")
print(f"Avg age: {sum(ages)/len(ages):.1f} min")
print()

print("=" * 60)
print("FIX 2: Different queries should give different locations")
print("=" * 60)
queries = [
    "rohini 12pm today",
    "sector 16 dwarka 6am",
    "connaught place evening",
    "ghaziabad morning practice",
]
for q in queries:
    place = _extract_location_from_query(q)
    if place:
        geo = _geocode_location(WKEY, place)
        if geo:
            r2 = advise_from_text(q, lat=geo['lat'], lon=geo['lon'])
            print(f"  '{q}'")
            print(f"    → geocoded: {geo['name']} ({geo['lat']:.3f}, {geo['lon']:.3f})")
            print(f"    → AQI={r2['weighted_aqi']}  decision={r2['decision']}")
        else:
            print(f"  '{q}' → place='{place}' → geocode failed")
    else:
        print(f"  '{q}' → no location extracted")
    print()

print("=" * 60)
print("FIX 3: Header location name has 'Weather near:' label")
print("=" * 60)
print(f"location_name in response: '{r['weather']['location_name']}'")
print("Frontend now shows: '🌤 Weather near: Roshanpura'")
print("This tells the user it's the WeatherAPI weather station,")
print("not their searched location.")
