"""
Local development server for Clear Air Window.

Run from the project root:
    python -m backend.server
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# ── Load .env automatically ────────────────────────────────────────────────
def _load_env(*paths):
    for p in paths:
        path = Path(p)
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val

_load_env(_PROJECT_ROOT / ".env", _PROJECT_ROOT / "backend" / ".env")

from backend.agent import advise_from_audio, advise_from_text   # noqa: E402
from backend.ground_finder import scan_nearby_grounds            # noqa: E402


class AdvisoryHandler(BaseHTTPRequestHandler):

    def _send_json(self, status_code: int, payload: dict) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self) -> None:
        self._send_json(204, {})

    def do_GET(self) -> None:
        path = self.path.rstrip("/")
        if path == "/health":
            self._send_json(200, {
                "status": "ok",
                "wkey_set": bool(os.getenv("WKEY")),
                "cpcb_key_set": bool(os.getenv("CPCB_KEY")),
            })
        elif path == "/refresh":
            self._do_refresh()
        else:
            self._send_json(404, {"error": "Not found"})

    def _do_refresh(self):
        try:
            from backend.ingest import run_ingestion, DEFAULT_SNAPSHOT_PATH
            snap = run_ingestion(city=None, snapshot_path=DEFAULT_SNAPSHOT_PATH)
            self._send_json(200, {
                "refreshed": True,
                "reading_time": snap.get("reading_time"),
                "stations": len(snap.get("stations", [])),
            })
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body_bytes = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(body_bytes.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            self._send_json(400, {"error": "Invalid JSON body"})
            return

        path = self.path.rstrip("/").lower()
        query = payload.get("query") or payload.get("transcript") or "Can we practice outside?"
        simulate = payload.get("simulate")
        ground_id = payload.get("ground_id")

        try:
            lat = float(payload["lat"]) if payload.get("lat") is not None else None
            lon = float(payload["lon"]) if payload.get("lon") is not None else None
        except (TypeError, ValueError):
            lat = lon = None

        if path == "/refresh":
            self._do_refresh()
            return

        if path == "/nearby":
            self._do_nearby(payload, lat, lon)
            return

        try:
            kwargs = dict(simulate=simulate, ground_id=ground_id, lat=lat, lon=lon)
            if path == "/voice-advise" or payload.get("audio_base64"):
                result = advise_from_audio(
                    audio_base64=payload.get("audio_base64"),
                    fallback_text=query,
                    **kwargs,
                )
            elif path == "/advise":
                result = advise_from_text(query=query, **kwargs)
            else:
                self._send_json(404, {"error": f"Unknown endpoint: {self.path}"})
                return
            self._send_json(200, result)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            self._send_json(500, {"error": str(exc)})

    def _do_nearby(self, payload: dict, lat, lon):
        if lat is None or lon is None:
            self._send_json(400, {"error": "lat and lon required for /nearby"})
            return
        try:
            from backend.ingest import fetch_weather_5factor
            from backend.agent import _get_or_refresh_snapshot, DEFAULT_SNAPSHOT_PATH

            snap = _get_or_refresh_snapshot(DEFAULT_SNAPSHOT_PATH)
            stations = snap.get("stations", [])
            reading_time = snap.get("reading_time")
            max_km = float(payload.get("max_km", 25))

            wkey = os.getenv("WKEY", "").strip()
            if wkey:
                try:
                    weather = fetch_weather_5factor(wkey, lat, lon)
                except Exception:
                    weather = snap.get("weather", {})
            else:
                weather = snap.get("weather", {})

            results = scan_nearby_grounds(
                user_lat=lat, user_lon=lon,
                stations=stations, weather=weather,
                reading_time=reading_time,
                max_scan_km=max_km,
                max_results=int(payload.get("max_results", 8)),
            )

            self._send_json(200, {
                "user_lat": lat,
                "user_lon": lon,
                "weather": weather,
                "reading_time": reading_time,
                "results": results,
                "count": len(results),
            })
        except Exception as exc:
            import traceback
            traceback.print_exc()
            self._send_json(500, {"error": str(exc)})

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        print(f"  [{self.address_string()}] {format % args}")


def run_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    wkey = os.getenv("WKEY", "")
    cpcb = os.getenv("CPCB_KEY", "")
    print(f"\nClear Air Window API  →  http://{host}:{port}")
    print(f"  WKEY:     {'✓ set' if wkey else '✗ missing'}")
    print(f"  CPCB_KEY: {'✓ set' if cpcb else '✗ missing'}")
    print(f"\nEndpoints:")
    print(f"  POST /advise           text advisory (send lat/lon for exact location)")
    print(f"  POST /nearby           nearest playable ground scan (requires lat/lon)")
    print(f"  POST /voice-advise     audio advisory")
    print(f"  GET  /health           status")
    print(f"  GET  /refresh          force AQI data refresh\n")
    server = ThreadingHTTPServer((host, port), AdvisoryHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    run_server()
