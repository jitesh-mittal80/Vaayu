import os, json, requests

API_KEY = os.environ["CPCB_KEY"]
URL = "https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"

all_records = []
offset = 0
limit = 1000

while True:
    r = requests.get(URL, params={
        "api-key": API_KEY,
        "format": "json",
        "limit": limit,
        "offset": offset,
    }, timeout=20)
    r.raise_for_status()
    records = r.json().get("records", [])
    if not records:
        break
    all_records.extend(records)
    print(f"Fetched offset={offset}, batch={len(records)}, total={len(all_records)}")
    offset += limit

with open("backend/cpcb_snapshot.json", "w") as f:
    json.dump(all_records, f, indent=2)
print("Saved backend/cpcb_snapshot.json")
