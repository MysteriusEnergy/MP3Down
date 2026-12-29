import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Lock
from time import monotonic
from urllib.parse import parse_qs, urlsplit
import winreg

ROOT = Path(__file__).resolve().parent
if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(ROOT / ".deps"))
import imageio_ffmpeg
import webview
import yt_dlp
from yt_dlp.utils import DownloadCancelled, formatSeconds, sanitize_filename


def client_options():
    node = ROOT / "node.exe"
    return {
        "quiet": True, "no_warnings": True, "noplaylist": True,
        "socket_timeout": 20, "retries": 2,
        "js_runtimes": {"node": {"path": str(node) if node.exists() else shutil.which("node")}},
    }


def downloads():
    key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as folder:
            value = winreg.QueryValueEx(folder, "{374DE290-123F-4565-9164-39C4925E467B}")[0]
        return Path(os.path.expandvars(value))
    except OSError:
        return Path.home() / "Downloads"


def video_url(text):
    text = text.strip()
    url = urlsplit(text if "://" in text else "https://" + text)
    parts = url.path.strip("/").split("/")
    code = ""
    if url.hostname == "youtu.be":
        code = parts[0]
    elif url.hostname in ("youtube.com", "www.youtube.com", "music.youtube.com", "m.youtube.com"):
        if parts == ["watch"]:
            code = parse_qs(url.query).get("v", [""])[0]
        elif len(parts) == 2 and parts[0] in ("shorts", "live", "embed"):
            code = parts[1]
    if not re.fullmatch(r"[\w-]{11}", code, re.ASCII):
        raise ValueError
    return "https://www.youtube.com/watch?v=" + code


def convert(source, title, destination, cancelled):
    output = source.parent / "result.mp3"
    with subprocess.Popen([
        imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-v", "error", "-i", str(source),
        "-vn", "-codec:a", "libmp3lame", "-q:a", "2", "-metadata", f"title={title}", str(output)
    ], creationflags=subprocess.CREATE_NO_WINDOW) as process:
        while process.poll() is None:
            if cancelled.wait(0.1):
                process.kill()
                raise DownloadCancelled()
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, process.args)
    if cancelled.is_set():
        raise DownloadCancelled()
    stem = sanitize_filename(title, is_id=False)[:110].strip(" .") or "Audio"
    if os.path.isreserved(stem):
        stem = "_" + stem
    target = destination / (stem + ".mp3")
    index = 1
    while True:
        try:
            return output.rename(target)
        except FileExistsError:
            target = destination / f"{stem} ({index}).mp3"
            index += 1


