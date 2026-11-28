import json
import os
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", 8000))


def format_duration(ms: int) -> str:
    if not ms or ms <= 0:
        return "0:00"
    total_seconds = ms // 1000
    minutes = total_seconds // 60
    seconds = total_seconds % 60
    return f"{minutes}:{seconds:02d}"


def search_tracks(query: str, limit: int = 10) -> list[dict]:
    if not query.strip():
        return []

    safe_limit = max(1, min(limit, 50))
    params = urllib.parse.urlencode({
        "term": query.strip(),
        "media": "music",
        "entity": "song",
        "limit": safe_limit,
    })
    url = f"https://itunes.apple.com/search?{params}"

    req = urllib.request.Request(
        url,
        headers={"User-Agent": "VybeServer/1.0"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    tracks = []
    for item in data.get("results", []):
        audio_url = item.get("previewUrl") or ""
        if not audio_url:
            continue

        artwork = item.get("artworkUrl100") or ""
        if artwork:
            artwork = artwork.replace("100x100bb", "600x600bb")

        duration_ms = int(item.get("trackTimeMillis") or 0)
        tracks.append({
            "id": str(item.get("trackId") or ""),
            "title": item.get("trackName") or "Sem título",
            "artist": item.get("artistName") or "Artista desconhecido",
            "album": item.get("collectionName") or "",
            "audioUrl": audio_url,
            "artworkUrl": artwork,
            "duration_ms": duration_ms,
            "duration_str": format_duration(duration_ms),
        })

    return tracks[:safe_limit]


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, status_code: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/":
            self._send_json(200, {"status": "ok", "service": "vybe-server"})
            return

        if path == "/search":
            params = urllib.parse.parse_qs(parsed.query)
            query = (params.get("q") or [""])[0]
            raw_limit = (params.get("limit") or ["10"])[0]
            try:
                limit = int(raw_limit)
            except ValueError:
                limit = 10

            try:
                results = search_tracks(query=query, limit=limit)
                self._send_json(200, {"results": results})
            except Exception as exc:
                self._send_json(500, {"results": [], "error": str(exc)})
            return

        self._send_json(404, {"error": "Not found"})

    def log_message(self, format, *args):
        print(f"[vybe-server] {self.address_string()} - {format % args}", flush=True)


if __name__ == "__main__":
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Servidor a correr em http://{HOST}:{PORT}", flush=True)
    server.serve_forever()
