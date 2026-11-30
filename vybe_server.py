
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import tempfile
from urllib.parse import parse_qs, quote, urlparse

import yt_dlp

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", 8000))


def fmt_sec(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 60}:{s % 60:02d}"


def run_search(query: str, limit: int = 10, base_url: str = "") -> dict:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": "in_playlist",
    }

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)

    items = []

    for entry in (info or {}).get("entries") or []:
        if not isinstance(entry, dict):
            continue

        vid = str(entry.get("id") or "").strip()
        raw_url = str(
            entry.get("url") or entry.get("webpage_url") or ""
        ).strip()

        if not vid and "v=" in raw_url:
            vid = raw_url.split("v=")[-1].split("&")[0]

        if not vid:
            continue

        duration = entry.get("duration")
        thumbs = entry.get("thumbnails") or []

        thumb = next(
            (
                x.get("url")
                for x in reversed(thumbs)
                if isinstance(x, dict) and x.get("url")
            ),
            None,
        )

        thumb_final = thumb or (
            f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        )

        webpage_url = (
            raw_url
            if raw_url.startswith("http")
            else f"https://www.youtube.com/watch?v={vid}"
        )

        download_path = (
            f"/download?url={quote(webpage_url, safe='')}"
            f"&video_id={quote(vid, safe='')}"
        )

        audio_url = (
            f"{base_url.rstrip('/')}{download_path}"
            if base_url
            else download_path
        )

        items.append({
            "video_id": vid,
            "title": str(entry.get("title") or "Sem título"),
            "artist": str(
                entry.get("uploader")
                or entry.get("channel")
                or "YouTube"
            ),
            "duration_str": (
                fmt_sec(duration)
                if isinstance(duration, (int, float))
                else "--:--"
            ),
            "webpage_url": webpage_url,
            "thumb_url": thumb_final,
            "audioUrl": audio_url,
            "artworkUrl": thumb_final,
        })

    return {"results": items}


def run_download(url: str, video_id: str = "track"):
    tmp_dir = Path(tempfile.mkdtemp(prefix="vybe_render_"))

    safe_vid = "".join(
        c for c in video_id
        if c.isalnum() or c in ("-", "_")
    ) or "track"

    out_template = str(
        tmp_dir / f"%(title).55s [{safe_vid}].%(ext)s"
    )

    options = {
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": out_template,
        "quiet": True,
        "no_warnings": True,
        "extractor_args": {
            "youtube": {
                "player_client": ["android", "web"],
            }
        },
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }],
    }

    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.extract_info(url, download=True)

        mp3_file = next(tmp_dir.glob("*.mp3"), None)

        if (
            not mp3_file
            or not mp3_file.exists()
            or mp3_file.stat().st_size <= 0
        ):
            raise FileNotFoundError(
                "O download terminou, mas o MP3 não foi localizado."
            )

        return mp3_file, tmp_dir

    except Exception:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise


class VybeHandler(BaseHTTPRequestHandler):

    def _get_base_url(self):
        env_base = os.environ.get("PUBLIC_BASE_URL", "").strip()

        if env_base:
            return env_base

        host = self.headers.get("Host", "").strip()

        if not host:
            return ""

        proto = self.headers.get(
            "X-Forwarded-Proto", "https"
        ).split(",")[0].strip() or "https"

        return f"{proto}://{host}"

    def _send_json(self, status: int, payload: dict):
        raw = json.dumps(
            payload, ensure_ascii=False
        ).encode("utf-8")

        self.send_response(status)
        self.send_header(
            "Content-Type",
            "application/json; charset=utf-8"
        )
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)

        if parsed.path == "/":
            self._send_json(200, {
                "status": "ok",
                "service": "vybe-server"
            })
            return

        if parsed.path == "/search":
            q = (params.get("q") or [""])[0].strip()

            if not q:
                self._send_json(400, {
                    "error": "Parâmetro 'q' é obrigatório."
                })
                return

            try:
                limit = int(
                    (params.get("limit") or ["10"])[0]
                )

                data = run_search(
                    q,
                    limit=max(1, min(25, limit)),
                    base_url=self._get_base_url(),
                )

                self._send_json(200, data)

            except Exception as exc:
                self._send_json(500, {"error": str(exc)})

            return

        if parsed.path == "/download":

            # Aceita o formato antigo: /download?id=VIDEO_ID
            video_id = (
                params.get("video_id")
                or params.get("id")
                or ["track"]
            )[0].strip()

            # Aceita também o formato novo: /download?url=...
            url = (params.get("url") or [""])[0].strip()

            # Se recebeu somente o ID, monta a URL do YouTube.
            if not url and video_id != "track":
                if len(video_id) != 11:
                    self._send_json(400, {
                        "error": "ID de vídeo inválido."
                    })
                    return

                url = (
                    "https://www.youtube.com/watch?v="
                    + video_id
                )

            if not url.startswith(
                ("https://www.youtube.com/", "https://youtube.com/",
                 "https://youtu.be/")
            ):
                self._send_json(400, {
                    "error": "URL inválida."
                })
                return

            tmp_dir = None

            try:
                mp3_file, tmp_dir = run_download(
                    url,
                    video_id=video_id
                )

                data = mp3_file.read_bytes()

                self.send_response(200)
                self.send_header(
                    "Content-Type", "audio/mpeg"
                )
                self.send_header(
                    "Content-Disposition",
                    f'attachment; filename="{mp3_file.name}"'
                )
                self.send_header(
                    "Content-Length", str(len(data))
                )
                self.end_headers()
                self.wfile.write(data)

            except Exception as exc:
                print(
                    f"[DOWNLOAD ERROR] {exc}",
                    flush=True
                )
                self._send_json(500, {"error": str(exc)})

            finally:
                if tmp_dir and tmp_dir.exists():
                    shutil.rmtree(
                        tmp_dir, ignore_errors=True
                    )

            return

        self._send_json(404, {
            "error": "Rota não encontrada."
        })

    def log_message(self, format, *args):
        print(
            f"[vybe-server] {self.address_string()} - "
            f"{format % args}",
            flush=True
        )


def main():
    server = ThreadingHTTPServer(
        (HOST, PORT), VybeHandler
    )

    print(
        f"Vybe server ativo em http://{HOST}:{PORT}",
        flush=True
    )

    server.serve_forever()


if __name__ == "__main__":
    main()