class App:
    def __init__(self):
        self._lock = Lock()
        self._folder = downloads()
        self._cancelled = Event()
        self._saved_folder = None
        self._metadata_lock = Lock()
        self._metadata_url = None
        self._expires = 0
        self._pending_info = None
        self._summary = None

    def _metadata(self, url, client=None):
        # A preview may still be loading when the folder dialog closes.
        while not self._metadata_lock.acquire(timeout=0.1):
            if client is not None:
                self._check_cancelled()
        try:
            if client is not None:
                self._check_cancelled()
            fresh = self._metadata_url == url and monotonic() < self._expires
            if not fresh or (client is not None and self._pending_info is None):
                if client is None:
                    with yt_dlp.YoutubeDL({**client_options(), "extractor_retries": 0}) as preview:
                        info = preview.extract_info(url, download=False, process=False)
                else:
                    info = client.extract_info(url, download=False, process=False)
                if not info or info.get("_type", "video") != "video":
                    raise yt_dlp.utils.DownloadError("Video no disponible")
                self._summary = {"id": url[-11:], "title": info.get("title") or "",
                                 "duration": formatSeconds(info["duration"]) if info.get("duration") else ""}
                self._metadata_url = url
                self._expires = monotonic() + 120
                self._pending_info = info
            if client is None:
                return self._summary
            # process_ie_result mutates the extractor result. Only hand it out once.
            info, self._pending_info = self._pending_info, None
            return info
        finally:
            self._metadata_lock.release()

    def preview(self, text):
        try:
            return self._metadata(video_url(text))
        except (ValueError, yt_dlp.utils.YoutubeDLError, OSError):
            return None

    def cancel(self):
        self._cancelled.set()

    def open_folder(self):
        if self._saved_folder and self._saved_folder.is_dir():
            os.startfile(self._saved_folder)

    def _check_cancelled(self, *_args, **_kwargs):
        if self._cancelled.is_set():
            raise DownloadCancelled()

    def download(self, text):
        try:
            url = video_url(text)
        except ValueError:
            return {"error": "Pega el enlace de un video de YouTube."}
        if not self._lock.acquire(False):
            return {"error": "Ya hay una descarga en curso."}
        self._cancelled.clear()
        last = 0
        first_byte = None

        def progress(data):
            nonlocal last, first_byte
            self._check_cancelled()
            now = monotonic()
            if first_byte is None and data.get("downloaded_bytes"):
                first_byte = now
            if data["status"] != "downloading" or now - last < 0.4:
                return
            last = now
            total = data.get("total_bytes") or data.get("total_bytes_estimate")
            percent = min(99, int(100 * data["downloaded_bytes"] / total)) if total else -1
            speed = int(data.get("speed") or 0)
            eta = data.get("eta")
            seconds = int(eta) if eta is not None else -1
            window.evaluate_js(f"progress({percent},{speed},{seconds})")

        try:
            selected = window.create_file_dialog(webview.FileDialog.FOLDER, directory=str(self._folder))
            if not selected:
                return {"cancelled": True}
            folder = self._folder = Path(selected[0])
            started = monotonic()
            window.evaluate_js("preparing()")
            live_filter = yt_dlp.utils.match_filter_func("!is_live")

            def check_video(info, *, incomplete=False):
                self._check_cancelled()
                return live_filter(info, incomplete=incomplete)

            with TemporaryDirectory(dir=folder) as tmp:
                options = {
                    **client_options(),
                    "format": "bestaudio[protocol=https]/bestaudio/best[height<=360]/best",
                    "concurrent_fragment_downloads": 4,
                    "noprogress": True,
                    "outtmpl": str(Path(tmp).joinpath("audio")).replace("%", "%%") + ".%(ext)s",
                    "progress_hooks": [progress],
                    "match_filter": check_video,
                }
                with yt_dlp.YoutubeDL(options) as client:
                    raw = self._metadata(url, client)
                    self._check_cancelled()
                    info = client.process_ie_result(raw, download=True)
                    self._check_cancelled()
                    source = Path(client.prepare_filename(info))
                if not source.is_file():
                    return {"error": "El video no está disponible o sigue en directo."}
                received = monotonic()
                window.evaluate_js("progress(100)")
                result = convert(source, info["title"], folder, self._cancelled)
                self._saved_folder = folder
                transfer = first_byte or received
                return {"file": result.name, "folder": str(folder),
                        "times": [transfer - started, received - transfer, monotonic() - received]}
        except DownloadCancelled:
            return {"cancelled": True}
        except yt_dlp.utils.DownloadError as exc:
            if self._cancelled.is_set():
                return {"cancelled": True}
            if "sign in" in str(exc).lower():
                return {"error": "YouTube pide iniciar sesión para este enlace."}
            return {"error": "No se pudo descargar. Revisa el enlace y tu conexión."}
        except subprocess.CalledProcessError:
            return {"error": "No se pudo convertir el audio a MP3."}
        except OSError:
            return {"error": "No se pudo guardar el archivo. Revisa la carpeta elegida."}
        finally:
            self._lock.release()


if __name__ == "__main__":
    window = webview.create_window(
        "MP3Down 2.0.1", html=(ROOT / "index.html").read_text(encoding="utf-8"),
        js_api=App(), width=650, height=685, min_size=(420, 520),
        background_color="#101113",
    )
    webview.start(gui="edgechromium")
