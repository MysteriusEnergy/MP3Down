import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic
from urllib.parse import parse_qs, urlsplit
import winreg

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / ".deps"))
import imageio_ffmpeg
import webview
import yt_dlp
from yt_dlp.utils import sanitize_filename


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


def convert(source, title, destination):
    output = source.parent / "result.mp3"
    subprocess.run([
        imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-v", "error", "-i", str(source),
        "-vn", "-codec:a", "libmp3lame", "-q:a", "2", "-metadata", f"title={title}", str(output)
    ], check=True, creationflags=subprocess.CREATE_NO_WINDOW)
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

    def download(self, text):
        try:
            url = video_url(text)
        except ValueError:
            return {"error": "Pega el enlace de un video de YouTube."}
        if not self._lock.acquire(False):
            return {"error": "Ya hay una descarga en curso."}
        last = 0

        def progress(data):
            nonlocal last
            now = monotonic()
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
            window.evaluate_js("preparing()")
            with TemporaryDirectory(dir=folder) as tmp:
                options = {
                    "format": "bestaudio[protocol=https]/bestaudio/best[height<=360]/best",
                    "noplaylist": True,
                    "concurrent_fragment_downloads": 4,
                    "noprogress": True,
                    "outtmpl": str(Path(tmp).joinpath("audio")).replace("%", "%%") + ".%(ext)s",
                    "quiet": True, "no_warnings": True, "progress_hooks": [progress],
                    "socket_timeout": 20, "retries": 2,
                    "js_runtimes": {"node": {"path": shutil.which("node")}},
                    "match_filter": yt_dlp.utils.match_filter_func("!is_live"),
                }
                with yt_dlp.YoutubeDL(options) as client:
                    info = client.extract_info(url, download=True)
                    source = Path(client.prepare_filename(info))
                if not source.is_file():
                    return {"error": "El video no está disponible o sigue en directo."}
                window.evaluate_js("progress(100)")
                result = convert(source, info["title"], folder)
                return {"file": result.name, "folder": str(folder)}
        except yt_dlp.utils.DownloadError as exc:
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
        "MP3Down", html=(ROOT / "index.html").read_text(encoding="utf-8"),
        js_api=App(), width=650, height=685, min_size=(420, 520),
        background_color="#101113",
    )
    webview.start(gui="edgechromium")
