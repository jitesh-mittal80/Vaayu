import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from backend.agent import advise_from_audio, advise_from_text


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
        if self.path.rstrip("/") == "/health":
            self._send_json(200, {"status": "ok"})
            return
        self._send_json(404, {"error": "Not found"})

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
            if path == "/voice-advise" or payload.get("audio_base64"):
                result = advise_from_audio(
                    audio_base64=payload.get("audio_base64"),
                    simulate=simulate,
                    fallback_text=query,
                    ground_id=ground_id,
                )
            elif path == "/advise":
                result = advise_from_text(
                    query=query,
                    simulate=simulate,
                    ground_id=ground_id,
                )
            else:
                self._send_json(404, {"error": f"Unknown endpoint: {self.path}"})
                return

            self._send_json(200, result)
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})

    def log_message(self, format: str, *args) -> None:
        return


def run_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    server = ThreadingHTTPServer((host, port), AdvisoryHandler)
    print(f"Clear Air Window local API listening on http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    run_server()

